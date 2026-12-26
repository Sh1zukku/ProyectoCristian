"""Genera docvet.ico a partir de docvet.svg.

Correr después de cambiar el dibujo: uv run python empaquetado/generar_icono.py
"""

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

CARPETA = Path(__file__).parent
LADOS = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _png(dibujo: QSvgRenderer, lado: int) -> bytes:
    imagen = QImage(lado, lado, QImage.Format.Format_ARGB32)
    imagen.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    dibujo.render(pintor)
    pintor.end()
    memoria = QBuffer()
    memoria.open(QIODevice.OpenModeFlag.WriteOnly)
    imagen.save(memoria, "PNG")
    return bytes(memoria.data())


def main() -> None:
    dibujo = QSvgRenderer(str(CARPETA / "docvet.svg"))
    if not dibujo.isValid():
        raise SystemExit("No se pudo leer docvet.svg")
    imagenes = [(lado, _png(dibujo, lado)) for lado in LADOS]
    # Formato ICO: cabecera, una entrada de 16 bytes por tamaño y después los PNG.
    cabecera = struct.pack("<HHH", 0, 1, len(imagenes))
    inicio = len(cabecera) + 16 * len(imagenes)
    entradas = b""
    for lado, png in imagenes:
        medida = lado % 256  # en el formato, 0 significa 256
        entradas += struct.pack("<BBBBHHII", medida, medida, 0, 0, 1, 32, len(png), inicio)
        inicio += len(png)
    cuerpo = b"".join(png for _, png in imagenes)
    (CARPETA / "docvet.ico").write_bytes(cabecera + entradas + cuerpo)


if __name__ == "__main__":
    main()
