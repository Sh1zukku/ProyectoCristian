"""Utilidades compartidas por los tests."""

from sqlalchemy.engine import make_url


def validar_url_de_test(url: str) -> str:
    """Devuelve la URL si apunta a una base de test; si no, lanza ValueError.

    Los tests borran y recrean el esquema, así que nunca deben correr contra
    la base de desarrollo o de producción.
    """
    nombre = make_url(url).database or ""
    if not nombre.endswith("_test"):
        raise ValueError(
            f"La base de test debe terminar en '_test' (se recibió {nombre!r}). "
            "Revisá DOCVET_TEST_DATABASE_URL."
        )
    return url
