from datetime import date

from docvet.models.paciente import Paciente
from docvet.services.edad import Edad, calcular_edad, restar_meses


def _paciente(**datos: object) -> Paciente:
    return Paciente(nombre="Tom", especie="Felino", **datos)


def test_edad_desde_fecha_de_nacimiento() -> None:
    paciente = _paciente(fecha_nacimiento=date(2020, 3, 15))

    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(6, 8)


def test_edad_el_dia_del_cumpleanios() -> None:
    paciente = _paciente(fecha_nacimiento=date(2020, 12, 9))

    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(6, 0)


def test_edad_la_vispera_del_cumpleanios() -> None:
    paciente = _paciente(fecha_nacimiento=date(2020, 12, 10))

    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(5, 11)


def test_edad_declarada_avanza_con_el_tiempo() -> None:
    paciente = _paciente(
        edad_declarada_anios=2, edad_declarada_meses=3, edad_declarada_fecha=date(2025, 6, 1)
    )

    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(3, 9)


def test_edad_declarada_sin_meses() -> None:
    paciente = _paciente(edad_declarada_anios=4, edad_declarada_fecha=date(2026, 1, 1))

    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(4, 11)


def test_edad_declarada_el_29_de_febrero() -> None:
    paciente = _paciente(edad_declarada_anios=1, edad_declarada_fecha=date(2024, 2, 29))

    assert calcular_edad(paciente, date(2025, 2, 28)) == Edad(2, 0)


def test_sin_datos_de_edad_devuelve_none() -> None:
    assert calcular_edad(_paciente(), date(2026, 12, 9)) is None


def test_fecha_de_nacimiento_posterior_a_hoy_da_edad_cero() -> None:
    paciente = _paciente(fecha_nacimiento=date(2027, 1, 1))

    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(0, 0)


def test_restar_meses_ajusta_fin_de_mes() -> None:
    assert restar_meses(date(2026, 3, 31), 1) == date(2026, 2, 28)


def test_restar_meses_cruza_anios() -> None:
    assert restar_meses(date(2026, 2, 15), 14) == date(2024, 12, 15)


def test_la_edad_de_un_fallecido_se_detiene_en_la_fecha_de_fallecimiento() -> None:
    paciente = _paciente(
        fecha_nacimiento=date(2010, 5, 1),
        fallecido=True,
        fecha_fallecimiento=date(2020, 8, 15),
    )

    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(10, 3)


def test_la_edad_declarada_de_un_fallecido_tambien_se_detiene() -> None:
    paciente = _paciente(
        edad_declarada_anios=3,
        edad_declarada_fecha=date(2020, 1, 1),
        fallecido=True,
        fecha_fallecimiento=date(2021, 1, 1),
    )

    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(4, 0)
