"""Administración de usuarios (solo el propietario)."""

import pytest
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso, tiene_permiso
from docvet.errores import CredencialesInvalidas
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.autenticacion import autenticar
from docvet.services.usuarios import asignar_permisos
from docvet.ui.contexto import ContextoApp
from docvet.ui.usuarios import (
    EditarUsuarioDialogo,
    NuevoUsuarioDialogo,
    ResetearClaveDialogo,
    UsuariosPestana,
)
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, base_caida


def _pestana(ventana: VentanaDePrueba, propietario: Usuario) -> UsuariosPestana:
    sesion = ventana.abrir(propietario)
    ventana.accion_usuarios.trigger()
    pestana = sesion.pestanas.currentWidget()
    assert isinstance(pestana, UsuariosPestana)
    return pestana


def _filas(p: UsuariosPestana) -> dict[str, int]:
    return {p.tabla.item(i, 0).text(): i for i in range(p.tabla.rowCount())}


def _puede_entrar(contexto: ContextoApp, username: str, clave: str) -> bool:
    try:
        with contexto.transaccion() as s:
            autenticar(s, username, clave)
    except CredencialesInvalidas:
        return False
    return True


def test_lista_usuarios(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])
    p = _pestana(ventana, propietario)
    filas = _filas(p)
    assert set(filas) == {"dueno", "empleado"}
    assert p.tabla.item(filas["dueno"], 1).text() == "Dra. Vet"
    assert p.tabla.item(filas["dueno"], 2).text() == "Sí"
    assert p.tabla.item(filas["dueno"], 3).text() == "Sí"
    assert p.tabla.item(filas["dueno"], 5).text() == "Todos"
    assert p.tabla.item(filas["empleado"], 3).text() == "No"
    assert p.tabla.item(filas["empleado"], 5).text() == "Editar clientes"


