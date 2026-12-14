"""Par de campos para escribir una contraseña nueva dos veces."""

from PySide6.QtWidgets import QFormLayout, QLineEdit, QWidget

MENSAJE_NO_COINCIDEN = "Las contraseñas no coinciden."


class CamposClaveNueva(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.campo_clave = QLineEdit()
        self.campo_clave.setEchoMode(QLineEdit.EchoMode.Password)
        self.campo_repetir = QLineEdit()
        self.campo_repetir.setEchoMode(QLineEdit.EchoMode.Password)

        formulario = QFormLayout(self)
        formulario.setContentsMargins(0, 0, 0, 0)
        formulario.addRow("Contraseña nueva:", self.campo_clave)
        formulario.addRow("Repetila:", self.campo_repetir)

    def clave(self) -> str:
        return self.campo_clave.text()

    def coinciden(self) -> bool:
        return self.campo_clave.text() == self.campo_repetir.text()

    def limpiar(self) -> None:
        self.campo_clave.clear()
        self.campo_repetir.clear()
