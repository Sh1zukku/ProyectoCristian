"""Asistente de primer arranque: crea la cuenta del propietario."""

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from docvet.errores import PrimerArranqueYaRealizado
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import crear_propietario_inicial
from docvet.ui.contexto import ContextoApp
from docvet.ui.formularios import AYUDA_USERNAME, etiqueta_mensaje, leer_nuevo_usuario
from docvet.ui.widgets.clave_nueva import CamposClaveNueva

MENSAJE_YA_REALIZADO = "Ya se creó el propietario desde otra PC. Iniciá sesión."

_BIENVENIDA = (
    "Bienvenido a DocVet. Creá la cuenta del propietario: es la que administra "
    "los usuarios y tiene todos los permisos."
)


class PrimerArranqueDialogo(QDialog):
    def __init__(self, contexto: ContextoApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.contexto = contexto
        self.usuario: Usuario | None = None
        self.setWindowTitle("DocVet — Primer arranque")

        bienvenida = QLabel(_BIENVENIDA)
        bienvenida.setWordWrap(True)

        self.campo_usuario = QLineEdit()
        ayuda = QLabel(AYUDA_USERNAME)
        ayuda.setStyleSheet("color: gray;")
        self.campo_nombre = QLineEdit()
        self.claves = CamposClaveNueva()
        self.mensaje = etiqueta_mensaje()
        self.boton_crear = QPushButton("Crear propietario")
        self.boton_crear.setDefault(True)
        self.boton_crear.clicked.connect(self._crear)

        formulario = QFormLayout()
        formulario.addRow("Usuario:", self.campo_usuario)
        formulario.addRow("", ayuda)
        formulario.addRow("Nombre:", self.campo_nombre)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(bienvenida)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.claves)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_crear)

    def _crear(self) -> None:
        datos = leer_nuevo_usuario(self.campo_usuario.text(), self.campo_nombre.text(), self.claves)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            return

        ya_realizado = False

        def al_error(error: Exception) -> None:
            nonlocal ya_realizado
            ya_realizado = isinstance(error, PrimerArranqueYaRealizado)

        hecho = self.contexto.intentar(
            self,
            lambda s: crear_propietario_inicial(s, datos),
            mostrar=self.mensaje.setText,
            al_error=al_error,
        )
        if ya_realizado:
            self.contexto.avisos.informar(self, MENSAJE_YA_REALIZADO)
            self.reject()
            return
        if hecho is None:
            return
        self.contexto.avisos.mostrar_clave_recuperacion(self, hecho.valor.clave_recuperacion)
        self.usuario = hecho.valor.propietario
        self.accept()
