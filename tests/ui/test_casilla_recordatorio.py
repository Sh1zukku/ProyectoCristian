"""La casilla «Enviar recordatorio» y cómo la usan los formularios."""

from datetime import date

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import crear_cliente, editar_cliente
from docvet.services.clinica import obtener_consulta, registrar_consulta
from docvet.services.config_recordatorios import guardar_config
from docvet.services.esquemas import DatosCliente, DatosVacuna
from docvet.services.pacientes import crear_paciente
from docvet.services.sanidad import registrar_vacuna
from docvet.ui.contexto import ContextoApp
from docvet.ui.sanidad_dialogo import SanidadDialogo
from docvet.ui.sanidad_tipos import TIPOS_SANITARIOS, VACUNAS, TipoSanitario
from docvet.ui.widgets.fecha import CampoFechaOpcional
from docvet.ui.widgets.recordatorio import CasillaRecordatorio
from tests.ui.conftest import DATOS_CLIENTE, DATOS_PACIENTE, VentanaDePrueba, datos_consulta
from tests.ui.test_sanidad_dialogo import completar
from tests.ui.test_sincronizador import CONFIG

SIN_CORREO = "El cliente no tiene correo: no se enviará hasta que lo cargues."
SIN_CONFIGURAR = (
    "Los recordatorios no están configurados. El propietario los activa en «Recordatorios»."
)
SIN_CONSENTIMIENTO = "El cliente no quiere recordatorios. Se activan desde la ficha del cliente."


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
    assert casilla.casilla.text() == "Enviar recordatorio ese día"
    assert casilla.valor() is True and not casilla.casilla.isEnabled()
    campo.fijar(date(2027, 1, 12))
    assert casilla.casilla.isEnabled()
    casilla.casilla.click()
    campo.fijar(None)
    assert not casilla.casilla.isEnabled()
    assert casilla.valor() is False  # conserva lo elegido


@pytest.mark.parametrize(
    ("correo", "activos", "por_correo", "por_whatsapp", "texto"),
    [
        (
            "maria@ejemplo.com",
            True,
            True,
            True,
            "Se enviará por correo a maria@ejemplo.com y por WhatsApp",
        ),
        ("maria@ejemplo.com", True, True, False, "Se enviará por correo a maria@ejemplo.com"),
        (None, True, True, True, "Se enviará por WhatsApp\n" + SIN_CORREO),
        ("maria@ejemplo.com", False, True, False, SIN_CONFIGURAR),
        (None, False, True, True, "Se enviará por WhatsApp\n" + SIN_CONFIGURAR),
        (None, True, False, True, "Se enviará por WhatsApp"),
    ],
)
def test_ayuda(
    campo: CampoFechaOpcional,
    casilla: CasillaRecordatorio,
    correo: str | None,
    activos: bool,
    por_correo: bool,
    por_whatsapp: bool,
    texto: str,
):
    casilla.mostrar(correo, activos, por_correo=por_correo, por_whatsapp=por_whatsapp)
    assert casilla.ayuda.text() == ""  # sin fecha no se envía nada
    campo.fijar(date(2027, 1, 12))
    assert casilla.ayuda.text() == texto
    casilla.casilla.click()
    assert casilla.ayuda.text() == ""


@pytest.mark.parametrize("correo", ["maria@ejemplo.com", None])
def test_sin_consentimiento(campo: CampoFechaOpcional, casilla: CasillaRecordatorio, correo):
    casilla.mostrar(correo, True, por_correo=False, por_whatsapp=False)
    assert casilla.ayuda.text() == SIN_CONSENTIMIENTO
    campo.fijar(date(2027, 1, 12))
    assert not casilla.casilla.isEnabled()
    assert casilla.valor() is False
    assert casilla.ayuda.text() == SIN_CONSENTIMIENTO
    casilla.fijar(True)  # un registro viejo marcado
    assert casilla.valor() is False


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

    assert ayuda() == "Se enviará por WhatsApp\n" + SIN_CONFIGURAR
    with contexto.transaccion() as s:
        guardar_config(s, propietario, CONFIG)
    assert ayuda() == "Se enviará por WhatsApp\n" + SIN_CORREO
    with contexto.transaccion() as s:
        datos = DATOS_CLIENTE.model_copy(update={"correo": "laura@ejemplo.com"})
        editar_cliente(s, propietario, cliente.id, datos)
    assert ayuda() == "Se enviará por correo a laura@ejemplo.com y por WhatsApp"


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
    assert p.recordatorio.ayuda.text() == "Se enviará por WhatsApp\n" + SIN_CONFIGURAR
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


def _cliente_sin_consentimiento(contexto: ContextoApp, propietario: Usuario) -> Paciente:
    with contexto.transaccion() as s:
        c = crear_cliente(s, propietario, DatosCliente(nombre="Sin", apellido="Consentimiento"))
        return crear_paciente(s, propietario, c.id, DATOS_PACIENTE)


