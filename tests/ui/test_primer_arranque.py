"""Asistente de primer arranque: crea al propietario y muestra la clave."""

import re

from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from docvet.models.usuario import Usuario
from docvet.services.autenticacion import hay_usuarios
from docvet.ui.contexto import ContextoApp
from docvet.ui.primer_arranque import PrimerArranqueDialogo
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN
from tests.ui.soporte import AvisosFalsos


def _llenar(
    d: PrimerArranqueDialogo,
    usuario: str = "dueno",
    nombre: str = "Dra. Vet",
    clave: str = "clave-dueno",
    repetir: str | None = None,
) -> None:
    d.campo_usuario.setText(usuario)
    d.campo_nombre.setText(nombre)
    d.claves.campo_clave.setText(clave)
    d.claves.campo_repetir.setText(clave if repetir is None else repetir)


def _hay_usuarios(contexto: ContextoApp) -> bool:
    with contexto.transaccion() as s:
        return hay_usuarios(s)


def test_crea_propietario_y_muestra_clave(
    qtbot: QtBot, contexto: ContextoApp, avisos: AvisosFalsos
):
    d = PrimerArranqueDialogo(contexto)
    qtbot.addWidget(d)
    _llenar(d)
    d.boton_crear.click()
    assert d.result() == QDialog.DialogCode.Accepted
    assert d.usuario is not None and d.usuario.es_propietario
    assert re.fullmatch(r"[A-Z0-9]{4}(-[A-Z0-9]{4}){4}", avisos.claves[0])
    assert _hay_usuarios(contexto)


def test_claves_distintas_no_llama_al_servicio(qtbot: QtBot, contexto: ContextoApp):
    d = PrimerArranqueDialogo(contexto)
    qtbot.addWidget(d)
    _llenar(d, repetir="otra-clave")
    d.boton_crear.click()
    assert d.mensaje.text() == MENSAJE_NO_COINCIDEN
    assert not _hay_usuarios(contexto)


def test_datos_invalidos_muestra_mensajes_en_castellano(qtbot: QtBot, contexto: ContextoApp):
    d = PrimerArranqueDialogo(contexto)
    qtbot.addWidget(d)
    _llenar(d, usuario="A B", nombre="", clave="corta")
    d.boton_crear.click()
    assert "Usuario: no tiene un formato válido." in d.mensaje.text()
    assert "Nombre: es obligatorio." in d.mensaje.text()
    assert "Contraseña: tiene que tener al menos 8 caracteres." in d.mensaje.text()
    assert not _hay_usuarios(contexto)


def test_ya_realizado_desde_otra_pc(
    qtbot: QtBot, contexto: ContextoApp, avisos: AvisosFalsos, propietario: Usuario
):
    d = PrimerArranqueDialogo(contexto)
    qtbot.addWidget(d)
    _llenar(d, usuario="otro")
    d.boton_crear.click()
    assert d.result() == QDialog.DialogCode.Rejected
    assert d.usuario is None
    assert avisos.informes == ["Ya se creó el propietario desde otra PC. Iniciá sesión."]
