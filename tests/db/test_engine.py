"""Creación del engine."""

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from docvet.db.sesion import crear_engine


def test_los_errores_no_incluyen_los_datos_enviados(engine: Engine, test_database_url: str):
    """El texto del error va al log: no tiene que llevar datos de clientes."""
    otro = crear_engine(test_database_url)
    try:
        with otro.connect() as conexion, pytest.raises(DBAPIError) as error:
            conexion.execute(text("SELECT :dato FROM tabla_inexistente"), {"dato": "20123456"})
    finally:
        otro.dispose()
    assert "20123456" not in str(error.value)
