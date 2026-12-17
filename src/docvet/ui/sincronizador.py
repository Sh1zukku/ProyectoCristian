"""Cuándo se comunica DocVet con Google: al abrir, después de guardar y cada 15 minutos.

Siempre en segundo plano. Un error no interrumpe a quien está usando la app: queda
guardado, y la ventana avisa si pasa más de una hora sin poder comunicarse.
"""

import logging
import time
from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QObject, QTimer, Signal

from docvet.correo.cliente import ClienteScript, ScriptRemoto
from docvet.services.sincronizacion import Resumen, sincronizar
from docvet.ui.contexto import ContextoApp

_CADA_MS = 15 * 60 * 1000
_REINTENTO_MS = 30 * 1000  # si otra PC estaba comunicando

logger = logging.getLogger("docvet")


class Sincronizador(QObject):
    terminado = Signal(object)  # Resumen

    def __init__(
        self,
        contexto: ContextoApp,
        crear_script: Callable[[str, str], ScriptRemoto] = ClienteScript,
    ) -> None:
        super().__init__()
        self._contexto = contexto
        self._crear_script = crear_script
        self._en_curso = False
        self._repetir = False
        self._cerrado = False

        self.reloj = QTimer(self)
        self.reloj.setInterval(_CADA_MS)
        self.reloj.timeout.connect(self.pedir)
        self.reintento = QTimer(self)
        self.reintento.setInterval(_REINTENTO_MS)
        self.reintento.setSingleShot(True)
        self.reintento.timeout.connect(self.pedir)

    def iniciar(self) -> None:
        self.reloj.start()
        self.pedir()

    def pedir(self) -> None:
        """Comunica ahora o, si ya se está comunicando, otra vez al terminar."""
        if self._cerrado:
            return
        if self._en_curso:
            self._repetir = True
            return
        self._en_curso = True
        self.reintento.stop()
        self._contexto.ejecutor.ejecutar(self._comunicar, self._al_terminar, self._al_fallar)

    def cerrar(self, segundos: float = 5) -> None:
        """Al salir: espera lo que está en curso y lo que se pidió mientras tanto.

        Lo que no llegue a salir queda pendiente hasta la próxima vez.
        """
        if self._cerrado:
            return
        self._cerrado = True
        self.reloj.stop()
        falta_otra = self._repetir or self.reintento.isActive()
        self.reintento.stop()
        ejecutor = self._contexto.ejecutor
        limite = time.monotonic() + segundos
        if self._en_curso and not ejecutor.esperar(segundos):
            return
        if falta_otra:
            ejecutor.ejecutar(self._comunicar, lambda _: None, self._registrar)
            ejecutor.esperar(max(0.0, limite - time.monotonic()))

    def _comunicar(self) -> Resumen:
        return sincronizar(self._contexto.fabrica, self._crear_script, date.today())

    def _al_terminar(self, resumen: Resumen) -> None:
        self._en_curso = False
        if resumen.ocupado:
            if not self._cerrado:
                self.reintento.start()
        else:
            self.terminado.emit(resumen)
        self._seguir()

    def _al_fallar(self, error: Exception) -> None:
        self._en_curso = False
        self._registrar(error)
        self._seguir()

    def _seguir(self) -> None:
        if self._repetir:
            self._repetir = False
            self.pedir()

    def _registrar(self, error: Exception) -> None:
        logger.error("No se pudieron comunicar los recordatorios", exc_info=error)
