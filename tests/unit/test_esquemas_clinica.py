from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from docvet.models.clinica import EstadoSistema, SistemaCorporal
from docvet.services.esquemas import DatosConsulta, DatosSistema

FECHA = date(2026, 12, 5)


def _datos(**cambios: object) -> DatosConsulta:
    minimos = {"fecha_consulta": FECHA, "veterinario_id": 1, "motivo_consulta": "Vómitos"}
    return DatosConsulta(**{**minimos, **cambios})


def test_consulta_minima_es_valida_y_completa_los_12_sistemas_como_no_evaluado() -> None:
    datos = _datos()

    sistemas = datos.sistemas_completos()

    assert list(sistemas) == list(SistemaCorporal)
    assert all(s == DatosSistema(estado=EstadoSistema.NO_EVALUADO) for s in sistemas.values())


@pytest.mark.parametrize("motivo", ["", "   "])
def test_motivo_vacio_o_solo_espacios_es_invalido(motivo: str) -> None:
    with pytest.raises(ValidationError):
        _datos(motivo_consulta=motivo)


def test_textos_se_recortan_y_los_opcionales_vacios_quedan_en_none() -> None:
    datos = _datos(motivo_consulta="  Vómitos ", historia="   ", mucosas="", pronostico=" Bueno ")

    assert datos.motivo_consulta == "Vómitos"
    assert (datos.historia, datos.mucosas) == (None, None)
    assert datos.pronostico == "Bueno"


@pytest.mark.parametrize("campo", ["motivo_consulta", "historia", "plan_terapeutico"])
def test_texto_de_mas_de_10000_caracteres_es_invalido(campo: str) -> None:
    _datos(**{campo: "x" * 10_000})

    with pytest.raises(ValidationError):
        _datos(**{campo: "x" * 10_001})


def test_mucosas_de_mas_de_120_caracteres_es_invalido() -> None:
    with pytest.raises(ValidationError):
        _datos(mucosas="x" * 121)


def test_fecha_consulta_futura_es_invalida() -> None:
    _datos(fecha_consulta=date.today())

    with pytest.raises(ValidationError):
        _datos(fecha_consulta=date.today() + timedelta(days=1))


@pytest.mark.parametrize("control", [FECHA, FECHA - timedelta(days=1)])
def test_fecha_control_igual_o_anterior_a_la_consulta_es_invalida(control: date) -> None:
    with pytest.raises(ValidationError):
        _datos(fecha_control=control)


def test_fecha_control_posterior_es_valida() -> None:
    assert _datos(fecha_control=FECHA + timedelta(days=7)).fecha_control == date(2026, 12, 12)


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("peso_kg", "0"),
        ("peso_kg", "1500.001"),
        ("peso_kg", "1.0005"),
        ("temperatura_c", "24.9"),
        ("temperatura_c", "45.1"),
        ("temperatura_c", "38.55"),
        ("frecuencia_cardiaca", 0),
        ("frecuencia_cardiaca", 401),
        ("frecuencia_respiratoria", 0),
        ("frecuencia_respiratoria", 201),
        ("tllc_seg", "-0.1"),
        ("tllc_seg", "10.1"),
        ("tllc_seg", "1.25"),
    ],
)
def test_mediciones_fuera_de_rango_son_invalidas(campo: str, valor: object) -> None:
    with pytest.raises(ValidationError):
        _datos(**{campo: valor})


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("peso_kg", "1500"),
        ("peso_kg", "0.001"),
        ("temperatura_c", "25"),
        ("temperatura_c", "45"),
        ("frecuencia_cardiaca", 400),
        ("frecuencia_respiratoria", 200),
        ("tllc_seg", "0"),
        ("tllc_seg", "10"),
    ],
)
def test_mediciones_en_el_borde_del_rango_son_validas(campo: str, valor: object) -> None:
    assert getattr(_datos(**{campo: valor}), campo) == (
        Decimal(valor) if isinstance(valor, str) else valor
    )


def test_sistema_anormal_sin_hallazgos_es_invalido() -> None:
    with pytest.raises(ValidationError, match="hallazgos"):
        DatosSistema(estado=EstadoSistema.ANORMAL, hallazgos="   ")


@pytest.mark.parametrize("estado", [EstadoSistema.NORMAL, EstadoSistema.NO_EVALUADO])
def test_sistema_normal_o_no_evaluado_admite_hallazgos(estado: EstadoSistema) -> None:
    assert DatosSistema(estado=estado, hallazgos=" Sarro leve ").hallazgos == "Sarro leve"


def test_sistemas_completos_respeta_los_indicados() -> None:
    otitis = DatosSistema(estado=EstadoSistema.ANORMAL, hallazgos="Otitis")
    datos = _datos(sistemas={SistemaCorporal.OIDOS: otitis})

    sistemas = datos.sistemas_completos()

    assert sistemas[SistemaCorporal.OIDOS] == otitis
    otros = [estado for sistema, estado in sistemas.items() if sistema != SistemaCorporal.OIDOS]
    assert len(otros) == 11
    assert {s.estado for s in otros} == {EstadoSistema.NO_EVALUADO}
