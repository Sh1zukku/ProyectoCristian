"""Ayudas comunes a los formularios: armar DTOs y mostrar errores en línea."""

from pydantic import ValidationError
from PySide6.QtWidgets import QLabel

from docvet.services.esquemas import NuevoUsuario
from docvet.ui.errores import traducir_validacion
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN, CamposClaveNueva

ETIQUETAS_NUEVO_USUARIO = {"username": "Usuario", "nombre": "Nombre", "clave": "Contraseña"}
AYUDA_USERNAME = "Minúsculas, números, punto, guion o guion bajo (3 a 50)."


def etiqueta_mensaje() -> QLabel:
    """Etiqueta roja para los errores en línea de un formulario."""
    etiqueta = QLabel()
    etiqueta.setObjectName("mensaje")
    etiqueta.setWordWrap(True)
    etiqueta.setStyleSheet("color: #b00020;")
    return etiqueta


def leer_nuevo_usuario(username: str, nombre: str, claves: CamposClaveNueva) -> NuevoUsuario | str:
    """Devuelve el DTO, o el mensaje de error en castellano si algo no valida."""
    if not claves.coinciden():
        return MENSAJE_NO_COINCIDEN
    try:
        return NuevoUsuario(username=username, nombre=nombre, clave=claves.clave())
    except ValidationError as error:
        return "\n".join(traducir_validacion(error, ETIQUETAS_NUEVO_USUARIO))
