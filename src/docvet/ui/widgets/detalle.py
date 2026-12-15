"""Panel de solo lectura con los datos de un registro."""

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLabel, QScrollArea, QWidget

from docvet.ui.formularios import etiqueta_valor

# Etiqueta y texto. Con texto ``None`` es un subtítulo.
type Fila = tuple[str, str | None]


class PanelDetalle(QScrollArea):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.filas: list[Fila] = []

    def mostrar(self, filas: Sequence[Fila]) -> None:
        """Si no cambió nada, no rearma: quien está leyendo conserva su lugar."""
        if list(filas) == self.filas:
            return
        self.filas = list(filas)
        contenido = QWidget()
        formulario = QFormLayout(contenido)
        formulario.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        formulario.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        for etiqueta, texto in self.filas:
            rotulo = QLabel(etiqueta if texto is None else f"{etiqueta}:")
            rotulo.setTextFormat(Qt.TextFormat.PlainText)
            if texto is None:
                rotulo.setStyleSheet("font-weight: bold; font-size: 14px; padding-top: 8px;")
                formulario.addRow(rotulo)
                continue
            valor = etiqueta_valor()
            valor.setText(texto)
            formulario.addRow(rotulo, valor)
        self.setWidget(contenido)  # borra el contenido anterior
        self.verticalScrollBar().setValue(0)
