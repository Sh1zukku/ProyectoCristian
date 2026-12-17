"""Cuándo se comunica DocVet con Google, sin demorar ni interrumpir a quien lo usa."""

from datetime import UTC, date, datetime, timedelta

import pytest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import editar_cliente
from docvet.services.config_recordatorios import guardar_config, obtener_config
from docvet.services.esquemas import DatosRecordatorios, DatosVacuna
from docvet.services.sanidad import registrar_vacuna
from docvet.services.sincronizacion import Resumen
from docvet.ui import sincronizador as modulo
from docvet.ui.contexto import ContextoApp
from docvet.ui.sincronizador import Sincronizador
from tests.google_en_memoria import GoogleEnMemoria
from tests.ui.conftest import DATOS_CLIENTE, VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, EjecutorDiferido

PROXIMA = date.today() + timedelta(days=30)
CONFIG = DatosRecordatorios(
    activo=True,
    url="https://script.google.com/macros/s/una/exec",
    nombre_veterinaria="San Roque",
)
LISTO = Resumen(comunicado=True, ocupado=False, cambios=0, pendientes=0, error=None)
OCUPADO = Resumen(comunicado=False, ocupado=True, cambios=0, pendientes=0, error=None)


@pytest.fixture
def google() -> GoogleEnMemoria:
    return GoogleEnMemoria()


@pytest.fixture
def sincronizador(
    contexto: ContextoApp, ventana: VentanaDePrueba, google: GoogleEnMemoria
) -> Sincronizador:
    sincronizador = Sincronizador(contexto, google.crear)
    ventana.conectar(sincronizador)
    return sincronizador


@pytest.fixture
def vacuna_proxima(
    contexto: ContextoApp, propietario: Usuario, cliente: Cliente, paciente: Paciente
) -> None:
    """Recordatorios configurados y una vacuna con su aviso por programar."""
    with contexto.transaccion() as s:
        guardar_config(s, propietario, CONFIG)
        datos = DATOS_CLIENTE.model_copy(update={"correo": "laura@ejemplo.com"})
        editar_cliente(s, propietario, cliente.id, datos)
        vacuna = DatosVacuna(
            nombre_comercial="Quíntuple",
            fecha_aplicacion=date.today(),
            fecha_proxima_dosis=PROXIMA,
        )
        registrar_vacuna(s, propietario, paciente.id, vacuna)


class ServicioFalso:
    """Reemplaza ``sincronizar``: cuenta las llamadas y da las respuestas indicadas."""

    def __init__(self) -> None:
        self.llamadas = 0
        self.respuestas: list[Resumen | Exception] = []

    def __call__(self, *_: object) -> Resumen:
        self.llamadas += 1
        respuesta = self.respuestas.pop(0) if self.respuestas else LISTO
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


@pytest.fixture
def servicio(monkeypatch: pytest.MonkeyPatch) -> ServicioFalso:
    servicio = ServicioFalso()
    monkeypatch.setattr(modulo, "sincronizar", servicio)
    return servicio


@pytest.fixture
def ejecutor(contexto: ContextoApp) -> EjecutorDiferido:
    contexto.ejecutor = EjecutorDiferido()
    return contexto.ejecutor


def test_al_iniciar_se_comunica_y_lo_repite_cada_quince_minutos(
    sincronizador: Sincronizador, google: GoogleEnMemoria, vacuna_proxima: None
):
    sincronizador.iniciar()
    assert len(google.avisos) == 1
    assert sincronizador.reloj.isActive()
    assert sincronizador.reloj.interval() == 15 * 60 * 1000
    sincronizador.reloj.timeout.emit()
    assert len(google.pedidos) == 2


def test_guardar_en_la_interfaz_pide_sincronizar(
    ventana: VentanaDePrueba,
    propietario: Usuario,
    sincronizador: Sincronizador,
    google: GoogleEnMemoria,
    vacuna_proxima: None,
):
    sesion = ventana.abrir(propietario)
    assert google.pedidos == []
    sesion.datos_modificados.emit()
    assert len(google.avisos) == 1


def test_pedidos_durante_uno_en_curso_se_juntan(
    ejecutor: EjecutorDiferido, sincronizador: Sincronizador, servicio: ServicioFalso
):
    sincronizador.pedir()
    for _ in range(3):
        sincronizador.pedir()
    assert len(ejecutor.tareas) == 1
    ejecutor.correr_una()
    assert len(ejecutor.tareas) == 1
    ejecutor.correr_una()
    assert ejecutor.tareas == [] and servicio.llamadas == 2


