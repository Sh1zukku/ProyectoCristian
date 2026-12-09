import pytest
from sqlalchemy.orm import Session

from docvet.models.usuario import Usuario
from docvet.services.autenticacion import PropietarioCreado, crear_propietario_inicial
from docvet.services.esquemas import NuevoUsuario
from docvet.services.usuarios import crear_usuario

DATOS_PROPIETARIO = NuevoUsuario(username="dueno", nombre="Dra. Vet", clave="clave-dueno")
DATOS_EMPLEADO = NuevoUsuario(username="empleado", nombre="Juan Gómez", clave="clave-empleado")


@pytest.fixture
def primer_arranque(db_session: Session) -> PropietarioCreado:
    return crear_propietario_inicial(db_session, DATOS_PROPIETARIO)


@pytest.fixture
def propietario(primer_arranque: PropietarioCreado) -> Usuario:
    return primer_arranque.propietario


@pytest.fixture
def clave_recuperacion(primer_arranque: PropietarioCreado) -> str:
    return primer_arranque.clave_recuperacion


@pytest.fixture
def empleado(db_session: Session, propietario: Usuario) -> Usuario:
    return crear_usuario(db_session, propietario, DATOS_EMPLEADO)
