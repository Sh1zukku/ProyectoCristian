"""Mensajes modales al usuario.

Toda la interfaz los muestra a través de un ``Avisos``: así los tests los
reemplazan por un doble que no bloquea.
"""

from typing import Protocol

from PySide6.QtWidgets import QInputDialog, QMessageBox, QWidget

_TITULO = "DocVet"


class Avisos(Protocol):
    def error(self, parent: QWidget | None, texto: str) -> None: ...

    def informar(self, parent: QWidget | None, texto: str) -> None: ...

    def confirmar(self, parent: QWidget | None, texto: str) -> bool: ...

    def pedir_motivo(self, parent: QWidget | None, texto: str) -> str | None:
        """El motivo escrito (puede ser vacío), o ``None`` si se canceló."""
        ...

    def mostrar_clave_recuperacion(self, parent: QWidget | None, clave: str) -> None: ...


class AvisosQt:
    """Implementación real, con cuadros de diálogo de Qt."""

    def error(self, parent: QWidget | None, texto: str) -> None:
        QMessageBox.critical(parent, _TITULO, texto)

    def informar(self, parent: QWidget | None, texto: str) -> None:
        QMessageBox.information(parent, _TITULO, texto)

    def confirmar(self, parent: QWidget | None, texto: str) -> bool:
        respuesta = QMessageBox.question(
            parent,
            _TITULO,
            texto,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return respuesta == QMessageBox.StandardButton.Yes

    def pedir_motivo(self, parent: QWidget | None, texto: str) -> str | None:
        motivo, aceptado = QInputDialog.getMultiLineText(parent, _TITULO, texto)
        return motivo if aceptado else None

    def mostrar_clave_recuperacion(self, parent: QWidget | None, clave: str) -> None:
        from docvet.ui.widgets.clave_recuperacion import ClaveRecuperacionDialogo

        ClaveRecuperacionDialogo(clave, parent).exec()
