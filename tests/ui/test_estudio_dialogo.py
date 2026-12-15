"""Alta y edición de estudios."""

from datetime import date

import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from docvet.models.clinica import Consulta
from docvet.models.estudios import Estudio, TipoEstudio
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clinica import anular_consulta
from docvet.services.esquemas import DatosEstudio
from docvet.services.estudios import editar_estudio, obtener_estudio
from docvet.ui.contexto import ContextoApp
from docvet.ui.estudio_dialogo import ETIQUETAS_ESTUDIO, EstudioDialogo
from docvet.ui.widgets.fecha import fijar_fecha, leer_fecha
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, base_caida


def opciones_de_consulta(dialogo: EstudioDialogo) -> list[str]:
    combo = dialogo.combo_consulta
    return [combo.itemText(i) for i in range(combo.count())]


def test_hay_etiqueta_para_cada_campo():
    assert set(ETIQUETAS_ESTUDIO) == set(DatosEstudio.model_fields)


def test_alta_con_consulta_vinculada(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    sesion = ventana.abrir(propietario)
    d = EstudioDialogo(sesion, paciente_id=paciente.id)
    assert d.windowTitle() == "Nuevo estudio"
    assert opciones_de_consulta(d) == ["Sin consulta", "10/12/2026 · Vómitos"]
    assert d.combo_consulta.currentData() is None
    d.combo_tipo.setCurrentText("Ecografía")
    fijar_fecha(d.campo_fecha, date(2026, 12, 11))
    d.campo_descripcion.setPlainText("Abdomen")
    d.campo_interpretacion.setPlainText("Sin particularidades")
    d.combo_consulta.setCurrentIndex(1)
    with qtbot.waitSignal(sesion.datos_modificados):
        d.boton_guardar.click()
    assert d.result() == QDialog.DialogCode.Accepted and d.estudio_id is not None
    with contexto.transaccion() as s:
        e = obtener_estudio(s, propietario, d.estudio_id)
        assert (e.tipo, e.fecha) == (TipoEstudio.ECOGRAFIA, date(2026, 12, 11))
        assert (e.descripcion, e.interpretacion) == ("Abdomen", "Sin particularidades")
        assert (e.consulta_id, e.created_by) == (consulta.id, propietario.id)


def test_sin_descripcion(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    d = EstudioDialogo(ventana.abrir(propietario), paciente_id=paciente.id)
    d.boton_guardar.click()
    assert d.mensaje.text() == "Descripción: es obligatorio." and d.estudio_id is None


def test_editar_conserva_la_consulta_anulada(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
    estudio: Estudio,
):
    with contexto.transaccion() as s:
        anular_consulta(s, propietario, consulta.id, "Repetida")
    d = EstudioDialogo(ventana.abrir(propietario), paciente_id=paciente.id, estudio_id=estudio.id)
    assert d.windowTitle() == "Editar estudio"
    assert d.combo_consulta.currentText() == "10/12/2026 · Vómitos (anulada)"
    assert (d.combo_tipo.currentText(), d.campo_descripcion.toPlainText()) == (
        "Radiografía",
        "Tórax",
    )
    d.campo_interpretacion.setPlainText("Normal")
    d.boton_guardar.click()
    with contexto.transaccion() as s:
        guardado = obtener_estudio(s, propietario, estudio.id)
        assert (guardado.consulta_id, guardado.interpretacion) == (consulta.id, "Normal")


def test_no_ofrece_consultas_anuladas_en_un_alta(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    with contexto.transaccion() as s:
        anular_consulta(s, propietario, consulta.id, "Repetida")
    d = EstudioDialogo(ventana.abrir(propietario), paciente_id=paciente.id)
    assert opciones_de_consulta(d) == ["Sin consulta"]


@pytest.mark.parametrize(("recargar", "queda"), [(True, "De otro"), (False, "Mía")])
def test_conflicto_recargar_y_seguir_editando(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
    avisos: AvisosFalsos,
    recargar: bool,
    queda: str,
):
    d = EstudioDialogo(ventana.abrir(propietario), paciente_id=paciente.id, estudio_id=estudio.id)
    d.campo_descripcion.setPlainText("Mía")
    with contexto.transaccion() as s:
        datos = DatosEstudio(tipo=estudio.tipo, fecha=estudio.fecha, descripcion="De otro")
        editar_estudio(s, propietario, estudio.id, datos, version_esperada=1)
    avisos.respuesta_confirmar = recargar
    d.boton_guardar.click()
    assert avisos.botones == [("Recargar", "Seguir editando")]
    assert d.campo_descripcion.toPlainText() == queda
    assert d.result() != QDialog.DialogCode.Accepted
    if recargar:
        assert d.mensaje.text() == "" and d.combo_consulta.currentData() is None
        d.boton_guardar.click()
        assert d.result() == QDialog.DialogCode.Accepted


def test_animal_fallecido_arranca_en_su_fecha(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente_fallecido: Paciente
):
    d = EstudioDialogo(ventana.abrir(propietario), paciente_id=paciente_fallecido.id)
    assert leer_fecha(d.campo_fecha) == date(2026, 12, 1)
    assert d.campo_fecha.maximumDate() == QDate(2026, 12, 1)


def test_base_caida_al_abrir(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    sesion = ventana.abrir(propietario)
    contexto.fabrica = base_caida
    d = EstudioDialogo(sesion, paciente_id=paciente.id)
    assert d.mensaje.text() and not d.boton_guardar.isEnabled()
