import pytest

from tests.soporte import validar_url_de_test


def test_acepta_una_base_que_termina_en_test() -> None:
    url = "postgresql+psycopg://u:p@localhost:5432/docvet_test"

    assert validar_url_de_test(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@localhost:5432/docvet",
        "postgresql+psycopg://u:p@localhost:5432/test_docvet",
        "postgresql+psycopg://u:p@localhost:5432",
    ],
)
def test_rechaza_bases_que_no_son_de_test(url: str) -> None:
    with pytest.raises(ValueError, match="_test"):
        validar_url_de_test(url)
