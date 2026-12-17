"""Correr algo en otro hilo y recibir el resultado en el hilo de Qt."""

import threading
import time

import pytest
from pytestqt.qtbot import QtBot

from docvet.ui.segundo_plano import EjecutorHilo


@pytest.fixture
def ejecutor(qtbot: QtBot) -> EjecutorHilo:
    return EjecutorHilo()


def _sin_fallas(error: Exception) -> None:
    raise AssertionError from error


def test_el_resultado_vuelve_al_hilo_de_qt(qtbot: QtBot, ejecutor: EjecutorHilo):
    hilos: list[int] = []
    resultados: list[str] = []

    def tarea() -> str:
        hilos.append(threading.get_ident())
        return "listo"

    def al_terminar(resultado: str) -> None:
        hilos.append(threading.get_ident())
        resultados.append(resultado)

    ejecutor.ejecutar(tarea, al_terminar, _sin_fallas)
    qtbot.waitUntil(lambda: resultados == ["listo"], timeout=2000)
    assert hilos[0] != threading.get_ident()
    assert hilos[1] == threading.get_ident()


def test_una_falla_llega_a_al_fallar(qtbot: QtBot, ejecutor: EjecutorHilo):
    fallas: list[tuple[str, int]] = []

    def tarea() -> None:
        raise ValueError("se rompió")

    ejecutor.ejecutar(
        tarea, lambda _: None, lambda error: fallas.append((str(error), threading.get_ident()))
    )
    qtbot.waitUntil(lambda: bool(fallas), timeout=2000)
    assert fallas == [("se rompió", threading.get_ident())]


def test_esperar_corta_a_tiempo(qtbot: QtBot, ejecutor: EjecutorHilo):
    seguir = threading.Event()
    ejecutor.ejecutar(lambda: seguir.wait(2), lambda _: None, _sin_fallas)
    inicio = time.monotonic()
    assert ejecutor.esperar(0.1) is False
    assert time.monotonic() - inicio < 1
    seguir.set()
    assert ejecutor.esperar(2) is True
