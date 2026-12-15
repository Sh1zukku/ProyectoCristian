"""Archivos de un estudio: agregar, abrir, descargar, anular y eliminar."""

import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from sqlalchemy import text

from docvet.auth.permisos import Permiso
from docvet.models.estudios import Estudio
from docvet.models.usuario import Usuario
from docvet.services.adjuntos import agregar_adjunto
from docvet.services.estudios import anular_estudio, obtener_estudio
from docvet.services.pacientes import dar_de_baja_paciente
from docvet.services.usuarios import asignar_permisos, dar_de_baja
from docvet.ui.contexto import ContextoApp
from docvet.ui.panel_archivos import PanelArchivos
from docvet.ui.presentacion import formatear_fecha
from docvet.ui.widgets.tabla import elegir_id
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import ArchivosFalsos, AvisosFalsos, zona

HOY = formatear_fecha(date.today())


def abrir(ventana: VentanaDePrueba, usuario: Usuario, estudio: Estudio) -> PanelArchivos:
    ficha = ventana.abrir(usuario).abrir_paciente(estudio.paciente_id)
    ficha.secciones.setCurrentWidget(ficha.estudios)
    return ficha.estudios.archivos


def con_anulados(panel: PanelArchivos) -> None:
    ficha = panel.sesion.pestanas.currentWidget()
    ficha.estudios.casilla_anulados.setChecked(True)


def adjuntar(
    contexto: ContextoApp, actor: Usuario, estudio: Estudio, nombre: str, contenido: bytes = b"x"
) -> int:
    with contexto.transaccion() as s:
        return agregar_adjunto(s, actor, estudio.id, nombre, contenido, max_bytes=1000).id


def nombres(panel: PanelArchivos) -> list[str]:
    return [panel.tabla.item(f, 0).text() for f in range(panel.tabla.rowCount())]


def estado(panel: PanelArchivos, fila: int = 0) -> str:
    return panel.tabla.item(fila, 3).text()


def test_agregar_varios_y_uno_falla(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
    tmp_path: Path,
):
    contexto.settings = replace(contexto.settings, max_adjunto_bytes=10)
    (tmp_path / "a.txt").write_bytes(b"hola")
    (tmp_path / "grande.txt").write_bytes(b"x" * 11)
    (tmp_path / "b.txt").write_bytes(b"chau")
    archivos.para_adjuntar = [
        tmp_path / n for n in ("a.txt", "grande.txt", "no_existe.txt", "b.txt")
    ]
    panel = abrir(ventana, propietario, estudio)
    emisiones: list[int] = []
    panel.sesion.datos_modificados.connect(lambda: emisiones.append(1))
    panel.boton_agregar.click()
    assert nombres(panel) == ["a.txt", "b.txt"] and emisiones == [1]
    (aviso,) = avisos.errores
    assert aviso.startswith("No se agregaron estos archivos:\n\ngrande.txt: El archivo supera")
    assert aviso.endswith("\nno_existe.txt: no se pudo leer.")
    with contexto.transaccion() as s:
        adjunto = obtener_estudio(s, propietario, estudio.id).adjuntos[0]
        assert adjunto.created_by == propietario.id


def test_agregar_cancelado_no_hace_nada(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    avisos: AvisosFalsos,
):
    panel = abrir(ventana, propietario, estudio)
    emisiones: list[int] = []
    panel.sesion.datos_modificados.connect(lambda: emisiones.append(1))
    panel.boton_agregar.click()
    assert nombres(panel) == [] and avisos.errores == [] and emisiones == []


def test_agregar_repetido(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
    tmp_path: Path,
):
    ruta = tmp_path / "a.txt"
    ruta.write_bytes(b"hola")
    archivos.para_adjuntar = [ruta, ruta]
    panel = abrir(ventana, propietario, estudio)
    panel.boton_agregar.click()
    assert nombres(panel) == ["a.txt"]
    assert avisos.errores == [
        "No se agregaron estos archivos:\n\na.txt: Ese archivo ya está adjunto a este estudio."
    ]


