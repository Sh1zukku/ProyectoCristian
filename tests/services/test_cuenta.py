"""Cambio de contraseña propia y recuperación de acceso del propietario."""

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from docvet.errores import CredencialesInvalidas, PermisoDenegado
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import autenticar
from docvet.services.cuenta import (
    cambiar_clave_con_recuperacion,
    cambiar_clave_propia,
    recuperar_acceso_propietario,
    regenerar_clave_recuperacion,
)

FORMATO_CLAVE = r"[A-Z0-9]{4}(-[A-Z0-9]{4}){4}"


def puede_entrar(session: Session, username: str, clave: str) -> bool:
    try:
        autenticar(session, username, clave)
    except CredencialesInvalidas:
        return False
    return True


# --- Recuperar el acceso sin iniciar sesión (propietario olvidó su clave) ---


def test_con_la_clave_de_recuperacion_el_propietario_define_una_clave_nueva(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    recuperar_acceso_propietario(db_session, clave_recuperacion, "clave-nueva-123")

    assert puede_entrar(db_session, "dueno", "clave-nueva-123")
    assert not puede_entrar(db_session, "dueno", "clave-dueno")


def test_la_clave_de_recuperacion_se_acepta_tipeada_con_minusculas_y_espacios(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    tipeada = " " + clave_recuperacion.lower().replace("-", " ") + " "

    recuperar_acceso_propietario(db_session, tipeada, "clave-nueva-123")

    assert puede_entrar(db_session, "dueno", "clave-nueva-123")


def test_recuperar_el_acceso_entrega_una_clave_de_recuperacion_nueva(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    import re

    nueva = recuperar_acceso_propietario(db_session, clave_recuperacion, "clave-nueva-123")

    assert re.fullmatch(FORMATO_CLAVE, nueva)
    assert nueva != clave_recuperacion


def test_la_clave_de_recuperacion_sirve_una_sola_vez(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    nueva = recuperar_acceso_propietario(db_session, clave_recuperacion, "clave-nueva-123")

    with pytest.raises(CredencialesInvalidas):
        recuperar_acceso_propietario(db_session, clave_recuperacion, "clave-otra-456")
    recuperar_acceso_propietario(db_session, nueva, "clave-otra-456")

    assert puede_entrar(db_session, "dueno", "clave-otra-456")


def test_una_clave_de_recuperacion_incorrecta_no_cambia_nada(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(CredencialesInvalidas):
        recuperar_acceso_propietario(db_session, "AAAA-BBBB-CCCC-DDDD-EEEE", "clave-nueva-123")

    assert puede_entrar(db_session, "dueno", "clave-dueno")


def test_sin_propietario_no_hay_nada_que_recuperar(db_session: Session) -> None:
    with pytest.raises(CredencialesInvalidas):
        recuperar_acceso_propietario(db_session, "AAAA-BBBB-CCCC-DDDD-EEEE", "clave-nueva-123")


def test_la_clave_nueva_de_la_recuperacion_debe_cumplir_el_largo_minimo(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    with pytest.raises(ValidationError):
        recuperar_acceso_propietario(db_session, clave_recuperacion, "corta")

    # La clave de recuperación no se consumió.
    recuperar_acceso_propietario(db_session, clave_recuperacion, "clave-nueva-123")


def test_la_clave_de_recuperacion_no_sirve_para_iniciar_sesion(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    assert not puede_entrar(db_session, "dueno", clave_recuperacion)


# --- Con la sesión iniciada: cambiar la clave con la clave actual ---


def test_un_usuario_cambia_su_clave_indicando_la_actual(
    db_session: Session, empleado: Usuario
) -> None:
    cambiar_clave_propia(db_session, empleado, "clave-empleado", "clave-nueva-123")

    assert puede_entrar(db_session, "empleado", "clave-nueva-123")
    assert not puede_entrar(db_session, "empleado", "clave-empleado")
    assert empleado.updated_by == empleado.id


def test_el_propietario_cambia_su_clave_indicando_la_actual(
    db_session: Session, propietario: Usuario
) -> None:
    cambiar_clave_propia(db_session, propietario, "clave-dueno", "clave-nueva-123")

    assert puede_entrar(db_session, "dueno", "clave-nueva-123")


def test_con_la_clave_actual_incorrecta_no_se_cambia(
    db_session: Session, empleado: Usuario
) -> None:
    with pytest.raises(CredencialesInvalidas):
        cambiar_clave_propia(db_session, empleado, "clave-equivocada", "clave-nueva-123")

    assert puede_entrar(db_session, "empleado", "clave-empleado")


def test_la_clave_nueva_debe_cumplir_el_largo_minimo(
    db_session: Session, empleado: Usuario
) -> None:
    with pytest.raises(ValidationError):
        cambiar_clave_propia(db_session, empleado, "clave-empleado", "corta")


def test_un_usuario_dado_de_baja_no_puede_cambiar_su_clave(
    db_session: Session, empleado: Usuario
) -> None:
    db_session.execute(
        text("UPDATE usuario SET activo = false WHERE id = :id"), {"id": empleado.id}
    )

    with pytest.raises(PermisoDenegado):
        cambiar_clave_propia(db_session, empleado, "clave-empleado", "clave-nueva-123")


# --- Con la sesión iniciada: cambiar la clave con la clave de recuperación ---


def test_el_propietario_conectado_cambia_su_clave_con_la_de_recuperacion(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    nueva = cambiar_clave_con_recuperacion(
        db_session, propietario, clave_recuperacion, "clave-nueva-123"
    )

    assert puede_entrar(db_session, "dueno", "clave-nueva-123")
    assert nueva != clave_recuperacion
    with pytest.raises(CredencialesInvalidas):
        cambiar_clave_con_recuperacion(db_session, propietario, clave_recuperacion, "otra-clave-1")


def test_cambiar_con_una_clave_de_recuperacion_incorrecta_falla(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(CredencialesInvalidas):
        cambiar_clave_con_recuperacion(
            db_session, propietario, "AAAA-BBBB-CCCC-DDDD-EEEE", "clave-nueva-123"
        )

    assert puede_entrar(db_session, "dueno", "clave-dueno")


def test_un_empleado_no_usa_claves_de_recuperacion(
    db_session: Session, empleado: Usuario, clave_recuperacion: str
) -> None:
    with pytest.raises(PermisoDenegado):
        cambiar_clave_con_recuperacion(db_session, empleado, clave_recuperacion, "clave-nueva-123")


# --- Regenerar la clave de recuperación (se perdió el papel) ---


def test_el_propietario_regenera_la_clave_de_recuperacion_con_su_clave(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    import re

    nueva = regenerar_clave_recuperacion(db_session, propietario, "clave-dueno")

    assert re.fullmatch(FORMATO_CLAVE, nueva)
    with pytest.raises(CredencialesInvalidas):
        recuperar_acceso_propietario(db_session, clave_recuperacion, "clave-nueva-123")
    recuperar_acceso_propietario(db_session, nueva, "clave-nueva-123")


def test_regenerar_exige_la_clave_actual_correcta(
    db_session: Session, propietario: Usuario, clave_recuperacion: str
) -> None:
    with pytest.raises(CredencialesInvalidas):
        regenerar_clave_recuperacion(db_session, propietario, "clave-equivocada")

    recuperar_acceso_propietario(db_session, clave_recuperacion, "clave-nueva-123")


def test_un_empleado_no_puede_regenerar_claves_de_recuperacion(
    db_session: Session, empleado: Usuario
) -> None:
    with pytest.raises(PermisoDenegado):
        regenerar_clave_recuperacion(db_session, empleado, "clave-empleado")
