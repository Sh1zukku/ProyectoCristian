"""Pestaña «Recordatorios de hoy»: los avisos de WhatsApp del día, por cliente."""

from collections.abc import Callable
from datetime import date, timedelta

import pytest
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services import sanidad
from docvet.services.clientes import editar_cliente
from docvet.services.esquemas import DatosVacuna
from docvet.ui.contexto import ContextoApp
from docvet.ui.whatsapp import RecordatoriosDelDiaPestana
from tests.ui.conftest import DATOS_CLIENTE, VentanaDePrueba
from tests.ui.soporte import ArchivosFalsos, AvisosFalsos, base_caida

HOY = date.today()
MANANA = HOY + timedelta(days=1)


def _vacuna(contexto: ContextoApp, actor: Usuario, paciente: Paciente, proxima: date) -> None:
    datos = DatosVacuna(
        nombre_comercial="Quíntuple",
        fecha_aplicacion=HOY - timedelta(days=30),
        fecha_proxima_dosis=proxima,
    )
    with contexto.transaccion() as session:
        sanidad.registrar_vacuna(session, actor, paciente.id, datos)


@pytest.fixture
def dias() -> list[date]:
    return [HOY]


@pytest.fixture
def abrir(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, dias: list[date]
) -> Callable[[], RecordatoriosDelDiaPestana]:
    def _abrir() -> RecordatoriosDelDiaPestana:
        sesion = ventana.abrir(propietario)
        pestana = RecordatoriosDelDiaPestana(sesion, hoy=lambda: dias[0])
        qtbot.addWidget(pestana)
        pestana.show()
        return pestana

    return _abrir


def test_titulos_con_los_dias_en_castellano(abrir, dias: list[date]):
    dias[0] = date(2026, 12, 23)
    pestana = abrir()
    assert pestana.titulo_fecha.text() == "Hoy, miércoles 23/12/2026"
    pestana.ver_manana()
    assert pestana.titulo_fecha.text() == "Mañana, jueves 24/12/2026"


def test_muestra_el_dia_y_cambia_a_manana(
    abrir, contexto: ContextoApp, propietario: Usuario, paciente: Paciente
):
    _vacuna(contexto, propietario, paciente, HOY)
    pestana = abrir()
    assert pestana.titulo_fecha.text().startswith("Hoy, ")
    assert pestana.tabla.rowCount() == 1
    assert pestana.tabla.item(0, 0).text() == "Gómez, Laura"
    assert pestana.tabla.item(0, 2).text() == "Toby: vacunación"
    assert pestana.vacio.isHidden()

    pestana.ver_manana()
    assert pestana.dia == MANANA
    assert pestana.titulo_fecha.text().startswith("Mañana, ")
    assert pestana.tabla.rowCount() == 0
    pestana.ver_hoy()
    assert pestana.tabla.rowCount() == 1


def test_cambio_de_dia_vuelve_a_hoy(abrir, dias: list[date]):
    dias[0] = date(2026, 12, 23)
    pestana = abrir()
    pestana.ver_manana()
    dias[0] = date(2026, 12, 24)
    pestana.revisar_dia()
    assert pestana.dia == date(2026, 12, 24)
    assert pestana.titulo_fecha.text() == "Hoy, jueves 24/12/2026"


def test_revisar_dia_no_hace_nada_si_no_se_ve(abrir, dias: list[date]):
    dias[0] = date(2026, 12, 23)
    pestana = abrir()
    pestana.hide()
    dias[0] = date(2026, 12, 24)
    pestana.revisar_dia()
    assert pestana.dia == date(2026, 12, 23)


def test_al_volver_a_la_pestana_tras_cambiar_el_dia_muestra_hoy(abrir, dias: list[date]):
    dias[0] = date(2026, 12, 23)
    pestana = abrir()
    pestana.hide()
    dias[0] = date(2026, 12, 24)
    pestana.show()
    assert pestana.dia == date(2026, 12, 24)
    assert pestana.titulo_fecha.text() == "Hoy, jueves 24/12/2026"


def test_enviar_abre_el_enlace(
    abrir, contexto: ContextoApp, propietario: Usuario, paciente: Paciente, archivos: ArchivosFalsos
):
    _vacuna(contexto, propietario, paciente, HOY)
    pestana = abrir()
    boton = pestana.boton_enviar(0)
    assert boton is not None
    assert boton.text() == "Enviar por WhatsApp"
    boton.click()
    assert len(archivos.enlaces) == 1
    assert archivos.enlaces[0].startswith("https://wa.me/549")


def test_casilla_enviado_persiste(
    abrir, contexto: ContextoApp, propietario: Usuario, paciente: Paciente
):
    _vacuna(contexto, propietario, paciente, HOY)
    pestana = abrir()
    assert not pestana.casilla_enviado(0).isChecked()
    pestana.casilla_enviado(0).click()
    pestana.recargar()
    assert pestana.casilla_enviado(0).isChecked()


def test_casilla_enviado_no_emite_datos_modificados(
    qtbot: QtBot, abrir, contexto: ContextoApp, propietario: Usuario, paciente: Paciente
):
    _vacuna(contexto, propietario, paciente, HOY)
    pestana = abrir()
    with qtbot.assertNotEmitted(pestana.sesion.datos_modificados):
        pestana.casilla_enviado(0).click()


@pytest.mark.parametrize(
    ("telefono", "texto"), [("123", "Teléfono no válido"), (None, "Sin teléfono")]
)
def test_telefono_no_valido_ofrece_abrir_ficha(
    abrir,
    contexto: ContextoApp,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
    telefono: str | None,
    texto: str,
):
    with contexto.transaccion() as session:
        datos = DATOS_CLIENTE.model_copy(update={"telefono": telefono})
        editar_cliente(session, propietario, cliente.id, datos)
    _vacuna(contexto, propietario, paciente, HOY)
    pestana = abrir()
    assert pestana.boton_enviar(0) is None
    celda = pestana.tabla.cellWidget(0, 3)
    assert celda.findChild(QLabel).text() == texto
    boton = pestana.boton_ficha(0)
    assert boton is not None
    assert boton.text() == "Abrir ficha"
    boton.click()
    assert f"cliente:{cliente.id}" in pestana.sesion._claves


def test_doble_clic_abre_la_ficha(
    abrir, contexto: ContextoApp, propietario: Usuario, cliente: Cliente, paciente: Paciente
):
    _vacuna(contexto, propietario, paciente, HOY)
    pestana = abrir()
    pestana.tabla.cellDoubleClicked.emit(0, 0)
    assert f"cliente:{cliente.id}" in pestana.sesion._claves


def test_sin_avisos_muestra_vacio(abrir):
    pestana = abrir()
    assert pestana.tabla.rowCount() == 0
    assert not pestana.vacio.isHidden()
    assert pestana.vacio.text() == "No hay recordatorios para este día"


def test_recarga_con_error_va_a_estado(abrir, contexto: ContextoApp, avisos: AvisosFalsos):
    pestana = abrir()
    contexto.fabrica = base_caida
    pestana.recargar()
    assert pestana.estado.text() != ""
    assert avisos.errores == []