def test_si_lo_dan_de_baja_en_el_medio_corta_sin_avisar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
    tmp_path: Path,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.ESTUDIOS_EDITAR])
    for nombre in ("a.txt", "b.txt"):
        (tmp_path / nombre).write_text(nombre)
    archivos.para_adjuntar = [tmp_path / "a.txt", tmp_path / "b.txt"]
    panel = abrir(ventana, empleado, estudio)
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    panel.boton_agregar.click()
    assert avisos.errores == [] and len(avisos.informes) == 1  # solo el aviso de la baja


def test_abrir_extrae_el_contenido(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "placa.jpg", b"imagen")
    panel = abrir(ventana, propietario, estudio)
    assert [panel.tabla.item(0, c).text() for c in range(4)] == ["placa.jpg", "6 B", HOY, ""]
    assert not panel.boton_abrir.isEnabled() and not panel.boton_descargar.isEnabled()
    elegir_id(panel.tabla, adjunto_id)
    panel.boton_abrir.click()
    panel.tabla.itemDoubleClicked.emit(panel.tabla.item(0, 1))
    assert [ruta.read_bytes() for ruta in archivos.abiertos] == [b"imagen", b"imagen"]
    assert archivos.abiertos[0].suffix == ".jpg"
    assert avisos.errores == []


def test_sin_un_programa_para_abrirlo(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "placa.dcm")
    panel = abrir(ventana, propietario, estudio)
    elegir_id(panel.tabla, adjunto_id)
    archivos.respuesta_abrir = False
    panel.boton_abrir.click()
    assert avisos.errores == [
        "No hay ningún programa para abrir este archivo. Descargalo y abrilo desde la carpeta."
    ]


def test_un_programa_no_se_abre(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "informe.pdf.exe")
    panel = abrir(ventana, propietario, estudio)
    elegir_id(panel.tabla, adjunto_id)
    panel.boton_abrir.click()
    assert archivos.abiertos == []
    assert avisos.informes == [
        "Por seguridad, DocVet no abre este tipo de archivo. Descargalo si confiás en su origen."
    ]


def test_archivo_corrupto_no_se_abre_ni_se_descarga(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
    tmp_path: Path,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "placa.jpg")
    with contexto.transaccion() as s:
        s.execute(
            text("UPDATE estudio_adjunto SET sha256 = :hash WHERE id = :id"),
            {"hash": "0" * 64, "id": adjunto_id},
        )
    archivos.destino = tmp_path / "salida.jpg"
    panel = abrir(ventana, propietario, estudio)
    elegir_id(panel.tabla, adjunto_id)
    panel.boton_abrir.click()
    panel.boton_descargar.click()
    assert len(avisos.errores) == 2
    assert all(e.startswith("El archivo está dañado: ") for e in avisos.errores)
    assert archivos.abiertos == [] and not archivos.destino.exists()


def test_descargar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    avisos: AvisosFalsos,
    tmp_path: Path,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "x.exe", b"contenido")
    panel = abrir(ventana, propietario, estudio)
    elegir_id(panel.tabla, adjunto_id)
    panel.boton_descargar.click()  # canceló
    assert archivos.nombres_sugeridos == ["x.exe"] and avisos.errores == []
    archivos.destino = tmp_path / "x.exe"
    panel.boton_descargar.click()
    assert archivos.destino.read_bytes() == b"contenido"
    archivos.destino = tmp_path / "no_existe" / "x.exe"
    panel.boton_descargar.click()
    assert avisos.errores == ["No se pudo guardar el archivo en esa carpeta."]


@pytest.mark.skipif(sys.platform != "win32", reason="La marca es de Windows")
def test_descargar_marca_el_archivo_como_de_internet(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    archivos: ArchivosFalsos,
    tmp_path: Path,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "x.exe", b"contenido")
    panel = abrir(ventana, propietario, estudio)
    elegir_id(panel.tabla, adjunto_id)
    archivos.destino = tmp_path / "x.exe"
    panel.boton_descargar.click()
    assert "ZoneId=3" in zona(archivos.destino)


