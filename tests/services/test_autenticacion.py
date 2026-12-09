import re

import pytest
from argon2 import PasswordHasher
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.auth.hashing import necesita_rehash, verificar_clave
from docvet.auth.recuperacion import normalizar_clave_recuperacion
from docvet.errores import CredencialesInvalidas, PrimerArranqueYaRealizado
from docvet.models.usuario import Usuario
from docvet.services import autenticacion
from docvet.services.autenticacion import autenticar, crear_propietario_inicial, hay_usuarios
from docvet.services.esquemas import NuevoUsuario
from tests.services.conftest import DATOS_PROPIETARIO

# --- Primer arranque ---


def test_sin_usuarios_hay_que_hacer_el_primer_arranque(db_session: Session) -> None:
    assert hay_usuarios(db_session) is False


def test_el_primer_arranque_crea_el_propietario(db_session: Session) -> None:
    propietario = crear_propietario_inicial(db_session, DATOS_PROPIETARIO).propietario

    assert propietario.id is not None
    assert propietario.username == "dueno"
    assert propietario.es_propietario is True
    assert propietario.activo is True
    assert hay_usuarios(db_session) is True


def test_el_propietario_inicial_guarda_la_clave_hasheada(db_session: Session) -> None:
    propietario = crear_propietario_inicial(db_session, DATOS_PROPIETARIO).propietario

    assert propietario.password_hash != "clave-dueno"
    assert verificar_clave(propietario.password_hash, "clave-dueno")


def test_el_primer_arranque_entrega_una_clave_de_recuperacion(db_session: Session) -> None:
    creado = crear_propietario_inicial(db_session, DATOS_PROPIETARIO)

    assert re.fullmatch(r"[A-Z0-9]{4}(-[A-Z0-9]{4}){4}", creado.clave_recuperacion)
    # Solo se guarda el hash, como con la contraseña.
    hash_guardado = creado.propietario.clave_recuperacion_hash
    assert hash_guardado is not None
    assert creado.clave_recuperacion not in hash_guardado
    assert verificar_clave(hash_guardado, normalizar_clave_recuperacion(creado.clave_recuperacion))


def test_el_primer_arranque_no_se_puede_repetir(db_session: Session) -> None:
    crear_propietario_inicial(db_session, DATOS_PROPIETARIO)
    otro = NuevoUsuario(username="intruso", nombre="Intruso", clave="clave-intruso")

    with pytest.raises(PrimerArranqueYaRealizado):
        crear_propietario_inicial(db_session, otro)


def test_dos_primeros_arranques_simultaneos_crean_un_solo_propietario(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simula la carrera: ambas PCs vieron la base vacía antes de insertar.
    monkeypatch.setattr(autenticacion, "hay_usuarios", lambda _session: False)
    crear_propietario_inicial(db_session, DATOS_PROPIETARIO)
    otro = NuevoUsuario(username="otro", nombre="Otro", clave="clave-del-otro")

    with pytest.raises(PrimerArranqueYaRealizado):
        crear_propietario_inicial(db_session, otro)

    # La sesión sigue usable después del error.
    assert autenticar(db_session, "dueno", "clave-dueno").es_propietario


def test_en_la_carrera_un_username_repetido_no_se_informa_como_propietario_existente(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_session.add(Usuario(username="dueno", nombre="Otro", password_hash="h"))
    db_session.flush()
    monkeypatch.setattr(autenticacion, "hay_usuarios", lambda _session: False)

    with pytest.raises(IntegrityError):
        crear_propietario_inicial(db_session, DATOS_PROPIETARIO)


# --- Login (el fixture "propietario" está en conftest.py) ---


def test_login_correcto_devuelve_el_usuario(db_session: Session, propietario: Usuario) -> None:
    assert autenticar(db_session, "dueno", "clave-dueno") is propietario


def test_el_username_del_login_ignora_mayusculas_y_espacios(
    db_session: Session, propietario: Usuario
) -> None:
    assert autenticar(db_session, "  DUENO ", "clave-dueno") is propietario


def test_clave_incorrecta_rechaza_el_login(db_session: Session, propietario: Usuario) -> None:
    with pytest.raises(CredencialesInvalidas):
        autenticar(db_session, "dueno", "clave-equivocada")


def test_usuario_inexistente_da_el_mismo_error_que_clave_incorrecta(
    db_session: Session, propietario: Usuario
) -> None:
    # No revelar qué usernames existen.
    with pytest.raises(CredencialesInvalidas) as inexistente:
        autenticar(db_session, "nadie", "clave-dueno")
    with pytest.raises(CredencialesInvalidas) as clave_mala:
        autenticar(db_session, "dueno", "clave-equivocada")

    assert str(inexistente.value) == str(clave_mala.value)


def test_un_usuario_dado_de_baja_no_puede_entrar(db_session: Session, propietario: Usuario) -> None:
    propietario.activo = False
    db_session.flush()

    with pytest.raises(CredencialesInvalidas):
        autenticar(db_session, "dueno", "clave-dueno")


def test_el_login_actualiza_hashes_con_parametros_viejos(
    db_session: Session, propietario: Usuario
) -> None:
    propietario.password_hash = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(
        "clave-dueno"
    )
    db_session.flush()

    autenticar(db_session, "dueno", "clave-dueno")

    assert necesita_rehash(propietario.password_hash) is False
    assert verificar_clave(propietario.password_hash, "clave-dueno")
