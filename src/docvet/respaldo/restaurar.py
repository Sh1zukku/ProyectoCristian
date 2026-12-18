"""Restauración de una copia de seguridad sobre la base de datos."""

import csv
import io
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy import create_engine

from docvet.db.migraciones import (
    actualizar_a_head,
    revision_actual,
    revision_conocida,
    revision_del_programa,
)
from docvet.errores import ErrorDeRespaldo
from docvet.respaldo.archivo import (
    Manifiesto,
    TipoCopia,
    generar_copia,
    leer_manifiesto,
    nombre_copia,
    ruta_libre,
    url_libpq,
)
from docvet.respaldo.herramientas import HerramientasPg

_DUMP = "docvet.dump"
_CSV = "estudio_adjunto.csv"
_MOTIVO_ANULACION = "No incluido en la copia de seguridad"


def restaurar(
    database_url: str,
    herramientas: HerramientasPg,
    archivo: Path,
    *,
    reemplazar: bool = False,
    carpeta_respaldos: Path,
    ahora: datetime,
) -> Manifiesto:
    manifiesto = leer_manifiesto(archivo)
    if not revision_conocida(manifiesto.revision):
        raise ErrorDeRespaldo(
            "La copia es de una versión de DocVet más nueva que este programa. "
            "Usá el programa con el que se hizo."
        )
    # El archivo se valida entero antes de tocar la base.
    csv_adjuntos = _validar_archivo(archivo, manifiesto)
    previa: Path | None = None
    if not _esta_vacia(database_url):
        if not reemplazar:
            raise ErrorDeRespaldo("La base ya tiene datos. Para pisarlos, agregá --reemplazar.")
        previa = ruta_libre(
            carpeta_respaldos
            / nombre_copia("antes-de-restaurar", ahora, _revision_de_la_base(database_url))
        )
        generar_copia(database_url, herramientas, previa, TipoCopia.COMPLETA)
        _vaciar(database_url)
    try:
        _aplicar(database_url, herramientas, archivo, manifiesto, csv_adjuntos, ahora)
    except Exception as error:
        if previa is None:
            raise
        raise ErrorDeRespaldo(
            f"No se pudo restaurar la copia ({error}). "
            f"La base quedó vacía o incompleta; los datos anteriores están en {previa}."
        ) from error
    return manifiesto


def _validar_archivo(archivo: Path, manifiesto: Manifiesto) -> bytes | None:
    try:
        with zipfile.ZipFile(archivo) as z:
            nombres = set(z.namelist())
            if _DUMP not in nombres:
                raise ErrorDeRespaldo("La copia no trae los datos (falta docvet.dump).")
            if manifiesto.tipo is not TipoCopia.SIN_ADJUNTOS:
                return None
            if _CSV not in nombres:
                raise ErrorDeRespaldo("La copia no trae la lista de archivos adjuntos.")
            return z.read(_CSV)
    except (OSError, zipfile.BadZipFile) as error:
        raise ErrorDeRespaldo("El archivo no es una copia de DocVet.") from error


def _aplicar(
    database_url: str,
    herramientas: HerramientasPg,
    archivo: Path,
    manifiesto: Manifiesto,
    csv_adjuntos: bytes | None,
    ahora: datetime,
) -> None:
    with tempfile.TemporaryDirectory() as temporal:
        with zipfile.ZipFile(archivo) as z:
            dump = Path(z.extract(_DUMP, temporal))
        _restaurar_dump(database_url, herramientas, dump, Path(temporal))
    if csv_adjuntos is not None:
        _cargar_adjuntos_sin_contenido(database_url, csv_adjuntos, ahora)
    if manifiesto.revision != revision_del_programa():
        actualizar_a_head(database_url)


def _restaurar_dump(
    database_url: str, herramientas: HerramientasPg, dump: Path, temporal: Path
) -> None:
    # --single-transaction: si algo falla, no queda una base a medio restaurar.
    argumentos = [
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
        "--single-transaction",
        str(dump),
    ]
    try:
        herramientas.ejecutar("pg_restore", database_url, argumentos)
        return
    except ErrorDeRespaldo as error:
        if "unrecognized configuration parameter" not in str(error):
            raise
        original = error
    # Herramientas más nuevas que el servidor: el dump trae SET que el servidor no conoce.
    # Se pasa por SQL, sin esa línea, y se carga con psql. La conversión y el chequeo van
    # antes de vaciar: si el script se rechaza, la base queda como estaba.
    script = temporal / "docvet.sql"
    herramientas.convertir_a_sql(dump, script)
    lineas = script.read_bytes().splitlines(keepends=True)
    if not _protegido_por_restrict(lineas):
        raise ErrorDeRespaldo(
            "Las herramientas de PostgreSQL no protegen la restauración por psql "
            "(hacen falta 17.6, 16.10, 15.14 o más nuevas, que agregan \\restrict). "
            "Actualizá PostgreSQL o usá herramientas de la misma versión que el servidor. "
            f"(pg_restore había fallado antes: {original})"
        )
    _vaciar(database_url)
    # Solo se quita transaction_timeout (el único SET de PG17+ que pg_dump emite al inicio).
    # startswith es seguro: pg_dump pone cada SET en su propia línea al comienzo, y los datos
    # de las tablas de DocVet van en COPY, donde una línea de texto no puede empezar así
    # sin ser parte de un valor de columna de varias líneas, que DocVet no guarda.
    script.write_bytes(
        b"".join(ln for ln in lineas if not ln.startswith(b"SET transaction_timeout"))
    )
    try:
        herramientas.ejecutar(
            "psql", database_url, ["-q", "-1", "-v", "ON_ERROR_STOP=1", "-f", str(script)]
        )
    except ErrorDeRespaldo as error:
        raise ErrorDeRespaldo(f"{error} (pg_restore había fallado antes: {original})") from original


