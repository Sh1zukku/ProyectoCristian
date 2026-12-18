"""El archivo de copia de seguridad: un .zip con el dump, el manifiesto y, para Drive, un CSV."""

import json
import os
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

from docvet.errores import ErrorDeRespaldo
from docvet.respaldo.herramientas import HerramientasPg

FORMATO = 1
_DUMP = "docvet.dump"
_CSV = "estudio_adjunto.csv"
_MANIFIESTO = "manifiesto.json"


class TipoCopia(StrEnum):
    SIN_ADJUNTOS = "sin_adjuntos"
    COMPLETA = "completa"


@dataclass(frozen=True)
class Manifiesto:
    formato: int
    tipo: TipoCopia
    revision: str
    version_docvet: str
    creada: datetime
    adjuntos: int


def url_libpq(database_url: str) -> str:
    """La URL de SQLAlchemy convertida a la que entiende psycopg (libpq)."""
    libpq = make_url(database_url).set(drivername="postgresql")
    return libpq.render_as_string(hide_password=False)


def _version_docvet() -> str:
    try:
        return version("docvet")
    except PackageNotFoundError:
        return "desconocida"


def generar_copia(
    database_url: str, herramientas: HerramientasPg, destino: Path, tipo: TipoCopia
) -> Manifiesto:
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    try:
        # Junto al destino: si se corta el programa, queda bajo la carpeta que se barre.
        with tempfile.TemporaryDirectory(dir=destino.parent, prefix="dump-") as temporal:
            dump = Path(temporal) / _DUMP
            manifiesto, csv = _volcar(database_url, herramientas, dump, tipo)
            with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(dump, _DUMP)
                if csv is not None:
                    z.writestr(_CSV, csv)
                z.writestr(_MANIFIESTO, _a_json(manifiesto))
        os.replace(parcial, destino)
    except BaseException:
        parcial.unlink(missing_ok=True)
        raise
    return manifiesto


def _volcar(
    database_url: str, herramientas: HerramientasPg, dump: Path, tipo: TipoCopia
) -> tuple[Manifiesto, bytes | None]:
    """pg_dump, CSV y conteo comparten un mismo snapshot: ven la base en el mismo instante."""
    try:
        with psycopg.connect(url_libpq(database_url), autocommit=True) as con:
            con.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
            fila = con.execute("SELECT pg_export_snapshot()").fetchone()
            assert fila is not None
            argumentos = [
                "-Fc",
                "--no-owner",
                "--no-privileges",
                f"--snapshot={fila[0]}",
                "-f",
                str(dump),
            ]
            if tipo is TipoCopia.SIN_ADJUNTOS:
                argumentos.append("--exclude-table-data=estudio_adjunto")
            # La transacción sigue abierta: el snapshot exportado vale mientras corre pg_dump.
            herramientas.ejecutar("pg_dump", database_url, argumentos)

            revision = _revision_en(con)
            adjuntos_fila = con.execute("SELECT count(*) FROM estudio_adjunto").fetchone()
            assert adjuntos_fila is not None
            csv = _csv_sin_contenido(con) if tipo is TipoCopia.SIN_ADJUNTOS else None
            con.execute("ROLLBACK")
    except psycopg.Error as error:
        raise ErrorDeRespaldo(f"No se pudo leer la base para la copia: {error}") from error
    manifiesto = Manifiesto(
        formato=FORMATO,
        tipo=tipo,
        revision=revision,
        version_docvet=_version_docvet(),
        creada=datetime.now(UTC),
        adjuntos=adjuntos_fila[0],
    )
    return manifiesto, csv


def _revision_en(con: psycopg.Connection) -> str:
    fila = con.execute("SELECT version_num FROM alembic_version").fetchone()
    if fila is None:
        raise ErrorDeRespaldo("La base no tiene migraciones aplicadas.")
    return fila[0]


def _csv_sin_contenido(con: psycopg.Connection) -> bytes:
    columnas = [
        f'"{fila[0]}"'
        for fila in con.execute(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_schema = 'public' AND table_name = 'estudio_adjunto'"
            " AND column_name <> 'contenido' ORDER BY ordinal_position"
        )
    ]
    consulta = f"COPY (SELECT {', '.join(columnas)} FROM estudio_adjunto ORDER BY id)"
    consulta += " TO STDOUT WITH (FORMAT csv, HEADER)"
    partes: list[bytes] = []
    with con.cursor().copy(consulta) as copia:
        partes.extend(bytes(trozo) for trozo in copia)
    return b"".join(partes)


def _a_json(m: Manifiesto) -> str:
    return json.dumps(
        {
            "formato": m.formato,
            "tipo": m.tipo.value,
            "revision": m.revision,
            "version_docvet": m.version_docvet,
            "creada": m.creada.isoformat(),
            "adjuntos": m.adjuntos,
        },
        indent=2,
    )


def leer_manifiesto(archivo: Path) -> Manifiesto:
    ajeno = ErrorDeRespaldo("El archivo no es una copia de DocVet.")
    try:
        with zipfile.ZipFile(archivo) as z:
            datos = json.loads(z.read(_MANIFIESTO))
        manifiesto = Manifiesto(
            formato=int(datos["formato"]),
            tipo=TipoCopia(datos["tipo"]),
            revision=str(datos["revision"]),
            version_docvet=str(datos["version_docvet"]),
            creada=datetime.fromisoformat(datos["creada"]),
            adjuntos=int(datos["adjuntos"]),
        )
    except (OSError, zipfile.BadZipFile, KeyError, ValueError, TypeError) as error:
        raise ajeno from error
    if manifiesto.formato > FORMATO:
        raise ErrorDeRespaldo("La copia es de una versión más nueva de DocVet.")
    return manifiesto


def nombre_copia(tipo_nombre: str, ahora: datetime, revision: str) -> str:
    return f"{tipo_nombre}-{ahora:%Y-%m-%d-%H%M}-{revision}.zip"


def ruta_libre(ruta: Path) -> Path:
    """Nunca pisa una copia previa: si el nombre existe, agrega un contador."""
    candidata, n = ruta, 1
    while candidata.exists():
        n += 1
        candidata = ruta.with_name(f"{ruta.stem}-{n}{ruta.suffix}")
    return candidata


def conservar_ultimas(carpeta: Path, prefijo: str, cantidad: int) -> list[Path]:
    copias = sorted(carpeta.glob(f"{prefijo}*.zip"), key=lambda p: p.name)
    sobrantes = copias[:-cantidad] if cantidad > 0 else copias
    for copia in sobrantes:
        copia.unlink()
    return sobrantes
