"""Cuándo se hace la copia en Drive y cómo avisa la ventana si falta."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pytestqt.qtbot import QtBot

from docvet.models.usuario import Usuario
from docvet.services.config_recordatorios import guardar_config
from docvet.services.respaldo import ResultadoRespaldo, obtener_config_respaldo
from docvet.ui.contexto import ContextoApp
from docvet.ui.respaldador import Respaldador
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import EjecutorDiferido
from tests.ui.test_sincronizador import CONFIG

AVISO = (
    "Hace más de 3 días que no se hace una copia de seguridad en Drive. "
    "El propietario puede revisarlo en Recordatorios y copia."
)


class RespaldoFalso:
    """Reemplaza la copia real: anota con qué ``forzar`` lo llamaron."""

    def __init__(self, resultado: ResultadoRespaldo = ResultadoRespaldo.HECHA) -> None:
        self.llamadas: list[bool] = []
        self.resultado = resultado

    def __call__(self, forzar: bool) -> ResultadoRespaldo:
        self.llamadas.append(forzar)
        return self.resultado


@pytest.fixture
def respaldo() -> RespaldoFalso:
    return RespaldoFalso()


def hace_dias(contexto: ContextoApp, propietario: Usuario, dias: int) -> None:
    with contexto.transaccion() as s:
        guardar_config(s, propietario, CONFIG)
        obtener_config_respaldo(s, propietario).ultima_copia = datetime.now(UTC) - timedelta(
            days=dias
        )


def test_respaldador_pide_al_iniciar_y_cada_hora(
    qtbot: QtBot, contexto: ContextoApp, respaldo: RespaldoFalso
):
    respaldador = Respaldador(contexto, respaldo)
    respaldador.iniciar()
    assert respaldo.llamadas == [False]
    assert respaldador.reloj.isActive()
    assert respaldador.reloj.interval() == 60 * 60 * 1000
    respaldador.reloj.timeout.emit()
    assert respaldo.llamadas == [False, False]
    respaldador.cerrar()


def test_respaldador_no_superpone_copias(
    qtbot: QtBot, contexto: ContextoApp, respaldo: RespaldoFalso
):
    ejecutor = EjecutorDiferido()
    contexto.ejecutor = ejecutor
    respaldador = Respaldador(contexto, respaldo)
    respaldador.pedir()
    respaldador.pedir()
    assert len(ejecutor.tareas) == 1
    ejecutor.correr_una()
    assert respaldo.llamadas == [False]
    assert not ejecutor.tareas


def test_forzar_durante_una_copia_la_repite_al_terminar(
    qtbot: QtBot, contexto: ContextoApp, respaldo: RespaldoFalso
):
    ejecutor = EjecutorDiferido()
    contexto.ejecutor = ejecutor
    respaldador = Respaldador(contexto, respaldo)
    respaldador.pedir()
    respaldador.pedir(forzar=True)
    ejecutor.correr_una()
    assert len(ejecutor.tareas) == 1
    ejecutor.correr_una()
    assert respaldo.llamadas == [False, True]


def test_cerrar_no_espera_la_copia_en_curso(
    qtbot: QtBot, contexto: ContextoApp, respaldo: RespaldoFalso
):
    ejecutor = EjecutorDiferido()
    contexto.ejecutor = ejecutor
    respaldador = Respaldador(contexto, respaldo)
    respaldador.iniciar()
    respaldador.cerrar()
    assert ejecutor.esperas == []
    assert not respaldador.reloj.isActive()
    respaldador.pedir()
    assert len(ejecutor.tareas) == 1  # ya no se piden más


def test_un_error_inesperado_avisa_que_fallo(qtbot: QtBot, contexto: ContextoApp):
    def rota(forzar: bool) -> ResultadoRespaldo:
        raise RuntimeError("se cayó")

    respaldador = Respaldador(contexto, rota)
    with qtbot.waitSignal(respaldador.terminado) as señal:
        respaldador.pedir()
    assert señal.args == [ResultadoRespaldo.FALLIDA]


def test_la_ventana_avisa_a_los_3_dias_sin_copia(
    ventana: VentanaDePrueba,
    contexto: ContextoApp,
    propietario: Usuario,
    respaldo: RespaldoFalso,
):
    respaldo.resultado = ResultadoRespaldo.FALLIDA
    hace_dias(contexto, propietario, 4)
    ventana.abrir(propietario)
    respaldador = Respaldador(contexto, respaldo)
    ventana.conectar_respaldador(respaldador)
    assert ventana.etiqueta_respaldo.isHidden()
    respaldador.pedir()
    assert ventana.etiqueta_respaldo.isVisible()
    assert ventana.etiqueta_respaldo.text() == AVISO
    assert ventana.statusBar().isVisible()


def test_la_ventana_oculta_el_aviso_tras_una_copia_exitosa(
    ventana: VentanaDePrueba,
    contexto: ContextoApp,
    propietario: Usuario,
    respaldo: RespaldoFalso,
):
    hace_dias(contexto, propietario, 4)
    ventana.abrir(propietario)
    respaldador = Respaldador(contexto, respaldo)
    ventana.conectar_respaldador(respaldador)
    respaldador.pedir()
    assert ventana.etiqueta_respaldo.isVisible()
    with contexto.transaccion() as s:
        obtener_config_respaldo(s, propietario).ultima_copia = datetime.now(UTC)
    respaldador.pedir()
    assert ventana.etiqueta_respaldo.isHidden()
    assert ventana.statusBar().isHidden()


def test_la_ventana_pide_la_copia_forzada_por_el_contexto(
    ventana: VentanaDePrueba, contexto: ContextoApp, respaldo: RespaldoFalso
):
    ventana.conectar_respaldador(Respaldador(contexto, respaldo))
    contexto.respaldar_ahora()
    assert respaldo.llamadas == [True]


def test_el_nombre_de_la_copia_usa_la_hora_local_con_zona(
    qtbot: QtBot, contexto: ContextoApp, monkeypatch: pytest.MonkeyPatch
):
    local = datetime(2026, 12, 18, 9, 0, tzinfo=timezone(timedelta(hours=-3)))

    class RelojFalso(datetime):
        @classmethod
        def now(cls, tz=None):
            return local if tz is None else local.astimezone(tz)

    recibidas: list[datetime] = []

    def espia(*args, **_kwargs):
        recibidas.append(args[4])
        return ResultadoRespaldo.NO_CORRESPONDE

    monkeypatch.setattr("docvet.ui.respaldador.datetime", RelojFalso)
    monkeypatch.setattr("docvet.ui.respaldador.respaldar_en_drive", espia)
    Respaldador(contexto)._respaldar_en_drive(False)
    assert recibidas[0].utcoffset() == timedelta(hours=-3) and recibidas[0].hour == 9
