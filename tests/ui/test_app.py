"""Arranque de la app: verificación de la base y elección de la primera pantalla."""

import os
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

from docvet.app import (
    ErrorDeArranque,
    cargar_entorno,
    hay_que_hacer_primer_arranque,
    verificar_base,
)
from docvet.db.sesion import crear_engine
from docvet.models.usuario import Usuario
from docvet.ui.contexto import ContextoApp


def test_verificar_base_ok(engine: Engine):
    verificar_base(engine)


def test_verificar_base_sin_conexion(test_database_url: str):
    url = make_url(test_database_url).set(database="docvet_no_existe_test")
    otro = crear_engine(url.render_as_string(hide_password=False))
    try:
        with pytest.raises(ErrorDeArranque, match="No se pudo conectar"):
            verificar_base(otro)
    finally:
        otro.dispose()


def test_verificar_base_sin_tablas(engine: Engine):
    with engine.connect() as conexion:
        transaccion = conexion.begin()
        conexion.execute(text("ALTER TABLE usuario RENAME TO usuario_x"))
        try:
            with pytest.raises(ErrorDeArranque, match="alembic upgrade head"):
                verificar_base(conexion)
        finally:
            transaccion.rollback()


def test_sin_usuarios_hay_que_hacer_primer_arranque(contexto: ContextoApp):
    assert hay_que_hacer_primer_arranque(contexto) is True


def test_con_propietario_no_hay_primer_arranque(contexto: ContextoApp, propietario: Usuario):
    assert hay_que_hacer_primer_arranque(contexto) is False


def test_cargar_entorno_lee_el_env_sin_pisar_lo_definido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    (tmp_path / ".env").write_text(
        "DOCVET_DATABASE_URL=postgresql://desde-env/x\nDOCVET_PRUEBA_7A=del-archivo\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DOCVET_DATABASE_URL", raising=False)
    monkeypatch.setenv("DOCVET_PRUEBA_7A", "ya-definida")
    cargar_entorno(tmp_path)
    assert os.environ["DOCVET_DATABASE_URL"] == "postgresql://desde-env/x"
    assert os.environ["DOCVET_PRUEBA_7A"] == "ya-definida"


def test_cargar_entorno_sin_archivo_no_falla(tmp_path: Path):
    cargar_entorno(tmp_path)
