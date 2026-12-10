"""DTOs de entrada validados con pydantic."""

import re
from datetime import date
from typing import Annotated, Any, Self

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
    model_validator,
)

from docvet.models.paciente import Sexo
from docvet.models.sanidad import TipoDesparasitacion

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


class DatosPaciente(BaseModel):
    """Datos de un paciente, para el alta y para la edición (reemplaza todos).

    La edad se indica con la fecha de nacimiento o con la edad declarada
    (años, meses opcionales y la fecha en que se declaró), nunca con ambas.
    """

    model_config = ConfigDict(frozen=True)

    nombre: Nombre
    # Texto libre que carga el veterinario.
    especie: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    raza: Texto120 = None
    color: Texto120 = None
    sexo: Sexo = Sexo.DESCONOCIDO
    castrado: bool | None = None
    fecha_nacimiento: date | None = None
    edad_declarada_anios: Annotated[int, Field(ge=0, le=40)] | None = None
    edad_declarada_meses: Annotated[int, Field(ge=0, le=11)] | None = None
    edad_declarada_fecha: date | None = None

    @model_validator(mode="after")
    def _validar_edad(self) -> Self:
        declarada = (
            self.edad_declarada_anios,
            self.edad_declarada_meses,
            self.edad_declarada_fecha,
        )
        hay_declarada = any(valor is not None for valor in declarada)
        if self.fecha_nacimiento is not None and hay_declarada:
            raise ValueError("Indicá la fecha de nacimiento o la edad declarada, no ambas.")
        if hay_declarada and (
            self.edad_declarada_anios is None or self.edad_declarada_fecha is None
        ):
            raise ValueError("La edad declarada necesita los años y la fecha en que se declaró.")
        hoy = date.today()
        for fecha in (self.fecha_nacimiento, self.edad_declarada_fecha):
            if fecha is not None and fecha > hoy:
                raise ValueError("Las fechas no pueden ser posteriores a hoy.")
        return self


Texto120Obligatorio = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Dosis = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


def _validar_fechas_sanitarias(aplicacion: date, proxima: date | None) -> None:
    if aplicacion > date.today():
        raise ValueError("La fecha de aplicación no puede ser posterior a hoy.")
    if proxima is not None and proxima <= aplicacion:
        raise ValueError("La próxima fecha tiene que ser posterior a la de aplicación.")


class DatosVacuna(BaseModel):
    """Datos de una vacuna, para el alta y para la edición (reemplaza todos)."""

    model_config = ConfigDict(frozen=True)

    nombre_comercial: Texto120Obligatorio
    laboratorio: Texto120 = None
    numero_lote: Texto120 = None
    fecha_aplicacion: date
    fecha_proxima_dosis: date | None = None

    @model_validator(mode="after")
    def _validar_fechas(self) -> Self:
        _validar_fechas_sanitarias(self.fecha_aplicacion, self.fecha_proxima_dosis)
        return self


class DatosAntirrabica(BaseModel):
    """Datos de una antirrábica, para el alta y para la edición (reemplaza todos)."""

    model_config = ConfigDict(frozen=True)

    marca_comercial: Texto120Obligatorio
    principio_activo: Texto120Obligatorio
    fecha_administracion: date
    dosis: Dosis
    fecha_proximo_refuerzo: date | None = None

    @model_validator(mode="after")
    def _validar_fechas(self) -> Self:
        _validar_fechas_sanitarias(self.fecha_administracion, self.fecha_proximo_refuerzo)
        return self


class DatosDesparasitacion(BaseModel):
    """Datos de una desparasitación, para el alta y para la edición (reemplaza todos)."""

    model_config = ConfigDict(frozen=True)

    tipo: TipoDesparasitacion
    marca_comercial: Texto120Obligatorio
    principio_activo: Texto120Obligatorio
    fecha_administracion: date
    dosis: Dosis
    fecha_proximo_tratamiento: date | None = None

    @model_validator(mode="after")
    def _validar_fechas(self) -> Self:
        _validar_fechas_sanitarias(self.fecha_administracion, self.fecha_proximo_tratamiento)
        return self
