"""Ficha del cliente: datos, animales, permisos, bajas y recargas."""

from collections.abc import Callable
from datetime import date

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import crear_cliente, editar_cliente, obtener_cliente
from docvet.services.edad import calcular_edad
from docvet.services.esquemas import DatosCliente
from docvet.services.pacientes import dar_de_baja_paciente, marcar_fallecido
from docvet.services.usuarios import asignar_permisos, dar_de_baja
from docvet.ui.contexto import ContextoApp
from docvet.ui.ficha_cliente import FichaCliente
from docvet.ui.presentacion import describir_edad
from docvet.ui.sesion_usuario import MENSAJE_BAJA, SesionUsuario
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, base_caida


def _titulo(sesion: SesionUsuario, ficha: FichaCliente) -> str:
    return sesion.pestanas.tabText(sesion.pestanas.indexOf(ficha))


def _cambiar_telefono(contexto: ContextoApp, actor: Usuario, cliente: Cliente, tel: str) -> None:
    with contexto.transaccion() as s:
        datos = DatosCliente(nombre="Laura", apellido="Gómez", telefono=tel)
        editar_cliente(s, actor, cliente.id, datos)


def test_muestra_datos_y_animales(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente.id)
    assert _titulo(sesion, f) == "Gómez, Laura"
    assert f.valores["telefono"].text() == "11-4455-6677"
    assert f.valores["correo"].text() == "—"
    assert f.tabla_animales.rowCount() == 1
    edad = describir_edad(calcular_edad(paciente, date.today()))
    assert [f.tabla_animales.item(0, c).text() for c in range(6)] == [
        "Toby",
        "Perro",
        "Caniche",
        "Macho castrado",
        edad,
        "",
    ]
    assert f.tabla_animales.item(0, 0).data(Qt.ItemDataRole.UserRole) == paciente.id
    assert f.marca_baja.isHidden()


def test_abrir_dos_veces_activa_la_misma_pestana(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, cliente: Cliente
):
    sesion = ventana.abrir(propietario)
    assert sesion.abrir_cliente(cliente.id) is sesion.abrir_cliente(cliente.id)
    assert sesion.pestanas.count() == 1


def test_los_datos_se_muestran_como_texto_y_no_como_html_ni_atajos(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    with contexto.transaccion() as s:
        datos = DatosCliente(nombre="Ana", apellido="Paz & Hijos", observaciones="<b>ojo</b>")
        cliente_id = crear_cliente(s, propietario, datos).id
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente_id)
    assert f.valores["observaciones"].textFormat() == Qt.TextFormat.PlainText
    assert _titulo(sesion, f) == "Paz && Hijos, Ana"  # «&&» se ve como «&»


def test_animal_dado_de_baja_y_fallecido_aparecen_marcados(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, paciente.id)
        marcar_fallecido(s, propietario, paciente.id, True, date(2026, 12, 1))
    f = ventana.abrir(propietario).abrir_cliente(cliente.id)
    assert f.tabla_animales.item(0, 5).text() == "FALLECIDO (01/12/2026) · DADO DE BAJA"


def test_sin_permiso_no_ve_botones_de_edicion(
    qtbot: QtBot, ventana: VentanaDePrueba, empleado: Usuario, cliente: Cliente
):
    f = ventana.abrir(empleado).abrir_cliente(cliente.id)
    assert f.boton_editar.isHidden() and f.boton_baja.isHidden()
    assert f.boton_reactivar.isHidden() and f.boton_nuevo_animal.isHidden()


def test_cada_permiso_muestra_sus_botones(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    cliente: Cliente,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.PACIENTES_EDITAR])
    sesion = ventana.abrir(empleado)
    f = sesion.abrir_cliente(cliente.id)
    assert f.boton_editar.isHidden() and not f.boton_nuevo_animal.isHidden()


def test_le_quitan_el_permiso_y_al_activarse_desaparecen_los_botones(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    cliente: Cliente,
    activar: Callable[[], None],
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])
    sesion = ventana.abrir(empleado)
    f = sesion.abrir_cliente(cliente.id)
    assert not f.boton_editar.isHidden()
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [])
    activar()
    assert f.boton_editar.isHidden()


def test_dar_de_baja_pide_motivo_y_reactivar(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    avisos: AvisosFalsos,
):
    f = ventana.abrir(propietario).abrir_cliente(cliente.id)
    assert f.boton_baja.isEnabled() and not f.boton_reactivar.isEnabled()
    f.boton_baja.click()
    assert avisos.motivos == ["Motivo de la baja de Gómez, Laura (opcional):"]
    assert not f.marca_baja.isHidden()
    assert f.marca_baja.text() == "DADO DE BAJA — Se mudó"
    assert not f.boton_baja.isEnabled() and f.boton_reactivar.isEnabled()
    assert not f.boton_nuevo_animal.isEnabled()
    f.boton_reactivar.click()
    assert f.marca_baja.isHidden()
    assert f.boton_nuevo_animal.isEnabled()


def test_dar_de_baja_sin_escribir_motivo(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    avisos: AvisosFalsos,
):
    avisos.respuesta_motivo = ""
    f = ventana.abrir(propietario).abrir_cliente(cliente.id)
    f.boton_baja.click()
    assert f.marca_baja.text() == "DADO DE BAJA"


def test_cancelar_el_motivo_no_da_de_baja(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    avisos: AvisosFalsos,
):
    avisos.respuesta_motivo = None
    f = ventana.abrir(propietario).abrir_cliente(cliente.id)
    f.boton_baja.click()
    assert len(avisos.motivos) == 1
    with contexto.transaccion() as s:
        assert obtener_cliente(s, propietario, cliente.id).activo


