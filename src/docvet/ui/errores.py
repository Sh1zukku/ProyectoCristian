"""Traducción de errores a mensajes en castellano para mostrar en la interfaz.

Los errores de negocio (``DocVetError``) ya traen su mensaje en castellano. Los
de pydantic se traducen por tipo de error; los mensajes propios de los
validadores (``ValueError``) ya están en castellano y solo se les quita el
prefijo que agrega pydantic. Cualquier otro error se registra y se muestra con
un mensaje genérico, nunca con la traza.
"""

import logging
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from docvet.errores import DocVetError

MENSAJE_INESPERADO = "Ocurrió un error inesperado. Si se repite, avisá al propietario."

_CAMPO_SIN_NOMBRE = "La contraseña"
_PREFIJO_VALUE_ERROR = "Value error, "

logger = logging.getLogger("docvet")


def traducir_validacion(
    error: ValidationError, etiquetas: Mapping[str, str] | None = None
) -> list[str]:
    """Un mensaje en castellano por cada error de validación."""
    etiquetas = etiquetas or {}
    return [_traducir(detalle, etiquetas) for detalle in error.errors()]


def mensaje_de_error(error: Exception, etiquetas: Mapping[str, str] | None = None) -> str:
    if isinstance(error, DocVetError):
        return str(error)
    if isinstance(error, ValidationError):
        return "\n".join(traducir_validacion(error, etiquetas))
    logger.exception("Error inesperado", exc_info=error)
    return MENSAJE_INESPERADO


def _traducir(detalle: Mapping[str, Any], etiquetas: Mapping[str, str]) -> str:
    tipo: str = detalle["type"]
    if tipo == "value_error":
        mensaje = str(detalle["msg"]).removeprefix(_PREFIJO_VALUE_ERROR)
        # El mensaje no dice en cuál de las partes está (por ejemplo, en qué sistema).
        parte = etiquetas.get(_clave_de_parte(detalle))
        return mensaje if parte is None else f"{parte}: {mensaje}"

    campo = _campo(detalle, etiquetas)
    ctx = detalle.get("ctx") or {}
    if tipo == "missing":
        return f"{campo}: es obligatorio."
    # too_short / too_long: los da SecretStr (las contraseñas).
    if tipo in {"string_too_short", "too_short"}:
        minimo = ctx.get("min_length", 1)
        if minimo <= 1:
            return f"{campo}: es obligatorio."
        return f"{campo}: tiene que tener al menos {minimo} caracteres."
    if tipo in {"string_too_long", "too_long"}:
        return f"{campo}: tiene como máximo {ctx.get('max_length')} caracteres."
    if tipo == "decimal_max_places":
        return f"{campo}: tiene como máximo {ctx.get('decimal_places')} decimales."
    if tipo == "string_pattern_mismatch":
        return f"{campo}: no tiene un formato válido."
    if tipo.startswith(("greater_than", "less_than")):
        return f"{campo}: está fuera del rango permitido."
    if tipo in {"int_parsing", "decimal_parsing", "float_parsing", "finite_number"}:
        return f"{campo}: tiene que ser un número."
    if tipo.startswith("date_"):
        return f"{campo}: no es una fecha válida."
    return f"{campo}: el valor no es válido."


def _campo(detalle: Mapping[str, Any], etiquetas: Mapping[str, str]) -> str:
    loc = detalle.get("loc") or ()
    if not loc:
        return _CAMPO_SIN_NOMBRE
    nombre = str(loc[0])
    return etiquetas.get(_clave_de_parte(detalle)) or etiquetas.get(nombre, nombre)


def _clave_de_parte(detalle: Mapping[str, Any]) -> str:
    """``"sistemas.ojos"`` para un error adentro de un campo compuesto; si no, vacío."""
    loc = detalle.get("loc") or ()
    return ".".join(str(parte) for parte in loc[:2]) if len(loc) >= 2 else ""
