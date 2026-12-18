"""Sección de la copia de seguridad en Drive, dentro de la pantalla del propietario."""

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QGroupBox, QLabel, QPushButton, QVBoxLayout
from sqlalchemy.orm import Session

from docvet.models.respaldo import ConfigRespaldo
from docvet.services.config_recordatorios import obtener_config
from docvet.services.respaldo import activar_respaldo, obtener_config_respaldo
from docvet.ui.formularios import etiqueta_mensaje

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario


class SeccionRespaldo(QGroupBox):
    def __init__(self, sesion: "SesionUsuario") -> None:
        super().__init__("Copia de seguridad en Drive")
        self.sesion = sesion
        self._haciendo = False
        self._config: ConfigRespaldo | None = None
        self._hay_url = False

        self.casilla_activo = QCheckBox("Hacer una copia diaria en Drive")
        self.etiqueta_ultima = QLabel()
        self.etiqueta_error = QLabel()
        self.etiqueta_error.setWordWrap(True)
        self.etiqueta_estado = QLabel()
        self.mensaje = etiqueta_mensaje()
        self.boton_copiar = QPushButton("Hacer copia ahora")

        disposicion = QVBoxLayout(self)
        for widget in (
            self.casilla_activo,
            self.etiqueta_ultima,
            self.etiqueta_error,
            self.etiqueta_estado,
            self.mensaje,
            self.boton_copiar,
        ):
            disposicion.addWidget(widget)

        self.casilla_activo.toggled.connect(self._guardar_activo)
        self.boton_copiar.clicked.connect(self._copiar_ahora)
        sesion.respaldo_actualizado.connect(self._al_terminar_copia)
        sesion.datos_modificados.connect(self.actualizar)
        self.actualizar()

    def actualizar(self) -> None:
        """Muestra cómo está la copia. Un error no interrumpe: queda lo que había."""
        actor = self.sesion.actor

        def leer(session: Session) -> tuple[ConfigRespaldo, bool]:
            url = obtener_config(session, actor).url
            return obtener_config_respaldo(session, actor), bool(url)

        hecho = self.sesion.intentar(leer, mostrar=lambda _mensaje: None)
        if hecho is None:
            self._config = None
        else:
            self._config, self._hay_url = hecho.valor
            self.casilla_activo.blockSignals(True)
            self.casilla_activo.setChecked(self._config.activo)
            self.casilla_activo.blockSignals(False)
            ultima = self._config.ultima_copia
            self.etiqueta_ultima.setText(
                "Todavía no se hizo ninguna"
                if ultima is None
                else f"Última copia: {ultima.astimezone():%d/%m/%Y %H:%M}"
            )
            error = self._config.ultimo_error
            self.etiqueta_error.setText("" if error is None else f"Último error: {error}")
            self.etiqueta_error.setVisible(error is not None)
        self._mostrar_estado()

    def _mostrar_estado(self) -> None:
        self.etiqueta_estado.setText("Haciendo la copia…" if self._haciendo else "")
        listo = self._config is not None
        self.casilla_activo.setEnabled(listo)
        self.boton_copiar.setEnabled(
            listo
            and self._hay_url
            and self._config is not None
            and self._config.activo
            and not self._haciendo
        )

    def _guardar_activo(self, activo: bool) -> None:
        self.mensaje.clear()
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: activar_respaldo(s, actor, activo), mostrar=self.mensaje.setText
        )
        if hecho is None:
            self.actualizar()  # vuelve a lo que quedó guardado
        else:
            self._config = hecho.valor
            self._mostrar_estado()

    def _copiar_ahora(self) -> None:
        self.mensaje.clear()
        self._haciendo = True
        self._mostrar_estado()
        self.sesion.contexto.respaldar_ahora()

    def _al_terminar_copia(self) -> None:
        self._haciendo = False
        self.actualizar()
