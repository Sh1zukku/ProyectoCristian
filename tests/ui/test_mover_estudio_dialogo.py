"""Mover un estudio a otro animal."""

from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QTreeWidgetItemIterator
from pytestqt.qtbot import QtBot

from docvet.models.clinica import Consulta
from docvet.models.estudios import Estudio
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import crear_cliente
from docvet.services.clinica import registrar_consulta
from docvet.services.esquemas import DatosCliente, DatosEstudio, DatosPaciente
from docvet.services.estudios import editar_estudio, obtener_estudio
from docvet.services.pacientes import crear_paciente, dar_de_baja_paciente
from docvet.ui.contexto import ContextoApp
from docvet.ui.mover_estudio_dialogo import MoverEstudioDialogo
from tests.ui.conftest import VentanaDePrueba, datos_consulta
from tests.ui.soporte import AvisosFalsos, base_caida


@pytest.fixture
def mishi(contexto: ContextoApp, propietario: Usuario) -> Paciente:
    """Un animal de otro cliente."""
    with contexto.transaccion() as s:
        otro = crear_cliente(s, propietario, DatosCliente(nombre="Raúl", apellido="Paz"))
        return crear_paciente(
            s, propietario, otro.id, DatosPaciente(nombre="Mishi", especie="Gato")
        )


@pytest.fixture
def consulta_de_mishi(contexto: ContextoApp, propietario: Usuario, mishi: Paciente) -> Consulta:
    with contexto.transaccion() as s:
        datos = datos_consulta(
            propietario, fecha_consulta=date(2026, 12, 8), motivo_consulta="Control"
        )
        return registrar_consulta(s, propietario, mishi.id, datos)


def elegir(dialogo: MoverEstudioDialogo, tipo: str, registro_id: int) -> None:
    arbol = dialogo.busqueda.resultados
    iterador = QTreeWidgetItemIterator(arbol)
    while (item := iterador.value()) is not None:
        if item.data(0, Qt.ItemDataRole.UserRole) == (tipo, registro_id):
            arbol.setCurrentItem(item)
            return
        iterador += 1
    raise AssertionError(f"No está en la lista: {tipo} {registro_id}")


def consultas(dialogo: MoverEstudioDialogo) -> list[str]:
    combo = dialogo.combo_consulta
    return [combo.itemText(i) for i in range(combo.count())]


def test_mover_con_consulta_del_destino(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    mishi: Paciente,
    consulta_de_mishi: Consulta,
):
    sesion = ventana.abrir(propietario)
    ficha_mishi = sesion.abrir_paciente(mishi.id)
    ficha_toby = sesion.abrir_paciente(estudio.paciente_id)
    d = MoverEstudioDialogo(sesion, estudio.id)
    assert d.etiqueta_estudio.text() == "Radiografía del 10/12/2026: Tórax"
    d.busqueda.campo_busqueda.setText("mishi")
    d.busqueda.buscar_ahora()
    elegir(d, "paciente", mishi.id)
    assert consultas(d) == ["Sin consulta", "08/12/2026 · Control"]
    d.combo_consulta.setCurrentIndex(1)
    d.campo_motivo.setPlainText("Era de Mishi")
    d.boton_mover.click()
    assert d.result() == QDialog.DialogCode.Accepted
    with contexto.transaccion() as s:
        movido = obtener_estudio(s, propietario, estudio.id)
        assert (movido.paciente_id, movido.consulta_id) == (mishi.id, consulta_de_mishi.id)
        (movimiento,) = movido.movimientos
        assert (movimiento.motivo, movimiento.created_by) == ("Era de Mishi", propietario.id)
    assert ficha_mishi.estudios.lista.rowCount() == 1
    assert ficha_toby.estudios.lista.rowCount() == 0


def test_sin_animal_elegido_no_se_puede_mover(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    mishi: Paciente,
):
    d = MoverEstudioDialogo(ventana.abrir(propietario), estudio.id)
    assert not d.boton_mover.isEnabled()
    elegir(d, "cliente", mishi.cliente_id)
    assert not d.boton_mover.isEnabled()
    elegir(d, "paciente", mishi.id)
    assert d.boton_mover.isEnabled()
    elegir(d, "cliente", mishi.cliente_id)
    assert not d.boton_mover.isEnabled()


