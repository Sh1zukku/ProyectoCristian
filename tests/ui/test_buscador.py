"""Buscador de clientes y animales del panel izquierdo."""

from collections.abc import Callable
from datetime import date

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import buscar_clientes, crear_cliente, dar_de_baja_cliente
from docvet.services.esquemas import DatosCliente
from docvet.services.pacientes import dar_de_baja_paciente, marcar_fallecido
from docvet.services.usuarios import asignar_permisos, dar_de_baja
from docvet.ui.buscador import AVISO_LIMITE, LIMITE_RESULTADOS, Buscador
from docvet.ui.cliente_dialogo import ClienteDialogo
from docvet.ui.contexto import ContextoApp
from docvet.ui.sesion_usuario import MENSAJE_BAJA
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, base_caida

LAURA = "Gómez, Laura · 11-4455-6677"


def _textos(b: Buscador) -> list[tuple[str, list[str]]]:
    raiz = b.resultados.invisibleRootItem()
    clientes = [raiz.child(i) for i in range(raiz.childCount())]
    return [(c.text(0), [c.child(j).text(0) for j in range(c.childCount())]) for c in clientes]


def _crear(contexto: ContextoApp, actor: Usuario, *apellidos: str) -> list[int]:
    with contexto.transaccion() as s:
        return [
            crear_cliente(s, actor, DatosCliente(nombre="Ana", apellido=apellido)).id
            for apellido in apellidos
        ]


