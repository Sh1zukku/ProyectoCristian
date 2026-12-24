"""Fixtures de la interfaz.

El ``contexto`` entrega sesiones atadas a una única conexión con una
transacción externa: cada ``commit`` de la interfaz es un savepoint y todo se
revierte al terminar el test.
"""

from collections.abc import Callable, Iterator
from datetime import date

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from docvet.config import Settings
from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta
from docvet.models.estudios import Estudio, TipoEstudio
from docvet.models.paciente import Paciente, Sexo
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import PropietarioCreado, crear_propietario_inicial
from docvet.services.clientes import crear_cliente
from docvet.services.clinica import registrar_consulta
from docvet.services.esquemas import (
    DatosCliente,
    DatosConsulta,
    DatosEstudio,
    DatosPaciente,
    NuevoUsuario,
)
from docvet.services.estudios import registrar_estudio
from docvet.services.pacientes import crear_paciente, marcar_fallecido
from docvet.services.usuarios import crear_usuario
from docvet.ui.contexto import ContextoApp
from docvet.ui.ventana_principal import VentanaPrincipal
from tests.ui.soporte import ArchivosFalsos, AvisosFalsos, EjecutorInmediato

DATOS_PROPIETARIO = NuevoUsuario(username="dueno", nombre="Dra. Vet", clave="clave-dueno")
DATOS_EMPLEADO = NuevoUsuario(username="empleado", nombre="Juan Gómez", clave="clave-empleado")
DATOS_CLIENTE = DatosCliente(
    nombre="Laura",
    apellido="Gómez",
    telefono="11-4455-6677",
    dni_cuit="20123456",
    recordatorios_por_correo=True,
    recordatorios_por_whatsapp=True,
)
DATOS_PACIENTE = DatosPaciente(
    nombre="Toby",
    especie="Perro",
    raza="Caniche",
    sexo=Sexo.MACHO,
    castrado=True,
    fecha_nacimiento=date(2019, 9, 1),
)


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

        contexto = ContextoApp(
            settings=Settings(database_url="postgresql://test/x_test"),
            fabrica=fabrica,
            avisos=AvisosFalsos(),
            archivos=ArchivosFalsos(),
            ejecutor=EjecutorInmediato(),
        )
        try:
            yield contexto
        finally:
            contexto.temporales.limpiar()
            transaccion.rollback()


@pytest.fixture
def avisos(contexto: ContextoApp) -> AvisosFalsos:
    assert isinstance(contexto.avisos, AvisosFalsos)
    return contexto.avisos


@pytest.fixture
def archivos(contexto: ContextoApp) -> ArchivosFalsos:
    assert isinstance(contexto.archivos, ArchivosFalsos)
    return contexto.archivos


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


@pytest.fixture
def cliente(contexto: ContextoApp, propietario: Usuario) -> Cliente:
    with contexto.transaccion() as session:
        return crear_cliente(session, propietario, DATOS_CLIENTE)


@pytest.fixture
def paciente(contexto: ContextoApp, propietario: Usuario, cliente: Cliente) -> Paciente:
    with contexto.transaccion() as session:
        return crear_paciente(session, propietario, cliente.id, DATOS_PACIENTE)


@pytest.fixture
def paciente_fallecido(contexto: ContextoApp, propietario: Usuario, paciente: Paciente) -> Paciente:
    with contexto.transaccion() as session:
        return marcar_fallecido(session, propietario, paciente.id, True, date(2026, 12, 1))


def datos_consulta(veterinario: Usuario, **cambios: object) -> DatosConsulta:
    valores: dict[str, object] = {
        "fecha_consulta": date(2026, 12, 10),
        "veterinario_id": veterinario.id,
        "motivo_consulta": "Vómitos",
        "peso_kg": "7.500",
        "sistemas": {
            "ojos": {"estado": "anormal", "hallazgos": "Conjuntivitis"},
            "oidos": {"estado": "normal"},
        },
    }
    return DatosConsulta.model_validate(valores | cambios)


@pytest.fixture
def consulta(contexto: ContextoApp, propietario: Usuario, paciente: Paciente) -> Consulta:
    with contexto.transaccion() as session:
        datos = datos_consulta(propietario)
        return registrar_consulta(session, propietario, paciente.id, datos)


@pytest.fixture
def estudio(contexto: ContextoApp, propietario: Usuario, consulta: Consulta) -> Estudio:
    with contexto.transaccion() as session:
        datos = DatosEstudio(
            tipo=TipoEstudio.RADIOGRAFIA,
            fecha=date(2026, 12, 10),
            descripcion="Tórax",
            consulta_id=consulta.id,
        )
        return registrar_estudio(session, propietario, consulta.paciente_id, datos)


class VentanaDePrueba(VentanaPrincipal):
    """Ventana con login simulado: ``logins`` son las respuestas que dará."""

    def __init__(self, contexto: ContextoApp) -> None:
        self.logins: list[Usuario] = []
        self.vacio: list[bool] = []
        super().__init__(
            contexto,
            pedir_login=lambda parent: self.logins.pop(0) if self.logins else None,
            al_quedar_vacio=lambda: self.vacio.append(True),
        )


@pytest.fixture
def ventana(qtbot: QtBot, contexto: ContextoApp) -> Iterator[VentanaDePrueba]:
    ventana = VentanaDePrueba(contexto)
    yield ventana
    for sesion in ventana.sesiones():
        sesion.cerrar_forzado()
    ventana.deleteLater()


@pytest.fixture
def activar(ventana: VentanaDePrueba, monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """Simula que la ventana vuelve a tener el foco."""

    def _activar() -> None:
        monkeypatch.setattr(ventana, "isActiveWindow", lambda: True)
        QApplication.sendEvent(ventana, QEvent(QEvent.Type.ActivationChange))

    return _activar
