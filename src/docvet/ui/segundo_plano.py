"""Correr algo lento en otro hilo, sin frenar la pantalla."""

import threading
import time
from collections.abc import Callable
from contextlib import suppress
from typing import Protocol

from PySide6.QtCore import QObject, Signal, Slot


class Ejecutor(Protocol):
    def ejecutar[T](
        self,
        tarea: Callable[[], T],
        al_terminar: Callable[[T], None],
        al_fallar: Callable[[Exception], None],
    ) -> None:
        """Corre la tarea aparte. Los otros dos se llaman en el hilo de la interfaz."""
        ...

    def esperar(self, segundos: float) -> bool:
        """Espera a que terminen las tareas en curso. False si no alcanzó el tiempo."""
        ...


class EjecutorHilo(QObject):
    """Un hilo por tarea. Son ``daemon``: no impiden que la app se cierre."""

    _terminada = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._hilos: list[threading.Thread] = []
        # La señal sale de otro hilo: Qt la entrega en el de este objeto, el de la interfaz.
        self._terminada.connect(self._avisar)

    def ejecutar[T](
        self,
        tarea: Callable[[], T],
        al_terminar: Callable[[T], None],
        al_fallar: Callable[[Exception], None],
    ) -> None:
        def correr() -> None:
            try:
                resultado = tarea()
            except Exception as error:
                falla = error  # ``error`` deja de existir al salir del except
                self._emitir(lambda: al_fallar(falla))
            else:
                self._emitir(lambda: al_terminar(resultado))

        hilo = threading.Thread(target=correr, daemon=True)
        self._hilos = [vivo for vivo in self._hilos if vivo.is_alive()] + [hilo]
        hilo.start()

    def esperar(self, segundos: float) -> bool:
        limite = time.monotonic() + segundos
        for hilo in self._hilos:
            hilo.join(max(0.0, limite - time.monotonic()))
        return not any(hilo.is_alive() for hilo in self._hilos)

    def _emitir(self, aviso: Callable[[], None]) -> None:
        # RuntimeError: la app se cerró mientras tanto y ya no hay a quién avisarle.
        with suppress(RuntimeError):
            self._terminada.emit(aviso)

    @Slot(object)
    def _avisar(self, aviso: Callable[[], None]) -> None:
        aviso()