def test_cambiar_de_animal_rearma_las_consultas(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    mishi: Paciente,
    consulta_de_mishi: Consulta,
):
    with contexto.transaccion() as s:
        datos = DatosPaciente(nombre="Luna", especie="Gato")
        luna = crear_paciente(s, propietario, mishi.cliente_id, datos)
    d = MoverEstudioDialogo(ventana.abrir(propietario), estudio.id)
    elegir(d, "paciente", mishi.id)
    d.combo_consulta.setCurrentIndex(1)
    elegir(d, "paciente", luna.id)
    assert consultas(d) == ["Sin consulta"] and d.combo_consulta.currentData() is None


def test_buscar_de_nuevo_lo_mismo_conserva_la_consulta_elegida(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    mishi: Paciente,
    consulta_de_mishi: Consulta,
):
    d = MoverEstudioDialogo(ventana.abrir(propietario), estudio.id)
    elegir(d, "paciente", mishi.id)
    d.combo_consulta.setCurrentIndex(1)
    d.busqueda.buscar_ahora()
    assert d.combo_consulta.currentData() == consulta_de_mishi.id and d.boton_mover.isEnabled()
    d.busqueda.campo_busqueda.setText("nadie")
    d.busqueda.buscar_ahora()
    assert consultas(d) == ["Sin consulta"] and not d.boton_mover.isEnabled()


def test_enter_en_el_buscador_no_mueve(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    mishi: Paciente,
):
    d = MoverEstudioDialogo(ventana.abrir(propietario), estudio.id)
    d.show()
    elegir(d, "paciente", mishi.id)
    d.campo_motivo.setPlainText("Era de Mishi")
    qtbot.keyClick(d.busqueda.campo_busqueda, Qt.Key.Key_Return)
    assert d.isVisible()
    with contexto.transaccion() as s:
        assert obtener_estudio(s, propietario, estudio.id).paciente_id == estudio.paciente_id


def test_sin_motivo(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    mishi: Paciente,
):
    d = MoverEstudioDialogo(ventana.abrir(propietario), estudio.id)
    elegir(d, "paciente", mishi.id)
    d.boton_mover.click()
    assert d.mensaje.text() == "Indicá el motivo del cambio de paciente."
    assert d.result() != QDialog.DialogCode.Accepted


def test_al_mismo_animal(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, estudio: Estudio
):
    d = MoverEstudioDialogo(ventana.abrir(propietario), estudio.id)
    elegir(d, "paciente", estudio.paciente_id)
    d.campo_motivo.setPlainText("x")
    d.boton_mover.click()
    assert d.mensaje.text() == "El estudio ya es de ese paciente."


def test_destino_dado_de_baja(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    mishi: Paciente,
):
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, mishi.id, None)
    d = MoverEstudioDialogo(ventana.abrir(propietario), estudio.id)
    elegir(d, "paciente", mishi.id)
    d.campo_motivo.setPlainText("x")
    d.boton_mover.click()
    assert d.mensaje.text() == (
        "El paciente de destino está dado de baja: reactivalo para pasarle el estudio."
    )


def test_conflicto_recargar_conserva_el_destino(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    mishi: Paciente,
    consulta_de_mishi: Consulta,
    avisos: AvisosFalsos,
):
    d = MoverEstudioDialogo(ventana.abrir(propietario), estudio.id)
    elegir(d, "paciente", mishi.id)
    d.combo_consulta.setCurrentIndex(1)
    d.campo_motivo.setPlainText("Era de Mishi")
    with contexto.transaccion() as s:
        datos = DatosEstudio(tipo=estudio.tipo, fecha=estudio.fecha, descripcion="Abdomen")
        editar_estudio(s, propietario, estudio.id, datos, version_esperada=1)
    d.boton_mover.click()
    assert avisos.botones == [("Recargar", "Seguir editando")]
    assert d.etiqueta_estudio.text() == "Radiografía del 10/12/2026: Abdomen"
    assert d.mensaje.text() == "" and d.campo_motivo.toPlainText() == "Era de Mishi"
    d.boton_mover.click()
    assert d.result() == QDialog.DialogCode.Accepted
    with contexto.transaccion() as s:
        movido = obtener_estudio(s, propietario, estudio.id)
        assert (movido.paciente_id, movido.consulta_id) == (mishi.id, consulta_de_mishi.id)


def test_base_caida_al_abrir(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
):
    sesion = ventana.abrir(propietario)
    contexto.fabrica = base_caida
    d = MoverEstudioDialogo(sesion, estudio.id)
    assert d.mensaje.text() and not d.boton_mover.isEnabled()
