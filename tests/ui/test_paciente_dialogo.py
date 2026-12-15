"""Alta y edición de animales, y marca de fallecimiento."""

from datetime import date

import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente, Sexo
from docvet.models.usuario import Usuario
from docvet.services.clientes import dar_de_baja_cliente
from docvet.services.esquemas import DatosPaciente
from docvet.services.pacientes import crear_paciente, obtener_paciente
from docvet.ui.contexto import ContextoApp
from docvet.ui.paciente_dialogo import (
    ETIQUETAS_PACIENTE,
    FallecimientoDialogo,
    PacienteDialogo,
)
from tests.ui.conftest import VentanaDePrueba


def _leer(contexto: ContextoApp, actor: Usuario, paciente_id: int | None) -> Paciente:
    assert paciente_id is not None
    with contexto.transaccion() as s:
        return obtener_paciente(s, actor, paciente_id)


def test_hay_etiqueta_para_cada_campo():
    assert set(ETIQUETAS_PACIENTE) == set(DatosPaciente.model_fields)


def test_nuevo_animal_con_fecha_de_nacimiento(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    sesion = ventana.abrir(propietario)
    avisos_de_cambio: list[bool] = []
    sesion.datos_modificados.connect(lambda: avisos_de_cambio.append(True))
    d = PacienteDialogo(sesion, cliente_id=cliente.id)
    assert d.windowTitle() == "Nuevo animal"
    d.campo_nombre.setText("Mishi")
    d.campo_especie.setText("Gato")
    d.combo_sexo.setCurrentIndex(d.combo_sexo.findData(Sexo.HEMBRA))
    d.opcion_nacimiento.setChecked(True)
    d.campo_nacimiento.setDate(QDate(2022, 3, 10))
    d.boton_guardar.click()
    assert d.result() == QDialog.DialogCode.Accepted
    assert avisos_de_cambio == [True]
    p = _leer(contexto, propietario, d.paciente_id)
    assert (p.cliente_id, p.sexo) == (cliente.id, Sexo.HEMBRA)
    assert p.fecha_nacimiento == date(2022, 3, 10)
    assert p.edad_declarada_anios is None


def test_nuevo_animal_sin_tocar_las_opciones_queda_sin_datos_inventados(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    d = PacienteDialogo(ventana.abrir(propietario), cliente_id=cliente.id)
    d.campo_nombre.setText("Mishi")
    d.campo_especie.setText("Gato")
    d.boton_guardar.click()
    p = _leer(contexto, propietario, d.paciente_id)
    assert (p.sexo, p.castrado) == (Sexo.DESCONOCIDO, None)
    assert (p.fecha_nacimiento, p.edad_declarada_anios) == (None, None)


def test_edad_aproximada_se_declara_hoy(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    d = PacienteDialogo(ventana.abrir(propietario), cliente_id=cliente.id)
    d.campo_nombre.setText("Mishi")
    d.campo_especie.setText("Gato")
    d.opcion_edad_declarada.setChecked(True)
    d.campo_anios.setValue(3)
    d.campo_meses.setValue(2)
    d.boton_guardar.click()
    p = _leer(contexto, propietario, d.paciente_id)
    assert (p.edad_declarada_anios, p.edad_declarada_meses) == (3, 2)
    assert p.edad_declarada_fecha == date.today()
    assert p.fecha_nacimiento is None


def test_solo_se_habilitan_los_campos_de_la_edad_elegida(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, cliente: Cliente
):
    d = PacienteDialogo(ventana.abrir(propietario), cliente_id=cliente.id)

    def habilitados() -> tuple[bool, bool, bool]:
        return (
            d.campo_nacimiento.isEnabled(),
            d.campo_anios.isEnabled(),
            d.campo_meses.isEnabled(),
        )

    assert d.opcion_sin_edad.isChecked()
    assert habilitados() == (False, False, False)
    d.opcion_nacimiento.setChecked(True)
    assert habilitados() == (True, False, False)
    d.opcion_edad_declarada.setChecked(True)
    assert habilitados() == (False, True, True)


@pytest.mark.parametrize(("anios", "declarada"), [(5, date(2024, 1, 1)), (6, None)])
def test_la_edad_declarada_conserva_su_fecha_si_no_se_la_toca(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    anios: int,
    declarada: date | None,
):
    datos = DatosPaciente(
        nombre="Mishi",
        especie="Gato",
        edad_declarada_anios=5,
        edad_declarada_fecha=date(2024, 1, 1),
    )
    with contexto.transaccion() as s:
        paciente_id = crear_paciente(s, propietario, cliente.id, datos).id
    d = PacienteDialogo(ventana.abrir(propietario), paciente_id=paciente_id)
    assert d.opcion_edad_declarada.isChecked() and d.campo_anios.value() == 5
    d.campo_color.setText("Negro")
    d.campo_anios.setValue(anios)
    d.boton_guardar.click()
    p = _leer(contexto, propietario, paciente_id)
    assert (p.color, p.edad_declarada_anios) == ("Negro", anios)
    assert p.edad_declarada_fecha == (declarada or date.today())


def test_editar_muestra_lo_que_hay_en_la_base(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    d = PacienteDialogo(ventana.abrir(propietario), paciente_id=paciente.id)
    assert d.windowTitle() == "Editar animal"
    assert d.campo_nombre.text() == "Toby"
    assert d.combo_sexo.currentData() == Sexo.MACHO
    assert d.opcion_nacimiento.isChecked()
    assert d.campo_nacimiento.date() == QDate(2019, 9, 1)
    assert d.combo_castrado.currentData() is True


def test_guardar_sin_tocar_nada_no_cambia_los_datos(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    PacienteDialogo(ventana.abrir(propietario), paciente_id=paciente.id).boton_guardar.click()
    p = _leer(contexto, propietario, paciente.id)
    for campo in DatosPaciente.model_fields:
        assert getattr(p, campo) == getattr(paciente, campo), campo


def test_sin_especie_no_llama_al_servicio(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, cliente: Cliente
):
    d = PacienteDialogo(ventana.abrir(propietario), cliente_id=cliente.id)
    d.campo_nombre.setText("Mishi")
    d.boton_guardar.click()
    assert d.mensaje.text() == "Especie: es obligatorio."
    assert d.paciente_id is None


def test_cliente_dado_de_baja_muestra_el_error_del_servicio(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    with contexto.transaccion() as s:
        dar_de_baja_cliente(s, propietario, cliente.id)
    d = PacienteDialogo(ventana.abrir(propietario), cliente_id=cliente.id)
    d.campo_nombre.setText("Mishi")
    d.campo_especie.setText("Gato")
    d.boton_guardar.click()
    assert d.mensaje.text() == "No se pueden agregar animales a un cliente dado de baja."
    assert d.result() != QDialog.DialogCode.Accepted


def test_editar_un_animal_que_no_se_puede_leer_no_deja_guardar(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = PacienteDialogo(ventana.abrir(propietario), paciente_id=999_999)
    assert d.mensaje.text() == "No existe el paciente 999999."
    assert not d.boton_guardar.isEnabled()


def test_marcar_fallecido_con_la_fecha_elegida(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    sesion = ventana.abrir(propietario)
    avisos_de_cambio: list[bool] = []
    sesion.datos_modificados.connect(lambda: avisos_de_cambio.append(True))
    d = FallecimientoDialogo(sesion, paciente.id)
    assert d.campo_fecha.date().toPython() == date.today()
    d.campo_fecha.setDate(QDate(2026, 12, 1))
    d.boton_guardar.click()
    assert d.result() == QDialog.DialogCode.Accepted
    assert avisos_de_cambio == [True]
    p = _leer(contexto, propietario, paciente.id)
    assert (p.fallecido, p.fecha_fallecimiento) == (True, date(2026, 12, 1))


def test_fallecimiento_antes_del_nacimiento_muestra_el_error(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    d = FallecimientoDialogo(ventana.abrir(propietario), paciente.id)
    d.campo_fecha.setDate(QDate(2019, 1, 1))
    d.boton_guardar.click()
    assert d.mensaje.text() == "La fecha de fallecimiento es anterior al nacimiento."
    assert d.result() != QDialog.DialogCode.Accepted


def test_la_edad_declarada_aclara_de_cuando_es(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
):
    """La ficha muestra la edad de hoy; el diálogo, la que se declaró ese día."""
    datos = DatosPaciente(
        nombre="Mishi",
        especie="Gato",
        edad_declarada_anios=5,
        edad_declarada_fecha=date(2024, 1, 1),
    )
    with contexto.transaccion() as s:
        mishi_id = crear_paciente(s, propietario, cliente.id, datos).id
    sesion = ventana.abrir(propietario)
    d = PacienteDialogo(sesion, paciente_id=mishi_id)
    assert d.ayuda_edad.text() == "(al 01/01/2024)"
    d.campo_anios.setValue(6)
    assert d.ayuda_edad.text() == "(a hoy)"
    d.campo_anios.setValue(5)
    assert d.ayuda_edad.text() == "(al 01/01/2024)"
    assert PacienteDialogo(sesion, paciente_id=paciente.id).ayuda_edad.text() == "(a hoy)"
