"""Tabla de registros en solo lectura: cada fila tiene el id de su registro."""

from collections.abc import Sequence
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

_ROL = Qt.ItemDataRole.UserRole

# Id del registro, textos de las columnas y si está anulado.
type FilaTabla = tuple[int, Sequence[str], bool]


def crear_tabla(columnas: Sequence[str], *, estirada: str | None = None) -> QTableWidget:
    """Se elige una fila entera por vez. La columna ``estirada`` (la última, si no se
    indica) ocupa lo que sobra y corta los textos largos."""
    indice = len(columnas) - 1 if estirada is None else list(columnas).index(estirada)
    tabla = QTableWidget(0, len(columnas))
    tabla.setHorizontalHeaderLabels(list(columnas))
    tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    tabla.verticalHeader().setVisible(False)
    tabla.setWordWrap(False)
    encabezado = tabla.horizontalHeader()
    encabezado.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    encabezado.setSectionResizeMode(indice, QHeaderView.ResizeMode.Stretch)
    return tabla


def llenar_tabla(tabla: QTableWidget, filas: Sequence[FilaTabla]) -> None:
    """Reemplaza las filas y conserva la elegida (por id) y el desplazamiento.

    No emite señales: quien llama actualiza lo que depende de la fila elegida.
    """
    elegido = id_elegido(tabla)
    barras = (tabla.verticalScrollBar(), tabla.horizontalScrollBar())
    posiciones = [barra.value() for barra in barras]
    tabla.blockSignals(True)
    try:
        tabla.setRowCount(len(filas))
        for indice, (registro_id, textos, anulada) in enumerate(filas):
            for columna, texto in enumerate(textos):
                tabla.setItem(indice, columna, _item(registro_id, texto, anulada))
        if elegido is None or not elegir_id(tabla, elegido):
            tabla.setCurrentCell(-1, -1)
            tabla.clearSelection()
        tabla.doItemsLayout()  # para que las barras conozcan su nuevo rango
        for barra, posicion in zip(barras, posiciones, strict=True):
            barra.setValue(posicion)
    finally:
        tabla.blockSignals(False)


def _item(registro_id: int, texto: str, anulada: bool) -> QTableWidgetItem:
    item = QTableWidgetItem(texto)
    item.setData(_ROL, registro_id)
    if texto:
        # Para leer entero lo que no entra en la columna. La ayuda siempre admite HTML.
        item.setToolTip(f"<span>{escape(texto)}</span>")
    if anulada:
        fuente = item.font()
        fuente.setStrikeOut(True)
        item.setFont(fuente)
    return item


def id_elegido(tabla: QTableWidget) -> int | None:
    elegidas = tabla.selectionModel().selectedRows()
    return elegidas[0].data(_ROL) if elegidas else None


def elegir_id(tabla: QTableWidget, registro_id: int) -> bool:
    for fila in range(tabla.rowCount()):
        item = tabla.item(fila, 0)
        if item is not None and item.data(_ROL) == registro_id:
            tabla.setCurrentCell(fila, 0)
            return True
    return False