def test_ocupado_reintenta(sincronizador: Sincronizador, servicio: ServicioFalso):
    servicio.respuestas = [OCUPADO]
    sincronizador.pedir()
    assert sincronizador.reintento.isActive()
    assert sincronizador.reintento.interval() == 30 * 1000
    sincronizador.reintento.timeout.emit()
    assert servicio.llamadas == 2


def test_un_error_inesperado_no_abre_un_modal(
    sincronizador: Sincronizador,
    servicio: ServicioFalso,
    avisos: AvisosFalsos,
    caplog: pytest.LogCaptureFixture,
):
    servicio.respuestas = [RuntimeError("se rompió")]
    sincronizador.pedir()
    assert avisos.errores == []
    assert "se rompió" in caplog.text
    sincronizador.pedir()  # no quedó trabado
    assert servicio.llamadas == 2


def test_al_terminar_se_recargan_las_fichas_sin_bucle(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    sincronizador: Sincronizador,
    google: GoogleEnMemoria,
    vacuna_proxima: None,
):
    sesion = ventana.abrir(propietario)
    avisadas: list[bool] = []
    sesion.recordatorios_actualizados.connect(lambda: avisadas.append(True))
    sincronizador.pedir()
    assert (len(avisadas), len(google.pedidos)) == (1, 1)
    sincronizador.pedir()  # sin cambios no se recarga nada
    assert (len(avisadas), len(google.pedidos)) == (1, 2)


def test_la_ventana_avisa_si_hace_mas_de_una_hora(
    ventana: VentanaDePrueba,
    contexto: ContextoApp,
    propietario: Usuario,
    empleado: Usuario,
    sincronizador: Sincronizador,
    google: GoogleEnMemoria,
    vacuna_proxima: None,
):
    ventana.abrir(empleado)
    google.caido = True
    sincronizador.pedir()
    assert ventana.etiqueta_recordatorios.isHidden()
    with contexto.transaccion() as s:
        config = obtener_config(s, propietario)
        config.ultima_comunicacion = datetime.now(UTC) - timedelta(minutes=61)
    sincronizador.pedir()
    assert ventana.etiqueta_recordatorios.isVisible()
    assert ventana.etiqueta_recordatorios.text() == (
        "Hay recordatorios sin comunicar a Google. Se reintenta solo."
    )
    google.caido = False
    sincronizador.pedir()
    assert ventana.etiqueta_recordatorios.isHidden()


# --- Salir ---


@pytest.fixture
def sin_salir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QApplication, "quit", lambda: None)


def test_al_salir_espera_lo_pendiente(
    ventana: VentanaDePrueba,
    propietario: Usuario,
    sincronizador: Sincronizador,
    sin_salir: None,
    monkeypatch: pytest.MonkeyPatch,
):
    esperas: list[float] = []
    monkeypatch.setattr(sincronizador, "cerrar", lambda segundos=5: esperas.append(segundos))
    ventana.abrir(propietario)
    ventana.close()
    assert esperas == [5]


def test_cerrar_espera_lo_que_esta_en_curso_y_lo_que_se_pidio_despues(
    ejecutor: EjecutorDiferido, sincronizador: Sincronizador, servicio: ServicioFalso
):
    sincronizador.iniciar()
    sincronizador.pedir()
    sincronizador.cerrar(5)
    assert servicio.llamadas == 2
    assert all(0 < espera <= 5 for espera in ejecutor.esperas)
    assert not sincronizador.reloj.isActive()


def test_cerrar_sin_nada_en_curso_no_espera_ni_llama(
    ejecutor: EjecutorDiferido, sincronizador: Sincronizador, servicio: ServicioFalso
):
    sincronizador.cerrar(5)
    assert (servicio.llamadas, ejecutor.esperas) == (0, [])
    sincronizador.pedir()  # ya cerrado, no empieza nada más
    assert ejecutor.tareas == []


def test_cerrar_no_empieza_otro_si_se_acabo_el_tiempo(
    ejecutor: EjecutorDiferido, sincronizador: Sincronizador, servicio: ServicioFalso
):
    ejecutor.alcanza_el_tiempo = False
    sincronizador.pedir()
    sincronizador.pedir()
    sincronizador.cerrar(5)
    assert len(ejecutor.esperas) == 1
    assert len(ejecutor.tareas) == 1


def test_cerrar_sin_uso_del_sincronizador(ventana: VentanaDePrueba, sin_salir: None):
    ventana.close()  # no falla si los recordatorios no se conectaron
