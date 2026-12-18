# -*- mode: python ; coding: utf-8 -*-
"""Receta de PyInstaller: dist/DocVet/ con DocVet.exe y DocVetAdmin.exe.

Armar: uv run pyinstaller empaquetado/docvet.spec --noconfirm
"""

import os

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_submodules,
    copy_metadata,
)

RAIZ = os.path.abspath(os.path.join(SPECPATH, ".."))  # noqa: F821

datas = (
    [(os.path.join(RAIZ, "migrations"), "migrations")]
    + collect_data_files("docvet")
    + copy_metadata("docvet")
)
hiddenimports = (
    collect_submodules("alembic")
    + ["logging.config"]
    + collect_submodules("docvet.models")
)
excludes_datas = ["__pycache__"]


def _sin_pycache(entradas):
    return [e for e in entradas if not any(x in e[0] for x in excludes_datas)]


def _analisis(script):
    a = Analysis(  # noqa: F821
        [os.path.join(RAIZ, "empaquetado", script)],
        pathex=[os.path.join(RAIZ, "src")],
        datas=datas,
        hiddenimports=hiddenimports,
    )
    a.datas = _sin_pycache(a.datas)
    return a


a_gui = _analisis("docvet_gui.py")
a_admin = _analisis("docvet_admin.py")

exe_gui = EXE(  # noqa: F821
    PYZ(a_gui.pure),  # noqa: F821
    a_gui.scripts,
    [],
    exclude_binaries=True,
    name="DocVet",
    console=False,
)
exe_admin = EXE(  # noqa: F821
    PYZ(a_admin.pure),  # noqa: F821
    a_admin.scripts,
    [],
    exclude_binaries=True,
    name="DocVetAdmin",
    console=True,
)

COLLECT(  # noqa: F821
    exe_gui,
    a_gui.binaries,
    a_gui.datas,
    exe_admin,
    a_admin.binaries,
    a_admin.datas,
    name="DocVet",
)
