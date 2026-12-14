"""Fixtures de la interfaz.

El ``contexto`` entrega sesiones atadas a una única conexión con una
transacción externa: cada ``commit`` de la interfaz es un savepoint y todo se
revierte al terminar el test.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from docvet.config import Settings
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import PropietarioCreado, crear_propietario_inicial
from docvet.services.esquemas import NuevoUsuario
from docvet.services.usuarios import crear_usuario
from docvet.ui.contexto import ContextoApp
from tests.ui.soporte import AvisosFalsos

DATOS_PROPIETARIO = NuevoUsuario(username="dueno", nombre="Dra. Vet", clave="clave-dueno")
DATOS_EMPLEADO = NuevoUsuario(username="empleado", nombre="Juan Gómez", clave="clave-empleado")


@pytest.fixture
def contexto(engine: Engine) -> Iterator[ContextoApp]:
    with engine.connect() as conexion:
        transaccion = conexion.begin()

        def fabrica() -> Session:
            return Session(
                bind=conexion,
                join_transaction_mode="create_savepoint",
                expire_on_commit=False,
            )

        try:
            yield ContextoApp(
                settings=Settings(database_url="postgresql://test/x_test"),
                fabrica=fabrica,
                avisos=AvisosFalsos(),
            )
        finally:
            transaccion.rollback()


@pytest.fixture
def avisos(contexto: ContextoApp) -> AvisosFalsos:
    assert isinstance(contexto.avisos, AvisosFalsos)
    return contexto.avisos


@pytest.fixture
def primer_arranque_ui(contexto: ContextoApp) -> PropietarioCreado:
    with contexto.transaccion() as session:
        return crear_propietario_inicial(session, DATOS_PROPIETARIO)


@pytest.fixture
def propietario(primer_arranque_ui: PropietarioCreado) -> Usuario:
    return primer_arranque_ui.propietario


@pytest.fixture
def empleado(contexto: ContextoApp, propietario: Usuario) -> Usuario:
    with contexto.transaccion() as session:
        return crear_usuario(session, propietario, DATOS_EMPLEADO)
