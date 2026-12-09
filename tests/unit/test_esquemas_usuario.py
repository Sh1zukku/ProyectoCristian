import pytest
from pydantic import ValidationError

from docvet.services.esquemas import NuevoUsuario


def test_normaliza_el_username_a_minusculas_sin_espacios() -> None:
    datos = NuevoUsuario(username="  Ana.Perez ", nombre=" Ana Pérez ", clave="clave-segura")

    assert datos.username == "ana.perez"
    assert datos.nombre == "Ana Pérez"


@pytest.mark.parametrize("username", ["ab", "con espacio", "ñandú", "a" * 51, "ana@vet"])
def test_rechaza_usernames_invalidos(username: str) -> None:
    with pytest.raises(ValidationError, match="username"):
        NuevoUsuario(username=username, nombre="Ana", clave="clave-segura")


def test_rechaza_nombre_vacio() -> None:
    with pytest.raises(ValidationError, match="nombre"):
        NuevoUsuario(username="ana", nombre="   ", clave="clave-segura")


def test_la_clave_debe_tener_al_menos_8_caracteres() -> None:
    with pytest.raises(ValidationError, match="clave"):
        NuevoUsuario(username="ana", nombre="Ana", clave="corta")


def test_la_clave_no_se_muestra_en_la_representacion() -> None:
    datos = NuevoUsuario(username="ana", nombre="Ana", clave="clave-segura")

    assert "clave-segura" not in repr(datos)
    assert "clave-segura" not in str(datos)
