from docvet.auth.hashing import hashear_clave, necesita_rehash, verificar_clave


def test_el_hash_no_contiene_la_clave_en_texto_plano() -> None:
    hash_ = hashear_clave("clave-secreta-123")

    assert "clave-secreta-123" not in hash_
    assert hash_.startswith("$argon2id$")


def test_la_clave_correcta_se_verifica() -> None:
    hash_ = hashear_clave("clave-secreta-123")

    assert verificar_clave(hash_, "clave-secreta-123") is True


def test_una_clave_incorrecta_no_se_verifica() -> None:
    hash_ = hashear_clave("clave-secreta-123")

    assert verificar_clave(hash_, "otra-clave") is False


def test_un_hash_corrupto_no_verifica_y_no_lanza_excepcion() -> None:
    assert verificar_clave("no-es-un-hash", "cualquier-clave") is False


def test_la_misma_clave_genera_hashes_distintos() -> None:
    # Cada hash lleva su propia sal aleatoria.
    assert hashear_clave("clave-secreta-123") != hashear_clave("clave-secreta-123")


def test_un_hash_actual_no_necesita_rehash() -> None:
    assert necesita_rehash(hashear_clave("clave-secreta-123")) is False


def test_un_hash_con_parametros_viejos_necesita_rehash() -> None:
    from argon2 import PasswordHasher

    hash_viejo = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("clave")

    assert necesita_rehash(hash_viejo) is True
