"""Mi cuenta: cambiar la contraseña propia y manejar la clave de recuperación."""

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from docvet.services.cuenta import (
    cambiar_clave_con_recuperacion,
    cambiar_clave_propia,
    regenerar_clave_recuperacion,
)
from docvet.ui.formularios import etiqueta_mensaje
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN, CamposClaveNueva

if TYPE_CHECKING:
    from docvet.ui.ventana_principal import VentanaPrincipal

MENSAJE_CLAVE_CAMBIADA = "Tu contraseña se cambió."


def _campo_clave() -> QLineEdit:
    campo = QLineEdit()
    campo.setEchoMode(QLineEdit.EchoMode.Password)
    return campo


class MiCuentaDialogo(QDialog):
    def __init__(self, ventana: "VentanaPrincipal") -> None:
        super().__init__(ventana)
        self.ventana = ventana
        self.setWindowTitle("Mi cuenta")

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self._crear_grupo_clave())
        disposicion.addWidget(self._crear_grupo_regenerar())
        disposicion.addWidget(self._crear_grupo_recuperacion())

        es_propietario = bool(ventana.actor.es_propietario)
        self.grupo_regenerar.setVisible(es_propietario)
        self.grupo_recuperacion.setVisible(es_propietario)

    # --- Construcción ---

    def _crear_grupo_clave(self) -> QGroupBox:
        self.grupo_clave = QGroupBox("Cambiar mi contraseña")
        self.campo_actual = _campo_clave()
        self.claves_nuevas = CamposClaveNueva()
        self._mensaje_clave = etiqueta_mensaje()
        self.boton_cambiar = QPushButton("Cambiar contraseña")
        self.boton_cambiar.clicked.connect(self._cambiar_clave)

        formulario = QFormLayout()
        formulario.addRow("Contraseña actual:", self.campo_actual)
        caja = QVBoxLayout(self.grupo_clave)
        caja.addLayout(formulario)
        caja.addWidget(self.claves_nuevas)
        caja.addWidget(self._mensaje_clave)
        caja.addWidget(self.boton_cambiar)
        return self.grupo_clave

    def _crear_grupo_regenerar(self) -> QGroupBox:
        self.grupo_regenerar = QGroupBox("Regenerar clave de recuperación")
        explicacion = QLabel(
            "Si perdiste la clave de recuperación, generá una nueva. La anterior deja de servir."
        )
        explicacion.setWordWrap(True)
        self.campo_actual_regenerar = _campo_clave()
        self._mensaje_regenerar = etiqueta_mensaje()
        self.boton_regenerar = QPushButton("Generar clave nueva")
        self.boton_regenerar.clicked.connect(self._regenerar)

        formulario = QFormLayout()
        formulario.addRow("Contraseña actual:", self.campo_actual_regenerar)
        caja = QVBoxLayout(self.grupo_regenerar)
        caja.addWidget(explicacion)
        caja.addLayout(formulario)
        caja.addWidget(self._mensaje_regenerar)
        caja.addWidget(self.boton_regenerar)
        return self.grupo_regenerar

    def _crear_grupo_recuperacion(self) -> QGroupBox:
        self.grupo_recuperacion = QGroupBox("Cambiar contraseña con la clave de recuperación")
        self.campo_recuperacion = QLineEdit()
        self.campo_recuperacion.setPlaceholderText("XXXX-XXXX-XXXX-XXXX-XXXX")
        self.claves_recuperacion = CamposClaveNueva()
        self._mensaje_recuperacion = etiqueta_mensaje()
        self.boton_cambiar_recuperacion = QPushButton("Cambiar contraseña")
        self.boton_cambiar_recuperacion.clicked.connect(self._cambiar_con_recuperacion)

        formulario = QFormLayout()
        formulario.addRow("Clave de recuperación:", self.campo_recuperacion)
        caja = QVBoxLayout(self.grupo_recuperacion)
        caja.addLayout(formulario)
        caja.addWidget(self.claves_recuperacion)
        caja.addWidget(self._mensaje_recuperacion)
        caja.addWidget(self.boton_cambiar_recuperacion)
        return self.grupo_recuperacion

    # --- Acciones ---

    def _cambiar_clave(self) -> None:
        self._mensaje_clave.clear()
        if not self.claves_nuevas.coinciden():
            self._mensaje_clave.setText(MENSAJE_NO_COINCIDEN)
            return
        actor = self.ventana.actor
        actual = self.campo_actual.text()
        nueva = self.claves_nuevas.clave()
        hecho = self.ventana.intentar(
            lambda s: cambiar_clave_propia(s, actor, actual, nueva),
            mostrar=self._mensaje_clave.setText,
        )
        if hecho is None:
            return
        self.campo_actual.clear()
        self.claves_nuevas.limpiar()
        self.ventana.contexto.avisos.informar(self, MENSAJE_CLAVE_CAMBIADA)

    def _regenerar(self) -> None:
        self._mensaje_regenerar.clear()
        actor = self.ventana.actor
        actual = self.campo_actual_regenerar.text()
        hecho = self.ventana.intentar(
            lambda s: regenerar_clave_recuperacion(s, actor, actual),
            mostrar=self._mensaje_regenerar.setText,
        )
        if hecho is None:
            return
        self.campo_actual_regenerar.clear()
        self.ventana.contexto.avisos.mostrar_clave_recuperacion(self, hecho.valor)

    def _cambiar_con_recuperacion(self) -> None:
        self._mensaje_recuperacion.clear()
        if not self.claves_recuperacion.coinciden():
            self._mensaje_recuperacion.setText(MENSAJE_NO_COINCIDEN)
            return
        actor = self.ventana.actor
        recuperacion = self.campo_recuperacion.text()
        nueva = self.claves_recuperacion.clave()
        hecho = self.ventana.intentar(
            lambda s: cambiar_clave_con_recuperacion(s, actor, recuperacion, nueva),
            mostrar=self._mensaje_recuperacion.setText,
        )
        if hecho is None:
            return
        self.campo_recuperacion.clear()
        self.claves_recuperacion.limpiar()
        self.ventana.contexto.avisos.mostrar_clave_recuperacion(self, hecho.valor)
        self.ventana.contexto.avisos.informar(self, MENSAJE_CLAVE_CAMBIADA)
