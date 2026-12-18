"""Cuándo se hace la copia de seguridad en Drive: al abrir, cada hora y a pedido.

Siempre en segundo plano. Que ya haya una copia del día no se decide acá: lo resuelve
``respaldar_en_drive``, así que pedir de más no cuesta nada. Un error no interrumpe a
quien está usando la app: queda anotado y la ventana avisa si pasan días sin copia.
"""

import logging
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from docvet.correo.cliente import ClienteScript
from docvet.respaldo.herramientas import buscar_herramientas
from docvet.services.respaldo import ResultadoRespaldo, respaldar_en_drive
from docvet.ui.contexto import ContextoApp

_CADA_MS = 60 * 60 * 1000

logger = logging.getLogger("docvet")


class Respaldador(QObject):
    terminado = Signal(object)  # ResultadoRespaldo

    def __init__(
        self,
        contexto: ContextoApp,
        respaldar: Callable[[bool], ResultadoRespaldo] | None = None,
    ) -> None:
        """``respaldar`` recibe ``forzar``; por defecto, la copia real a Drive."""
        super().__init__()
        self._contexto = contexto
        self._respaldar = respaldar or self._respaldar_en_drive
        self._en_curso = False
        self._repetir_forzado = False
        self._cerrado = False

        self.reloj = QTimer(self)
        self.reloj.setInterval(_CADA_MS)
        self.reloj.timeout.connect(self.pedir)

    def iniciar(self) -> None:
        self.reloj.start()
        self.pedir()

    def pedir(self, forzar: bool = False) -> None:
        """Hace la copia ahora. Si ya hay una en curso, solo repite si ``forzar``."""
        if self._cerrado:
            return
        if self._en_curso:
            self._repetir_forzado = self._repetir_forzado or forzar
            return
        self._en_curso = True
        self._contexto.ejecutor.ejecutar(
            lambda: self._respaldar(forzar), self._al_terminar, self._al_fallar
        )

    def cerrar(self) -> None:
        """Al salir: detiene el reloj. No espera una copia en curso."""
        self._cerrado = True
        self.reloj.stop()

    def _respaldar_en_drive(self, forzar: bool) -> ResultadoRespaldo:
        settings = self._contexto.settings
        return respaldar_en_drive(
            self._contexto.fabrica,
            ClienteScript,
            lambda: buscar_herramientas(settings.pg_bin),
            settings.database_url,
            datetime.now().astimezone(),  # hora local: es la del nombre del archivo
            forzar=forzar,
        )

    def _al_terminar(self, resultado: ResultadoRespaldo) -> None:
        self._en_curso = False
        self._avisar(resultado)
        self._seguir()

    def _al_fallar(self, error: Exception) -> None:
        self._en_curso = False
        logger.error("No se pudo hacer la copia de seguridad en Drive", exc_info=error)
        self._avisar(ResultadoRespaldo.FALLIDA)
        self._seguir()

    def _avisar(self, resultado: ResultadoRespaldo) -> None:
        if not self._cerrado:
            self.terminado.emit(resultado)

    def _seguir(self) -> None:
        if self._repetir_forzado:
            self._repetir_forzado = False
            self.pedir(forzar=True)
