"""DTOs de entrada validados con pydantic."""

import re
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    TypeAdapter,
    field_validator,
)

Username = Annotated[str, Field(pattern=r"^[a-z0-9._-]{3,50}$")]
Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Clave = Annotated[SecretStr, Field(min_length=8, max_length=128)]


def _texto_opcional(valor: Any) -> Any:
    """Recorta los textos; uno vacío o de solo espacios se guarda como None."""
    if isinstance(valor, str):
        valor = valor.strip()
        return valor or None
    return valor


TextoOpcional = Annotated[str | None, BeforeValidator(_texto_opcional)]


def _texto_opcional_hasta(largo: int) -> Any:
    """Texto opcional con largo máximo (el límite se aplica solo si hay texto)."""
    return Annotated[
        Annotated[str, StringConstraints(max_length=largo)] | None,
        BeforeValidator(_texto_opcional),
    ]


def _solo_digitos(valor: str | None) -> str | None:
    if valor is None:
        return None
    digitos = re.sub(r"\D", "", valor)
    if len(digitos) > 11:
        raise ValueError("El DNI/CUIT tiene como máximo 11 dígitos.")
    return digitos or None


def _correo_valido(valor: str | None) -> str | None:
    if valor is not None and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", valor):
        raise ValueError("El correo no tiene un formato válido.")
    return valor


DniCuit = Annotated[TextoOpcional, AfterValidator(_solo_digitos)]
Correo = Annotated[_texto_opcional_hasta(254), AfterValidator(_correo_valido)]
Texto120 = _texto_opcional_hasta(120)
CodigoPostal = _texto_opcional_hasta(10)

# Valida una contraseña suelta (reseteo, cambio, recuperación).
validar_clave = TypeAdapter(Clave).validate_python


class NuevoUsuario(BaseModel):
    model_config = ConfigDict(frozen=True)

    username: Username
    nombre: Nombre
    clave: Clave

    @field_validator("username", mode="before")
    @classmethod
    def _normalizar_username(cls, valor: Any) -> Any:
        return normalizar_username(valor) if isinstance(valor, str) else valor


def normalizar_username(username: str) -> str:
    return username.strip().lower()


class DatosCliente(BaseModel):
    """Datos de un cliente, para el alta y para la edición (reemplaza todos)."""

    model_config = ConfigDict(frozen=True)

    nombre: Nombre
    apellido: Nombre
    dni_cuit: DniCuit = None
    observaciones: TextoOpcional = None
    calle: Texto120 = None
    numero: Texto120 = None
    localidad: Texto120 = None
    provincia: Texto120 = None
    cp: CodigoPostal = None
    telefono: Texto120 = None
    telefono_alternativo: Texto120 = None
    correo: Correo = None
