"""Mensajes modales al usuario.

Toda la interfaz los muestra a través de un ``Avisos``: así los tests los
reemplazan por un doble que no bloquea.
"""

from typing import Protocol

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QInputDialog, QLabel, QMessageBox, QWidget

_TITULO = "DocVet"


class Avisos(Protocol):
    def error(self, parent: QWidget | None, texto: str) -> None: ...

    def informar(self, parent: QWidget | None, texto: str) -> None: ...

    def confirmar(
        self,
        parent: QWidget | None,
        texto: str,
        *,
        aceptar: str | None = None,
        rechazar: str | None = None,
    ) -> bool:
        """``aceptar`` y ``rechazar`` reemplazan los textos «Sí» y «No»."""
        ...

    def pedir_motivo(self, parent: QWidget | None, texto: str) -> str | None:
        """El motivo escrito (puede ser vacío), o ``None`` si se canceló."""
        ...

    def mostrar_clave_recuperacion(self, parent: QWidget | None, clave: str) -> None: ...


class AvisosQt:
    """Implementación real, con cuadros de diálogo de Qt.

    Los textos llevan nombres que cargan los usuarios: se muestran como texto
    plano, para que Qt no los interprete como HTML.
    """

    def error(self, parent: QWidget | None, texto: str) -> None:
        _cuadro(QMessageBox.Icon.Critical, parent, texto).exec()

    def informar(self, parent: QWidget | None, texto: str) -> None:
        _cuadro(QMessageBox.Icon.Information, parent, texto).exec()

    def confirmar(
        self,
        parent: QWidget | None,
        texto: str,
        *,
        aceptar: str | None = None,
        rechazar: str | None = None,
    ) -> bool:
        cuadro = _cuadro(QMessageBox.Icon.Question, parent, texto)
        cuadro.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        cuadro.setDefaultButton(QMessageBox.StandardButton.No)
        if aceptar is not None:
            cuadro.button(QMessageBox.StandardButton.Yes).setText(aceptar)
        if rechazar is not None:
            cuadro.button(QMessageBox.StandardButton.No).setText(rechazar)
        return cuadro.exec() == QMessageBox.StandardButton.Yes

    def pedir_motivo(self, parent: QWidget | None, texto: str) -> str | None:
        dialogo = QInputDialog(parent)
        dialogo.setWindowTitle(_TITULO)
        dialogo.setOption(QInputDialog.InputDialogOption.UsePlainTextEditForTextInput)
        dialogo.setLabelText(texto)
        for etiqueta in dialogo.findChildren(QLabel):
            etiqueta.setTextFormat(Qt.TextFormat.PlainText)
        aceptado = dialogo.exec() == QDialog.DialogCode.Accepted
        return dialogo.textValue() if aceptado else None

    def mostrar_clave_recuperacion(self, parent: QWidget | None, clave: str) -> None:
        from docvet.ui.widgets.clave_recuperacion import ClaveRecuperacionDialogo

        ClaveRecuperacionDialogo(clave, parent).exec()


def _cuadro(icono: QMessageBox.Icon, parent: QWidget | None, texto: str) -> QMessageBox:
    cuadro = QMessageBox(parent)
    cuadro.setIcon(icono)
    cuadro.setWindowTitle(_TITULO)
    cuadro.setTextFormat(Qt.TextFormat.PlainText)
    cuadro.setText(texto)
    return cuadro
