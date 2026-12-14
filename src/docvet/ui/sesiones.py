"""Registro de las ventanas abiertas: una por usuario logueado en esta PC."""

from collections.abc import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget

from docvet.models.usuario import Usuario
from docvet.ui.contexto import ContextoApp
from docvet.ui.ventana_principal import VentanaPrincipal


class RegistroVentanas:
    def __init__(
        self,
        contexto: ContextoApp,
        *,
        pedir_login: Callable[[QWidget | None], Usuario | None],
        al_quedar_vacio: Callable[[], None],
    ) -> None:
        self.contexto = contexto
        self._pedir_login = pedir_login
        self._al_quedar_vacio = al_quedar_vacio
        self._ventanas: list[VentanaPrincipal] = []
        self._saliendo = False

    def ventanas(self) -> list[VentanaPrincipal]:
        return list(self._ventanas)

    def abrir(self, usuario: Usuario) -> VentanaPrincipal:
        """Abre la ventana del usuario, o trae al frente la que ya tiene."""
        ventana = next((v for v in self._ventanas if v.actor.id == usuario.id), None)
        if ventana is None:
            ventana = VentanaPrincipal(self.contexto, self, usuario)
            self._ventanas.append(ventana)
        ventana.show()
        ventana.raise_()
        ventana.activateWindow()
        return ventana

    def abrir_otra_sesion(self, parent: QWidget | None) -> None:
        usuario = self._pedir_login(parent)
        if usuario is not None:
            self.abrir(usuario)

    def quitar(self, ventana: VentanaPrincipal) -> None:
        """Lo llama la ventana al cerrarse."""
        if ventana in self._ventanas:
            self._ventanas.remove(ventana)
        if not self._ventanas and not self._saliendo:
            # Fuera del closeEvent: el login se abre cuando la ventana ya cerró.
            QTimer.singleShot(0, self._al_quedar_vacio)

    def salir(self) -> bool:
        """Cierra todas las sesiones y la app. Pregunta una vez si hay cambios."""
        pendientes = [t for v in self._ventanas for t in v.titulos_con_cambios()]
        if pendientes and not self.contexto.avisos.confirmar(
            None, f"Hay cambios sin guardar en: {', '.join(pendientes)}. ¿Salir igual?"
        ):
            return False
        self._saliendo = True
        for ventana in list(self._ventanas):
            ventana.cerrar_forzado()
        QApplication.quit()
        return True
