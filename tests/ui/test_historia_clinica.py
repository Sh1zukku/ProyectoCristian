"""Sección Historia clínica de la ficha del animal."""

from collections.abc import Callable
from datetime import date

import pytest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.clinica import Consulta
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clinica import anular_consulta, obtener_consulta, registrar_consulta
from docvet.services.pacientes import dar_de_baja_paciente
from docvet.services.usuarios import asignar_permisos
from docvet.ui.contexto import ContextoApp
from docvet.ui.historia_clinica import SeccionClinica, filas_consulta
from docvet.ui.presentacion import formatear_fecha
from docvet.ui.widgets.tabla import elegir_id, id_elegido
from tests.ui.conftest import VentanaDePrueba, datos_consulta
from tests.ui.soporte import AvisosFalsos


def abrir(ventana: VentanaDePrueba, usuario: Usuario, paciente: Paciente) -> SeccionClinica:
    ficha = ventana.abrir(usuario).abrir_paciente(paciente.id)
    ficha.secciones.setCurrentWidget(ficha.clinica)
    return ficha.clinica


def cargar(
    contexto: ContextoApp, actor: Usuario, paciente: Paciente, dia: int, **cambios: object
) -> int:
    with contexto.transaccion() as s:
        datos = datos_consulta(actor, fecha_consulta=date(2026, 12, dia), **cambios)
        return registrar_consulta(s, actor, paciente.id, datos).id


def textos(seccion: SeccionClinica, fila: int = 0) -> list[str]:
    return [seccion.lista.item(fila, c).text() for c in range(seccion.lista.columnCount())]


def test_filas_de_una_consulta(contexto: ContextoApp, propietario: Usuario, consulta: Consulta):
    with contexto.transaccion() as s:
        filas = filas_consulta(obtener_consulta(s, propietario, consulta.id))
    assert filas == [
        ("Fecha", "10/12/2026"),
        ("Veterinario", "Dra. Vet"),
        ("Anamnesis", None),
        ("Motivo", "Vómitos"),
        ("Examen", None),
        ("Peso (kg)", "7,5"),
        ("Ojos (anormal)", "Conjuntivitis"),
        ("Normales", "Oídos"),
        (
            "No evaluados",
            "Tegumentario, Boca y dientes, Linfonódulos, Cardiovascular, Respiratorio, "
            "Digestivo, Urinario, Reproductor, Musculoesquelético, Nervioso",
        ),
    ]


def test_filas_sin_examen_y_con_los_demas_grupos(
    contexto: ContextoApp, propietario: Usuario, paciente: Paciente
):
    consulta_id = cargar(
        contexto,
        propietario,
        paciente,
        11,
        peso_kg=None,
        sistemas={},
        diagnostico_final="Gastritis",
        fecha_control=date(2026, 12, 20),
    )
    with contexto.transaccion() as s:
        filas = filas_consulta(obtener_consulta(s, propietario, consulta_id))
    assert filas[4:] == [
        ("Examen", None),
        ("No evaluados", "Todos"),
        ("Evaluación", None),
        ("Diagnóstico final", "Gastritis"),
        ("Plan", None),
        ("Fecha de control", "20/12/2026"),
    ]


def test_los_hallazgos_se_ven_siempre(
    contexto: ContextoApp, propietario: Usuario, paciente: Paciente
):
    """También los de un sistema normal o sin evaluar: se escribieron por algo."""
    sistemas = {
        "ojos": {"estado": "normal", "hallazgos": "Leve lagrimeo"},
        "oidos": {"estado": "no_evaluado", "hallazgos": "No se dejó revisar"},
    }
    consulta_id = cargar(contexto, propietario, paciente, 11, sistemas=sistemas)
    with contexto.transaccion() as s:
        filas = filas_consulta(obtener_consulta(s, propietario, consulta_id))
    assert ("Ojos (normal)", "Leve lagrimeo") in filas
    assert ("Oídos (no evaluado)", "No se dejó revisar") in filas


