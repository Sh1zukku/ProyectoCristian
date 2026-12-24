import pytest
from pydantic import ValidationError

from docvet.services.esquemas import DatosCliente


def _cliente(**cambios: object) -> DatosCliente:
    return DatosCliente(**{"nombre": "Ana", "apellido": "Ruiz", **cambios})


@pytest.mark.parametrize("campo", ["telefono", "telefono_alternativo"])
def test_numero_internacional_sin_mas_se_rechaza(campo: str) -> None:
    marca = f"{campo}_internacional"
    with pytest.raises(ValidationError) as error:
        _cliente(**{campo: "598 99 123 456", marca: True})
    assert "Un número internacional se escribe con + y el código del país" in str(error.value)


@pytest.mark.parametrize("campo", ["telefono", "telefono_alternativo"])
def test_mas_de_otro_pais_sin_marca_se_rechaza(campo: str) -> None:
    with pytest.raises(ValidationError) as error:
        _cliente(**{campo: "+598 99 123 456"})
    assert 'Si el número es de otro país, marcá "Número internacional"' in str(error.value)


def test_mas_54_sin_marca_se_acepta() -> None:
    assert _cliente(telefono="+54 9 351 123 4567").telefono == "+54 9 351 123 4567"


def test_marca_internacional_sin_telefono_se_acepta() -> None:
    assert _cliente(telefono=None, telefono_internacional=True).telefono_internacional is True


def test_internacional_con_mas_y_marca_se_acepta() -> None:
    assert _cliente(telefono="+598 99 123 456", telefono_internacional=True)