def test_anular_y_mostrar_anulados(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    avisos: AvisosFalsos,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "placa.jpg")
    panel = abrir(ventana, propietario, estudio)
    elegir_id(panel.tabla, adjunto_id)
    avisos.respuesta_motivo = "De otro animal"
    panel.boton_anular.click()
    assert avisos.motivos == ["Motivo para anular «placa.jpg»:"]
    assert nombres(panel) == []
    con_anulados(panel)
    assert nombres(panel) == ["placa.jpg"]
    assert panel.tabla.item(0, 0).font().strikeOut()
    assert estado(panel) == f"Anulado el {HOY}: De otro animal"
    elegir_id(panel.tabla, adjunto_id)
    assert not panel.boton_anular.isEnabled() and panel.boton_abrir.isEnabled()


def test_eliminar_solo_el_propietario(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    estudio: Estudio,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, list(Permiso))
    assert abrir(ventana, empleado, estudio).boton_eliminar.isHidden()
    assert not abrir(ventana, propietario, estudio).boton_eliminar.isHidden()


def test_eliminar_exige_anularlo_antes(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
    avisos: AvisosFalsos,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "placa.jpg")
    panel = abrir(ventana, propietario, estudio)
    con_anulados(panel)
    elegir_id(panel.tabla, adjunto_id)
    assert not panel.boton_eliminar.isEnabled()
    panel.boton_anular.click()
    assert panel.boton_eliminar.isEnabled()  # sigue elegido

    avisos.respuesta_confirmar = False
    panel.boton_eliminar.click()
    assert estado(panel).startswith("Anulado")
    assert avisos.confirmaciones == ["¿Eliminar «placa.jpg»? Su contenido no se puede recuperar."]
    assert avisos.botones == [("Eliminar", None)]

    avisos.respuesta_confirmar = True
    avisos.respuesta_motivo = "Datos privados"
    panel.boton_eliminar.click()
    assert estado(panel) == f"Eliminado el {HOY}: Datos privados"
    botones = (panel.boton_eliminar, panel.boton_abrir, panel.boton_descargar, panel.boton_anular)
    assert not any(boton.isEnabled() for boton in botones)


def test_estudio_anulado_muestra_sus_archivos_sin_agregar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "placa.jpg")
    with contexto.transaccion() as s:
        anular_estudio(s, propietario, estudio.id, "Repetido")
    panel = abrir(ventana, propietario, estudio)
    assert nombres(panel) == []
    con_anulados(panel)
    assert nombres(panel) == ["placa.jpg"]
    elegir_id(panel.tabla, adjunto_id)
    assert not panel.boton_agregar.isEnabled() and not panel.boton_anular.isEnabled()
    assert panel.boton_abrir.isEnabled() and panel.boton_eliminar.isEnabled()


def test_sin_permisos_se_puede_abrir_y_descargar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    estudio: Estudio,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "placa.jpg")
    panel = abrir(ventana, empleado, estudio)
    elegir_id(panel.tabla, adjunto_id)
    assert panel.boton_agregar.isHidden() and panel.boton_anular.isHidden()
    assert panel.boton_abrir.isEnabled() and panel.boton_descargar.isEnabled()


def test_animal_dado_de_baja_no_admite_archivos(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    estudio: Estudio,
):
    adjunto_id = adjuntar(contexto, propietario, estudio, "placa.jpg")
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, estudio.paciente_id, None)
    panel = abrir(ventana, propietario, estudio)
    elegir_id(panel.tabla, adjunto_id)
    assert not panel.boton_agregar.isEnabled() and panel.boton_anular.isEnabled()


def test_sin_estudio_elegido_no_hay_acciones(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente
):
    ficha = ventana.abrir(propietario).abrir_paciente(paciente.id)
    panel = ficha.estudios.archivos
    botones = (
        panel.boton_agregar,
        panel.boton_abrir,
        panel.boton_descargar,
        panel.boton_anular,
        panel.boton_eliminar,
    )
    assert not any(boton.isEnabled() for boton in botones)
    assert panel.tabla.rowCount() == 0
