"""Sesión de un usuario en la ventana: identidad, fichas, cambios sin guardar y baja."""

import pytest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, tiene_permiso
from docvet.errores import ConsultaModificada, PermisoDenegado
from docvet.models.usuario import Usuario
from docvet.services.usuarios import asignar_permisos, dar_de_baja
from docvet.ui.contexto import ContextoApp
from docvet.ui.presentacion import color_de_usuario
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, PestanaFalsa

CONSULTA = "Toby · Consulta nueva"


def test_sesion_muestra_identidad(qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario):
    sesion = ventana.abrir(propietario)
    assert sesion.barra.text() == "● Dra. Vet · Propietario"
    assert color_de_usuario(propietario.id) in sesion.barra.styleSheet()


def test_abrir_pestana_no_duplica(qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario):
    sesion = ventana.abrir(propietario)
    creadas: list[QWidget] = []

    def crear() -> QWidget:
        creadas.append(QWidget())
        return creadas[-1]

    sesion.abrir_pestana("x", "X", crear)
    sesion.abrir_pestana("y", "Y", crear)
    assert sesion.abrir_pestana("x", "X", crear) is creadas[0]
    assert sesion.pestanas.count() == 3 and len(creadas) == 2
    assert sesion.pestanas.currentWidget() is creadas[0]


def test_cerrar_pestana_sin_cambios_no_pregunta(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    sesion = ventana.abrir(propietario)
    sesion.abrir_pestana("x", "Usuarios", QWidget)
    assert sesion.cerrar_pestana(1) is True
    assert sesion.pestanas.count() == 1 and avisos.confirmaciones == []


def test_cerrar_pestana_con_cambios_pregunta(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    sesion = ventana.abrir(propietario)
    sesion.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    assert sesion.cerrar_pestana(1) is False
    assert sesion.pestanas.count() == 2
    assert avisos.confirmaciones == [f"«{CONSULTA}» tiene cambios sin guardar. ¿Cerrarla igual?"]
    avisos.respuesta_confirmar = True
    assert sesion.cerrar_pestana(1) is True
    assert sesion.pestanas.count() == 1


def test_la_x_de_la_pestana_pregunta(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    sesion = ventana.abrir(propietario)
    falsa = sesion.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    sesion.pestanas.tabCloseRequested.emit(sesion.pestanas.indexOf(falsa))
    assert sesion.pestanas.count() == 2
    assert avisos.confirmaciones == [f"«{CONSULTA}» tiene cambios sin guardar. ¿Cerrarla igual?"]


def test_cerrar_sesion_con_cambios_cancelada(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    sesion = ventana.abrir(propietario)
    sesion.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    assert sesion.cerrar() is False
    assert sesion.isVisible() and ventana.sesiones() == [sesion]
    assert avisos.confirmaciones == [
        f"Hay cambios sin guardar en: {CONSULTA}. ¿Cerrar la sesión de Dra. Vet igual?"
    ]


def test_usuario_dado_de_baja_cierra_su_sesion(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    ventana.abrir(propietario)
    sesion = ventana.abrir(empleado)
    sesion.abrir_pestana("x", CONSULTA, lambda: PestanaFalsa(cambios=True))
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    assert sesion.verificar_usuario() is False
    assert avisos.informes == [
        "Tu usuario fue dado de baja. Se cerró tu sesión. "
        f"No se guardaron los cambios de: {CONSULTA}."
    ]
    assert avisos.confirmaciones == []
    assert [w.actor.id for w in ventana.sesiones()] == [propietario.id]
    assert sesion.verificar_usuario() is False
    assert len(avisos.informes) == 1


def test_baja_sin_cambios_mensaje_corto(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    sesion = ventana.abrir(empleado)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    sesion.verificar_usuario()
    assert avisos.informes == ["Tu usuario fue dado de baja. Se cerró tu sesión."]


def test_permiso_denegado_refresca_el_actor(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
):
    sesion = ventana.abrir(empleado)
    senales: list[int] = []
    sesion.actor_actualizado.connect(lambda: senales.append(1))
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])

    def falla(s: Session) -> None:
        raise PermisoDenegado("No tenés permiso.")

    assert sesion.intentar(falla) is None
    assert senales == [1]
    assert tiene_permiso(sesion.actor, Permiso.CLIENTES_EDITAR)


def test_la_barra_de_identidad_ocupa_solo_su_renglon(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    sesion = ventana.abrir(propietario)
    qtbot.waitUntil(lambda: sesion.height() > 300)
    assert sesion.barra.height() <= sesion.barra.sizeHint().height()


def test_los_avisos_muestran_el_titulo_sin_escapar(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    sesion = ventana.abrir(propietario)
    sesion.abrir_pestana("x", "Luna & Sol", lambda: PestanaFalsa(cambios=True))
    assert sesion.pestanas.tabText(1) == "Luna && Sol"  # en la pestaña se ve «Luna & Sol»
    assert sesion.titulos_con_cambios() == ["Luna & Sol"]
    sesion.cerrar_pestana(1)
    assert avisos.confirmaciones == ["«Luna & Sol» tiene cambios sin guardar. ¿Cerrarla igual?"]


def test_titular_marca_los_cambios_y_los_avisos_no_la_repiten(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    sesion = ventana.abrir(propietario)
    falsa = PestanaFalsa(cambios=True)
    sesion.abrir_pestana("x", CONSULTA, lambda: falsa)
    sesion.titular(falsa, CONSULTA)
    assert sesion.pestanas.tabText(1) == f"● {CONSULTA}"
    assert sesion.titulos_con_cambios() == [CONSULTA]
    falsa.cambios = False
    sesion.titular(falsa, CONSULTA)
    assert sesion.pestanas.tabText(1) == CONSULTA


def test_intentar_avisa_el_error_a_quien_llama(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    sesion = ventana.abrir(propietario)
    textos: list[str] = []
    errores: list[Exception] = []

    def falla(s: Session) -> None:
        raise ConsultaModificada("x")

    assert sesion.intentar(falla, mostrar=textos.append, al_error=errores.append) is None
    assert textos == ["x"]
    assert len(errores) == 1 and isinstance(errores[0], ConsultaModificada)


@pytest.mark.parametrize("respuesta", [True, False])
def test_confirmar_recarga(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    avisos: AvisosFalsos,
    respuesta: bool,
):
    sesion = ventana.abrir(propietario)
    avisos.respuesta_confirmar = respuesta
    assert sesion.confirmar_recarga(sesion, ConsultaModificada("Cambió.")) is respuesta
    assert avisos.confirmaciones == [
        "Cambió.\n\nSi recargás, se pierden los cambios que hiciste acá."
    ]
    assert avisos.botones == [("Recargar", "Seguir editando")]


def test_cerrada(qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario):
    sesion = ventana.abrir(propietario)
    assert sesion.cerrada is False
    sesion.cerrar_forzado()
    assert sesion.cerrada is True
