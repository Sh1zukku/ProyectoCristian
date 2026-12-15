"""Ayudas comunes a los formularios: armar DTOs y mostrar errores en línea."""

from collections.abc import Mapping

from pydantic import BaseModel, ValidationError
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from docvet.services.esquemas import NuevoUsuario
from docvet.ui.errores import traducir_validacion
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN, CamposClaveNueva

ETIQUETAS_NUEVO_USUARIO = {"username": "Usuario", "nombre": "Nombre", "clave": "Contraseña"}
# Se tienen que leer con el tema claro y con el oscuro de Windows.
COLOR_ERROR = "#e5484d"
FONDO_MARCA = "#b00020"
AYUDA_USERNAME = "Minúsculas, números, punto, guion o guion bajo (3 a 50)."


def etiqueta_mensaje() -> QLabel:
    """Etiqueta roja para los errores en línea de un formulario."""
    etiqueta = QLabel()
    etiqueta.setObjectName("mensaje")
    etiqueta.setWordWrap(True)
    etiqueta.setStyleSheet(f"color: {COLOR_ERROR};")
    return etiqueta


def etiqueta_valor() -> QLabel:
    """Un dato cargado por el usuario, en solo lectura. Se puede seleccionar y copiar."""
    etiqueta = QLabel()
    etiqueta.setTextFormat(Qt.TextFormat.PlainText)
    etiqueta.setWordWrap(True)
    etiqueta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return etiqueta


def etiqueta_marca() -> QLabel:
    """Marca bien visible de baja o fallecimiento; oculta hasta que haga falta."""
    etiqueta = QLabel()
    etiqueta.setTextFormat(Qt.TextFormat.PlainText)
    etiqueta.setWordWrap(True)
    etiqueta.setStyleSheet(
        f"background-color: {FONDO_MARCA}; color: white; font-weight: bold; padding: 4px 8px;"
    )
    etiqueta.hide()
    return etiqueta


def construir[M: BaseModel](
    modelo: type[M], valores: Mapping[str, object], etiquetas: Mapping[str, str]
) -> M | str:
    """Devuelve el DTO, o los mensajes de error en castellano, uno por renglón."""
    try:
        return modelo.model_validate(dict(valores))
    except ValidationError as error:
        return "\n".join(traducir_validacion(error, etiquetas))


def leer_nuevo_usuario(username: str, nombre: str, claves: CamposClaveNueva) -> NuevoUsuario | str:
    """Devuelve el DTO, o el mensaje de error en castellano si algo no valida."""
    if not claves.coinciden():
        return MENSAJE_NO_COINCIDEN
    valores = {"username": username, "nombre": nombre, "clave": claves.clave()}
    return construir(NuevoUsuario, valores, ETIQUETAS_NUEVO_USUARIO)