def test_al_abrir_lista_clientes_con_sus_animales(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    sesion = ventana.abrir(propietario)
    assert sesion.panel_izquierdo is sesion.buscador
    assert _textos(sesion.buscador) == [(LAURA, ["Toby"])]
    assert sesion.buscador.resultados.topLevelItem(0).isExpanded()


def test_busca_al_dejar_de_escribir(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    _crear(contexto, propietario, "Pérez")
    b = ventana.abrir(propietario).buscador
    qtbot.keyClicks(b.campo_busqueda, "pere")
    assert len(_textos(b)) == 2  # todavía no buscó
    qtbot.waitUntil(lambda: [t for t, _ in _textos(b)] == ["Pérez, Ana"], timeout=2000)


def test_dados_de_baja_solo_con_la_casilla(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    with contexto.transaccion() as s:
        dar_de_baja_cliente(s, propietario, cliente.id)
    b = ventana.abrir(propietario).buscador
    assert _textos(b) == []
    b.casilla_inactivos.setChecked(True)
    assert _textos(b) == [(f"{LAURA} (dado de baja)", [])]


def test_animal_fallecido_y_dado_de_baja_marcado(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        marcar_fallecido(s, propietario, paciente.id, True, date(2026, 12, 1))
    b = ventana.abrir(propietario).buscador
    assert _textos(b) == [(LAURA, ["Toby (fallecido)"])]
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, paciente.id)
    b.buscar_ahora()
    assert _textos(b) == [(LAURA, ["Toby (fallecido) (dado de baja)"])]


def test_doble_clic_abre_cliente_y_animal(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    sesion = ventana.abrir(propietario)
    item_cliente = sesion.buscador.resultados.topLevelItem(0)
    sesion.buscador.resultados.itemDoubleClicked.emit(item_cliente, 0)
    sesion.buscador.resultados.itemDoubleClicked.emit(item_cliente.child(0), 0)
    titulos = [sesion.pestanas.tabText(i) for i in range(sesion.pestanas.count())]
    assert titulos == ["Recordatorios de hoy", "Gómez, Laura", "Toby (Gómez)"]


def test_enter_abre_el_elegido(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, cliente: Cliente
):
    sesion = ventana.abrir(propietario)
    arbol = sesion.buscador.resultados
    arbol.setCurrentItem(arbol.topLevelItem(0))
    qtbot.keyClick(arbol, Qt.Key.Key_Return)
    assert sesion.pestanas.tabText(1) == "Gómez, Laura"


@pytest.mark.parametrize(
    ("cantidad", "aviso"), [(LIMITE_RESULTADOS - 1, ""), (LIMITE_RESULTADOS, AVISO_LIMITE)]
)
def test_limite_de_resultados_avisa(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cantidad: int,
    aviso: str,
):
    _crear(contexto, propietario, *(f"Apellido {i:02}" for i in range(cantidad)))
    b = ventana.abrir(propietario).buscador
    assert len(_textos(b)) == cantidad
    assert b.estado.text() == aviso


def test_nuevo_cliente_abre_su_ficha_y_aparece_en_la_lista(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    monkeypatch: pytest.MonkeyPatch,
):
    sesion = ventana.abrir(propietario)

    def crear() -> int:
        cliente_id = _crear(contexto, propietario, "Pérez")[0]
        sesion.datos_modificados.emit()
        return cliente_id

    monkeypatch.setattr(sesion.buscador, "abrir_nuevo_cliente", crear)
    sesion.buscador.boton_nuevo_cliente.click()
    assert sesion.pestanas.tabText(sesion.pestanas.currentIndex()) == "Pérez, Ana"
    assert "Pérez, Ana" in [t for t, _ in _textos(sesion.buscador)]


def test_cancelar_el_alta_no_abre_nada(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    monkeypatch: pytest.MonkeyPatch,
):
    sesion = ventana.abrir(propietario)
    monkeypatch.setattr(sesion.buscador, "abrir_nuevo_cliente", lambda: None)
    sesion.buscador.boton_nuevo_cliente.click()
    assert sesion.pestanas.count() == 1


def test_nuevo_cliente_segun_el_permiso(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    activar: Callable[[], None],
):
    b = ventana.abrir(empleado).buscador
    assert b.boton_nuevo_cliente.isHidden()
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])
    activar()
    assert not b.boton_nuevo_cliente.isHidden()


def test_lo_que_guarda_otra_sesion_aparece_al_volver_a_su_pestana(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])
    sesion_dueno, sesion_emp = ventana.abrir(propietario), ventana.abrir(empleado)
    for sesion, apellido in ((sesion_dueno, "Pérez"), (sesion_emp, "Ríos")):
        d = ClienteDialogo(sesion)
        d.campos["nombre"].setText("Ana")
        d.campos["apellido"].setText(apellido)
        d.boton_guardar.click()
    ventana.pestanas_usuarios.setCurrentWidget(sesion_dueno)
    assert [t for t, _ in _textos(sesion_dueno.buscador)] == ["Pérez, Ana", "Ríos, Ana"]
    with contexto.transaccion() as s:
        creados = {c.apellido: c.created_by for c in buscar_clientes(s, propietario, "ana")}
    assert creados == {"Pérez": propietario.id, "Ríos": empleado.id}


def test_al_recargar_conserva_el_elegido_y_el_desplazamiento(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    activar: Callable[[], None],
):
    """La lista se recarga cada vez que se activa la ventana: no tiene que saltar."""
    _crear(contexto, propietario, *(f"Apellido {i:02}" for i in range(45)))
    b = ventana.abrir(propietario).buscador
    barra = b.resultados.verticalScrollBar()
    b.resultados.setCurrentItem(b.resultados.topLevelItem(40))
    b.resultados.doItemsLayout()
    barra.setValue(barra.maximum())
    antes = barra.value()
    assert antes > 0
    activar()
    assert b.resultados.currentItem().text(0) == "Apellido 40, Ana"
    assert barra.value() == antes


def test_una_busqueda_nueva_empieza_arriba(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    _crear(contexto, propietario, *(f"Apellido {i:02}" for i in range(45)))
    b = ventana.abrir(propietario).buscador
    b.resultados.doItemsLayout()
    b.resultados.verticalScrollBar().setValue(b.resultados.verticalScrollBar().maximum())
    b.campo_busqueda.setText("ana")
    b.buscar_ahora()
    assert b.resultados.verticalScrollBar().value() == 0


def test_busqueda_con_la_base_caida_no_abre_modales(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    avisos: AvisosFalsos,
    monkeypatch: pytest.MonkeyPatch,
):
    b = ventana.abrir(propietario).buscador
    with monkeypatch.context() as m:
        m.setattr(contexto, "fabrica", base_caida)
        b.buscar_ahora()
    assert avisos.errores == []
    assert b.estado.text().startswith("No se pudo buscar:")
    assert [t for t, _ in _textos(b)] == [LAURA]  # queda lo que había
    b.buscar_ahora()
    assert b.estado.text() == ""


def test_entrar_justo_cuando_lo_dan_de_baja_no_deja_una_pestana_muerta(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    sesion_dueno = ventana.abrir(propietario)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    ventana.abrir(empleado)
    assert avisos.informes == [MENSAJE_BAJA]
    assert ventana.sesiones() == [sesion_dueno]


def test_el_buscador_arranca_mas_angosto_que_las_fichas(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    sesion = ventana.abrir(propietario)
    qtbot.waitUntil(lambda: sesion.pestanas.width() > 0, timeout=2000)
    assert 250 <= sesion.buscador.width() < sesion.pestanas.width() / 1.5


def test_la_ayuda_de_un_cliente_no_interpreta_html(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    _crear(contexto, propietario, "<b>Paz</b>")
    item = ventana.abrir(propietario).buscador.resultados.topLevelItem(0)
    assert item.text(0) == "<b>Paz</b>, Ana"
    assert "&lt;b&gt;Paz&lt;/b&gt;, Ana" in item.toolTip(0)
