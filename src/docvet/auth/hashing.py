"""Hash de contraseñas con Argon2id."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()


def hashear_clave(clave: str) -> str:
    return _hasher.hash(clave)


def verificar_clave(hash_: str, clave: str) -> bool:
    try:
        return _hasher.verify(hash_, clave)
    except (VerificationError, InvalidHashError):
        return False


_HASH_SEÑUELO = _hasher.hash("clave-señuelo-que-nunca-coincide")


def verificar_contra_señuelo(clave: str) -> None:
    """Gasta el mismo tiempo que una verificación real cuando no hay contra qué
    comparar (usuario inexistente), para no revelar si existe por el tiempo."""
    verificar_clave(_HASH_SEÑUELO, clave)


def necesita_rehash(hash_: str) -> bool:
    """Indica si el hash se generó con parámetros más débiles que los actuales."""
    return _hasher.check_needs_rehash(hash_)
