from pathlib import Path

from alembic import command
from alembic.config import Config

RAIZ_PROYECTO = Path(__file__).resolve().parents[3]
DIRECTORIO_MIGRACIONES = RAIZ_PROYECTO / "migrations"


def configuracion_alembic(database_url: str) -> Config:
    config = Config(str(RAIZ_PROYECTO / "alembic.ini"))
    config.set_main_option("script_location", str(DIRECTORIO_MIGRACIONES))
    # ConfigParser interpreta "%" como interpolación: hay que duplicarlo.
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    # Invocado por código (app o tests): no pisar el logging de quien llama.
    config.attributes["configure_logger"] = False
    return config


def actualizar_a_head(database_url: str) -> None:
    command.upgrade(configuracion_alembic(database_url), "head")
