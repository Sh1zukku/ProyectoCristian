from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from docvet.errores import AdjuntoCorrupto, DocVetError, EstudioModificado
from docvet.models.estudios import TipoEstudio
from docvet.services.esquemas import DatosEstudio

FECHA = date(2026, 12, 5)


def _datos(**cambios: object) -> DatosEstudio:
    minimos = {"tipo": TipoEstudio.LABORATORIO, "fecha": FECHA, "descripcion": "Hemograma"}
    return DatosEstudio(**{**minimos, **cambios})


def test_datos_estudio_recorta_textos_y_vacia_interpretacion() -> None:
    datos = _datos(descripcion="  Hemograma ", interpretacion="   ")

    assert datos.descripcion == "Hemograma"
    assert datos.interpretacion is None
    assert datos.consulta_id is None


@pytest.mark.parametrize("descripcion", ["", "   "])
def test_datos_estudio_descripcion_vacia_falla(descripcion: str) -> None:
    with pytest.raises(ValidationError):
        _datos(descripcion=descripcion)


def test_datos_estudio_fecha_futura_falla() -> None:
    with pytest.raises(ValidationError, match="posterior a hoy"):
        _datos(fecha=date.today() + timedelta(days=1))


def test_datos_estudio_texto_de_10001_caracteres_falla() -> None:
    with pytest.raises(ValidationError):
        _datos(interpretacion="x" * 10_001)


def test_datos_estudio_es_inmutable() -> None:
    with pytest.raises(ValidationError):
        _datos().descripcion = "otra"  # type: ignore[misc]


def test_errores_nuevos_son_errores_de_negocio() -> None:
    assert issubclass(EstudioModificado, DocVetError)
    assert issubclass(AdjuntoCorrupto, DocVetError)
