"""Fixtures de base de datos para los tests.

- La URL se toma de ``DOCVET_TEST_DATABASE_URL`` (definida en el entorno o en
  el archivo ``.env`` de la raíz del proyecto).
- Una vez por sesión se recrea el esquema vacío y se aplican las migraciones
  de Alembic, lo que también valida las migraciones.
- Cada test que usa ``db_session`` corre dentro de una transacción que se
  revierte al final; los ``commit()`` del código bajo prueba se convierten en
  savepoints.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from dotenv import load_dotenv
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from docvet.db.migraciones import actualizar_a_head
from docvet.db.sesion import crear_engine
from tests.soporte import validar_url_de_test

# Las variables ya definidas en el entorno tienen prioridad sobre el .env.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("DOCVET_TEST_DATABASE_URL")
    if not url:
        pytest.exit(
            "Falta DOCVET_TEST_DATABASE_URL: copiá .env.example como .env y completalo.",
            returncode=2,
        )
    try:
        return validar_url_de_test(url)
    except ValueError as error:
        pytest.exit(str(error), returncode=2)


@pytest.fixture(scope="session")
def engine(test_database_url: str) -> Iterator[Engine]:
    engine = crear_engine(test_database_url)
    with engine.begin() as conexion:
        conexion.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conexion.execute(text("CREATE SCHEMA public"))
    actualizar_a_head(test_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    with engine.connect() as conexion:
        transaccion = conexion.begin()
        session = Session(bind=conexion, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaccion.rollback()