def test_menu_usuarios_no_duplica_la_pestana(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    sesion = ventana.abrir(propietario)
    ventana.accion_usuarios.trigger()
    ventana.accion_usuarios.trigger()
    assert sesion.pestanas.count() == 1


def test_no_puede_darse_de_baja_a_si_mismo(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    p = _pestana(ventana, propietario)
    p.seleccionar(propietario.id)
    assert not p.boton_baja.isEnabled()
    assert not p.boton_reactivar.isEnabled()


def test_dar_de_baja_y_reactivar(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    p = _pestana(ventana, propietario)
    p.seleccionar(empleado.id)
    p.boton_baja.click()
    assert avisos.confirmaciones == [
        "¿Dar de baja a Juan Gómez? No va a poder entrar hasta que lo reactives."
    ]
    seleccionado = p.usuario_seleccionado()
    assert seleccionado is not None and seleccionado.activo is False
    assert p.tabla.item(_filas(p)["empleado"], 2).text() == "No"
    assert p.boton_reactivar.isEnabled() and not p.boton_baja.isEnabled()
    p.boton_reactivar.click()
    seleccionado = p.usuario_seleccionado()
    assert seleccionado is not None and seleccionado.activo is True


def test_dar_de_baja_cancelado(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    p = _pestana(ventana, propietario)
    p.seleccionar(empleado.id)
    avisos.respuesta_confirmar = False
    p.boton_baja.click()
    seleccionado = p.usuario_seleccionado()
    assert seleccionado is not None and seleccionado.activo is True


def test_nuevo_usuario(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    d = NuevoUsuarioDialogo(ventana.abrir(propietario))
    d.campo_usuario.setText("ana")
    d.campo_nombre.setText("Ana Pérez")
    d.claves.campo_clave.setText("clave-ana1")
    d.claves.campo_repetir.setText("clave-ana1")
    d.boton_crear.click()
    assert d.result() == QDialog.DialogCode.Accepted
    assert d.usuario_creado is not None and d.usuario_creado.username == "ana"
    assert _puede_entrar(contexto, "ana", "clave-ana1")


def test_nuevo_usuario_duplicado(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    d = NuevoUsuarioDialogo(ventana.abrir(propietario))
    d.campo_usuario.setText("empleado")
    d.campo_nombre.setText("Otro")
    d.claves.campo_clave.setText("clave-otro1")
    d.claves.campo_repetir.setText("clave-otro1")
    d.boton_crear.click()
    assert d.mensaje.text() == "Ya existe un usuario 'empleado'."
    assert d.usuario_creado is None


def test_nuevo_usuario_claves_distintas(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = NuevoUsuarioDialogo(ventana.abrir(propietario))
    d.campo_usuario.setText("ana")
    d.campo_nombre.setText("Ana")
    d.claves.campo_clave.setText("clave-ana1")
    d.claves.campo_repetir.setText("clave-ana2")
    d.boton_crear.click()
    assert d.mensaje.text() == MENSAJE_NO_COINCIDEN


def test_editar_permisos_y_veterinario(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
):
    d = EditarUsuarioDialogo(ventana.abrir(propietario), empleado.id)
    assert not any(c.isChecked() for c in d.casillas.values())
    d.casillas[Permiso.CLINICA_EDITAR].setChecked(True)
    d.casilla_veterinario.setChecked(True)
    d.campo_matricula.setText("MP 1234")
    d.boton_guardar.click()
    assert d.result() == QDialog.DialogCode.Accepted
    with contexto.transaccion() as s:
        u = actor_vigente(s, empleado)
        assert tiene_permiso(u, Permiso.CLINICA_EDITAR)
        assert not tiene_permiso(u, Permiso.CLIENTES_EDITAR)
        assert u.es_veterinario and u.matricula == "MP 1234"


def test_editar_lee_datos_frescos(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.SANIDAD_EDITAR])
    d = EditarUsuarioDialogo(ventana.abrir(propietario), empleado.id)
    assert d.casillas[Permiso.SANIDAD_EDITAR].isChecked()


def test_matricula_vacia_la_borra(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
):
    sesion = ventana.abrir(propietario)
    d = EditarUsuarioDialogo(sesion, propietario.id)
    d.campo_matricula.setText("MP 99")
    d.boton_guardar.click()
    d = EditarUsuarioDialogo(sesion, propietario.id)
    assert d.campo_matricula.text() == "MP 99"
    d.campo_matricula.setText("")
    d.boton_guardar.click()
    with contexto.transaccion() as s:
        assert actor_vigente(s, propietario).matricula is None


def test_propietario_permisos_deshabilitados(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = EditarUsuarioDialogo(ventana.abrir(propietario), propietario.id)
    assert all(c.isChecked() and not c.isEnabled() for c in d.casillas.values())


def test_resetear_clave(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    d = ResetearClaveDialogo(ventana.abrir(propietario), empleado.id)
    d.claves.campo_clave.setText("reseteada-1")
    d.claves.campo_repetir.setText("reseteada-1")
    d.boton_resetear.click()
    assert avisos.informes == ["Contraseña reseteada. Pasale la nueva a Juan Gómez."]
    assert _puede_entrar(contexto, "empleado", "reseteada-1")


def test_resetear_clave_corta(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    d = ResetearClaveDialogo(ventana.abrir(propietario), empleado.id)
    d.claves.campo_clave.setText("corta")
    d.claves.campo_repetir.setText("corta")
    d.boton_resetear.click()
    assert d.mensaje.text() == "La contraseña: tiene que tener al menos 8 caracteres."


def test_recarga_automatica_con_la_base_caida_no_abre_modales(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
    monkeypatch: pytest.MonkeyPatch,
):
    sesion = ventana.abrir(propietario)
    sesion.abrir_usuarios()
    pestana = sesion.pestanas.currentWidget()
    assert isinstance(pestana, UsuariosPestana)
    ventana.abrir(empleado)
    with monkeypatch.context() as m:
        m.setattr(contexto, "fabrica", base_caida)
        ventana.pestanas_usuarios.setCurrentWidget(sesion)
    assert avisos.errores == []
    assert pestana.estado.text().startswith("No se pudo actualizar:")
    assert pestana.tabla.rowCount() == 2  # queda lo que había
    pestana.recargar()  # volvió la base
    assert pestana.estado.text() == ""
