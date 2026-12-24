"""DTOs de entrada validados con pydantic."""

import re
from datetime import date
from decimal import Decimal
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

from docvet.models.clinica import EstadoSistema, SistemaCorporal
from docvet.models.estudios import TipoEstudio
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
    recordatorios_por_correo: bool = False
    recordatorios_por_whatsapp: bool = False
    telefono_internacional: bool = False
    telefono_alternativo_internacional: bool = False

    @model_validator(mode="after")
    def _telefonos_coherentes_con_su_marca(self) -> Self:
        pares = (
            (self.telefono, self.telefono_internacional),
            (self.telefono_alternativo, self.telefono_alternativo_internacional),
        )
        for texto, internacional in pares:
            if not texto:
                continue
            texto = texto.strip()
            if internacional and not texto.startswith("+"):
                raise ValueError("Un número internacional se escribe con + y el código del país")
            if not internacional and texto.startswith("+"):
                digitos = re.sub(r"\D", "", texto)
                if not digitos.startswith("54"):
                    raise ValueError('Si el número es de otro país, marcá "Número internacional"')
        return self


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
    enviar_recordatorio: bool = True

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
    enviar_recordatorio: bool = True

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
    enviar_recordatorio: bool = True

    @model_validator(mode="after")
    def _validar_fechas(self) -> Self:
        _validar_fechas_sanitarias(self.fecha_administracion, self.fecha_proximo_tratamiento)
        return self


# --- Historia clínica ---

_LARGO_TEXTO_CLINICO = 10_000

TextoLargo = _texto_opcional_hasta(_LARGO_TEXTO_CLINICO)
TextoLargoObligatorio = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=_LARGO_TEXTO_CLINICO)
]

# Rangos amplios: frenan errores de tipeo sin rechazar casos clínicos extremos.
PesoKg = Annotated[Decimal, Field(gt=0, le=1500, decimal_places=3)]
TemperaturaC = Annotated[Decimal, Field(ge=25, le=45, decimal_places=1)]
FrecuenciaCardiaca = Annotated[int, Field(ge=1, le=400)]
FrecuenciaRespiratoria = Annotated[int, Field(ge=1, le=200)]
TllcSeg = Annotated[Decimal, Field(ge=0, le=10, decimal_places=1)]


class DatosSistema(BaseModel):
    """Estado de un sistema en el examen. Un sistema anormal exige hallazgos."""

    model_config = ConfigDict(frozen=True)

    estado: EstadoSistema
    hallazgos: TextoLargo = None

    @model_validator(mode="after")
    def _validar_hallazgos(self) -> Self:
        if self.estado == EstadoSistema.ANORMAL and self.hallazgos is None:
            raise ValueError("Indicá los hallazgos del sistema anormal.")
        return self


_NO_EVALUADO = DatosSistema(estado=EstadoSistema.NO_EVALUADO)


class DatosConsulta(BaseModel):
    """Datos de una consulta, para el alta y para la edición (reemplaza todos,
    también los sistemas: los que no se indican quedan como no evaluados)."""

    model_config = ConfigDict(frozen=True)

    fecha_consulta: date
    veterinario_id: int

    # Anamnesis
    motivo_consulta: TextoLargoObligatorio
    historia: TextoLargo = None
    relato_propietario: TextoLargo = None

    # Examen físico
    peso_kg: PesoKg | None = None
    temperatura_c: TemperaturaC | None = None
    frecuencia_cardiaca: FrecuenciaCardiaca | None = None
    frecuencia_respiratoria: FrecuenciaRespiratoria | None = None
    tllc_seg: TllcSeg | None = None
    mucosas: Texto120 = None

    # Evaluación
    diagnosticos_diferenciales: TextoLargo = None
    diagnostico_provisorio: TextoLargo = None
    diagnostico_final: TextoLargo = None

    # Plan
    plan_diagnostico: TextoLargo = None
    plan_terapeutico: TextoLargo = None
    pronostico: TextoLargo = None
    indicaciones_propietario: TextoLargo = None
    fecha_control: date | None = None
    enviar_recordatorio: bool = True

    sistemas: dict[SistemaCorporal, DatosSistema] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validar_fechas(self) -> Self:
        if self.fecha_consulta > date.today():
            raise ValueError("La fecha de la consulta no puede ser posterior a hoy.")
        if self.fecha_control is not None and self.fecha_control <= self.fecha_consulta:
            raise ValueError("La fecha de control tiene que ser posterior a la de la consulta.")
        return self

    def sistemas_completos(self) -> dict[SistemaCorporal, DatosSistema]:
        """Los 12 sistemas, en orden; los no indicados, como no evaluados."""
        return {sistema: self.sistemas.get(sistema, _NO_EVALUADO) for sistema in SistemaCorporal}


class DatosEstudio(BaseModel):
    """Datos de un estudio, para el alta y para la edición (reemplaza todos)."""

    model_config = ConfigDict(frozen=True)

    tipo: TipoEstudio
    fecha: date
    descripcion: TextoLargoObligatorio
    interpretacion: TextoLargo = None
    consulta_id: int | None = None

    @model_validator(mode="after")
    def _validar_fecha(self) -> Self:
        if self.fecha > date.today():
            raise ValueError("La fecha del estudio no puede ser posterior a hoy.")
        return self


class DatosRecordatorios(BaseModel):
    """Configuración de los recordatorios por correo (reemplaza todos los datos)."""

    model_config = ConfigDict(frozen=True)

    activo: bool
    url: TextoOpcional = None
    nombre_veterinaria: Texto120Obligatorio
    telefono: Texto120 = None
    # A las 20 el script da por fallidos los del día.
    hora_envio: Annotated[int, Field(ge=0, le=19)] = 7


# Valida un correo suelto (el de la prueba de los recordatorios).
validar_correo = TypeAdapter(Correo).validate_python
