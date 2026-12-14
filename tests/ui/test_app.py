"""Arranque de la app: verificación de la base y elección de la primera pantalla."""

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

from docvet.app import ErrorDeArranque, hay_que_hacer_primer_arranque, verificar_base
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
