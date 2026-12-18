"""Lo que comparte toda la interfaz: configuración, sesiones y avisos.

Cada acción del usuario usa una sesión corta (``transaccion``): se abre, se
llama al servicio, se confirma o se revierte y se cierra. Así ninguna sesión
deja bloqueos tomados y lo que guarda una se ve en las demás al recargar.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from PySide6.QtWidgets import QWidget
from sqlalchemy.orm import Session

from docvet.config import Settings
from docvet.ui.archivos import Archivos, Temporales
from docvet.ui.avisos import Avisos
from docvet.ui.errores import mensaje_de_error
from docvet.ui.segundo_plano import Ejecutor


@dataclass(frozen=True)
class Hecho[T]:
    """Resultado de una acción que salió bien (distingue un ``None`` válido)."""

    valor: T


@dataclass
class ContextoApp:
    settings: Settings
    fabrica: Callable[[], Session]
    avisos: Avisos
    archivos: Archivos
    ejecutor: Ejecutor
    temporales: Temporales = field(default_factory=Temporales)
    # Pide comunicar los recordatorios a Google, en segundo plano. Lo conecta la ventana.
    sincronizar: Callable[[], None] = lambda: None
    # Pide una copia de seguridad en Drive ahora, en segundo plano. Lo conecta la ventana.
    respaldar_ahora: Callable[[], None] = lambda: None

    @contextmanager
    def transaccion(self) -> Iterator[Session]:
        session = self.fabrica()
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()

    def intentar[T](
        self,
        parent: QWidget | None,
        accion: Callable[[Session], T],
        *,
        mostrar: Callable[[str], None] | None = None,
        al_error: Callable[[Exception], None] | None = None,
    ) -> Hecho[T] | None:
        """Ejecuta la acción en una transacción; si falla, muestra el error."""
        try:
            with self.transaccion() as session:
                return Hecho(accion(session))
        except Exception as error:
            mensaje = mensaje_de_error(error)
            if mostrar is not None:
                mostrar(mensaje)
            else:
                self.avisos.error(parent, mensaje)
            if al_error is not None:
                al_error(error)
            return None
