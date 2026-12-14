"""Varias sesiones en la misma PC: una ventana por usuario."""

import pytest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from docvet.models.usuario import Usuario
from tests.ui.conftest import RegistroDePrueba


def test_dos_usuarios_dos_ventanas(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario, empleado: Usuario
):
    v1 = registro.abrir(propietario)
    registro.logins.append(empleado)
    registro.abrir_otra_sesion(v1)
    ventanas = registro.ventanas()
    assert len(ventanas) == 2
    assert {v.actor.id for v in ventanas} == {propietario.id, empleado.id}


def test_mismo_usuario_reusa_su_ventana(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario
):
    v1 = registro.abrir(propietario)
    registro.logins.append(propietario)
    registro.abrir_otra_sesion(v1)
    assert registro.ventanas() == [v1]


def test_login_cancelado_no_abre_ventana(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario
):
    v1 = registro.abrir(propietario)
    registro.abrir_otra_sesion(v1)
    assert registro.ventanas() == [v1]


def test_cerrar_ultima_ventana_vuelve_al_login(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario
):
    registro.abrir(propietario).close()
    assert registro.ventanas() == []
    qtbot.waitUntil(lambda: registro.vacio == [True])


def test_cerrar_una_de_dos_no_vuelve_al_login(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario, empleado: Usuario
):
    v1 = registro.abrir(propietario)
    registro.abrir(empleado)
    v1.close()
    qtbot.wait(10)
    assert registro.vacio == [] and len(registro.ventanas()) == 1


def test_salir_cierra_todo_sin_volver_al_login(
    qtbot: QtBot,
    registro: RegistroDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    monkeypatch: pytest.MonkeyPatch,
):
    salidas: list[bool] = []
    monkeypatch.setattr(QApplication, "quit", lambda: salidas.append(True))
    registro.abrir(propietario)
    registro.abrir(empleado)
    assert registro.salir() is True
    qtbot.wait(10)
    assert registro.ventanas() == [] and registro.vacio == [] and salidas == [True]
