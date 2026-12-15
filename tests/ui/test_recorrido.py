"""El recorrido de «Verificación» de docs/PLAN.md, desde la interfaz.

Usa los diálogos reales, completados sin ``exec()``.
"""

from collections.abc import Callable
from datetime import date
from pathlib import Path

from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.usuario import Usuario
from docvet.services.clientes import buscar_clientes
from docvet.services.clinica import listar_consultas
from docvet.services.estudios import listar_estudios
from docvet.services.usuarios import asignar_permisos
from docvet.ui.cliente_dialogo import ClienteDialogo
from docvet.ui.contexto import ContextoApp
from docvet.ui.estudio_dialogo import EstudioDialogo
from docvet.ui.paciente_dialogo import PacienteDialogo
from docvet.ui.sanidad_dialogo import SanidadDialogo
from docvet.ui.sanidad_tipos import TIPOS_SANITARIOS
from docvet.ui.sesion_usuario import SesionUsuario
from docvet.ui.widgets.fecha import fijar_fecha
from docvet.ui.widgets.tabla import elegir_id
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import ArchivosFalsos, AvisosFalsos

FECHA = date(2026, 12, 10)
PDF = b"%PDF-1.4\n%prueba\n"
PNG = b"\x89PNG\r\n\x1a\nprueba"


def guardar(dialogo: QDialog) -> None:
    dialogo.boton_guardar.click()
    assert dialogo.result() == QDialog.DialogCode.Accepted, dialogo.mensaje.text()


def cargar_animal(sesion: SesionUsuario, cliente_id: int, nombre: str, especie: str) -> int:
    dialogo = PacienteDialogo(sesion, cliente_id=cliente_id)
    dialogo.campo_nombre.setText(nombre)
    dialogo.campo_especie.setText(especie)
    guardar(dialogo)
    assert dialogo.paciente_id is not None
    return dialogo.paciente_id


def test_recorrido_de_la_verificacion_manual(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
    activar: Callable[[], None],
    tmp_path: Path,
):
    del_propietario = ventana.abrir(propietario)
    sesion = ventana.abrir(empleado)
    # Sin permisos solo ve los datos; con ellos, también carga.
    assert sesion.buscador.boton_nuevo_cliente.isHidden()
    with contexto.transaccion() as s:
        permisos = [p for p in Permiso if p is not Permiso.REGISTROS_ANULAR]
        asignar_permisos(s, propietario, empleado.id, permisos)
    activar()
    assert not sesion.buscador.boton_nuevo_cliente.isHidden()

    alta = ClienteDialogo(sesion)
    alta.campos["nombre"].setText("Ana")
    alta.campos["apellido"].setText("Pérez")
    guardar(alta)
    assert alta.cliente_id is not None
    toby = cargar_animal(sesion, alta.cliente_id, "Toby", "Perro")
    cargar_animal(sesion, alta.cliente_id, "Mishi", "Gato")
    assert sesion.abrir_cliente(alta.cliente_id).tabla_animales.rowCount() == 2
    # El propietario ya tenía abierta la ficha cuando el empleado empezó a cargar.
    ficha_propietario = del_propietario.abrir_paciente(toby)
    ficha = sesion.abrir_paciente(toby)

    for tipo in TIPOS_SANITARIOS:
        dialogo = SanidadDialogo(sesion, tipo, paciente_id=toby)
        for campo in tipo.campos:
            widget = dialogo.campos[campo.nombre]
            if campo.clase == "texto":
                widget.setText(f"{campo.etiqueta} de prueba")
            elif campo.clase == "fecha":
                fijar_fecha(widget, FECHA)
        guardar(dialogo)
        assert ficha.sanidad.tablas[tipo.titulo].tabla.rowCount() == 1

    ficha.clinica.boton_nueva.click()
    consulta = sesion.abrir_consulta(toby)
    consulta.campos["motivo_consulta"].setPlainText("Vómitos")
    consulta.campos["peso_kg"].setText("7,5")
    consulta.examen.boton_resto_normal.click()
    consulta.campos["diagnostico_provisorio"].setPlainText("Gastritis")
    consulta.campos["plan_terapeutico"].setPlainText("Dieta blanda")
    consulta.boton_guardar.click()
    assert sesion.pestanas.currentWidget() is ficha
    assert ("Peso (kg)", "7,5") in ficha.clinica.detalle.filas

    estudio = EstudioDialogo(sesion, paciente_id=toby)
    estudio.campo_descripcion.setPlainText("Radiografía de tórax")
    estudio.combo_consulta.setCurrentIndex(1)
    guardar(estudio)
    (tmp_path / "informe.pdf").write_bytes(PDF)
    (tmp_path / "placa.png").write_bytes(PNG)
    archivos.para_adjuntar = [tmp_path / "informe.pdf", tmp_path / "placa.png"]
    panel = ficha.estudios.archivos
    panel.boton_agregar.click()
    assert panel.tabla.rowCount() == 2

    # La sesión del propietario lo ve al activar su pestaña.
    assert ficha_propietario.estudios.lista.rowCount() == 0
    ventana.pestanas_usuarios.setCurrentWidget(del_propietario)
    activar()
    tablas = ficha_propietario.sanidad.tablas.values()
    assert [t.tabla.rowCount() for t in tablas] == [1, 1, 1]
    assert ficha_propietario.clinica.lista.rowCount() == 1
    panel = ficha_propietario.estudios.archivos
    assert panel.tabla.rowCount() == 2
    for fila in range(2):
        elegir_id(panel.tabla, ficha_propietario.estudios.elegido().adjuntos[fila].id)
        panel.boton_abrir.click()
    assert [ruta.read_bytes() for ruta in archivos.abiertos] == [PDF, PNG]
    assert [ruta.suffix for ruta in archivos.abiertos] == [".pdf", ".png"]

    with contexto.transaccion() as s:
        (cliente,) = buscar_clientes(s, propietario, "perez")
        registros = [cliente, *cliente.pacientes]
        for tipo in TIPOS_SANITARIOS:
            registros += tipo.listar(s, propietario, toby)
        registros += listar_consultas(s, propietario, toby)
        (guardado,) = listar_estudios(s, propietario, toby)
        registros += [guardado, *guardado.adjuntos]
        assert len(registros) == 10
        assert {r.created_by for r in registros} == {empleado.id}
        assert guardado.consulta_id is not None
    assert avisos.errores == [] and avisos.confirmaciones == []
