"""Piezas comunes de las secciones médicas: fechas, panel de detalle, tabla y sección base."""

from collections.abc import Callable
from datetime import date

import pytest
from PySide6.QtCore import QDate, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QWidget
from pytestqt.qtbot import QtBot
from sqlalchemy.orm import Session

from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.ui.seccion import SeccionAnimal
from docvet.ui.widgets.detalle import PanelDetalle
from docvet.ui.widgets.fecha import (
    CampoFechaOpcional,
    campo_fecha,
    fijar_fecha,
    leer_fecha,
    sin_rueda,
)
from docvet.ui.widgets.tabla import crear_tabla, elegir_id, id_elegido, llenar_tabla
from tests.ui.conftest import VentanaDePrueba


def _girar_rueda(widget: QWidget) -> QWheelEvent:
    evento = QWheelEvent(
        QPointF(5, 5),
        QPointF(widget.mapToGlobal(QPoint(5, 5))),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, evento)
    return evento


def _combo() -> QComboBox:
    combo = QComboBox()
    combo.addItems(["a", "b", "c"])
    combo.setCurrentIndex(1)
    sin_rueda(combo)
    return combo


@pytest.mark.parametrize("con_foco", [False, True])
@pytest.mark.parametrize(
    ("crear", "valor"),
    [
        (lambda: campo_fecha(date(2026, 12, 1)), lambda campo: campo.date()),
        (_combo, lambda combo: combo.currentIndex()),
    ],
    ids=["fecha", "combo"],
)
def test_la_rueda_no_cambia_ni_la_fecha_ni_un_combo(
    qtbot: QtBot, crear: Callable[[], QWidget], valor: Callable[[QWidget], object], con_foco: bool
):
    widget = crear()
    qtbot.addWidget(widget)
    widget.show()
    if con_foco:
        widget.activateWindow()
        widget.setFocus()
        qtbot.waitUntil(widget.hasFocus)
    # Con la fecha en un valor del medio: en el máximo, la rueda no haría nada igual.
    if not isinstance(widget, QComboBox):
        fijar_fecha(widget, date(2026, 11, 15))
    antes = valor(widget)
    evento = _girar_rueda(widget)
    assert valor(widget) == antes
    assert not evento.isAccepted()
    assert widget.focusPolicy() == Qt.FocusPolicy.StrongFocus


def test_campo_fecha_hasta_el_fallecimiento(qtbot: QtBot):
    campo = campo_fecha(date(2026, 12, 1))
    qtbot.addWidget(campo)
    assert leer_fecha(campo) == date(2026, 12, 1)
    assert campo.maximumDate() == QDate(2026, 12, 1)


def test_campo_fecha_sin_tope_llega_hasta_hoy(qtbot: QtBot):
    campo = campo_fecha()
    qtbot.addWidget(campo)
    assert leer_fecha(campo) == date.today()
    assert campo.maximumDate() == QDate.currentDate()


def test_campo_fecha_opcional(qtbot: QtBot):
    campo = CampoFechaOpcional()
    qtbot.addWidget(campo)
    assert campo.valor() is None and not campo.campo.isEnabled()
    with qtbot.waitSignal(campo.cambio):
        campo.fijar(date(2027, 1, 5))
    assert campo.valor() == date(2027, 1, 5) and campo.campo.isEnabled()
    with qtbot.waitSignal(campo.cambio):
        campo.casilla.setChecked(False)
    assert campo.valor() is None and not campo.campo.isEnabled()
    campo.fijar(date(2027, 1, 5))
    campo.fijar(None)
    assert campo.valor() is None


def test_panel_muestra_texto_plano_y_conserva_el_lugar(qtbot: QtBot):
    panel = PanelDetalle()
    qtbot.addWidget(panel)
    panel.resize(300, 200)
    panel.show()
    filas = [("Anamnesis", None), ("Motivo", "<b>x</b>")]
    filas += [(f"Dato {i}", str(i)) for i in range(60)]
    panel.mostrar(filas)
    assert panel.filas == filas
    (motivo,) = [e for e in panel.findChildren(QLabel) if e.text() == "<b>x</b>"]
    assert motivo.textFormat() == Qt.TextFormat.PlainText

    barra = panel.verticalScrollBar()
    qtbot.waitUntil(lambda: barra.maximum() > 100)
    barra.setValue(100)
    panel.mostrar(list(filas))
    QApplication.processEvents()
    assert barra.value() == 100
    panel.mostrar([*filas, ("Otra", "fila")])
    QApplication.processEvents()
    assert barra.value() == 0


def test_tabla_tacha_anuladas_y_conserva_la_elegida(qtbot: QtBot):
    tabla = crear_tabla(["Fecha", "Nombre"])
    qtbot.addWidget(tabla)
    llenar_tabla(tabla, [(7, ("a", "b"), False), (8, ("c", "d"), True)])
    assert tabla.item(1, 0).font().strikeOut() and not tabla.item(0, 0).font().strikeOut()
    assert id_elegido(tabla) is None
    assert elegir_id(tabla, 8) is True
    llenar_tabla(tabla, [(9, ("n", "n"), False), (7, ("a", "b"), False), (8, ("c", "d"), True)])
    assert id_elegido(tabla) == 8
    llenar_tabla(tabla, [(9, ("n", "n"), False)])
    assert id_elegido(tabla) is None
    assert elegir_id(tabla, 8) is False


def test_tabla_conserva_el_desplazamiento_y_no_emite_al_llenarse(qtbot: QtBot):
    tabla = crear_tabla(["Nombre"])
    qtbot.addWidget(tabla)
    tabla.resize(200, 200)
    tabla.show()
    filas = [(i, (f"fila {i}",), False) for i in range(60)]
    llenar_tabla(tabla, filas)
    elegir_id(tabla, 0)
    QApplication.processEvents()
    tabla.verticalScrollBar().setValue(30)
    elecciones: list[int] = []
    tabla.itemSelectionChanged.connect(lambda: elecciones.append(1))
    llenar_tabla(tabla, filas)
    QApplication.processEvents()
    assert tabla.verticalScrollBar().value() == 30  # aunque la elegida quede fuera de la vista
    assert id_elegido(tabla) == 0 and elecciones == []


class _SeccionFalsa(SeccionAnimal[int]):
    def __init__(self, sesion, paciente_id: int) -> None:
        super().__init__(sesion, paciente_id)
        self.lecturas = 0
        self.recargar()

    def leer(self, session: Session) -> int:
        self.lecturas += 1
        return self.lecturas

    def mostrar(self, datos: int) -> None:
        pass


def test_la_seccion_se_recarga_la_primera_vez_que_se_muestra(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    sesion = ventana.abrir(propietario)
    seccion = _SeccionFalsa(sesion, paciente.id)
    qtbot.addWidget(seccion)
    assert (seccion.paciente_id, seccion.titulo(), seccion.lecturas) == (paciente.id, "", 1)
    # Al activarse la ventana también se recarga: se mide solo la recarga por mostrarse.
    sesion.actor_actualizado.disconnect(seccion.recargar)
    seccion.show()
    qtbot.waitUntil(lambda: seccion.lecturas == 2)
