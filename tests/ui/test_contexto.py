"""Transacción corta por acción y manejo de errores de la interfaz."""

import pytest
from sqlalchemy.orm import Session

from docvet.errores import CredencialesInvalidas, DatosInvalidos, OperacionNoPermitida
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import autenticar
from docvet.services.esquemas import NuevoUsuario
from docvet.services.usuarios import crear_usuario
from docvet.ui.contexto import ContextoApp, Hecho
from docvet.ui.errores import MENSAJE_INESPERADO
from tests.ui.soporte import AvisosFalsos

ANA = NuevoUsuario(username="ana", nombre="Ana", clave="clave-ana1")


def test_transaccion_confirma_lo_hecho(contexto: ContextoApp, propietario: Usuario):
    with contexto.transaccion() as s:
        crear_usuario(s, propietario, ANA)
    with contexto.transaccion() as s:
        assert autenticar(s, "ana", "clave-ana1").nombre == "Ana"


def test_transaccion_revierte_si_falla(contexto: ContextoApp, propietario: Usuario):
    with pytest.raises(RuntimeError), contexto.transaccion() as s:
        crear_usuario(s, propietario, ANA)
        raise RuntimeError
    with contexto.transaccion() as s, pytest.raises(CredencialesInvalidas):
        autenticar(s, "ana", "clave-ana1")


def test_intentar_devuelve_hecho(contexto: ContextoApp):
    assert contexto.intentar(None, lambda s: 42) == Hecho(42)


def test_intentar_muestra_error_de_negocio(contexto: ContextoApp, avisos: AvisosFalsos):
    def falla(s: Session) -> None:
        raise OperacionNoPermitida("No podés darte de baja a vos mismo.")

    assert contexto.intentar(None, falla) is None
    assert avisos.errores == ["No podés darte de baja a vos mismo."]


def test_intentar_con_mostrar_no_usa_avisos(contexto: ContextoApp, avisos: AvisosFalsos):
    vistos: list[str] = []

    def falla(s: Session) -> None:
        raise DatosInvalidos("Motivo vacío.")

    contexto.intentar(None, falla, mostrar=vistos.append)
    assert vistos == ["Motivo vacío."]
    assert avisos.errores == []


def test_intentar_error_inesperado_mensaje_generico_y_al_error(
    contexto: ContextoApp, avisos: AvisosFalsos
):
    recibidos: list[Exception] = []

    def falla(s: Session) -> None:
        raise RuntimeError("se cayó la base")

    assert contexto.intentar(None, falla, al_error=recibidos.append) is None
    assert avisos.errores == [MENSAJE_INESPERADO]
    assert isinstance(recibidos[0], RuntimeError)


def test_intentar_revierte_lo_hecho_antes_del_error(contexto: ContextoApp, propietario: Usuario):
    def crea_y_falla(s: Session) -> None:
        crear_usuario(s, propietario, ANA)
        raise RuntimeError("se cayó la base")

    contexto.intentar(None, crea_y_falla)
    with contexto.transaccion() as s, pytest.raises(CredencialesInvalidas):
        autenticar(s, "ana", "clave-ana1")
