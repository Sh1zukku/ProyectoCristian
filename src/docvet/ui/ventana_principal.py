"""Ventana principal de un usuario logueado.

Cada usuario que inicia sesión en esta PC tiene su propia ventana, con su nombre
y su color en la barra superior para no confundirlas. Lo que se hace en una
ventana queda registrado a nombre de su usuario.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, Signal
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from docvet.errores import PermisoDenegado
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.ui.contexto import ContextoApp, Hecho
from docvet.ui.mi_cuenta import MiCuentaDialogo
from docvet.ui.presentacion import color_de_usuario, rol_de
from docvet.ui.usuarios import UsuariosPestana

if TYPE_CHECKING:
    from docvet.ui.sesiones import RegistroVentanas

MENSAJE_BAJA = "Tu usuario fue dado de baja. Se cerró tu sesión."


class VentanaPrincipal(QMainWindow):
    # Cambió el usuario (por ejemplo, sus permisos): las pestañas refrescan sus botones.
    actor_actualizado = Signal()

    def __init__(self, contexto: ContextoApp, registro: "RegistroVentanas", actor: Usuario) -> None:
        super().__init__()
        self.contexto = contexto
        self.registro = registro
        self.actor = actor
        self._forzado = False
        self._cerrada = False
        self._verificando = False
        self._claves: dict[str, QWidget] = {}

        self.barra = QLabel()
        self.panel_izquierdo = QWidget()
        self.pestanas = QTabWidget()
        self.pestanas.setTabsClosable(True)
        self.pestanas.setDocumentMode(True)
        self.pestanas.tabCloseRequested.connect(self.cerrar_pestana)

        divisor = QSplitter()
        divisor.addWidget(self.panel_izquierdo)
        divisor.addWidget(self.pestanas)
        divisor.setStretchFactor(1, 1)

        central = QWidget()
        disposicion = QVBoxLayout(central)
        disposicion.setContentsMargins(0, 0, 0, 0)
        disposicion.addWidget(self.barra)
        disposicion.addWidget(divisor)
        self.setCentralWidget(central)

        self._crear_menu()
        self._mostrar_actor()
        self.resize(1200, 760)

    # --- Menú e identidad ---

    def _crear_menu(self) -> None:
        menu = self.menuBar()
        sesion = menu.addMenu("Sesión")
        self.accion_otra_sesion = QAction("Abrir otra sesión…", self)
        self.accion_otra_sesion.triggered.connect(lambda: self.registro.abrir_otra_sesion(self))
        self.accion_cerrar_sesion = QAction("Cerrar sesión", self)
        self.accion_cerrar_sesion.triggered.connect(self.close)
        self.accion_salir = QAction("Salir", self)
        self.accion_salir.triggered.connect(lambda: self.registro.salir())
        sesion.addAction(self.accion_otra_sesion)
        sesion.addAction(self.accion_cerrar_sesion)
        sesion.addSeparator()
        sesion.addAction(self.accion_salir)

        self.accion_usuarios = QAction("Usuarios", self)
        self.accion_mi_cuenta = QAction("Mi cuenta", self)
        self.accion_mi_cuenta.triggered.connect(lambda: self.abrir_mi_cuenta())
        self.accion_usuarios.triggered.connect(self.abrir_usuarios)
        menu.addAction(self.accion_usuarios)
        menu.addAction(self.accion_mi_cuenta)

    def _mostrar_actor(self) -> None:
        nombre = self.actor.nombre
        self.setWindowTitle(f"DocVet — {nombre}")
        self.barra.setText(f"● {nombre} · {rol_de(self.actor)}")
        self.barra.setStyleSheet(
            f"background-color: {color_de_usuario(self.actor.id)}; color: white; "
            "padding: 6px 10px; font-weight: bold; font-size: 14px;"
        )
        self.accion_usuarios.setVisible(bool(self.actor.es_propietario))

    def abrir_usuarios(self) -> None:
        self.abrir_pestana("usuarios", "Usuarios", lambda: UsuariosPestana(self))

    def abrir_mi_cuenta(self) -> None:
        MiCuentaDialogo(self).exec()

    # --- Pestañas ---

    def abrir_pestana(self, clave: str, titulo: str, crear: Callable[[], QWidget]) -> QWidget:
        """Activa la pestaña ``clave`` si ya está abierta; si no, la crea."""
        widget = self._claves.get(clave)
        if widget is None or self.pestanas.indexOf(widget) < 0:
            widget = crear()
            self._claves[clave] = widget
            self.pestanas.addTab(widget, titulo)
        self.pestanas.setCurrentWidget(widget)
        return widget

    def cerrar_pestana(self, indice: int) -> bool:
        widget = self.pestanas.widget(indice)
        if widget is None:
            return False
        titulo = self.pestanas.tabText(indice)
        if _tiene_cambios(widget) and not self.contexto.avisos.confirmar(
            self, f"«{titulo}» tiene cambios sin guardar. ¿Cerrarla igual?"
        ):
            return False
        self.pestanas.removeTab(indice)
        self._claves = {c: w for c, w in self._claves.items() if w is not widget}
        widget.deleteLater()
        return True

    def titulos_con_cambios(self) -> list[str]:
        return [
            self.pestanas.tabText(i)
            for i in range(self.pestanas.count())
            if _tiene_cambios(self.pestanas.widget(i))
        ]

    # --- Acciones y usuario vigente ---

    def intentar[T](
        self, accion: Callable[[Session], T], *, mostrar: Callable[[str], None] | None = None
    ) -> Hecho[T] | None:
        """Como ``ContextoApp.intentar``; si falta un permiso, revisa el usuario."""

        def al_error(error: Exception) -> None:
            if isinstance(error, PermisoDenegado):
                self.verificar_usuario()

        return self.contexto.intentar(self, accion, mostrar=mostrar, al_error=al_error)

    def verificar_usuario(self, *, silencioso: bool = False) -> bool:
        """Relee el usuario. Si lo dieron de baja, avisa y cierra la ventana.

        ``silencioso``: si no se puede leer (por ejemplo, la base está caída), no
        muestra el error; solo queda en el log. Lo usa la verificación al activarse
        la ventana: un modal la reactivaría al cerrarse y el error se repetiría.
        """
        if self._cerrada or self._verificando:
            return not self._cerrada
        self._verificando = True
        try:
            return self._verificar_usuario(silencioso)
        finally:
            self._verificando = False

    def _verificar_usuario(self, silencioso: bool) -> bool:

        def leer(session: Session) -> Usuario | None:
            try:
                return actor_vigente(session, self.actor)
            except PermisoDenegado:  # el usuario ya no existe
                return None

        mostrar = (lambda _mensaje: None) if silencioso else None
        hecho = self.contexto.intentar(self, leer, mostrar=mostrar)
        if hecho is None:  # no se pudo leer; el error ya se mostró o se registró
            return True
        vigente = hecho.valor
        if vigente is None or not vigente.activo:
            texto = MENSAJE_BAJA
            pendientes = self.titulos_con_cambios()
            if pendientes:
                texto += f" No se guardaron los cambios de: {', '.join(pendientes)}."
            self.contexto.avisos.informar(self, texto)
            self.cerrar_forzado()
            return False
        self.actor = vigente
        self._mostrar_actor()
        self.actor_actualizado.emit()
        return True

    # --- Cierre ---

    def cerrar_forzado(self) -> None:
        """Cierra sin preguntar por los cambios sin guardar."""
        self._forzado = True
        self.close()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.verificar_usuario(silencioso=True)

    def closeEvent(self, event: QCloseEvent) -> None:
        pendientes = self.titulos_con_cambios()
        if (
            not self._forzado
            and pendientes
            and not self.contexto.avisos.confirmar(
                self,
                f"Hay cambios sin guardar en: {', '.join(pendientes)}. ¿Cerrar la sesión igual?",
            )
        ):
            event.ignore()
            return
        event.accept()
        self._cerrada = True
        self.registro.quitar(self)


def _tiene_cambios(widget: QWidget | None) -> bool:
    tiene_cambios = getattr(widget, "tiene_cambios", None)
    return bool(tiene_cambios()) if callable(tiene_cambios) else False
