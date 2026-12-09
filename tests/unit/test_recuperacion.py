import re

from docvet.auth.recuperacion import (
    ALFABETO_RECUPERACION,
    generar_clave_recuperacion,
    normalizar_clave_recuperacion,
)


def test_la_clave_tiene_cinco_grupos_de_cuatro_caracteres() -> None:
    clave = generar_clave_recuperacion()

    assert re.fullmatch(r"[A-Z0-9]{4}(-[A-Z0-9]{4}){4}", clave)


def test_la_clave_no_usa_caracteres_que_se_confunden_al_copiarla_a_mano() -> None:
    caracteres = set("".join(generar_clave_recuperacion() for _ in range(200)).replace("-", ""))

    assert caracteres <= set(ALFABETO_RECUPERACION)
    assert not caracteres & set("01OIL")


def test_cada_clave_es_distinta() -> None:
    claves = {generar_clave_recuperacion() for _ in range(100)}

    assert len(claves) == 100


def test_normalizar_ignora_guiones_espacios_y_minusculas() -> None:
    assert normalizar_clave_recuperacion(" abcd-efgh ijkm-npqr-stuv ") == "ABCDEFGHIJKMNPQRSTUV"


def test_una_clave_generada_y_su_version_tipeada_normalizan_igual() -> None:
    clave = generar_clave_recuperacion()
    tipeada = clave.lower().replace("-", " ")

    assert normalizar_clave_recuperacion(tipeada) == normalizar_clave_recuperacion(clave)
