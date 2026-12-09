"""Clave de recuperación del propietario.

Se muestra una sola vez para anotarla en papel; en la BD solo queda su hash.
Formato: 5 grupos de 4 caracteres (unos 99 bits de azar), sin caracteres que
se confunden al copiarlos a mano (0/O, 1/I/L).
"""

import secrets

ALFABETO_RECUPERACION = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
_GRUPOS = 5
_LARGO_GRUPO = 4


def generar_clave_recuperacion() -> str:
    grupos = (
        "".join(secrets.choice(ALFABETO_RECUPERACION) for _ in range(_LARGO_GRUPO))
        for _ in range(_GRUPOS)
    )
    return "-".join(grupos)


def normalizar_clave_recuperacion(clave: str) -> str:
    """Quita guiones y espacios y pasa a mayúsculas, como la tipee el usuario."""
    return "".join(caracter for caracter in clave.upper() if caracter.isalnum())
