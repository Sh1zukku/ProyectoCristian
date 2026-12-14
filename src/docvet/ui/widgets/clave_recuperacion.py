"""Muestra una clave de recuperación nueva para que el propietario la anote.

No se puede cerrar (ni con Esc ni con la X) sin confirmar que se anotó: la
clave no se vuelve a mostrar.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

_EXPLICACION = (
    "Esta es tu clave de recuperación. Sirve una sola vez para recuperar el acceso "
    "del propietario si olvidás tu contraseña.\n\n"
    "Anotala en papel y guardala en un lugar seguro: no se vuelve a mostrar."
)


class ClaveRecuperacionDialogo(QDialog):
    def __init__(self, clave: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Clave de recuperación")

        explicacion = QLabel(_EXPLICACION)
        explicacion.setWordWrap(True)

        self.etiqueta_clave = QLabel(clave)
        fuente = QFont("Consolas")
        fuente.setStyleHint(QFont.StyleHint.Monospace)
        fuente.setPointSize(18)
        fuente.setBold(True)
        self.etiqueta_clave.setFont(fuente)
        self.etiqueta_clave.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.boton_copiar = QPushButton("Copiar")
        self.boton_copiar.clicked.connect(self._copiar)

        self.casilla_anotada = QCheckBox("La anoté en un lugar seguro")
        self.boton_continuar = QPushButton("Continuar")
        self.boton_continuar.setEnabled(False)
        self.boton_continuar.setDefault(True)
        self.casilla_anotada.toggled.connect(self.boton_continuar.setEnabled)
        self.boton_continuar.clicked.connect(self.accept)

        fila_clave = QHBoxLayout()
        fila_clave.addWidget(self.etiqueta_clave)
        fila_clave.addWidget(self.boton_copiar)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(explicacion)
        disposicion.addLayout(fila_clave)
        disposicion.addWidget(self.casilla_anotada)
        disposicion.addWidget(self.boton_continuar)

    def reject(self) -> None:
        if self.casilla_anotada.isChecked():
            super().reject()

    def _copiar(self) -> None:
        QGuiApplication.clipboard().setText(self.etiqueta_clave.text())
