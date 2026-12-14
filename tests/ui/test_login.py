"""Login y recuperación de acceso del propietario."""

import pytest
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from docvet.errores import CredencialesInvalidas
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import PropietarioCreado, autenticar
from docvet.ui.contexto import ContextoApp
from docvet.ui.login import LoginDialogo, RecuperarAccesoDialogo
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN
from tests.ui.soporte import AvisosFalsos


def _puede_entrar(contexto: ContextoApp, username: str, clave: str) -> bool:
    try:
        with contexto.transaccion() as s:
            autenticar(s, username, clave)
    except CredencialesInvalidas:
        return False
    return True


def test_login_correcto(qtbot: QtBot, contexto: ContextoApp, propietario: Usuario):
    d = LoginDialogo(contexto)
    qtbot.addWidget(d)
    d.campo_usuario.setText("DUENO ")
    d.campo_clave.setText("clave-dueno")
    d.boton_entrar.click()
    assert d.result() == QDialog.DialogCode.Accepted
    assert d.usuario is not None and d.usuario.id == propietario.id


def test_login_incorrecto(qtbot: QtBot, contexto: ContextoApp, propietario: Usuario):
    d = LoginDialogo(contexto)
    qtbot.addWidget(d)
    d.campo_usuario.setText("dueno")
    d.campo_clave.setText("mala")
    d.boton_entrar.click()
    assert d.usuario is None
    assert d.mensaje.text() == "Usuario o contraseña incorrectos."
    assert d.campo_clave.text() == ""


def test_olvide_abre_recuperacion(
    qtbot: QtBot, contexto: ContextoApp, monkeypatch: pytest.MonkeyPatch
):
    d = LoginDialogo(contexto)
    qtbot.addWidget(d)
    llamado: list[bool] = []
    monkeypatch.setattr(d, "abrir_recuperacion", lambda: llamado.append(True))
    d.boton_olvide.click()
    assert llamado == [True]


def _llenar_recuperacion(d: RecuperarAccesoDialogo, clave_rec: str, nueva: str, repetir: str):
    d.campo_recuperacion.setText(clave_rec)
    d.claves.campo_clave.setText(nueva)
    d.claves.campo_repetir.setText(repetir)


def test_recuperar_acceso(
    qtbot: QtBot,
    contexto: ContextoApp,
    avisos: AvisosFalsos,
    primer_arranque_ui: PropietarioCreado,
):
    d = RecuperarAccesoDialogo(contexto)
    qtbot.addWidget(d)
    clave_vieja = primer_arranque_ui.clave_recuperacion
    _llenar_recuperacion(d, clave_vieja.lower(), "nueva-clave-1", "nueva-clave-1")
    d.boton_aceptar.click()
    assert d.result() == QDialog.DialogCode.Accepted
    assert len(avisos.claves) == 1 and avisos.claves[0] != clave_vieja
    assert avisos.informes == ["Listo: ya podés entrar con tu contraseña nueva."]
    assert _puede_entrar(contexto, "dueno", "nueva-clave-1")


def test_recuperar_con_clave_invalida(
    qtbot: QtBot, contexto: ContextoApp, avisos: AvisosFalsos, propietario: Usuario
):
    d = RecuperarAccesoDialogo(contexto)
    qtbot.addWidget(d)
    _llenar_recuperacion(d, "AAAA-AAAA-AAAA-AAAA-AAAA", "nueva-clave-1", "nueva-clave-1")
    d.boton_aceptar.click()
    assert d.mensaje.text() == "La clave de recuperación no es válida."
    assert avisos.claves == []


def test_recuperar_claves_distintas(
    qtbot: QtBot, contexto: ContextoApp, primer_arranque_ui: PropietarioCreado
):
    d = RecuperarAccesoDialogo(contexto)
    qtbot.addWidget(d)
    _llenar_recuperacion(d, primer_arranque_ui.clave_recuperacion, "nueva-clave-1", "otra")
    d.boton_aceptar.click()
    assert d.mensaje.text() == MENSAJE_NO_COINCIDEN
    assert _puede_entrar(contexto, "dueno", "clave-dueno")


def test_recuperar_clave_nueva_corta(
    qtbot: QtBot, contexto: ContextoApp, primer_arranque_ui: PropietarioCreado
):
    d = RecuperarAccesoDialogo(contexto)
    qtbot.addWidget(d)
    _llenar_recuperacion(d, primer_arranque_ui.clave_recuperacion, "corta", "corta")
    d.boton_aceptar.click()
    assert d.mensaje.text() == "La contraseña: tiene que tener al menos 8 caracteres."
