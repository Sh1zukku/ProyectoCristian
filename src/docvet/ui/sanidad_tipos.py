"""Los tres tipos de registro sanitario: qué campos tienen y con qué servicio se guardan."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from docvet.services import sanidad
from docvet.services.esquemas import DatosAntirrabica, DatosDesparasitacion, DatosVacuna
from docvet.services.recordatorios import TipoRegistro

type ClaseCampo = Literal["texto", "fecha", "fecha_opcional", "tipo"]


@dataclass(frozen=True)
class Campo:
    nombre: str
    etiqueta: str
    clase: ClaseCampo = "texto"


@dataclass(frozen=True)
class TipoSanitario:
    titulo: str
    nombre: str  # para los mensajes: «la vacuna»
    registro: TipoRegistro  # para sus recordatorios
    modelo: type[BaseModel]
    campos: tuple[Campo, ...]  # en el orden del formulario y de las columnas
    registrar: Callable[..., Any]
    editar: Callable[..., Any]
    anular: Callable[..., Any]
    obtener: Callable[..., Any]
    listar: Callable[..., list[Any]]

    @property
    def etiquetas(self) -> dict[str, str]:
        return {campo.nombre: campo.etiqueta for campo in self.campos}

    @property
    def campo_fecha(self) -> str:
        """El campo con la fecha de aplicación."""
        return next(campo.nombre for campo in self.campos if campo.clase == "fecha")


VACUNAS = TipoSanitario(
    titulo="Vacunas",
    nombre="la vacuna",
    registro=TipoRegistro.VACUNA,
    modelo=DatosVacuna,
    campos=(
        Campo("fecha_aplicacion", "Fecha", "fecha"),
        Campo("nombre_comercial", "Nombre comercial"),
        Campo("laboratorio", "Laboratorio"),
        Campo("numero_lote", "Lote"),
        Campo("fecha_proxima_dosis", "Próxima dosis", "fecha_opcional"),
    ),
    registrar=sanidad.registrar_vacuna,
    editar=sanidad.editar_vacuna,
    anular=sanidad.anular_vacuna,
    obtener=sanidad.obtener_vacuna,
    listar=sanidad.listar_vacunas,
)

ANTIRRABICAS = TipoSanitario(
    titulo="Antirrábica",
    nombre="la antirrábica",
    registro=TipoRegistro.ANTIRRABICA,
    modelo=DatosAntirrabica,
    campos=(
        Campo("fecha_administracion", "Fecha", "fecha"),
        Campo("marca_comercial", "Marca comercial"),
        Campo("principio_activo", "Principio activo"),
        Campo("dosis", "Dosis"),
        Campo("fecha_proximo_refuerzo", "Próximo refuerzo", "fecha_opcional"),
    ),
    registrar=sanidad.registrar_antirrabica,
    editar=sanidad.editar_antirrabica,
    anular=sanidad.anular_antirrabica,
    obtener=sanidad.obtener_antirrabica,
    listar=sanidad.listar_antirrabicas,
)

DESPARASITACIONES = TipoSanitario(
    titulo="Desparasitaciones",
    nombre="la desparasitación",
    registro=TipoRegistro.DESPARASITACION,
    modelo=DatosDesparasitacion,
    campos=(
        Campo("fecha_administracion", "Fecha", "fecha"),
        Campo("tipo", "Tipo", "tipo"),
        Campo("marca_comercial", "Marca comercial"),
        Campo("principio_activo", "Principio activo"),
        Campo("dosis", "Dosis"),
        Campo("fecha_proximo_tratamiento", "Próximo tratamiento", "fecha_opcional"),
    ),
    registrar=sanidad.registrar_desparasitacion,
    editar=sanidad.editar_desparasitacion,
    anular=sanidad.anular_desparasitacion,
    obtener=sanidad.obtener_desparasitacion,
    listar=sanidad.listar_desparasitaciones,
)

TIPOS_SANITARIOS = (VACUNAS, ANTIRRABICAS, DESPARASITACIONES)
