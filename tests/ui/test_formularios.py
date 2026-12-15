"""Armado de DTOs desde los formularios."""

from PySide6.QtGui import QColor

from docvet.services.esquemas import DatosCliente
from docvet.ui.formularios import COLOR_ERROR, FONDO_MARCA, construir

ETIQUETAS = {"nombre": "Nombre", "apellido": "Apellido"}


def test_construir_devuelve_el_dto():
    datos = construir(DatosCliente, {"nombre": "Laura", "apellido": "Gómez"}, ETIQUETAS)
    assert isinstance(datos, DatosCliente)
    assert datos.apellido == "Gómez"


def test_construir_devuelve_los_errores_con_etiquetas():
    assert construir(DatosCliente, {"nombre": "Laura", "apellido": " "}, ETIQUETAS) == (
        "Apellido: es obligatorio."
    )


def test_construir_une_los_errores_con_un_renglon_por_campo():
    assert construir(DatosCliente, {"nombre": "", "apellido": ""}, ETIQUETAS) == (
        "Nombre: es obligatorio.\nApellido: es obligatorio."
    )


def _luminancia(color: QColor) -> float:
    def lineal(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lineal(c) for c in (color.redF(), color.greenF(), color.blueF()))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contraste(uno: str, otro: str) -> float:
    claro, oscuro = sorted((_luminancia(QColor(uno)), _luminancia(QColor(otro))), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def test_los_errores_y_las_marcas_se_leen_con_tema_claro_y_oscuro():
    assert _contraste(COLOR_ERROR, "#ffffff") >= 3 and _contraste(COLOR_ERROR, "#2d2d2d") >= 3
    assert _contraste(FONDO_MARCA, "#ffffff") >= 4.5  # la marca va en blanco sobre ese fondo
