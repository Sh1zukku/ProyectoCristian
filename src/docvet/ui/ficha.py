"""Lo común a las fichas de cliente y de animal: lectura, recarga y acciones."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QWidget
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, tiene_permiso
from docvet.services.actor import actor_vigente
from docvet.ui.formularios import etiqueta_mensaje

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario


class Ficha[D](QWidget):
    """Pestaña de solo lectura que se mantiene al día.

    Se recarga cuando algo se guarda en la sesión, cuando se revisa al usuario
    (al activarse la ventana o su pestaña) y al volver a mostrarse. Si una recarga
    falla, el error va a ``estado`` y queda lo que había: un modal reactivaría la
    ventana y el error se repetiría sin fin.

    Cada ficha arma sus widgets en el constructor y termina llamando a ``recargar``.
    """

    def __init__(self, sesion: "SesionUsuario") -> None:
        super().__init__()
        self.sesion = sesion
        self.datos: D | None = None
        self._permisos: frozenset[Permiso] = frozenset()
        self.estado = etiqueta_mensaje()
        self._ya_se_mostro = False
        # Al mostrarse, recarga recién en el próximo ciclo de eventos: si dieron de
        # baja al usuario, la sesión se cierra, y no puede ser en medio del cambio
        # de pestaña.
        self._recarga_al_mostrar = QTimer(self)
        self._recarga_al_mostrar.setSingleShot(True)
        self._recarga_al_mostrar.setInterval(0)
        self._recarga_al_mostrar.timeout.connect(self.recargar)
        sesion.datos_modificados.connect(self.recargar)
        sesion.actor_actualizado.connect(self.recargar)

    # --- Lo que define cada ficha ---

    def leer(self, session: Session) -> D:
        """Lee todo lo que se muestra: fuera de la sesión no se toca ninguna relación."""
        raise NotImplementedError

    def mostrar(self, datos: D) -> None:
        """Actualiza los widgets y los botones (con ``puede``)."""
        raise NotImplementedError

    def titulo(self) -> str:
        raise NotImplementedError

    # --- Recarga ---

    def recargar(self) -> bool:
        actor = self.sesion.actor

        def leer(session: Session) -> tuple[D, frozenset[Permiso]]:
            # Los permisos se leen acá: el usuario recién logueado no los trae cargados.
            vigente = actor_vigente(session, actor)
            permisos = frozenset(p for p in Permiso if tiene_permiso(vigente, p))
            return self.leer(session), permisos

        hecho = self.sesion.intentar(leer, mostrar=self._mostrar_estado)
        if hecho is None:
            return False
        self.datos, self._permisos = hecho.valor
        self.estado.clear()
        self.mostrar(self.datos)
        self.sesion.titular(self, self.titulo())
        return True

    def puede(self, permiso: Permiso) -> bool:
        """Si el usuario tenía el permiso en la última recarga."""
        return permiso in self._permisos

    def _mostrar_estado(self, mensaje: str) -> None:
        self.estado.setText(f"No se pudo actualizar: {mensaje}")

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._ya_se_mostro:
            self._recarga_al_mostrar.start()
        self._ya_se_mostro = True  # la primera vez ya cargó el constructor

    # --- Acciones ---

    def ejecutar(self, accion: Callable[[Session], object]) -> None:
        """Guarda y avisa a la sesión; por ese aviso se recarga también esta ficha."""
        if self.sesion.intentar(accion) is not None:
            self.sesion.datos_modificados.emit()
