"""Diálogo de la clave de recuperación y campos de contraseña nueva."""

from PySide6.QtGui import QGuiApplication
from pytestqt.qtbot import QtBot

from docvet.ui.widgets.clave_nueva import CamposClaveNueva
from docvet.ui.widgets.clave_recuperacion import ClaveRecuperacionDialogo

CLAVE = "ABCD-EFGH-JKLM-NPQR-STUV"


def test_clave_recuperacion_continuar_requiere_casilla(qtbot: QtBot):
    d = ClaveRecuperacionDialogo(CLAVE)
    qtbot.addWidget(d)
    assert d.etiqueta_clave.text() == CLAVE
    assert not d.boton_continuar.isEnabled()
    d.casilla_anotada.setChecked(True)
    assert d.boton_continuar.isEnabled()


def test_clave_recuperacion_no_se_cierra_sin_casilla(qtbot: QtBot):
    d = ClaveRecuperacionDialogo(CLAVE)
    qtbot.addWidget(d)
    d.show()
    d.reject()
    assert d.isVisible()
    d.casilla_anotada.setChecked(True)
    d.reject()
    assert not d.isVisible()


def test_clave_recuperacion_continuar_cierra(qtbot: QtBot):
    d = ClaveRecuperacionDialogo(CLAVE)
    qtbot.addWidget(d)
    d.show()
    d.casilla_anotada.setChecked(True)
    d.boton_continuar.click()
    assert not d.isVisible()


def test_clave_recuperacion_copiar(qtbot: QtBot):
    d = ClaveRecuperacionDialogo(CLAVE)
    qtbot.addWidget(d)
    d.boton_copiar.click()
    assert QGuiApplication.clipboard().text() == CLAVE


def test_campos_clave_nueva(qtbot: QtBot):
    c = CamposClaveNueva()
    qtbot.addWidget(c)
    c.campo_clave.setText("clave-1234")
    c.campo_repetir.setText("clave-1235")
    assert not c.coinciden()
    c.campo_repetir.setText("clave-1234")
    assert c.coinciden()
    assert c.clave() == "clave-1234"
    c.limpiar()
    assert c.clave() == "" and c.campo_repetir.text() == ""
