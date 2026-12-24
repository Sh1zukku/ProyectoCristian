"""La casilla «Enviar recordatorio», al lado de cada próxima fecha."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from docvet.ui.widgets.fecha import CampoFechaOpcional

SIN_CORREO = "El cliente no tiene correo: no se enviará hasta que lo cargues."
SIN_CONFIGURAR = (
    "Los recordatorios no están configurados. El propietario los activa en «Recordatorios»."
)
SIN_CONSENTIMIENTO = "El cliente no quiere recordatorios. Se activan desde la ficha del cliente."


class CasillaRecordatorio(QWidget):
    """Viene marcada. Sin próxima fecha se deshabilita, pero conserva lo elegido."""

    cambio = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._texto = ""
        self._acepta = True
        self._campo: CampoFechaOpcional | None = None
        self.casilla = QCheckBox("Enviar recordatorio ese día")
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
        """Se habilita cuando el campo tiene fecha y el cliente acepta recordatorios."""
        self._campo = campo
        campo.cambio.connect(self._habilitar)
        self._habilitar()

    def mostrar(
        self, correo: str | None, activos: bool, *, por_correo: bool, por_whatsapp: bool
    ) -> None:
        """Cómo se enviaría. ``activos``: si los recordatorios están configurados."""
        self._acepta = por_correo or por_whatsapp
        if not self._acepta:
            self.casilla.setChecked(False)
            self._texto = SIN_CONSENTIMIENTO
        else:
            partes = []
            if por_correo and activos and correo:
                partes.append(f"por correo a {correo}")
            if por_whatsapp:
                partes.append("por WhatsApp")
            lineas = []
            if partes:
                lineas.append("Se enviará " + " y ".join(partes))
            if por_correo and not activos:
                lineas.append(SIN_CONFIGURAR)
            elif por_correo and not correo:
                lineas.append(SIN_CORREO)
            self._texto = "\n".join(lineas)
        self._habilitar()

    def fijar(self, valor: bool) -> None:
        self.casilla.setChecked(valor and self._acepta)

    def valor(self) -> bool:
        return self.casilla.isChecked()

    def _habilitar(self) -> None:
        hay_fecha = self._campo is None or self._campo.valor() is not None
        self.casilla.setEnabled(hay_fecha and self._acepta)
        self._actualizar()

    def _actualizar(self) -> None:
        if not self._acepta:
            self.ayuda.setText(self._texto)
            return
        se_envia = self.casilla.isEnabled() and self.casilla.isChecked()
        self.ayuda.setText(self._texto if se_envia else "")
