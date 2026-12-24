from collections.abc import Callable
from datetime import date

import pytest
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente, Sexo
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import PropietarioCreado, crear_propietario_inicial
from docvet.services.clientes import crear_cliente
from docvet.services.esquemas import DatosCliente, DatosPaciente, NuevoUsuario
from docvet.services.pacientes import crear_paciente
from docvet.services.usuarios import asignar_permisos, crear_usuario
from tests.google_en_memoria import GoogleEnMemoria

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


DATOS_CLIENTE = DatosCliente(
    nombre="María",
    apellido="Pérez",
    telefono="351 555-1234",
    recordatorios_por_correo=True,
    recordatorios_por_whatsapp=True,
)


@pytest.fixture
def con_permisos(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> Callable[..., Usuario]:
    """Asigna al empleado los permisos indicados y lo devuelve."""

    def asignar(*permisos: Permiso) -> Usuario:
        return asignar_permisos(db_session, propietario, empleado.id, permisos)

    return asignar


@pytest.fixture
def cliente(db_session: Session, propietario: Usuario) -> Cliente:
    return crear_cliente(db_session, propietario, DATOS_CLIENTE)


FIRULAIS = DatosPaciente(
    nombre="Firulais",
    especie="Canino",
    raza="Caniche",
    sexo=Sexo.MACHO,
    castrado=True,
    fecha_nacimiento=date(2020, 3, 15),
)


@pytest.fixture
def paciente(db_session: Session, propietario: Usuario, cliente: Cliente) -> Paciente:
    return crear_paciente(db_session, propietario, cliente.id, FIRULAIS)


@pytest.fixture
def paciente_sin_consentimiento(db_session: Session, propietario: Usuario) -> Paciente:
    """Paciente de un cliente que no aceptó recordatorios por ningún canal."""
    cliente = crear_cliente(db_session, propietario, DatosCliente(nombre="Sin", apellido="Aviso"))
    return crear_paciente(db_session, propietario, cliente.id, FIRULAIS)


@pytest.fixture
def fabrica(db_session: Session) -> Callable[[], Session]:
    """Sesiones propias sobre la conexión del test, como las que abre la app."""
    conexion = db_session.connection()

    def abrir() -> Session:
        return Session(
            bind=conexion, join_transaction_mode="create_savepoint", expire_on_commit=False
        )

    return abrir


@pytest.fixture
def google() -> GoogleEnMemoria:
    return GoogleEnMemoria()
