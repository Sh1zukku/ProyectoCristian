"""El ícono que va a usar el ejecutable está completo."""

import struct
from pathlib import Path

from PySide6.QtGui import QImage

ICONO = Path(__file__).parents[2] / "empaquetado" / "docvet.ico"
# Los tamaños que pide Windows entre la barra de título y la vista de íconos grandes.
LADOS = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def _entradas(datos: bytes) -> list[tuple[int, bytes]]:
    reservado, tipo, cantidad = struct.unpack_from("<HHH", datos)
    assert (reservado, tipo) == (0, 1)
    entradas = []
    for i in range(cantidad):
        ancho, _, _, _, _, _, largo, inicio = struct.unpack_from("<BBBBHHII", datos, 6 + 16 * i)
        entradas.append((ancho or 256, datos[inicio : inicio + largo]))
    return entradas


def test_el_icono_trae_todos_los_tamanos():
    entradas = _entradas(ICONO.read_bytes())

    assert [lado for lado, _ in entradas] == LADOS
    for lado, png in entradas:
        imagen = QImage.fromData(png, "PNG")
        assert (imagen.width(), imagen.height()) == (lado, lado)
        assert imagen.pixelColor(0, 0).alpha() == 0  # esquinas transparentes
