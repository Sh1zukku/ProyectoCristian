"""Armado de DTOs desde los formularios."""

from docvet.services.esquemas import DatosCliente
from docvet.ui.formularios import construir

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