def _protegido_por_restrict(lineas: list[bytes]) -> bool:
    """El script abre con \\restrict: psql no ejecuta meta-comandos que vengan en los datos.

    pg_restore (17.6, 16.10, 15.14 y posteriores) lo escribe después de los comentarios del
    encabezado y antes de cualquier SQL. Sin esa línea, un dump armado a mano podría hacer
    que psql ejecute comandos en la PC (por ejemplo con \\!).
    """
    for linea in lineas:
        texto = linea.strip()
        if not texto or texto.startswith(b"--"):
            continue
        return texto.startswith(b"\\restrict ")
    return False


def _esta_vacia(database_url: str) -> bool:
    with psycopg.connect(url_libpq(database_url)) as con:
        fila = con.execute("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'").fetchone()
        assert fila is not None
        return fila[0] == 0


def _revision_de_la_base(database_url: str) -> str:
    engine = create_engine(database_url)
    try:
        with engine.connect() as conexion:
            return revision_actual(conexion) or "sin-migrar"
    finally:
        engine.dispose()


def _vaciar(database_url: str) -> None:
    with psycopg.connect(url_libpq(database_url), autocommit=True) as con:
        con.execute("DROP SCHEMA public CASCADE")
        con.execute("CREATE SCHEMA public")


def _cargar_adjuntos_sin_contenido(database_url: str, datos: bytes, ahora: datetime) -> None:
    """Inserta los adjuntos de la copia de Drive como archivos eliminados (sin contenido)."""
    columnas = next(csv.reader(io.StringIO(datos.decode("utf-8"))))
    motivo = f"No incluido en la copia de seguridad (restaurada el {ahora:%d/%m/%Y})"
    try:
        with psycopg.connect(url_libpq(database_url)) as con, con.transaction():
            fila = con.execute("SELECT id FROM usuario WHERE es_propietario").fetchone()
            filas = _copiar_a_temporal(con, columnas, datos)
            if filas and fila is None:
                raise ErrorDeRespaldo("La copia no tiene un propietario para marcar los archivos.")
            if filas:
                _insertar_desde_temporal(con, columnas, fila[0], motivo, ahora)
            _ajustar_secuencia(con)
    except psycopg.Error as error:
        raise ErrorDeRespaldo(f"No se pudieron restaurar los adjuntos: {error}") from error


def _copiar_a_temporal(con: psycopg.Connection, columnas: list[str], datos: bytes) -> int:
    lista = sql.SQL(", ").join(sql.Identifier(c) for c in columnas)
    con.execute(
        sql.SQL(
            "CREATE TEMP TABLE adjunto_copia ON COMMIT DROP AS"
            " SELECT {} FROM estudio_adjunto WITH NO DATA"
        ).format(lista)
    )
    with con.cursor().copy(
        sql.SQL("COPY adjunto_copia ({}) FROM STDIN WITH (FORMAT csv, HEADER)").format(lista)
    ) as copia:
        copia.write(datos)
    fila = con.execute("SELECT count(*) FROM adjunto_copia").fetchone()
    assert fila is not None
    return fila[0]


def _insertar_desde_temporal(
    con: psycopg.Connection, columnas: list[str], propietario: int, motivo: str, ahora: datetime
) -> None:
    # Lo que ya estaba anulado o eliminado conserva sus datos; el resto se marca ahora.
    por_columna = {
        "anulado": sql.SQL("true"),
        "motivo_anulacion": sql.SQL("CASE WHEN anulado THEN motivo_anulacion ELSE {} END").format(
            sql.Literal(_MOTIVO_ANULACION)
        ),
        "anulado_at": sql.SQL("CASE WHEN anulado THEN anulado_at ELSE {} END").format(
            sql.Literal(ahora)
        ),
        "anulado_by": sql.SQL("CASE WHEN anulado THEN anulado_by ELSE {} END").format(
            sql.Literal(propietario)
        ),
        "eliminado": sql.SQL("true"),
        "motivo_eliminacion": sql.SQL(
            "CASE WHEN eliminado THEN motivo_eliminacion ELSE {} END"
        ).format(sql.Literal(motivo)),
        "eliminado_at": sql.SQL("CASE WHEN eliminado THEN eliminado_at ELSE {} END").format(
            sql.Literal(ahora)
        ),
        "eliminado_by": sql.SQL("CASE WHEN eliminado THEN eliminado_by ELSE {} END").format(
            sql.Literal(propietario)
        ),
    }
    destino = sql.SQL(", ").join(sql.Identifier(c) for c in columnas)
    origen = sql.SQL(", ").join(por_columna.get(c, sql.Identifier(c)) for c in columnas)
    con.execute(
        sql.SQL("INSERT INTO estudio_adjunto ({}) SELECT {} FROM adjunto_copia ORDER BY id").format(
            destino, origen
        )
    )


def _ajustar_secuencia(con: psycopg.Connection) -> None:
    fila = con.execute("SELECT pg_get_serial_sequence('estudio_adjunto', 'id')").fetchone()
    assert fila is not None and fila[0] is not None
    secuencia = sql.SQL(fila[0])
    # Nunca hacia atrás: el dump pudo traer la secuencia más adelantada que el CSV.
    con.execute(
        sql.SQL(
            "SELECT setval({}, GREATEST((SELECT coalesce(max(id), 1) FROM estudio_adjunto),"
            " (SELECT last_value FROM {})))"
        ).format(sql.Literal(fila[0]), secuencia)
    )
