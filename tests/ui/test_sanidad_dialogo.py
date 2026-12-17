"""Alta y edición de vacunas, antirrábicas y desparasitaciones."""

from datetime import date

import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QComboBox, QDialog, QLineEdit
from pytestqt.qtbot import QtBot

from docvet.models.paciente import Paciente
from docvet.models.sanidad import TipoDesparasitacion
from docvet.models.usuario import Usuario
from docvet.ui.contexto import ContextoApp
from docvet.ui.sanidad_dialogo import SanidadDialogo
from docvet.ui.sanidad_tipos import ANTIRRABICAS, DESPARASITACIONES, VACUNAS, TipoSanitario
from docvet.ui.widgets.fecha import CampoFechaOpcional, fijar_fecha, leer_fecha
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import base_caida

APLICACION = date(2026, 12, 10)
PROXIMA = date(2027, 12, 10)


def completar(dialogo: SanidadDialogo, tipo: TipoSanitario) -> dict[str, object]:
    """Completa todos los campos y devuelve lo que se espera encontrar guardado."""
    esperado: dict[str, object] = {}
    for campo in tipo.campos:
        widget = dialogo.campos[campo.nombre]
        if campo.clase == "fecha":
            fijar_fecha(widget, APLICACION)
            esperado[campo.nombre] = APLICACION
        elif campo.clase == "fecha_opcional":
            widget.fijar(PROXIMA)
            esperado[campo.nombre] = PROXIMA
        elif campo.clase == "tipo":
            widget.setCurrentText("Externa")
            esperado[campo.nombre] = TipoDesparasitacion.EXTERNA
        else:
            widget.setText(f"un {campo.nombre}")
            esperado[campo.nombre] = f"un {campo.nombre}"
    return esperado


def leer(dialogo: SanidadDialogo, tipo: TipoSanitario) -> dict[str, object]:
    valores: dict[str, object] = {}
    for campo in tipo.campos:
        widget = dialogo.campos[campo.nombre]
        if isinstance(widget, QLineEdit):
            valores[campo.nombre] = widget.text()
        elif isinstance(widget, QComboBox):
            valores[campo.nombre] = widget.currentData()
        elif isinstance(widget, CampoFechaOpcional):
            valores[campo.nombre] = widget.valor()
        else:
            valores[campo.nombre] = leer_fecha(widget)
    return valores


@pytest.mark.parametrize(
    "tipo", [VACUNAS, ANTIRRABICAS, DESPARASITACIONES], ids=lambda tipo: tipo.titulo
)
def test_alta_y_edicion(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    tipo: TipoSanitario,
):
    sesion = ventana.abrir(propietario)
    alta = SanidadDialogo(sesion, tipo, paciente_id=paciente.id)
    assert alta.windowTitle() == f"Agregar: {tipo.titulo}"
    esperado = completar(alta, tipo)
    with qtbot.waitSignal(sesion.datos_modificados):
        alta.boton_guardar.click()
    assert alta.result() == QDialog.DialogCode.Accepted
    assert alta.registro_id is not None
    with contexto.transaccion() as s:
        registro = tipo.obtener(s, propietario, alta.registro_id)
        assert {nombre: getattr(registro, nombre) for nombre in esperado} == esperado
        assert (registro.paciente_id, registro.created_by) == (paciente.id, propietario.id)

    edicion = SanidadDialogo(sesion, tipo, paciente_id=paciente.id, registro_id=alta.registro_id)
    assert edicion.windowTitle() == f"Editar: {tipo.titulo}"
    assert leer(edicion, tipo) == esperado
    texto = next(c.nombre for c in tipo.campos if c.clase == "texto")
    proxima = next(c.nombre for c in tipo.campos if c.clase == "fecha_opcional")
    edicion.campos[texto].setText("Corregido")
    edicion.campos[proxima].casilla.setChecked(False)
    edicion.boton_guardar.click()
    assert edicion.result() == QDialog.DialogCode.Accepted
    with contexto.transaccion() as s:
        registro = tipo.obtener(s, propietario, alta.registro_id)
        assert (getattr(registro, texto), getattr(registro, proxima)) == ("Corregido", None)


@pytest.mark.parametrize(
    "tipo", [VACUNAS, ANTIRRABICAS, DESPARASITACIONES], ids=lambda tipo: tipo.titulo
)
def test_hay_un_campo_por_cada_dato_del_servicio(tipo: TipoSanitario):
    # La casilla del recordatorio va aparte: no es un campo más del formulario.
    esperados = set(tipo.modelo.model_fields) - {"enviar_recordatorio"}
    assert {campo.nombre for campo in tipo.campos} == esperados


def test_campo_obligatorio_vacio_no_llama_al_servicio(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    d = SanidadDialogo(ventana.abrir(propietario), VACUNAS, paciente_id=paciente.id)
    d.boton_guardar.click()
    assert d.mensaje.text() == "Nombre comercial: es obligatorio."
    assert d.registro_id is None and d.result() != QDialog.DialogCode.Accepted


def test_proxima_fecha_no_posterior_muestra_el_mensaje(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    d = SanidadDialogo(ventana.abrir(propietario), VACUNAS, paciente_id=paciente.id)
    completar(d, VACUNAS)
    d.campos["fecha_proxima_dosis"].fijar(APLICACION)
    d.boton_guardar.click()
    assert d.mensaje.text() == "La próxima fecha tiene que ser posterior a la de aplicación."


def test_animal_fallecido_no_pasa_de_su_fecha(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente_fallecido: Paciente
):
    d = SanidadDialogo(ventana.abrir(propietario), VACUNAS, paciente_id=paciente_fallecido.id)
    campo = d.campos["fecha_aplicacion"]
    assert leer_fecha(campo) == date(2026, 12, 1)
    assert campo.maximumDate() == QDate(2026, 12, 1)


def test_error_del_servicio_deja_el_dialogo_abierto(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    d = SanidadDialogo(ventana.abrir(propietario), VACUNAS, paciente_id=paciente.id)
    completar(d, VACUNAS)
    fijar_fecha(d.campos["fecha_aplicacion"], date(2019, 1, 1))  # antes de nacer
    d.boton_guardar.click()
    assert d.mensaje.text() and d.registro_id is None
    assert d.result() != QDialog.DialogCode.Accepted


def test_si_no_puede_leer_no_deja_guardar(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    sesion = ventana.abrir(propietario)
    sesion.contexto.fabrica = base_caida
    d = SanidadDialogo(sesion, VACUNAS, paciente_id=paciente.id)
    assert d.mensaje.text() and not d.boton_guardar.isEnabled()
