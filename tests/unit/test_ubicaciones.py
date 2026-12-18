"""Dónde viven la configuración, los recursos y las copias locales."""

import sys
from pathlib import Path

from docvet.ubicaciones import (
    carpeta_configuracion,
    carpeta_instalacion,
    carpeta_recursos,
    carpeta_respaldos_locales,
)


def test_en_desarrollo_la_configuracion_es_la_carpeta_actual(tmp_path):
    assert carpeta_configuracion({}, frozen=False, cwd=tmp_path) == tmp_path


def test_empaquetado_la_configuracion_va_en_programdata(tmp_path):
    env = {"PROGRAMDATA": str(tmp_path)}
    assert carpeta_configuracion(env, frozen=True, cwd=Path("C:/otra")) == tmp_path / "DocVet"
    assert carpeta_respaldos_locales(env) == tmp_path / "DocVet" / "respaldos"


def test_sin_programdata_usa_la_ruta_de_windows():
    assert carpeta_instalacion({}) == Path(r"C:\ProgramData") / "DocVet"


def test_recursos_empaquetados_salen_de_meipass(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert carpeta_recursos() == tmp_path


def test_recursos_en_desarrollo_son_la_raiz_del_repo():
    assert (carpeta_recursos() / "migrations" / "env.py").is_file()
