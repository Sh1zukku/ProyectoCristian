"""El recorrido de «Verificación» de docs/PLAN.md, desde la interfaz.

Usa los diálogos reales, completados sin ``exec()``.
"""

from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.usuario import Usuario
from docvet.services.clientes import buscar_clientes
from docvet.services.clinica import listar_consultas
from docvet.services.estudios import listar_estudios
from docvet.services.usuarios import asignar_permisos
from docvet.services.whatsapp import avisos_whatsapp
from docvet.ui import sesion_usuario
from docvet.ui.avisos_anteriores_dialogo import AvisosAnterioresDialogo
from docvet.ui.cliente_dialogo import ClienteDialogo
from docvet.ui.contexto import ContextoApp
from docvet.ui.estudio_dialogo import EstudioDialogo
from docvet.ui.paciente_dialogo import FallecimientoDialogo, PacienteDialogo
from docvet.ui.recordatorios import RecordatoriosPestana
from docvet.ui.sanidad_dialogo import SanidadDialogo
from docvet.ui.sanidad_tipos import TIPOS_SANITARIOS, VACUNAS
from docvet.ui.sesion_usuario import SesionUsuario
from docvet.ui.sincronizador import Sincronizador
from docvet.ui.widgets.fecha import fijar_fecha
from docvet.ui.widgets.tabla import elegir_id
from tests.google_en_memoria import GoogleEnMemoria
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


def cargar_vacuna(
    sesion: SesionUsuario,
    paciente_id: int,
    nombre: str,
    proxima: date,
    vacuna_id: int | None = None,
    aplicada: date | None = None,
) -> int:
    dialogo = SanidadDialogo(sesion, VACUNAS, paciente_id=paciente_id, registro_id=vacuna_id)
    dialogo.campos["nombre_comercial"].setText(nombre)
    fijar_fecha(dialogo.campos["fecha_aplicacion"], aplicada or date.today())
    dialogo.campos["fecha_proxima_dosis"].fijar(proxima)
    guardar(dialogo)
    assert dialogo.registro_id is not None
    return dialogo.registro_id


def test_recorrido_de_un_recordatorio(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    monkeypatch: pytest.MonkeyPatch,
):
    google = GoogleEnMemoria()
    ventana.conectar(Sincronizador(contexto, google.crear))
    sesion = ventana.abrir(propietario)

    config = RecordatoriosPestana(sesion, google.crear)
    qtbot.addWidget(config)
    config.casilla_activo.setChecked(True)
    config.campo_url.setText("https://script.google.com/macros/s/una/exec")
    config.campo_nombre.setText("San Roque")
    config.boton_guardar.click()
    assert config.informe.text() == "Se guardaron los cambios."

    alta = ClienteDialogo(sesion)
    alta.campos["nombre"].setText("Ana")
    alta.campos["apellido"].setText("Pérez")
    alta.campos["correo"].setText("ana@ejemplo.com")
    alta.campos["telefono"].setText("11 5555-1234")
    alta.casilla_recordatorios.setChecked(True)
    guardar(alta)
    assert alta.cliente_id is not None
    toby = cargar_animal(sesion, alta.cliente_id, "Toby", "Perro")

    def programados() -> list[tuple[str, date]]:
        return [(aviso.correo, aviso.fecha) for aviso in google.avisos.values()]

    proxima = date.today() + timedelta(days=30)
    quintuple = cargar_vacuna(sesion, toby, "Quíntuple", proxima)
    assert programados() == [("ana@ejemplo.com", proxima)]

    semana = timedelta(days=7)
    cargar_vacuna(sesion, toby, "Quíntuple", proxima + semana, quintuple)
    assert programados() == [("ana@ejemplo.com", proxima + semana)]

    def cancelar_el_anterior(dialogo: AvisosAnterioresDialogo) -> int:
        dialogo.lista.item(0).setCheckState(Qt.CheckState.Checked)
        dialogo.boton_cancelar_avisos.click()
        return dialogo.result()

    monkeypatch.setattr(sesion_usuario.AvisosAnterioresDialogo, "exec", cancelar_el_anterior)
    cargar_vacuna(sesion, toby, "Antirrábica", proxima + 2 * semana)
    assert programados() == [("ana@ejemplo.com", proxima + 2 * semana)]

    ficha = sesion.abrir_paciente(toby)
    tabla = ficha.sanidad.tablas[VACUNAS.titulo].tabla
    estados = {tabla.item(f, 1).text(): tabla.item(f, 5).text() for f in range(tabla.rowCount())}
    assert estados == {"Antirrábica": "Programado", "Quíntuple": "No"}

    guardar(FallecimientoDialogo(sesion, toby))
    assert programados() == []
    assert google.enviados == {}

    # WhatsApp: el cliente quiere recordatorios por ambos canales y hay un control hoy.
    mishi = cargar_animal(sesion, alta.cliente_id, "Mishi", "Gato")
    cargar_vacuna(
        sesion, mishi, "Triple felina", date.today(), aplicada=date.today() - timedelta(days=365)
    )
    pestana = sesion.abrir_recordatorios_del_dia()
    pestana.ver_hoy()
    assert pestana.tabla.rowCount() == 1
    assert pestana.tabla.item(0, 0).text().startswith("Pérez")
    assert pestana.boton_enviar(0) is not None
    assert not pestana.casilla_enviado(0).isChecked()
    pestana.casilla_enviado(0).click()
    with contexto.transaccion() as s:
        (aviso,) = avisos_whatsapp(s, propietario, date.today(), date.today())
        assert aviso.enviado
    assert pestana.casilla_enviado(0).isChecked()
