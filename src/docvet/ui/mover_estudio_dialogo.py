"""Pasar un estudio, con sus archivos, a otro animal."""

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from docvet.errores import EstudioModificado
from docvet.services.clinica import listar_consultas
from docvet.services.estudios import mover_estudio, obtener_estudio
from docvet.ui.buscador import BusquedaClientes
from docvet.ui.estudio_dialogo import SIN_CONSULTA
from docvet.ui.formularios import etiqueta_mensaje, etiqueta_valor
from docvet.ui.presentacion import formatear_fecha, resumir, texto_consulta
from docvet.ui.widgets.fecha import sin_rueda

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario


class MoverEstudioDialogo(QDialog):
    def __init__(self, sesion: "SesionUsuario", estudio_id: int) -> None:
        super().__init__(sesion)
        self.sesion = sesion
        self.estudio_id = estudio_id
        self._version: int | None = None  # ``None`` hasta que se pudo leer
        self.setWindowTitle("Mover a otro animal")
        self.resize(520, 560)

        self.etiqueta_estudio = etiqueta_valor()
        self.etiqueta_estudio.setStyleSheet("font-weight: bold;")
        self.busqueda = BusquedaClientes(sesion)
        self.busqueda.eleccion_cambiada.connect(self._cambio_destino)
        self.combo_consulta = QComboBox()
        self.combo_consulta.addItem(SIN_CONSULTA, None)
        sin_rueda(self.combo_consulta)
        self.campo_motivo = QPlainTextEdit()
        self.campo_motivo.setTabChangesFocus(True)
        self.campo_motivo.setFixedHeight(60)
        self.mensaje = etiqueta_mensaje()
        self.boton_mover = QPushButton("Mover")
        # Enter en el buscador busca: no tiene que mover el estudio.
        self.boton_mover.setAutoDefault(False)
        self.boton_mover.setEnabled(False)
        self.boton_mover.clicked.connect(self._mover)

        formulario = QFormLayout()
        formulario.addRow("Consulta:", self.combo_consulta)
        formulario.addRow("Motivo:", self.campo_motivo)
        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.etiqueta_estudio)
        disposicion.addWidget(QLabel("Elegí el animal al que pertenece:"))
        disposicion.addWidget(self.busqueda, 1)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_mover)

        self.busqueda.buscar_ahora()
        self._leer_estudio()

    def _leer_estudio(self) -> None:
        """Lee el estudio y su versión; el destino y el motivo quedan como están."""
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: obtener_estudio(s, actor, self.estudio_id), mostrar=self.mensaje.setText
        )
        if hecho is None:
            return
        estudio = hecho.valor
        self._version = estudio.version
        self.etiqueta_estudio.setText(
            f"{estudio.tipo.etiqueta} del {formatear_fecha(estudio.fecha)}: "
            f"{resumir(estudio.descripcion)}"
        )
        self.mensaje.clear()
        self._actualizar_boton()

    # --- Destino ---

    def _destino(self) -> int | None:
        """El animal elegido. Elegir un cliente no alcanza."""
        elegido = self.busqueda.elegido()
        return elegido[1] if elegido is not None and elegido[0] == "paciente" else None

    def _actualizar_boton(self) -> None:
        self.boton_mover.setEnabled(self._version is not None and self._destino() is not None)

    def _cambio_destino(self) -> None:
        self.mensaje.clear()
        self.combo_consulta.clear()
        self.combo_consulta.addItem(SIN_CONSULTA, None)
        self._actualizar_boton()
        destino = self._destino()
        if destino is None:
            return
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: listar_consultas(s, actor, destino), mostrar=self.mensaje.setText
        )
        for consulta in hecho.valor if hecho is not None else []:
            self.combo_consulta.addItem(texto_consulta(consulta), consulta.id)

    # --- Mover ---

    def _mover(self) -> None:
        destino, version = self._destino(), self._version
        if destino is None or version is None:
            return
        self.mensaje.clear()
        actor = self.sesion.actor
        motivo = self.campo_motivo.toPlainText()
        consulta_id = self.combo_consulta.currentData()
        hecho = self.sesion.intentar(
            lambda s: mover_estudio(
                s,
                actor,
                self.estudio_id,
                destino,
                consulta_destino_id=consulta_id,
                motivo=motivo,
                version_esperada=version,
            ),
            mostrar=self.mensaje.setText,
            al_error=self._al_fallar,
        )
        if hecho is None:
            return
        self.sesion.datos_modificados.emit()
        self.accept()

    def _al_fallar(self, error: Exception) -> None:
        if isinstance(error, EstudioModificado) and self.sesion.confirmar_recarga(self, error):
            self._leer_estudio()
