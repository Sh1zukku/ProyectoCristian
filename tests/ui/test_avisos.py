"""Los cuadros reales, sin abrirlos: se reemplaza ``exec``."""

from collections.abc import Callable

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QInputDialog, QLabel, QMessageBox
from pytestqt.qtbot import QtBot

from docvet.ui.avisos import AvisosQt

# Un nombre cargado así no tiene que interpretarse como HTML.
TEXTO = "¿Dar de baja a <b>Ana</b>?"


@pytest.fixture
def cuadros(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> list[QMessageBox]:
    abiertos: list[QMessageBox] = []

    def abrir(cuadro: QMessageBox) -> int:
        abiertos.append(cuadro)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "exec", abrir)
    return abiertos


@pytest.mark.parametrize(
    ("mostrar", "icono"),
    [
        (lambda a: a.error(None, TEXTO), QMessageBox.Icon.Critical),
        (lambda a: a.informar(None, TEXTO), QMessageBox.Icon.Information),
        (lambda a: a.confirmar(None, TEXTO), QMessageBox.Icon.Question),
    ],
)
def test_los_avisos_muestran_texto_plano(
    cuadros: list[QMessageBox], mostrar: Callable[[AvisosQt], object], icono: QMessageBox.Icon
):
    mostrar(AvisosQt())
    (cuadro,) = cuadros
    assert (cuadro.windowTitle(), cuadro.text(), cuadro.icon()) == ("DocVet", TEXTO, icono)
    assert cuadro.textFormat() == Qt.TextFormat.PlainText


@pytest.mark.parametrize(
    ("respuesta", "esperado"),
    [(QMessageBox.StandardButton.Yes, True), (QMessageBox.StandardButton.No, False)],
)
def test_confirmar(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    respuesta: QMessageBox.StandardButton,
    esperado: bool,
):
    por_defecto: list[bool] = []

    def abrir(cuadro: QMessageBox) -> int:
        no = cuadro.button(QMessageBox.StandardButton.No)
        por_defecto.append(cuadro.defaultButton() is no)
        return respuesta

    monkeypatch.setattr(QMessageBox, "exec", abrir)
    assert AvisosQt().confirmar(None, TEXTO) is esperado
    assert por_defecto == [True]  # un Enter de más no confirma


@pytest.mark.parametrize(
    ("escrito", "resultado", "esperado"),
    [
        ("Se mudó\nlejos", QDialog.DialogCode.Accepted, "Se mudó\nlejos"),
        ("", QDialog.DialogCode.Accepted, ""),  # aceptó sin escribir un motivo
        ("Se mudó", QDialog.DialogCode.Rejected, None),  # canceló
    ],
)
def test_pedir_motivo(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    escrito: str,
    resultado: QDialog.DialogCode,
    esperado: str | None,
):
    etiquetas: list[tuple[str, Qt.TextFormat]] = []

    def abrir(dialogo: QInputDialog) -> int:
        etiquetas.extend((e.text(), e.textFormat()) for e in dialogo.findChildren(QLabel))
        dialogo.setTextValue(escrito)
        return resultado

    monkeypatch.setattr(QInputDialog, "exec", abrir)
    assert AvisosQt().pedir_motivo(None, TEXTO) == esperado
    assert etiquetas == [(TEXTO, Qt.TextFormat.PlainText)]


def test_confirmar_con_textos_propios(cuadros: list[QMessageBox]):
    AvisosQt().confirmar(None, "x", aceptar="Recargar", rechazar="Seguir editando")
    (cuadro,) = cuadros
    si = cuadro.button(QMessageBox.StandardButton.Yes)
    no = cuadro.button(QMessageBox.StandardButton.No)
    assert (si.text(), no.text()) == ("Recargar", "Seguir editando")
    assert cuadro.defaultButton() is no
