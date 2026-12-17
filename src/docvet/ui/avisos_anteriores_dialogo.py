"""Al cargar un registro nuevo: ¿siguen haciendo falta los avisos anteriores?"""

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from docvet.services.recordatorios import AvisoAnterior, Origen

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario


class AvisosAnterioresDialogo(QDialog):
    """Ninguno viene elegido, y cerrarlo los conserva todos."""

    def __init__(
        self,
        sesion: "SesionUsuario",
        anteriores: list[AvisoAnterior],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent or sesion)
        self.setWindowTitle("Recordatorios anteriores")
        self.setMinimumWidth(460)

        texto = QLabel(
            "El registro se guardó. Este animal ya tenía otros recordatorios del mismo tipo. "
            "Marcá los que ya no hagan falta:"
        )
        texto.setWordWrap(True)
        self.lista = QListWidget()
        for anterior in anteriores:
            item = QListWidgetItem(anterior.descripcion)
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, anterior)
            self.lista.addItem(item)
        self.lista.itemChanged.connect(lambda _: self._actualizar_boton())

        self.boton_cancelar_avisos = QPushButton("Cancelar los elegidos")
        self.boton_cancelar_avisos.setAutoDefault(False)
        self.boton_cancelar_avisos.clicked.connect(self.accept)
        self.boton_conservar = QPushButton("Conservar todos")
        self.boton_conservar.setDefault(True)
        self.boton_conservar.clicked.connect(self.reject)

        botones = QHBoxLayout()
        botones.addStretch()
        botones.addWidget(self.boton_cancelar_avisos)
        botones.addWidget(self.boton_conservar)
        disposicion = QVBoxLayout(self)
        disposicion.addWidget(texto)
        disposicion.addWidget(self.lista)
        disposicion.addLayout(botones)
        self._actualizar_boton()

    def elegidos(self) -> list[Origen]:
        items = (self.lista.item(i) for i in range(self.lista.count()))
        return [
            item.data(Qt.ItemDataRole.UserRole).origen
            for item in items
            if item.checkState() is Qt.CheckState.Checked
        ]

    def _actualizar_boton(self) -> None:
        self.boton_cancelar_avisos.setEnabled(bool(self.elegidos()))
