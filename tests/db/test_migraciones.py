from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from docvet.db.base import Base
from docvet.db.migraciones import configuracion_alembic


def test_las_migraciones_dejan_el_esquema_igual_a_los_modelos(engine: Engine) -> None:
    # Si falla, falta generar una migración: uv run alembic revision --autogenerate
    with engine.connect() as conexion:
        diferencias = compare_metadata(MigrationContext.configure(conexion), Base.metadata)

    assert diferencias == []


def test_las_migraciones_tienen_una_sola_cabeza(test_database_url: str) -> None:
    scripts = ScriptDirectory.from_config(configuracion_alembic(test_database_url))

    assert len(scripts.get_heads()) <= 1


def test_la_configuracion_de_alembic_usa_la_url_indicada() -> None:
    url = "postgresql+psycopg://u:p@servidor:5432/docvet_test"

    config = configuracion_alembic(url)

    assert config.get_main_option("sqlalchemy.url") == url


def test_la_metadata_usa_nombres_de_restricciones_estables() -> None:
    # Alembic necesita nombres explícitos para poder borrar o renombrar restricciones.
    convencion = Base.metadata.naming_convention

    assert {"pk", "fk", "uq", "ix", "ck"} <= set(convencion)