def test_lista_y_detalle(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    ficha = ventana.abrir(propietario).abrir_paciente(paciente.id)
    seccion = ficha.clinica
    assert ficha.secciones.widget(1) is seccion
    assert ficha.secciones.tabText(1) == "Historia clínica"
    assert textos(seccion) == ["10/12/2026", "Vómitos", "Dra. Vet"]
    assert id_elegido(seccion.lista) == consulta.id
    assert ("Ojos (anormal)", "Conjuntivitis") in seccion.detalle.filas


def test_elegir_otra_cambia_el_detalle(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    otra = cargar(contexto, propietario, paciente, 12, motivo_consulta="Tos")
    seccion = abrir(ventana, propietario, paciente)
    assert id_elegido(seccion.lista) == otra  # la más reciente
    assert ("Motivo", "Tos") in seccion.detalle.filas
    elegir_id(seccion.lista, consulta.id)
    assert ("Motivo", "Vómitos") in seccion.detalle.filas


def test_al_volver_el_foco_conserva_la_elegida_y_el_lugar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    activar: Callable[[], None],
):
    larga = cargar(contexto, propietario, paciente, 10, historia="renglón\n" * 200)
    cargar(contexto, propietario, paciente, 11)
    seccion = abrir(ventana, propietario, paciente)
    elegir_id(seccion.lista, larga)
    barra = seccion.detalle.verticalScrollBar()
    qtbot.waitUntil(lambda: barra.maximum() > 300)
    barra.setValue(300)
    cargar(contexto, propietario, paciente, 12)
    activar()
    QApplication.processEvents()
    assert seccion.lista.rowCount() == 3
    assert id_elegido(seccion.lista) == larga
    assert barra.value() == 300


def test_nueva_y_editar_abren_la_pestana(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    seccion = abrir(ventana, propietario, paciente)
    pestanas = seccion.sesion.pestanas
    seccion.boton_nueva.click()
    nueva = pestanas.currentWidget()
    assert seccion.sesion.abrir_consulta(paciente.id) is nueva
    seccion.boton_editar.click()
    edicion = pestanas.currentWidget()
    assert edicion is not nueva and pestanas.count() == 4
    seccion.lista.itemDoubleClicked.emit(seccion.lista.item(0, 1))
    assert seccion.sesion.abrir_consulta(paciente.id, consulta.id) is edicion
    assert pestanas.count() == 4


def test_anular_y_mostrar_anuladas(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
    avisos: AvisosFalsos,
):
    seccion = abrir(ventana, propietario, paciente)
    avisos.respuesta_motivo = None
    seccion.boton_anular.click()
    assert seccion.lista.rowCount() == 1
    avisos.respuesta_motivo = "Animal equivocado"
    seccion.boton_anular.click()
    assert avisos.motivos[-1] == "Motivo para anular la consulta del 10/12/2026:"
    assert seccion.lista.rowCount() == 0 and seccion.detalle.filas == []

    assert seccion.casilla_anulados.text() == "Mostrar anuladas"
    seccion.casilla_anulados.setChecked(True)
    assert seccion.lista.item(0, 0).font().strikeOut()
    anulacion = f"Anulado el {formatear_fecha(date.today())}: Animal equivocado"
    assert seccion.detalle.filas[0] == ("Anulación", anulacion)
    assert not seccion.boton_editar.isEnabled() and not seccion.boton_anular.isEnabled()


def test_sin_permisos_solo_se_lee(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    empleado: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    seccion = abrir(ventana, empleado, paciente)
    botones = (seccion.boton_nueva, seccion.boton_editar, seccion.boton_anular)
    assert all(boton.isHidden() for boton in botones)
    seccion.lista.itemDoubleClicked.emit(seccion.lista.item(0, 0))
    assert seccion.sesion.pestanas.count() == 2
    assert seccion.detalle.filas != []


@pytest.mark.parametrize(
    ("permiso", "edita", "anula"),
    [(Permiso.CLINICA_EDITAR, True, False), (Permiso.REGISTROS_ANULAR, False, True)],
)
def test_cada_permiso_muestra_sus_botones(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    paciente: Paciente,
    permiso: Permiso,
    edita: bool,
    anula: bool,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [permiso])
    seccion = abrir(ventana, empleado, paciente)
    assert seccion.boton_nueva.isHidden() is not edita
    assert seccion.boton_editar.isHidden() is not edita
    assert seccion.boton_anular.isHidden() is not anula


def test_animal_dado_de_baja_no_admite_cargas(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, paciente.id, None)
    seccion = abrir(ventana, propietario, paciente)
    assert not seccion.boton_nueva.isEnabled() and not seccion.boton_editar.isEnabled()
    assert seccion.boton_anular.isEnabled()


def test_sin_consultas(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    seccion = abrir(ventana, propietario, paciente)
    assert seccion.detalle.filas == [] and seccion.boton_nueva.isEnabled()
    assert not seccion.boton_editar.isEnabled() and not seccion.boton_anular.isEnabled()


def test_si_otro_anula_la_elegida_queda_la_siguiente(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
    activar: Callable[[], None],
):
    otra = cargar(contexto, propietario, paciente, 12, motivo_consulta="Tos")
    seccion = abrir(ventana, propietario, paciente)
    with contexto.transaccion() as s:
        anular_consulta(s, propietario, otra, "Repetida")
    activar()
    assert id_elegido(seccion.lista) == consulta.id
    assert ("Motivo", "Vómitos") in seccion.detalle.filas


def test_un_motivo_largo_no_esconde_al_veterinario(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    cargar(contexto, propietario, paciente, 10, motivo_consulta="control de la herida " * 4)
    seccion = abrir(ventana, propietario, paciente)
    QApplication.processEvents()
    encabezado = seccion.lista.horizontalHeader()
    assert encabezado.length() <= seccion.lista.viewport().width()


# --- Recordatorio ---


def test_detalle_de_la_consulta_con_su_recordatorio(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    cargar(contexto, propietario, paciente, 11, fecha_control=date(2027, 12, 20))
    seccion = abrir(ventana, propietario, paciente)
    registro = seccion.elegido()
    assert registro is not None
    assert seccion.filas_detalle(registro)[-2:] == [
        ("Fecha de control", "20/12/2027"),
        ("Recordatorio", "Sin configurar"),
    ]


def test_consulta_sin_fecha_de_control_no_muestra_la_fila(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    cargar(contexto, propietario, paciente, 11)
    seccion = abrir(ventana, propietario, paciente)
    registro = seccion.elegido()
    assert registro is not None
    assert "Recordatorio" not in dict(seccion.filas_detalle(registro))


def test_la_recarga_por_recordatorios_conserva_la_consulta_elegida(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    monkeypatch: pytest.MonkeyPatch,
):
    vieja = cargar(contexto, propietario, paciente, 1)
    cargar(contexto, propietario, paciente, 11)
    seccion = abrir(ventana, propietario, paciente)
    elegir_id(seccion.lista, vieja)
    lecturas: list[bool] = []
    leer = seccion.leer
    monkeypatch.setattr(seccion, "leer", lambda s: (lecturas.append(True), leer(s))[1])
    seccion.sesion.recordatorios_actualizados.emit()
    assert lecturas == [True] and id_elegido(seccion.lista) == vieja
