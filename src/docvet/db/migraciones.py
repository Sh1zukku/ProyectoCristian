from enum import StrEnum

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from sqlalchemy import Connection

from docvet.ubicaciones import carpeta_recursos, empaquetado


class EstadoBase(StrEnum):
    VACIA = "vacia"
    AL_DIA = "al_dia"
    VIEJA = "vieja"
    NUEVA = "nueva"  # también cubre una revisión que este programa no conoce


def configuracion_alembic(database_url: str) -> Config:
    recursos = carpeta_recursos()
    # Empaquetado no hay alembic.ini: la configuración se arma toda por código.
    config = Config() if empaquetado() else Config(str(recursos / "alembic.ini"))
    config.set_main_option("script_location", str(recursos / "migrations"))
    # ConfigParser interpreta "%" como interpolación: hay que duplicarlo.
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    # Invocado por código (app o tests): no pisar el logging de quien llama.
    config.attributes["configure_logger"] = False
    return config


def _scripts() -> ScriptDirectory:
    return ScriptDirectory.from_config(configuracion_alembic("postgresql+psycopg://"))


def revision_del_programa() -> str:
    cabeza = _scripts().get_current_head()
    assert cabeza is not None
    return cabeza


def revision_actual(conexion: Connection) -> str | None:
    return MigrationContext.configure(conexion).get_current_revision()


def revision_conocida(revision: str) -> bool:
    try:
        return _scripts().get_revision(revision) is not None
    except CommandError:
        return False


def estado_de_la_base(conexion: Connection) -> EstadoBase:
    actual = revision_actual(conexion)
    if actual is None:
        return EstadoBase.VACIA
    if not revision_conocida(actual):
        return EstadoBase.NUEVA
    if actual == revision_del_programa():
        return EstadoBase.AL_DIA
    return EstadoBase.VIEJA


def actualizar_a_head(database_url: str) -> None:
    command.upgrade(configuracion_alembic(database_url), "head")
