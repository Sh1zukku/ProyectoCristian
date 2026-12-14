"""Ventana principal: identidad, pestañas, cambios sin guardar y baja del usuario."""

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, tiene_permiso
from docvet.errores import PermisoDenegado
from docvet.models.usuario import Usuario
from docvet.services.usuarios import asignar_permisos, dar_de_baja
from docvet.ui.contexto import ContextoApp
from docvet.ui.presentacion import color_de_usuario
from tests.ui.conftest import RegistroDePrueba
from tests.ui.soporte import AvisosFalsos, PestanaFalsa

CONSULTA = "Toby · Consulta nueva"


def test_ventana_muestra_identidad(qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario):
    v = registro.abrir(propietario)
    assert v.windowTitle() == "DocVet — Dra. Vet"
    assert v.barra.text() == "● Dra. Vet · Propietario"
    assert color_de_usuario(propietario.id) in v.barra.styleSheet()
    assert v.accion_usuarios.isVisible()


def test_empleado_no_ve_usuarios(qtbot: QtBot, registro: RegistroDePrueba, empleado: Usuario):
    v = registro.abrir(empleado)
    assert v.barra.text() == "● Juan Gómez · Usuario"
    assert not v.accion_usuarios.isVisible()


def test_abrir_pestana_no_duplica(qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario):
    v = registro.abrir(propietario)
    creadas: list[QWidget] = []

    def crear() -> QWidget:
        creadas.append(QWidget())
        return creadas[-1]

    v.abrir_pestana("x", "X", crear)
    v.abrir_pestana("y", "Y", crear)
    assert v.abrir_pestana("x", "X", crear) is creadas[0]
    assert v.pestanas.count() == 2 and len(creadas) == 2
    assert v.pestanas.currentWidget() is creadas[0]


def test_cerrar_pestana_sin_cambios_no_pregunta(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    v = registro.abrir(propietario)
    v.abrir_pestana("x", "Usuarios", QWidget)
    assert v.cerrar_pestana(0) is True
    assert v.pestanas.count() == 0 and avisos.confirmaciones == []


def test_cerrar_pestana_con_cambios_pregunta(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    v = registro.abrir(propietario)
    v.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    assert v.cerrar_pestana(0) is False
    assert v.pestanas.count() == 1
    assert avisos.confirmaciones == [f"«{CONSULTA}» tiene cambios sin guardar. ¿Cerrarla igual?"]
    avisos.respuesta_confirmar = True
    assert v.cerrar_pestana(0) is True
    assert v.pestanas.count() == 0


def test_la_x_de_la_pestana_pregunta(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    v = registro.abrir(propietario)
    v.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    v.pestanas.tabCloseRequested.emit(0)
    assert v.pestanas.count() == 1


def test_cerrar_sesion_con_cambios_cancelada(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    v = registro.abrir(propietario)
    v.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    v.accion_cerrar_sesion.trigger()
    assert v.isVisible() and registro.ventanas() == [v]
    assert avisos.confirmaciones == [
        f"Hay cambios sin guardar en: {CONSULTA}. ¿Cerrar la sesión igual?"
    ]


def test_salir_cancelado_por_cambios(
    qtbot: QtBot,
    registro: RegistroDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
    monkeypatch: pytest.MonkeyPatch,
):
    salidas: list[bool] = []
    monkeypatch.setattr(QApplication, "quit", lambda: salidas.append(True))
    registro.abrir(propietario)
    v2 = registro.abrir(empleado)
    v2.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    assert registro.salir() is False
    assert v2 in registro.ventanas() and salidas == []
    # Después de cancelar, cerrar la otra ventana sí vuelve a funcionar normal.
    assert registro.vacio == []


def test_usuario_dado_de_baja_cierra_su_ventana(
    qtbot: QtBot,
    contexto: ContextoApp,
    registro: RegistroDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    registro.abrir(propietario)
    v = registro.abrir(empleado)
    v.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    assert v.verificar_usuario() is False
    assert avisos.informes == [
        "Tu usuario fue dado de baja. Se cerró tu sesión. "
        f"No se guardaron los cambios de: {CONSULTA}."
    ]
    assert avisos.confirmaciones == []
    assert [w.actor.id for w in registro.ventanas()] == [propietario.id]
    assert v.verificar_usuario() is False
    assert len(avisos.informes) == 1


def test_baja_sin_cambios_mensaje_corto(
    qtbot: QtBot,
    contexto: ContextoApp,
    registro: RegistroDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    v = registro.abrir(empleado)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    v.verificar_usuario()
    assert avisos.informes == ["Tu usuario fue dado de baja. Se cerró tu sesión."]


def test_permiso_denegado_refresca_el_actor(
    qtbot: QtBot,
    contexto: ContextoApp,
    registro: RegistroDePrueba,
    propietario: Usuario,
    empleado: Usuario,
):
    v = registro.abrir(empleado)
    senales: list[int] = []
    v.actor_actualizado.connect(lambda: senales.append(1))
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])

    def falla(s: Session) -> None:
        raise PermisoDenegado("No tenés permiso.")

    assert v.intentar(falla) is None
    assert senales == [1]
    assert tiene_permiso(v.actor, Permiso.CLIENTES_EDITAR)


def test_activarse_con_la_base_caida_no_muestra_errores(
    qtbot: QtBot,
    contexto: ContextoApp,
    registro: RegistroDePrueba,
    propietario: Usuario,
    avisos: AvisosFalsos,
    monkeypatch: pytest.MonkeyPatch,
):
    """Si al activarse no puede leer el usuario, no abre un modal: cerrarlo
    reactivaría la ventana y el error volvería a aparecer sin fin."""
    v = registro.abrir(propietario)

    def base_caida() -> Session:
        raise OperationalError("SELECT 1", {}, Exception("se cayó la base"))

    monkeypatch.setattr(contexto, "fabrica", base_caida)
    monkeypatch.setattr(v, "isActiveWindow", lambda: True)
    for _ in range(3):
        QApplication.sendEvent(v, QEvent(QEvent.Type.ActivationChange))
    assert avisos.errores == []
    assert v.isVisible() and registro.ventanas() == [v]


def test_activarse_detecta_la_baja(
    qtbot: QtBot,
    contexto: ContextoApp,
    registro: RegistroDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
    monkeypatch: pytest.MonkeyPatch,
):
    v = registro.abrir(empleado)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    monkeypatch.setattr(v, "isActiveWindow", lambda: True)
    QApplication.sendEvent(v, QEvent(QEvent.Type.ActivationChange))
    assert avisos.informes == ["Tu usuario fue dado de baja. Se cerró tu sesión."]
    assert registro.ventanas() == []
