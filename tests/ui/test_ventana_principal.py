"""Ventana única de la app: una pestaña por usuario logueado."""

from collections.abc import Callable

import pytest
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QApplication, QTabBar, QWidget
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.usuario import Usuario
from docvet.services.esquemas import NuevoUsuario
from docvet.services.usuarios import asignar_permisos, crear_usuario, dar_de_baja
from docvet.ui.contexto import ContextoApp
from docvet.ui.mi_cuenta import MiCuentaDialogo
from docvet.ui.presentacion import color_de_usuario
from docvet.ui.sesion_usuario import SesionUsuario
from docvet.ui.whatsapp import RecordatoriosDelDiaPestana
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, PestanaFalsa, base_caida

CONSULTA = "Toby · Consulta nueva"


@pytest.fixture
def salidas(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Registra los ``QApplication.quit()`` en vez de ejecutarlos."""
    salidas: list[bool] = []
    monkeypatch.setattr(QApplication, "quit", lambda: salidas.append(True))
    return salidas


# --- Una pestaña por usuario ---


def test_otro_usuario_se_abre_como_pestana_de_la_misma_ventana(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    s1 = ventana.abrir(propietario)
    ventana.logins.append(empleado)
    ventana.accion_otra_sesion.trigger()
    s2 = ventana.sesion_actual()
    assert s2 is not None
    assert ventana.sesiones() == [s1, s2]
    assert s1.window() is ventana and s2.window() is ventana
    pestanas = ventana.pestanas_usuarios
    assert [pestanas.tabText(i) for i in range(pestanas.count())] == ["Dra. Vet", "Juan Gómez"]
    assert s2.actor.id == empleado.id


def test_mismo_usuario_activa_su_pestana(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    s1 = ventana.abrir(propietario)
    s2 = ventana.abrir(empleado)
    ventana.logins.append(propietario)
    ventana.abrir_otra_sesion()
    assert ventana.sesiones() == [s1, s2]
    assert ventana.sesion_actual() is s1


def test_login_cancelado_no_abre_sesion(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    s1 = ventana.abrir(propietario)
    ventana.abrir_otra_sesion()
    assert ventana.sesiones() == [s1]


def test_titulo_y_menu_siguen_al_usuario_activo(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    ventana.abrir(propietario)
    assert ventana.windowTitle() == "DocVet — Dra. Vet"
    assert ventana.accion_usuarios.isVisible()
    ventana.abrir(empleado)
    assert ventana.windowTitle() == "DocVet — Juan Gómez"
    assert not ventana.accion_usuarios.isVisible()
    ventana.pestanas_usuarios.setCurrentIndex(0)
    assert ventana.windowTitle() == "DocVet — Dra. Vet"
    assert ventana.accion_usuarios.isVisible()


def test_el_menu_actua_sobre_la_sesion_activa(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    s1 = ventana.abrir(propietario)
    s2 = ventana.abrir(empleado)
    ventana.pestanas_usuarios.setCurrentWidget(s1)
    ventana.accion_usuarios.trigger()
    assert s1.pestanas.count() == 2 and s2.pestanas.count() == 1
    ventana.accion_cerrar_sesion.trigger()
    assert ventana.sesiones() == [s2]


def test_la_sesion_abre_con_recordatorios_de_hoy(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    sesion = ventana.abrir(propietario)
    assert isinstance(sesion.pestanas.currentWidget(), RecordatoriosDelDiaPestana)
    assert sesion.pestanas.tabText(sesion.pestanas.currentIndex()) == "Recordatorios de hoy"


def test_el_menu_reabre_la_pestana(qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario):
    sesion = ventana.abrir(propietario)
    sesion.cerrar_pestana(0)
    assert sesion.pestanas.count() == 0
    ventana.accion_recordatorios_dia.trigger()
    assert sesion.pestanas.count() == 1
    assert isinstance(sesion.pestanas.currentWidget(), RecordatoriosDelDiaPestana)
    ventana.accion_recordatorios_dia.trigger()
    assert sesion.pestanas.count() == 1


# --- Cerrar sesión ---


def test_la_x_de_la_pestana_cierra_solo_esa_sesion(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    ventana.abrir(propietario)
    s2 = ventana.abrir(empleado)
    ventana.pestanas_usuarios.tabCloseRequested.emit(0)
    qtbot.wait(10)
    assert ventana.sesiones() == [s2]
    assert ventana.vacio == [] and ventana.isVisible()


def test_la_x_de_la_pestana_pregunta_si_hay_cambios(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    sesion = ventana.abrir(propietario)
    sesion.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    ventana.pestanas_usuarios.tabCloseRequested.emit(0)
    assert ventana.sesiones() == [sesion] and len(avisos.confirmaciones) == 1


def test_cerrar_la_ultima_sesion_vuelve_al_login(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    ventana.abrir(propietario).cerrar()
    assert ventana.sesiones() == [] and not ventana.isVisible()
    qtbot.waitUntil(lambda: ventana.vacio == [True])
    ventana.abrir(propietario)
    assert ventana.isVisible() and len(ventana.sesiones()) == 1


def test_si_entra_otro_usuario_enseguida_no_vuelve_al_login(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    """La única sesión se cierra (por una baja) justo cuando otro termina de entrar."""
    ventana.abrir(empleado).cerrar_forzado()
    ventana.abrir(propietario)
    qtbot.wait(10)
    assert ventana.vacio == [] and ventana.isVisible()


# --- Salir ---


def test_salir_cierra_todo_sin_volver_al_login(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    salidas: list[bool],
):
    ventana.abrir(propietario)
    ventana.abrir(empleado)
    ventana.accion_salir.trigger()
    qtbot.wait(10)
    assert ventana.sesiones() == [] and ventana.vacio == [] and salidas == [True]


def test_la_x_de_la_ventana_sale_de_la_app(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, salidas: list[bool]
):
    ventana.abrir(propietario)
    assert ventana.close() is True
    qtbot.wait(10)
    assert ventana.sesiones() == [] and ventana.vacio == [] and salidas == [True]


def test_salir_avisa_de_quien_son_los_cambios_y_se_puede_cancelar(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
    salidas: list[bool],
):
    s1 = ventana.abrir(propietario)
    s1.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    s2 = ventana.abrir(empleado)
    avisos.respuesta_confirmar = False
    assert ventana.close() is False
    assert avisos.confirmaciones == [
        f"Hay cambios sin guardar en: {CONSULTA} (Dra. Vet). ¿Salir igual?"
    ]
    assert ventana.sesiones() == [s1, s2] and ventana.isVisible() and salidas == []


# --- Usuario vigente ---


def test_cambiar_de_pestana_detecta_la_baja(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    s_empleado = ventana.abrir(empleado)
    s_dueno = ventana.abrir(propietario)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    ventana.pestanas_usuarios.setCurrentWidget(s_empleado)
    assert avisos.informes == ["Tu usuario fue dado de baja. Se cerró tu sesión."]
    assert ventana.sesiones() == [s_dueno]
    assert ventana.windowTitle() == "DocVet — Dra. Vet"


def test_cambiar_de_pestana_refresca_los_permisos(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
):
    s_empleado = ventana.abrir(empleado)
    ventana.abrir(propietario)
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])
    with qtbot.waitSignal(s_empleado.actor_actualizado, timeout=1000):
        ventana.pestanas_usuarios.setCurrentWidget(s_empleado)


class _PestanaQueVerifica(QWidget):
    """Como una ficha: al volver a mostrarse puede descubrir que hubo una baja."""

    def __init__(self, sesion: SesionUsuario) -> None:
        super().__init__()
        self.sesion = sesion

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.sesion.verificar_usuario()


def test_baja_detectada_por_una_ficha_mientras_se_cambia_de_pestana(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    """La sesión se cierra en medio del cambio de pestaña, sin dejar restos."""
    s_empleado = ventana.abrir(empleado)
    s_empleado.abrir_pestana("x", "X", lambda: _PestanaQueVerifica(s_empleado))
    s_dueno = ventana.abrir(propietario)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    ventana.pestanas_usuarios.setCurrentWidget(s_empleado)
    qtbot.wait(10)
    assert len(avisos.informes) == 1
    assert ventana.sesiones() == [s_dueno] and ventana.sesion_actual() is s_dueno
    assert s_dueno.isVisible() and ventana.windowTitle() == "DocVet — Dra. Vet"


def test_baja_con_un_dialogo_abierto_lo_cierra(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
):
    ventana.abrir(propietario)
    s_empleado = ventana.abrir(empleado)
    dialogo = MiCuentaDialogo(s_empleado)
    dialogo.show()
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    with qtbot.waitSignal(dialogo.destroyed, timeout=1000):
        s_empleado.verificar_usuario()


def test_activarse_detecta_la_baja(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
    activar: Callable[[], None],
):
    ventana.abrir(empleado)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    activar()
    assert avisos.informes == ["Tu usuario fue dado de baja. Se cerró tu sesión."]
    assert ventana.sesiones() == []
    qtbot.waitUntil(lambda: ventana.vacio == [True])


def test_activarse_con_la_base_caida_no_muestra_errores(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    avisos: AvisosFalsos,
    activar: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
):
    """Si al activarse no puede leer el usuario, no abre un modal: cerrarlo
    reactivaría la ventana y el error volvería a aparecer sin fin."""
    sesion = ventana.abrir(propietario)
    monkeypatch.setattr(contexto, "fabrica", base_caida)
    for _ in range(3):
        activar()
    assert avisos.errores == []
    assert ventana.isVisible() and ventana.sesiones() == [sesion]


def test_cada_pestana_lleva_el_color_de_su_usuario(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    ventana.abrir(propietario)
    ventana.abrir(empleado)
    barra: QTabBar = ventana.pestanas_usuarios.tabBar()
    colores = [barra.tabIcon(i).pixmap(12, 12).toImage().pixelColor(6, 6).name() for i in range(2)]
    assert colores == [color_de_usuario(propietario.id), color_de_usuario(empleado.id)]


def test_el_ampersand_del_nombre_se_ve_en_la_pestana(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    with contexto.transaccion() as s:
        datos = NuevoUsuario(username="ana", nombre="Ana & Luis", clave="clave-larga")
        usuario = crear_usuario(s, propietario, datos)
    ventana.abrir(usuario)
    assert ventana.pestanas_usuarios.tabText(0) == "Ana && Luis"  # «&&» se ve como «&»
    assert ventana.windowTitle() == "DocVet — Ana & Luis"
