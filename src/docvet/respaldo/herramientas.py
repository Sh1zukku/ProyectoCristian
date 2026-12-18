"""Ubicación y ejecución de las herramientas de PostgreSQL (pg_dump, pg_restore, psql)."""

import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from sqlalchemy.engine import make_url

from docvet.errores import ErrorDeRespaldo

_PROGRAMAS_POSTGRES = Path(r"C:\Program Files\PostgreSQL")
_EXTENSION = ".exe" if sys.platform == "win32" else ""


def _nombre(programa: str) -> str:
    return programa + _EXTENSION


@dataclass(frozen=True)
class HerramientasPg:
    bin: Path

    def ejecutar(
        self,
        programa: Literal["pg_dump", "pg_restore", "psql"],
        database_url: str,
        argumentos: Sequence[str],
        *,
        entrada: bytes | None = None,
    ) -> bytes:
        url = make_url(database_url)
        comando = [
            str(self.bin / _nombre(programa)),
            "-h",
            url.host or "localhost",
            "-p",
            str(url.port or 5432),
            "-U",
            url.username or "",
            "-d",
            url.database or "",
            *argumentos,
        ]
        return _correr(programa, comando, url.password, entrada)

    def convertir_a_sql(self, dump: Path, script: Path) -> None:
        """pg_restore sin conexión: escribe el dump como script SQL."""
        comando = [
            str(self.bin / _nombre("pg_restore")),
            "--no-owner",
            "--no-privileges",
            "-f",
            str(script),
            str(dump),
        ]
        _correr("pg_restore", comando, None, None)

    def version(self) -> str:
        comando = [str(self.bin / _nombre("pg_dump")), "--version"]
        return _correr("pg_dump", comando, None, None).decode("utf-8", errors="replace").strip()


def _correr(programa: str, comando: list[str], clave: str | None, entrada: bytes | None) -> bytes:
    """Ejecuta el programa; los fallos salen como ErrorDeRespaldo sin la clave."""
    entorno = {**os.environ, "PGPASSWORD": clave or ""}
    opciones = {}
    if sys.platform == "win32":
        opciones["creationflags"] = subprocess.CREATE_NO_WINDOW

    def limpiar(texto: str) -> str:
        return texto.replace(clave, "***") if clave else texto

    try:
        resultado = subprocess.run(
            comando, input=entrada, capture_output=True, env=entorno, check=False, **opciones
        )
    except OSError as error:
        raise ErrorDeRespaldo(
            limpiar(f"No se pudo ejecutar {programa}: {error.strerror or error}")
        ) from error
    if resultado.returncode != 0:
        detalle = limpiar(resultado.stderr.decode("utf-8", errors="replace").strip())[:500]
        raise ErrorDeRespaldo(f"{programa} falló: {detalle}")
    return resultado.stdout


def buscar_herramientas(
    configurado: Path | None, programas: Path = _PROGRAMAS_POSTGRES
) -> HerramientasPg:
    if configurado is not None:
        if (
            not (configurado / _nombre("pg_dump")).is_file()
            and not (configurado / "pg_dump.exe").is_file()
        ):
            raise ErrorDeRespaldo(
                f"No está pg_dump en {configurado}. Revisá [respaldo] bin en config.toml."
            )
        return HerramientasPg(configurado)

    candidatas: list[tuple[int, Path]] = []
    if programas.is_dir():
        for carpeta in programas.iterdir():
            bin_ = carpeta / "bin"
            if carpeta.name.isdecimal() and (
                (bin_ / "pg_dump.exe").is_file() or (bin_ / _nombre("pg_dump")).is_file()
            ):
                candidatas.append((int(carpeta.name), bin_))
    if candidatas:
        return HerramientasPg(max(candidatas)[1])

    # Último recurso, pensado para CI sin la instalación de Windows.
    en_path = shutil.which("pg_dump")
    if en_path:
        return HerramientasPg(Path(en_path).parent)
    raise ErrorDeRespaldo(
        "No se encontraron las herramientas de PostgreSQL (pg_dump). "
        "Instalá PostgreSQL o indicá [respaldo] bin en config.toml."
    )