def test_dialogo_sanidad_cliente_sin_consentimiento(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    paciente = _cliente_sin_consentimiento(contexto, propietario)
    sesion = ventana.abrir(propietario)
    dialogo = SanidadDialogo(sesion, VACUNAS, paciente_id=paciente.id)
    completar(dialogo, VACUNAS)
    dialogo.campos["fecha_proxima_dosis"].fijar(date(2027, 1, 12))
    assert not dialogo.recordatorio.casilla.isEnabled()
    assert not dialogo.recordatorio.casilla.isChecked()
    assert dialogo.recordatorio.ayuda.text() == SIN_CONSENTIMIENTO
    dialogo.boton_guardar.click()
    assert dialogo.registro_id is not None
    with contexto.transaccion() as s:
        assert VACUNAS.obtener(s, propietario, dialogo.registro_id).enviar_recordatorio is False


def test_consulta_cliente_sin_consentimiento(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    paciente = _cliente_sin_consentimiento(contexto, propietario)
    with contexto.transaccion() as s:
        consulta = registrar_consulta(s, propietario, paciente.id, datos_consulta(propietario))
    p = ventana.abrir(propietario).abrir_consulta(paciente.id, consulta.id)
    p.campos["fecha_control"].fijar(date(2027, 1, 12))
    assert not p.recordatorio.casilla.isEnabled()
    assert p.recordatorio.valor() is False
    assert p.recordatorio.ayuda.text() == SIN_CONSENTIMIENTO
    p.boton_guardar.click()
    with contexto.transaccion() as s:
        assert obtener_consulta(s, propietario, consulta.id).enviar_recordatorio is False


def _sin_recordatorios(contexto: ContextoApp, propietario: Usuario, cliente: Cliente) -> None:
    datos = DATOS_CLIENTE.model_copy(
        update={"recordatorios_por_correo": False, "recordatorios_por_whatsapp": False}
    )
    with contexto.transaccion() as s:
        editar_cliente(s, propietario, cliente.id, datos)


def test_dialogo_sanidad_editar_tras_quitar_el_consentimiento(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    datos = DatosVacuna(
        nombre_comercial="Quíntuple",
        fecha_aplicacion=date(2026, 12, 1),
        fecha_proxima_dosis=date(2027, 1, 12),
        enviar_recordatorio=True,
    )
    with contexto.transaccion() as s:
        vacuna = registrar_vacuna(s, propietario, paciente.id, datos)
        vacuna_id = vacuna.id
    _sin_recordatorios(contexto, propietario, cliente)
    dialogo = SanidadDialogo(
        ventana.abrir(propietario), VACUNAS, paciente_id=paciente.id, registro_id=vacuna_id
    )
    assert not dialogo.recordatorio.casilla.isEnabled()
    assert not dialogo.recordatorio.casilla.isChecked()
    dialogo.boton_guardar.click()
    with contexto.transaccion() as s:
        assert VACUNAS.obtener(s, propietario, vacuna_id).enviar_recordatorio is False


def test_consulta_nueva_se_habilita_al_dar_el_consentimiento(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    paciente = _cliente_sin_consentimiento(contexto, propietario)
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id)
    p.campos["fecha_control"].fijar(date(2027, 1, 12))
    p.campos["motivo_consulta"].setPlainText("Vómitos")
    assert not p.recordatorio.casilla.isEnabled()
    cambios_antes = p.tiene_cambios()
    titulo_antes = p.sesion.pestanas.tabText(p.sesion.pestanas.indexOf(p))
    with contexto.transaccion() as s:
        datos = DatosCliente(
            nombre="Sin", apellido="Consentimiento", recordatorios_por_whatsapp=True
        )
        editar_cliente(s, propietario, paciente.cliente_id, datos)

    sesion.datos_modificados.emit()

    assert p.recordatorio.casilla.isEnabled()
    assert p.recordatorio.ayuda.text() == ""  # destildada: no se enviaría
    assert p.campos["motivo_consulta"].toPlainText() == "Vómitos"
    assert p.campos["fecha_control"].valor() == date(2027, 1, 12)
    assert p.tiene_cambios() == cambios_antes
    assert p.sesion.pestanas.tabText(p.sesion.pestanas.indexOf(p)) == titulo_antes


def test_consulta_abierta_se_deshabilita_al_quitar_el_consentimiento(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    consulta: Consulta,
):
    with contexto.transaccion() as s:
        obtener_consulta(s, propietario, consulta.id).fecha_control = date(2027, 1, 12)
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(consulta.paciente_id, consulta.id)
    assert p.recordatorio.casilla.isEnabled() and p.recordatorio.valor() is True
    _sin_recordatorios(contexto, propietario, cliente)

    sesion.datos_modificados.emit()

    assert not p.recordatorio.casilla.isEnabled()
    assert p.recordatorio.valor() is False
    assert p.recordatorio.ayuda.text() == SIN_CONSENTIMIENTO
    p.boton_guardar.click()
    with contexto.transaccion() as s:
        assert obtener_consulta(s, propietario, consulta.id).enviar_recordatorio is False
