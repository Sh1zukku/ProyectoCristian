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
    if not _esta_vacia(database_url):
        if not reemplazar:
            raise ErrorDeRespaldo("La base ya tiene datos. Para pisarlos, agregá --reemplazar.")
        previa = carpeta_respaldos / nombre_copia(
            "antes-de-restaurar", ahora, _revision_de_la_base(database_url)
        )
        generar_copia(database_url, herramientas, previa, TipoCopia.COMPLETA)
        _vaciar(database_url)

    with tempfile.TemporaryDirectory() as temporal:
        with zipfile.ZipFile(archivo) as z:
            dump = Path(z.extract(_DUMP, temporal))
            csv_adjuntos = z.read(_CSV) if _CSV in z.namelist() else None
        _restaurar_dump(database_url, herramientas, dump, Path(temporal))
    if manifiesto.tipo is TipoCopia.SIN_ADJUNTOS:
        if csv_adjuntos is None:
            raise ErrorDeRespaldo("La copia no trae la lista de archivos adjuntos.")
        _cargar_adjuntos_sin_contenido(database_url, csv_adjuntos, ahora)
    if manifiesto.revision != revision_del_programa():
        actualizar_a_head(database_url)
    return manifiesto


def _restaurar_dump(
    database_url: str, herramientas: HerramientasPg, dump: Path, temporal: Path
) -> None:
    argumentos = ["--no-owner", "--no-privileges", "--exit-on-error", str(dump)]
    try:
        herramientas.ejecutar("pg_restore", database_url, argumentos)
        return
    except ErrorDeRespaldo as error:
        if "unrecognized configuration parameter" not in str(error):
            raise
    # Herramientas más nuevas que el servidor: el dump trae SET que el servidor no conoce
    # (p. ej. transaction_timeout). Se pasa por SQL, sin esas líneas, y se carga con psql.
    _vaciar(database_url)
    script = temporal / "docvet.sql"
    herramientas.convertir_a_sql(dump, script)
    lineas = script.read_bytes().splitlines(keepends=True)
    script.write_bytes(
        b"".join(ln for ln in lineas if not ln.startswith(b"SET transaction_timeout"))
    )
    herramientas.ejecutar(
        "psql", database_url, ["-q", "-1", "-v", "ON_ERROR_STOP=1", "-f", str(script)]
    )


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
