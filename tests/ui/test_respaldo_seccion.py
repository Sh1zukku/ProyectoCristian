"""Sección «Copia de seguridad en Drive» de la pantalla del propietario."""

from datetime import UTC, datetime

import pytest

from docvet.models.usuario import Usuario
from docvet.services.config_recordatorios import guardar_config
from docvet.services.respaldo import (
    ResultadoRespaldo,
    obtener_config_respaldo,
    respaldar_en_drive,
)
from docvet.ui.contexto import ContextoApp
from docvet.ui.recordatorios import RecordatoriosPestana
from docvet.ui.respaldador import Respaldador
from docvet.ui.respaldo import SeccionRespaldo
from docvet.ui.sesion_usuario import SesionUsuario
from tests.google_en_memoria import GoogleEnMemoria
from tests.ui.conftest import VentanaDePrueba
from tests.ui.test_sincronizador import CONFIG


@pytest.fixture
def sesion(ventana: VentanaDePrueba, propietario: Usuario) -> SesionUsuario:
    return ventana.abrir(propietario)


def seccion_de(sesion: SesionUsuario) -> SeccionRespaldo:
    sesion.abrir_recordatorios()
    pestana = sesion.pestanas.currentWidget()
    assert isinstance(pestana, RecordatoriosPestana)
    return pestana.seccion_respaldo


def con_script(contexto: ContextoApp, propietario: Usuario) -> None:
    with contexto.transaccion() as s:
        guardar_config(s, propietario, CONFIG)


def test_seccion_muestra_ultima_copia_y_error(
    contexto: ContextoApp, propietario: Usuario, sesion: SesionUsuario
):
    seccion = seccion_de(sesion)
    assert seccion.etiqueta_ultima.text() == "Todavía no se hizo ninguna"
    assert seccion.etiqueta_error.isHidden()
    with contexto.transaccion() as s:
        config = obtener_config_respaldo(s, propietario)
        config.ultima_copia = datetime(2026, 12, 10, 15, 30, tzinfo=UTC)
        config.ultimo_error = "No se pudo conectar con Google."
    sesion.respaldo_actualizado.emit()
    esperada = datetime(2026, 12, 10, 15, 30, tzinfo=UTC).astimezone()
    assert seccion.etiqueta_ultima.text() == f"Última copia: {esperada:%d/%m/%Y %H:%M}"
    assert seccion.etiqueta_error.isVisible()
    assert "No se pudo conectar con Google." in seccion.etiqueta_error.text()


def test_hacer_copia_ahora_sin_script_esta_deshabilitado(sesion: SesionUsuario):
    seccion = seccion_de(sesion)
    assert not seccion.boton_copiar.isEnabled()


def test_hacer_copia_ahora_sube_una_copia(
    ventana: VentanaDePrueba,
    contexto: ContextoApp,
    propietario: Usuario,
    sesion: SesionUsuario,
):
    con_script(contexto, propietario)
    google = GoogleEnMemoria()

    def respaldar(forzar: bool) -> ResultadoRespaldo:
        return respaldar_en_drive(
            contexto.fabrica,
            google.crear,
            lambda: pytest.fail("no usa pg_dump"),
            "postgresql://test/x_test",
            datetime.now(UTC),
            forzar=forzar,
            generar=lambda _url, ruta: (ruta.write_bytes(b"copia"), "0001")[1],
        )

    ventana.conectar_respaldador(Respaldador(contexto, respaldar))
    seccion = seccion_de(sesion)
    assert seccion.boton_copiar.isEnabled()
    seccion.boton_copiar.click()
    assert [contenido for _, contenido in google.respaldos] == [b"copia"]
    assert seccion.etiqueta_ultima.text().startswith("Última copia: ")
    assert seccion.etiqueta_estado.text() == ""
    assert seccion.boton_copiar.isEnabled()


def test_muestra_haciendo_la_copia_hasta_que_termina(
    contexto: ContextoApp, propietario: Usuario, sesion: SesionUsuario
):
    con_script(contexto, propietario)
    pedidas: list[bool] = []
    contexto.respaldar_ahora = lambda: pedidas.append(True)
    seccion = seccion_de(sesion)
    seccion.boton_copiar.click()
    assert pedidas == [True]
    assert seccion.etiqueta_estado.text() == "Haciendo la copia…"
    assert not seccion.boton_copiar.isEnabled()
    sesion.respaldo_actualizado.emit()
    assert seccion.etiqueta_estado.text() == ""
    assert seccion.boton_copiar.isEnabled()


def test_desmarcar_la_casilla_desactiva_la_copia(
    contexto: ContextoApp, propietario: Usuario, sesion: SesionUsuario
):
    con_script(contexto, propietario)
    seccion = seccion_de(sesion)
    assert seccion.casilla_activo.isChecked()
    seccion.casilla_activo.click()
    with contexto.transaccion() as s:
        assert not obtener_config_respaldo(s, propietario).activo
    assert not seccion.boton_copiar.isEnabled()
    seccion.casilla_activo.click()
    with contexto.transaccion() as s:
        assert obtener_config_respaldo(s, propietario).activo


def test_la_seccion_solo_la_ve_el_propietario(
    ventana: VentanaDePrueba, propietario: Usuario, empleado: Usuario
):
    assert ventana.accion_recordatorios.text() == "Recordatorios y copia"
    ventana.abrir(propietario)
    assert ventana.accion_recordatorios.isVisible()
    ventana.abrir(empleado)
    assert not ventana.accion_recordatorios.isVisible()
