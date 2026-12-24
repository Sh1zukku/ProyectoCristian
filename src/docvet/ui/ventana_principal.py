"""Ventana única de la app, con una pestaña por usuario logueado en esta PC.

El menú y el título corresponden siempre al usuario de la pestaña activa.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QTabWidget, QWidget

from docvet.models.usuario import Usuario
from docvet.services.respaldo import ResultadoRespaldo, hay_que_avisar_respaldo
from docvet.services.sincronizacion import Resumen, hay_que_avisar
from docvet.ui.contexto import ContextoApp
from docvet.ui.presentacion import color_de_usuario, sin_atajo
from docvet.ui.respaldador import Respaldador
from docvet.ui.sesion_usuario import SesionUsuario
from docvet.ui.sincronizador import Sincronizador

_LADO_ICONO = 12


class VentanaPrincipal(QMainWindow):
    def __init__(
        self,
        contexto: ContextoApp,
        *,
        pedir_login: Callable[[QWidget | None], Usuario | None],
        al_quedar_vacio: Callable[[], None],
    ) -> None:
        super().__init__()
        self.contexto = contexto
        self._pedir_login = pedir_login
        self._al_quedar_vacio = al_quedar_vacio
        self._saliendo = False
        self._quitando = False
        self._sincronizador: Sincronizador | None = None
        self._respaldador: Respaldador | None = None

        self.pestanas_usuarios = QTabWidget()
        self.pestanas_usuarios.setTabsClosable(True)
        self.pestanas_usuarios.setIconSize(QSize(_LADO_ICONO, _LADO_ICONO))
        self.pestanas_usuarios.tabCloseRequested.connect(self._cerrar_sesion_en)
        self.pestanas_usuarios.currentChanged.connect(self._al_cambiar_de_sesion)
        self.setCentralWidget(self.pestanas_usuarios)

        self.etiqueta_recordatorios = QLabel(
            "Hay recordatorios sin comunicar a Google. Se reintenta solo."
        )
        self.etiqueta_respaldo = QLabel(
            "Hace más de 3 días que no se hace una copia de seguridad en Drive. "
            "El propietario puede revisarlo en Recordatorios y copia."
        )
        self.statusBar().addWidget(self.etiqueta_recordatorios)
        self.statusBar().addWidget(self.etiqueta_respaldo)
        self._avisar_recordatorios(False)
        self._avisar_respaldo(False)

        self._crear_menu()
        self.setWindowTitle("DocVet")
        self.resize(1200, 760)

    def _crear_menu(self) -> None:
        menu = self.menuBar()
        menu_sesion = menu.addMenu("Sesión")
        self.accion_otra_sesion = QAction("Abrir otra sesión…", self)
        self.accion_otra_sesion.triggered.connect(lambda: self.abrir_otra_sesion())
        self.accion_cerrar_sesion = QAction("Cerrar sesión", self)
        self.accion_cerrar_sesion.triggered.connect(
            lambda: self._en_sesion_actual(SesionUsuario.cerrar)
        )
        self.accion_salir = QAction("Salir", self)
        self.accion_salir.triggered.connect(self.close)
        menu_sesion.addAction(self.accion_otra_sesion)
        menu_sesion.addAction(self.accion_cerrar_sesion)
        menu_sesion.addSeparator()
        menu_sesion.addAction(self.accion_salir)

        self.accion_recordatorios_dia = QAction("Recordatorios de hoy", self)
        self.accion_recordatorios_dia.triggered.connect(
            lambda: self._en_sesion_actual(lambda sesion: sesion.abrir_recordatorios_del_dia())
        )
        self.accion_usuarios = QAction("Usuarios", self)
        self.accion_usuarios.triggered.connect(
            lambda: self._en_sesion_actual(lambda sesion: sesion.abrir_usuarios())
        )
        self.accion_recordatorios = QAction("Recordatorios y copia", self)
        self.accion_recordatorios.triggered.connect(
            lambda: self._en_sesion_actual(lambda sesion: sesion.abrir_recordatorios())
        )
        self.accion_mi_cuenta = QAction("Mi cuenta", self)
        self.accion_mi_cuenta.triggered.connect(
            lambda: self._en_sesion_actual(lambda sesion: sesion.abrir_mi_cuenta())
        )
        menu.addAction(self.accion_usuarios)
        menu.addAction(self.accion_recordatorios_dia)
        menu.addAction(self.accion_recordatorios)
        menu.addAction(self.accion_mi_cuenta)

    def _en_sesion_actual(self, accion: Callable[[SesionUsuario], object]) -> None:
        sesion = self.sesion_actual()
        if sesion is not None:
            accion(sesion)

    # --- Sesiones ---

    def sesiones(self) -> list[SesionUsuario]:
        widgets = (self.pestanas_usuarios.widget(i) for i in range(self.pestanas_usuarios.count()))
        return [w for w in widgets if isinstance(w, SesionUsuario)]

    def sesion_actual(self) -> SesionUsuario | None:
        widget = self.pestanas_usuarios.currentWidget()
        return widget if isinstance(widget, SesionUsuario) else None

    def abrir(self, usuario: Usuario) -> SesionUsuario:
        """Abre la pestaña del usuario, o activa la que ya tiene."""
        sesion = next((s for s in self.sesiones() if s.actor.id == usuario.id), None)
        if sesion is None:
            sesion = self._crear_sesion(usuario)
        self.pestanas_usuarios.setCurrentWidget(sesion)
        self.show()
        self.raise_()
        self.activateWindow()
        return sesion

    def _crear_sesion(self, usuario: Usuario) -> SesionUsuario:
        sesion = SesionUsuario(self.contexto, usuario)
        sesion.terminada.connect(lambda: self._quitar(sesion))
        sesion.actor_actualizado.connect(self._mostrar_identidad)
        self.pestanas_usuarios.addTab(
            sesion, _icono_de_color(color_de_usuario(usuario.id)), sin_atajo(usuario.nombre)
        )
        sesion.abrir_recordatorios_del_dia()
        return sesion

    def abrir_otra_sesion(self) -> None:
        usuario = self._pedir_login(self)
        if usuario is not None:
            self.abrir(usuario)

    def _cerrar_sesion_en(self, indice: int) -> None:
        sesion = self.pestanas_usuarios.widget(indice)
        if isinstance(sesion, SesionUsuario):
            sesion.cerrar()

    def _quitar(self, sesion: SesionUsuario) -> None:
        """Saca la pestaña de una sesión que terminó."""
        self._quitando = True
        try:
            self.pestanas_usuarios.removeTab(self.pestanas_usuarios.indexOf(sesion))
        finally:
            self._quitando = False
        sesion.deleteLater()  # también cierra los diálogos que haya dejado abiertos
        if self._saliendo:
            return
        if self.sesiones():
            self._al_cambiar_de_sesion()
        else:
            self.hide()
            # Fuera del evento actual: el login se abre cuando la sesión ya cerró.
            QTimer.singleShot(0, self._avisar_si_quedo_vacia)

    def _avisar_si_quedo_vacia(self) -> None:
        if not self.sesiones():  # pudo entrar otro usuario mientras tanto
            self._al_quedar_vacio()

    # --- Sesión activa ---

    def _al_cambiar_de_sesion(self) -> None:
        # Al quitar una pestaña se espera a que termine: verificar a la siguiente
        # podría cerrarla también, en medio del cambio.
        if self._quitando:
            return
        self._mostrar_identidad()
        self._verificar_sesion_actual()

    def _mostrar_identidad(self) -> None:
        for indice, sesion in enumerate(self.sesiones()):
            self.pestanas_usuarios.setTabText(indice, sin_atajo(sesion.actor.nombre))
        actual = self.sesion_actual()
        if actual is not None:
            self.setWindowTitle(f"DocVet — {actual.actor.nombre}")
            for accion in (self.accion_usuarios, self.accion_recordatorios):
                accion.setVisible(bool(actual.actor.es_propietario))

    def _verificar_sesion_actual(self) -> None:
        sesion = self.sesion_actual()
        if sesion is not None:
            sesion.verificar_usuario(silencioso=True)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self._verificar_sesion_actual()

    # --- Recordatorios ---

    def conectar(self, sincronizador: Sincronizador) -> None:
        """Lo que se guarde en cualquier sesión se comunica a Google."""
        self._sincronizador = sincronizador
        self.contexto.sincronizar = sincronizador.pedir
        sincronizador.terminado.connect(self._al_comunicar)

    def _al_comunicar(self, resumen: Resumen) -> None:
        for sesion in self.sesiones():
            sesion.comunicado.emit()
            if resumen.cambios:
                sesion.recordatorios_actualizados.emit()
        hecho = self.contexto.intentar(
            self,
            lambda session: hay_que_avisar(session, date.today(), datetime.now(UTC)),
            mostrar=lambda _mensaje: None,
        )
        if hecho is not None:
            self._avisar_recordatorios(hecho.valor)

    def _avisar_recordatorios(self, avisar: bool) -> None:
        self.etiqueta_recordatorios.setVisible(avisar)
        self._mostrar_barra()

    # --- Copia de seguridad ---

    def conectar_respaldador(self, respaldador: Respaldador) -> None:
        """Las secciones piden la copia por el contexto; acá se avisa si falta hace días."""
        self._respaldador = respaldador
        self.contexto.respaldar_ahora = lambda: respaldador.pedir(forzar=True)
        respaldador.terminado.connect(self._al_respaldar)

    def _al_respaldar(self, _resultado: ResultadoRespaldo) -> None:
        for sesion in self.sesiones():
            sesion.respaldo_actualizado.emit()
        hecho = self.contexto.intentar(
            self,
            lambda session: hay_que_avisar_respaldo(session, datetime.now(UTC)),
            mostrar=lambda _mensaje: None,
        )
        if hecho is not None:
            self._avisar_respaldo(hecho.valor)

    def _avisar_respaldo(self, avisar: bool) -> None:
        self.etiqueta_respaldo.setVisible(avisar)
        self._mostrar_barra()

    def _mostrar_barra(self) -> None:
        # Vacía, ocuparía un renglón.
        self.statusBar().setVisible(
            not self.etiqueta_recordatorios.isHidden() or not self.etiqueta_respaldo.isHidden()
        )

    # --- Salir ---

    def closeEvent(self, event: QCloseEvent) -> None:
        """Cierra todas las sesiones y la app. Pregunta una vez si hay cambios."""
        if self._saliendo:
            event.accept()
            return
        pendientes = [
            f"{titulo} ({sesion.actor.nombre})"
            for sesion in self.sesiones()
            for titulo in sesion.titulos_con_cambios()
        ]
        if pendientes and not self.contexto.avisos.confirmar(
            self, f"Hay cambios sin guardar en: {', '.join(pendientes)}. ¿Salir igual?"
        ):
            event.ignore()
            return
        event.accept()
        self._saliendo = True
        for sesion in self.sesiones():
            sesion.cerrar_forzado()
        self.hide()  # que no quede a la vista, congelada, mientras espera
        if self._sincronizador is not None:
            self._sincronizador.cerrar(5)
        if self._respaldador is not None:
            self._respaldador.cerrar()
        QApplication.quit()


def _icono_de_color(color: str) -> QIcon:
    """Círculo del color del usuario, el mismo de su barra superior."""
    imagen = QPixmap(_LADO_ICONO, _LADO_ICONO)
    imagen.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setPen(Qt.PenStyle.NoPen)
    pintor.setBrush(QColor(color))
    pintor.drawEllipse(0, 0, _LADO_ICONO, _LADO_ICONO)
    pintor.end()
    return QIcon(imagen)
