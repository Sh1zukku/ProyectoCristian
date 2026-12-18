"""Carga de la configuración de DocVet.

Orden de prioridad para la URL de la base de datos:
1. Variable de entorno ``DOCVET_DATABASE_URL``.
2. Clave ``[database] url`` del archivo ``config.toml``.

La ruta del archivo se toma de ``DOCVET_CONFIG``; si no está definida se usa
``config.toml`` en el directorio actual.
"""

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ENV_DATABASE_URL = "DOCVET_DATABASE_URL"
ENV_CONFIG_PATH = "DOCVET_CONFIG"
DEFAULT_CONFIG_PATH = Path("config.toml")
DEFAULT_MAX_ADJUNTO_MB = 25

_MB = 1024 * 1024


class ConfigError(Exception):
    """La configuración falta o es inválida."""


@dataclass(frozen=True)
class Settings:
    database_url: str
    max_adjunto_bytes: int = DEFAULT_MAX_ADJUNTO_MB * _MB
    pg_bin: Path | None = None


def load_settings(
    config_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    env = os.environ if environ is None else environ
    if config_path is None:
        config_path = Path(env.get(ENV_CONFIG_PATH, DEFAULT_CONFIG_PATH))

    datos = _leer_toml(config_path)

    database_url = env.get(ENV_DATABASE_URL) or datos.get("database", {}).get("url")
    if not database_url:
        raise ConfigError(
            f"Falta la URL de la base de datos: definí {ENV_DATABASE_URL} "
            f"o [database] url en {config_path}"
        )

    max_mb = datos.get("adjuntos", {}).get("max_mb", DEFAULT_MAX_ADJUNTO_MB)
    if not isinstance(max_mb, int | float) or max_mb <= 0:
        raise ConfigError(f"[adjuntos] max_mb debe ser un número positivo (vale {max_mb!r})")

    pg_bin = datos.get("respaldo", {}).get("bin")
    if pg_bin is not None and not isinstance(pg_bin, str):
        raise ConfigError("[respaldo] bin debe ser una ruta (texto)")

    return Settings(
        database_url=database_url,
        max_adjunto_bytes=int(max_mb * _MB),
        pg_bin=Path(pg_bin) if pg_bin else None,
    )


def _leer_toml(ruta: Path) -> dict[str, Any]:
    if not ruta.is_file():
        return {}
    try:
        with ruta.open("rb") as archivo:
            return tomllib.load(archivo)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(
            f"El archivo de configuración {ruta} no es TOML válido: {error}"
        ) from error
