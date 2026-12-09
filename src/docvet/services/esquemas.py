"""DTOs de entrada validados con pydantic."""

from typing import Annotated, Any

from pydantic import (
    BaseModel,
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
