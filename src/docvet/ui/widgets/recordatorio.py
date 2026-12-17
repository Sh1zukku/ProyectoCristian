"""La casilla «Enviar recordatorio», al lado de cada próxima fecha."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from docvet.ui.widgets.fecha import CampoFechaOpcional

_SIN_CORREO = "El cliente no tiene correo: no se enviará hasta que lo cargues."
_SIN_CONFIGURAR = (
    "Los recordatorios no están configurados. El propietario los activa en «Recordatorios»."
)


class CasillaRecordatorio(QWidget):
    """Viene marcada. Sin próxima fecha se deshabilita, pero conserva lo elegido."""

    cambio = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._texto = ""
        self.casilla = QCheckBox("Enviar recordatorio por correo ese día")
        self.casilla.setChecked(True)
        self.casilla.setEnabled(False)
        self.casilla.toggled.connect(lambda _: self._actualizar())
        self.casilla.toggled.connect(lambda _: self.cambio.emit())
        self.ayuda = QLabel()
        self.ayuda.setTextFormat(Qt.TextFormat.PlainText)
        self.ayuda.setWordWrap(True)
        self.setFocusProxy(self.casilla)

        disposicion = QVBoxLayout(self)
        disposicion.setContentsMargins(0, 0, 0, 0)
        disposicion.setSpacing(2)
        disposicion.addWidget(self.casilla)
        disposicion.addWidget(self.ayuda)

    def seguir(self, campo: CampoFechaOpcional) -> None:
        """Se habilita cuando el campo tiene fecha."""

        def actualizar() -> None:
            self.casilla.setEnabled(campo.valor() is not None)
            self._actualizar()

        campo.cambio.connect(actualizar)
        actualizar()

    def mostrar(self, correo: str | None, activos: bool) -> None:
        """A quién se le enviaría. ``activos``: si los recordatorios están configurados."""
        if not activos:
            self._texto = _SIN_CONFIGURAR
        elif correo is None:
            self._texto = _SIN_CORREO
        else:
            self._texto = f"Se enviará a {correo}"
        self._actualizar()

    def fijar(self, valor: bool) -> None:
        self.casilla.setChecked(valor)

    def valor(self) -> bool:
        return self.casilla.isChecked()

    def _actualizar(self) -> None:
        se_envia = self.casilla.isEnabled() and self.casilla.isChecked()
        self.ayuda.setText(self._texto if se_envia else "")
