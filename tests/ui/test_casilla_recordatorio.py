"""La casilla «Enviar recordatorio» y cómo la usan los formularios."""

from datetime import date

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import editar_cliente
from docvet.services.clinica import obtener_consulta
from docvet.services.config_recordatorios import guardar_config
from docvet.ui.contexto import ContextoApp
from docvet.ui.sanidad_dialogo import SanidadDialogo
from docvet.ui.sanidad_tipos import TIPOS_SANITARIOS, VACUNAS, TipoSanitario
from docvet.ui.widgets.fecha import CampoFechaOpcional
from docvet.ui.widgets.recordatorio import CasillaRecordatorio
from tests.ui.conftest import DATOS_CLIENTE, VentanaDePrueba
from tests.ui.test_sanidad_dialogo import completar
from tests.ui.test_sincronizador import CONFIG

SIN_CORREO = "El cliente no tiene correo: no se enviará hasta que lo cargues."
SIN_CONFIGURAR = (
    "Los recordatorios no están configurados. El propietario los activa en «Recordatorios»."
)


@pytest.fixture
def campo(qtbot: QtBot) -> CampoFechaOpcional:
    campo = CampoFechaOpcional()
    qtbot.addWidget(campo)
    return campo


@pytest.fixture
def casilla(qtbot: QtBot, campo: CampoFechaOpcional) -> CasillaRecordatorio:
    casilla = CasillaRecordatorio()
    qtbot.addWidget(casilla)
    casilla.seguir(campo)
    return casilla


def test_viene_marcada_y_se_habilita_con_la_fecha(
    campo: CampoFechaOpcional, casilla: CasillaRecordatorio
):
    assert casilla.casilla.text() == "Enviar recordatorio por correo ese día"
    assert casilla.valor() is True and not casilla.casilla.isEnabled()
    campo.fijar(date(2027, 1, 12))
    assert casilla.casilla.isEnabled()
    casilla.casilla.click()
    campo.fijar(None)
    assert not casilla.casilla.isEnabled()
    assert casilla.valor() is False  # conserva lo elegido


@pytest.mark.parametrize(
    ("correo", "activos", "texto"),
    [
        ("maria@ejemplo.com", True, "Se enviará a maria@ejemplo.com"),
        (None, True, SIN_CORREO),
        (None, False, SIN_CONFIGURAR),
        ("maria@ejemplo.com", False, SIN_CONFIGURAR),
    ],
)
def test_ayuda(
    campo: CampoFechaOpcional,
    casilla: CasillaRecordatorio,
    correo: str | None,
    activos: bool,
    texto: str,
):
    casilla.mostrar(correo, activos)
    assert casilla.ayuda.text() == ""  # sin fecha no se envía nada
    campo.fijar(date(2027, 1, 12))
    assert casilla.ayuda.text() == texto
    casilla.casilla.click()
    assert casilla.ayuda.text() == ""


def test_el_correo_se_muestra_como_texto_plano(casilla: CasillaRecordatorio):
    assert casilla.ayuda.textFormat() == Qt.TextFormat.PlainText


def test_avisa_los_cambios(qtbot: QtBot, campo: CampoFechaOpcional, casilla: CasillaRecordatorio):
    campo.fijar(date(2027, 1, 12))
    with qtbot.waitSignal(casilla.cambio):
        casilla.casilla.click()


# --- En los formularios ---


@pytest.mark.parametrize("tipo", TIPOS_SANITARIOS, ids=lambda tipo: tipo.titulo)
def test_se_guarda_y_se_relee(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    tipo: TipoSanitario,
):
    sesion = ventana.abrir(propietario)
    alta = SanidadDialogo(sesion, tipo, paciente_id=paciente.id)
    completar(alta, tipo)
    assert alta.recordatorio.valor() is True
    alta.recordatorio.casilla.click()
    alta.boton_guardar.click()
    with contexto.transaccion() as s:
        assert tipo.obtener(s, propietario, alta.registro_id).enviar_recordatorio is False

    edicion = SanidadDialogo(sesion, tipo, paciente_id=paciente.id, registro_id=alta.registro_id)
    assert edicion.recordatorio.valor() is False
    edicion.recordatorio.casilla.click()
    edicion.boton_guardar.click()
    with contexto.transaccion() as s:
        assert tipo.obtener(s, propietario, alta.registro_id).enviar_recordatorio is True


def test_el_dialogo_dice_a_quien_se_envia(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    sesion = ventana.abrir(empleado)

    def ayuda() -> str:
        dialogo = SanidadDialogo(sesion, VACUNAS, paciente_id=paciente.id)
        dialogo.campos["fecha_proxima_dosis"].fijar(date(2027, 1, 12))
        return dialogo.recordatorio.ayuda.text()

    assert ayuda() == SIN_CONFIGURAR
    with contexto.transaccion() as s:
        guardar_config(s, propietario, CONFIG)
    assert ayuda() == SIN_CORREO
    with contexto.transaccion() as s:
        datos = DATOS_CLIENTE.model_copy(update={"correo": "laura@ejemplo.com"})
        editar_cliente(s, propietario, cliente.id, datos)
    assert ayuda() == "Se enviará a laura@ejemplo.com"


def test_la_consulta_la_guarda_y_la_relee(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    consulta: Consulta,
):
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(consulta.paciente_id, consulta.id)
    assert p.recordatorio.valor() is True
    p.campos["fecha_control"].fijar(date(2027, 1, 12))
    assert p.recordatorio.ayuda.text() == SIN_CONFIGURAR
    p.recordatorio.casilla.click()
    p.boton_guardar.click()
    with contexto.transaccion() as s:
        assert obtener_consulta(s, propietario, consulta.id).enviar_recordatorio is False
    p = sesion.abrir_consulta(consulta.paciente_id, consulta.id)
    assert p.recordatorio.valor() is False


def test_desmarcarla_es_un_cambio_sin_guardar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    consulta: Consulta,
):
    with contexto.transaccion() as s:
        obtener_consulta(s, propietario, consulta.id).fecha_control = date(2027, 1, 12)
    p = ventana.abrir(propietario).abrir_consulta(consulta.paciente_id, consulta.id)
    assert not p.tiene_cambios()
    p.recordatorio.casilla.click()
    assert p.tiene_cambios()
    indice = p.sesion.pestanas.indexOf(p)
    assert p.sesion.pestanas.tabText(indice).startswith("● ")