def test_editar_actualiza_ficha_y_titulo(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    monkeypatch: pytest.MonkeyPatch,
):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente.id)

    def editar_en_la_base() -> bool:
        with contexto.transaccion() as s:
            datos = DatosCliente(nombre="Laura", apellido="Gómez Paz")
            editar_cliente(s, propietario, cliente.id, datos)
        sesion.datos_modificados.emit()
        return True

    monkeypatch.setattr(f, "abrir_edicion", editar_en_la_base)
    f.boton_editar.click()
    assert _titulo(sesion, f) == "Gómez Paz, Laura"
    assert f.valores["telefono"].text() == "—"


def test_nuevo_animal_abre_su_dialogo(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    monkeypatch: pytest.MonkeyPatch,
):
    f = ventana.abrir(propietario).abrir_cliente(cliente.id)
    abiertos: list[bool] = []
    monkeypatch.setattr(f, "abrir_nuevo_animal", lambda: abiertos.append(True))
    f.boton_nuevo_animal.click()
    assert abiertos == [True]


def test_doble_clic_en_un_animal_abre_su_ficha(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
    monkeypatch: pytest.MonkeyPatch,
):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente.id)
    abiertos: list[int] = []
    monkeypatch.setattr(sesion, "abrir_paciente", abiertos.append)
    f.tabla_animales.itemDoubleClicked.emit(f.tabla_animales.item(0, 2))
    assert abiertos == [paciente.id]


def test_recarga_automatica_con_la_base_caida_no_abre_modales(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    avisos: AvisosFalsos,
    monkeypatch: pytest.MonkeyPatch,
):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente.id)
    with monkeypatch.context() as m:
        m.setattr(contexto, "fabrica", base_caida)
        sesion.datos_modificados.emit()
        sesion.actor_actualizado.emit()
    assert avisos.errores == []
    assert f.estado.text().startswith("No se pudo actualizar:")
    assert f.valores["telefono"].text() == "11-4455-6677"
    assert f.recargar() is True  # volvió la base
    assert f.estado.text() == ""


def test_abrir_con_la_base_caida_no_ofrece_acciones(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    monkeypatch: pytest.MonkeyPatch,
):
    sesion = ventana.abrir(propietario)
    monkeypatch.setattr(contexto, "fabrica", base_caida)
    f = sesion.abrir_cliente(cliente.id)
    assert _titulo(sesion, f) == "Cliente"
    assert f.estado.text().startswith("No se pudo actualizar:")
    assert f.boton_editar.isHidden() and f.boton_baja.isHidden()


def test_al_volver_a_su_pestana_se_recarga(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente.id)
    sesion.abrir_usuarios()
    _cambiar_telefono(contexto, propietario, cliente, "999")
    sesion.pestanas.setCurrentWidget(f)
    qtbot.waitUntil(lambda: f.valores["telefono"].text() == "999", timeout=2000)


def test_dado_de_baja_con_una_ficha_abierta_se_cierra_solo_su_sesion(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    cliente: Cliente,
    avisos: AvisosFalsos,
):
    sesion_empleado = ventana.abrir(empleado)
    sesion_empleado.abrir_cliente(cliente.id)
    sesion_dueno = ventana.abrir(propietario)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    ventana.pestanas_usuarios.setCurrentWidget(sesion_empleado)
    qtbot.wait(50)  # que corran las recargas pendientes
    assert avisos.informes == [MENSAJE_BAJA]
    assert avisos.errores == []
    assert ventana.sesiones() == [sesion_dueno]


def test_abre_aunque_todavia_no_se_haya_verificado_al_usuario(
    qtbot: QtBot, contexto: ContextoApp, empleado: Usuario, cliente: Cliente
):
    """Si la base falló al activarse la pestaña, el usuario sigue siendo el del
    login, sin los permisos cargados."""
    sesion = SesionUsuario(contexto, empleado)
    qtbot.addWidget(sesion)
    f = sesion.abrir_cliente(cliente.id)
    assert f.valores["telefono"].text() == "11-4455-6677"
    assert f.boton_editar.isHidden()


def test_la_tabla_de_animales_no_corta_los_textos_y_ocupa_el_ancho(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, paciente.id)
        marcar_fallecido(s, propietario, paciente.id, True, date(2026, 12, 1))
    tabla = ventana.abrir(propietario).abrir_cliente(cliente.id).tabla_animales
    qtbot.wait(50)
    anchos = [tabla.columnWidth(c) for c in range(6)]
    assert all(ancho >= tabla.sizeHintForColumn(c) for c, ancho in enumerate(anchos))
    assert sum(anchos) >= tabla.viewport().width()


@pytest.mark.parametrize(
    ("correo", "whatsapp", "texto"),
    [
        (True, True, "Por correo y WhatsApp"),
        (True, False, "Solo por correo"),
        (False, True, "Solo por WhatsApp"),
        (False, False, "No"),
    ],
)
def test_ficha_muestra_recordatorios(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    correo: bool,
    whatsapp: bool,
    texto: str,
):
    with contexto.transaccion() as s:
        datos = DatosCliente(
            nombre="Laura",
            apellido="Gómez",
            recordatorios_por_correo=correo,
            recordatorios_por_whatsapp=whatsapp,
        )
        editar_cliente(s, propietario, cliente.id, datos)
    f = ventana.abrir(propietario).abrir_cliente(cliente.id)
    assert f.valor_recordatorios.text() == texto
