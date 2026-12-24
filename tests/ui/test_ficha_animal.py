"""Ficha del animal: encabezado, dueño y acciones del paciente."""

from datetime import date

import pytest
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import editar_cliente
from docvet.services.edad import calcular_edad
from docvet.services.esquemas import DatosCliente, DatosPaciente
from docvet.services.pacientes import crear_paciente, marcar_fallecido, obtener_paciente
from docvet.services.usuarios import asignar_permisos
from docvet.ui.contexto import ContextoApp
from docvet.ui.ficha_animal import FichaAnimal
from docvet.ui.presentacion import describir_edad
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, base_caida


def test_encabezado_y_titulo(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_paciente(paciente.id)
    edad = describir_edad(calcular_edad(paciente, date.today()))
    assert f.encabezado.text() == f"Toby · Perro, Caniche · Macho castrado · {edad}"
    assert f.enlace_cliente.text() == "Cliente: Gómez, Laura"
    assert f.marca_estado.isHidden()
    assert sesion.pestanas.tabText(sesion.pestanas.indexOf(f)) == "Toby (Gómez)"
    assert [f.secciones.tabText(i) for i in range(3)] == [
        "Sanidad",
        "Historia clínica",
        "Estudios",
    ]


def test_encabezado_sin_raza(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    with contexto.transaccion() as s:
        datos = DatosPaciente(nombre="Mishi", especie="Gato")
        paciente_id = crear_paciente(s, propietario, cliente.id, datos).id
    f = ventana.abrir(propietario).abrir_paciente(paciente_id)
    assert f.encabezado.text() == "Mishi · Gato · Sexo desconocido · Edad desconocida"


def test_abrir_dos_veces_activa_la_misma_pestana(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    sesion = ventana.abrir(propietario)
    assert sesion.abrir_paciente(paciente.id) is sesion.abrir_paciente(paciente.id)
    assert sesion.pestanas.count() == 2


def test_el_ampersand_del_duenio_se_ve_en_el_enlace(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        datos = DatosCliente(nombre="Ana", apellido="Paz & Hijos")
        editar_cliente(s, propietario, cliente.id, datos)
    f = ventana.abrir(propietario).abrir_paciente(paciente.id)
    assert f.enlace_cliente.text() == "Cliente: Paz && Hijos, Ana"


def test_enlace_abre_la_ficha_del_cliente_sin_duplicarla(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    sesion = ventana.abrir(propietario)
    ficha_cliente = sesion.abrir_cliente(cliente.id)
    sesion.abrir_paciente(paciente.id).enlace_cliente.click()
    assert sesion.pestanas.currentWidget() is ficha_cliente
    assert sesion.pestanas.count() == 3


def test_marcar_y_quitar_fallecido(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    avisos: AvisosFalsos,
    monkeypatch: pytest.MonkeyPatch,
):
    f = ventana.abrir(propietario).abrir_paciente(paciente.id)
    assert not f.boton_fallecido.isHidden() and f.boton_quitar_fallecido.isHidden()

    def marcar() -> bool:
        with contexto.transaccion() as s:
            marcar_fallecido(s, propietario, paciente.id, True, date(2026, 12, 1))
        f.sesion.datos_modificados.emit()
        return True

    monkeypatch.setattr(f, "abrir_fallecimiento", marcar)
    f.boton_fallecido.click()
    assert not f.marca_estado.isHidden()
    assert f.marca_estado.text() == "FALLECIDO (01/12/2026)"
    assert f.boton_fallecido.isHidden() and not f.boton_quitar_fallecido.isHidden()

    avisos.respuesta_confirmar = False
    f.boton_quitar_fallecido.click()
    assert not f.marca_estado.isHidden()

    avisos.respuesta_confirmar = True
    f.boton_quitar_fallecido.click()
    assert avisos.confirmaciones == ["¿Quitar la marca de fallecido de Toby?"] * 2
    assert f.marca_estado.isHidden()


def test_editar_abre_su_dialogo(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    monkeypatch: pytest.MonkeyPatch,
):
    f = ventana.abrir(propietario).abrir_paciente(paciente.id)
    abiertos: list[bool] = []
    monkeypatch.setattr(f, "abrir_edicion", lambda: abiertos.append(True))
    f.boton_editar.click()
    assert abiertos == [True]


def test_dar_de_baja_y_reactivar_el_animal(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    avisos: AvisosFalsos,
):
    f = ventana.abrir(propietario).abrir_paciente(paciente.id)
    assert f.boton_baja.isEnabled() and not f.boton_reactivar.isEnabled()
    f.boton_baja.click()
    assert avisos.motivos == ["Motivo de la baja de Toby (opcional):"]
    assert f.marca_estado.text() == "DADO DE BAJA"
    assert not f.boton_baja.isEnabled() and f.boton_reactivar.isEnabled()
    with contexto.transaccion() as s:
        assert obtener_paciente(s, propietario, paciente.id).motivo_baja == "Se mudó"
    f.boton_reactivar.click()
    assert f.marca_estado.isHidden()


def test_cancelar_el_motivo_no_da_de_baja(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    avisos: AvisosFalsos,
):
    avisos.respuesta_motivo = None
    f = ventana.abrir(propietario).abrir_paciente(paciente.id)
    f.boton_baja.click()
    assert f.marca_estado.isHidden() and f.recargar() and f.marca_estado.isHidden()


def test_la_ficha_del_cliente_abierta_se_entera_del_cambio(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    sesion = ventana.abrir(propietario)
    ficha_cliente = sesion.abrir_cliente(cliente.id)
    sesion.abrir_paciente(paciente.id).boton_baja.click()
    assert ficha_cliente.tabla_animales.item(0, 5).text() == "DADO DE BAJA"


def test_sin_permiso_no_ve_acciones(
    qtbot: QtBot, ventana: VentanaDePrueba, empleado: Usuario, paciente: Paciente
):
    f = ventana.abrir(empleado).abrir_paciente(paciente.id)
    assert [b.isHidden() for b in _botones(f)] == [True] * 5


def test_error_del_servicio_se_muestra_sin_cerrar_la_ficha(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    paciente: Paciente,
    avisos: AvisosFalsos,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.PACIENTES_EDITAR])
    sesion = ventana.abrir(empleado)
    f = sesion.abrir_paciente(paciente.id)
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [])
    f.boton_baja.click()
    assert len(avisos.errores) == 1 and "permiso" in avisos.errores[0].lower()
    assert sesion.pestanas.currentWidget() is f
    assert f.boton_baja.isHidden() and f.marca_estado.isHidden()


def test_recarga_automatica_con_la_base_caida_no_abre_modales(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    avisos: AvisosFalsos,
    monkeypatch: pytest.MonkeyPatch,
):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_paciente(paciente.id)
    monkeypatch.setattr(contexto, "fabrica", base_caida)
    sesion.datos_modificados.emit()
    assert avisos.errores == []
    assert f.estado.text().startswith("No se pudo actualizar:")
    assert f.encabezado.text().startswith("Toby · Perro")


def _botones(f: FichaAnimal) -> tuple:
    return (
        f.boton_editar,
        f.boton_baja,
        f.boton_reactivar,
        f.boton_fallecido,
        f.boton_quitar_fallecido,
    )
