"""Dónde viven la configuración, los recursos y las copias locales.

Empaquetada (PyInstaller), la app lee su configuración de ``%PROGRAMDATA%\\DocVet``;
en desarrollo, de la carpeta actual.
"""

import os
import sys
from collections.abc import Mapping
from pathlib import Path


def empaquetado() -> bool:
    return bool(getattr(sys, "frozen", False))


def carpeta_recursos() -> Path:
    """Donde están ``migrations``, ``alembic.ini``, etc.: ``_MEIPASS`` o la raíz del repo."""
    if empaquetado():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[2]


def carpeta_instalacion(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    return Path(env.get("PROGRAMDATA", r"C:\ProgramData")) / "DocVet"


def carpeta_configuracion(
    environ: Mapping[str, str] | None = None,
    *,
    frozen: bool | None = None,
    cwd: Path | None = None,
) -> Path:
    if empaquetado() if frozen is None else frozen:
        return carpeta_instalacion(environ)
    return Path.cwd() if cwd is None else cwd


def carpeta_respaldos_locales(environ: Mapping[str, str] | None = None) -> Path:
    return carpeta_instalacion(environ) / "respaldos"
