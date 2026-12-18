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
from contextlib import contextmanager
from pathlib import Path

import pytest
from dotenv import load_dotenv
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from docvet.db.migraciones import actualizar_a_head
from docvet.db.sesion import crear_engine
from docvet.errores import ErrorDeRespaldo
from docvet.respaldo.herramientas import HerramientasPg, buscar_herramientas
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


@contextmanager
def crear_base_aparte(url_de_test: str, nombre: str) -> Iterator[tuple[Engine, str]]:
    """Crea una base vacía aparte (su nombre debe terminar en ``_test``) y la borra al salir."""
    url = make_url(url_de_test).set(database=nombre).render_as_string(hide_password=False)
    validar_url_de_test(url)
    admin = crear_engine(url_de_test).execution_options(isolation_level="AUTOCOMMIT")
    with admin.connect() as conexion:
        conexion.execute(text(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)'))
        conexion.execute(text(f'CREATE DATABASE "{nombre}"'))
    engine = crear_engine(url)
    try:
        yield engine, url
    finally:
        engine.dispose()
        with admin.connect() as conexion:
            conexion.execute(text(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def base_aparte(test_database_url: str, engine: Engine) -> Iterator[Engine]:
    with crear_base_aparte(test_database_url, "docvet_migraciones_test") as (base, _url):
        yield base


@pytest.fixture
def url_aparte(base_aparte: Engine) -> str:
    return base_aparte.url.render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def herramientas_pg() -> HerramientasPg:
    """pg_dump/pg_restore: ``DOCVET_TEST_PG_BIN`` o la instalación de PostgreSQL."""
    try:
        configurado = os.environ.get("DOCVET_TEST_PG_BIN")
        herramientas = buscar_herramientas(Path(configurado) if configurado else None)
        for programa in ("pg_dump", "pg_restore"):
            if not (herramientas.bin / (programa + (".exe" if os.name == "nt" else ""))).is_file():
                raise ErrorDeRespaldo(f"No está {programa} en {herramientas.bin}")
    except ErrorDeRespaldo as error:
        pytest.skip(f"Faltan pg_dump/pg_restore: {error}")
    return herramientas
