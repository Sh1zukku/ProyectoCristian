"""Examen por sistemas: estados, hallazgos y «Marcar el resto como normal»."""

from pytestqt.qtbot import QtBot

from docvet.models.clinica import ConsultaSistema, EstadoSistema, SistemaCorporal
from docvet.ui.formularios import COLOR_ERROR
from docvet.ui.widgets.examen_sistemas import ExamenSistemas

OJOS, OIDOS = SistemaCorporal.OJOS, SistemaCorporal.OIDOS
NORMAL, ANORMAL = EstadoSistema.NORMAL, EstadoSistema.ANORMAL


def test_arranca_todo_en_no_evaluado_y_en_orden(qtbot: QtBot):
    examen = ExamenSistemas()
    qtbot.addWidget(examen)
    valores = examen.valores()
    assert list(valores) == list(SistemaCorporal)
    assert all(
        v == {"estado": EstadoSistema.NO_EVALUADO, "hallazgos": ""} for v in valores.values()
    )


def test_marcar_el_resto_como_normal_respeta_lo_ya_evaluado(qtbot: QtBot):
    examen = ExamenSistemas()
    qtbot.addWidget(examen)
    examen.opciones[OJOS][ANORMAL].click()
    examen.hallazgos[OJOS].setPlainText("Conjuntivitis")
    examen.opciones[OIDOS][NORMAL].click()
    examen.boton_resto_normal.click()
    valores = examen.valores()
    assert valores.pop(OJOS) == {"estado": ANORMAL, "hallazgos": "Conjuntivitis"}
    assert len(valores) == 11 and all(v["estado"] is NORMAL for v in valores.values())


def test_anormal_sin_hallazgos_se_marca_antes_de_guardar(qtbot: QtBot):
    examen = ExamenSistemas()
    qtbot.addWidget(examen)
    assert examen.faltan_hallazgos() == []
    examen.opciones[OJOS][ANORMAL].click()
    assert examen.faltan_hallazgos() == [OJOS]
    assert COLOR_ERROR in examen.hallazgos[OJOS].styleSheet()
    examen.hallazgos[OJOS].setPlainText("  ")
    assert examen.faltan_hallazgos() == [OJOS]
    examen.hallazgos[OJOS].setPlainText("Conjuntivitis")
    assert examen.faltan_hallazgos() == []
    assert examen.hallazgos[OJOS].styleSheet() == ""


def test_fijar_reemplaza_todo(qtbot: QtBot):
    examen = ExamenSistemas()
    qtbot.addWidget(examen)
    examen.opciones[OIDOS][ANORMAL].click()
    examen.hallazgos[OIDOS].setPlainText("Otitis")
    examen.fijar([ConsultaSistema(sistema=OJOS, estado=ANORMAL, hallazgos="Conjuntivitis")])
    assert examen.valores()[OJOS] == {"estado": ANORMAL, "hallazgos": "Conjuntivitis"}
    assert examen.valores()[OIDOS] == {"estado": EstadoSistema.NO_EVALUADO, "hallazgos": ""}


def test_avisa_los_cambios(qtbot: QtBot):
    examen = ExamenSistemas()
    qtbot.addWidget(examen)
    with qtbot.waitSignal(examen.cambio):
        examen.opciones[OJOS][NORMAL].click()
    with qtbot.waitSignal(examen.cambio):
        examen.hallazgos[OJOS].setPlainText("x")
