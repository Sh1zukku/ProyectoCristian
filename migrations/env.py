from logging.config import fileConfig
from pathlib import Path

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, pool

from docvet.config import load_settings
from docvet.db.base import Base

# Credenciales (DOCVET_DATABASE_URL) desde el .env de la raíz del proyecto.
# Las variables ya definidas en el entorno tienen prioridad.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

config = context.config

# Solo configurar logging si se invoca desde la línea de comandos (no desde
# los tests, que ya tienen su propio logging).
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Importar los modelos registra sus tablas en Base.metadata (se agregan a
# partir de la fase 2).
target_metadata = Base.metadata


def _database_url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    return url or load_settings().database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
