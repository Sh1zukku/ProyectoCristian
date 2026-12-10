from datetime import date, timedelta

import pytest
from pydantic import BaseModel, ValidationError

from docvet.models.sanidad import TipoDesparasitacion
from docvet.services.esquemas import DatosAntirrabica, DatosDesparasitacion, DatosVacuna

HOY = date.today()


def _vacuna(**cambios: object) -> DatosVacuna:
    return DatosVacuna(**{"nombre_comercial": "Nobivac", "fecha_aplicacion": HOY, **cambios})


def _antirrabica(**cambios: object) -> DatosAntirrabica:
    datos = {
        "marca_comercial": "Rabisin",
        "principio_activo": "Virus inactivado",
        "fecha_administracion": HOY,
        "dosis": "1 ml",
    }
    return DatosAntirrabica(**{**datos, **cambios})


def _desparasitacion(**cambios: object) -> DatosDesparasitacion:
    datos = {
        "tipo": TipoDesparasitacion.INTERNA,
        "marca_comercial": "Total Full",
        "principio_activo": "Praziquantel",
        "fecha_administracion": HOY,
        "dosis": "1 comprimido",
    }
    return DatosDesparasitacion(**{**datos, **cambios})


# (fábrica, campo de aplicación, campo de la próxima fecha)
TIPOS = [
    pytest.param(_vacuna, "fecha_aplicacion", "fecha_proxima_dosis", id="vacuna"),
    pytest.param(_antirrabica, "fecha_administracion", "fecha_proximo_refuerzo", id="antirrabica"),
    pytest.param(
        _desparasitacion,
        "fecha_administracion",
        "fecha_proximo_tratamiento",
        id="desparasitacion",
    ),
]


def test_vacuna_minima_es_valida() -> None:
    datos = _vacuna()

    assert (datos.laboratorio, datos.numero_lote, datos.fecha_proxima_dosis) == (None, None, None)


def test_textos_se_recortan_y_vacios_opcionales_son_none() -> None:
    datos = _vacuna(nombre_comercial="  Nobivac  ", laboratorio="   ")

    assert datos.nombre_comercial == "Nobivac"
    assert datos.laboratorio is None


@pytest.mark.parametrize(
    ("fabrica", "campo"),
    [
        (_vacuna, "nombre_comercial"),
        (_antirrabica, "marca_comercial"),
        (_antirrabica, "principio_activo"),
        (_antirrabica, "dosis"),
        (_desparasitacion, "marca_comercial"),
        (_desparasitacion, "principio_activo"),
        (_desparasitacion, "dosis"),
    ],
)
def test_texto_obligatorio_vacio_es_invalido(fabrica, campo: str) -> None:
    with pytest.raises(ValidationError):
        fabrica(**{campo: "  "})


@pytest.mark.parametrize(("fabrica", "aplicacion", "proxima"), TIPOS)
def test_fecha_de_aplicacion_futura_es_invalida(fabrica, aplicacion: str, proxima: str) -> None:
    with pytest.raises(ValidationError, match="posterior a hoy"):
        fabrica(**{aplicacion: HOY + timedelta(days=1)})


@pytest.mark.parametrize("dias", [0, -1], ids=["igual", "anterior"])
@pytest.mark.parametrize(("fabrica", "aplicacion", "proxima"), TIPOS)
def test_proxima_fecha_no_posterior_es_invalida(
    fabrica, aplicacion: str, proxima: str, dias: int
) -> None:
    with pytest.raises(ValidationError, match="posterior a la de aplicación"):
        fabrica(**{proxima: HOY + timedelta(days=dias)})


@pytest.mark.parametrize(("fabrica", "aplicacion", "proxima"), TIPOS)
def test_proxima_fecha_puede_ser_futura(fabrica, aplicacion: str, proxima: str) -> None:
    datos: BaseModel = fabrica(**{proxima: HOY + timedelta(days=365)})

    assert getattr(datos, proxima) == HOY + timedelta(days=365)


def test_tipo_de_desparasitacion_invalido() -> None:
    with pytest.raises(ValidationError):
        _desparasitacion(tipo="otro")
