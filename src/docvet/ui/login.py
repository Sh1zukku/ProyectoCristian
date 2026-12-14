"""Login y recuperación de acceso del propietario."""

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from docvet.models.usuario import Usuario
from docvet.services.autenticacion import autenticar
from docvet.services.cuenta import recuperar_acceso_propietario
from docvet.ui.contexto import ContextoApp
from docvet.ui.formularios import etiqueta_mensaje
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN, CamposClaveNueva

MENSAJE_RECUPERADO = "Listo: ya podés entrar con tu contraseña nueva."

_SOLO_PROPIETARIO = (
    "Solo para el propietario. Si sos otro usuario, pedile al propietario que te "
    "resetee la contraseña."
)


class LoginDialogo(QDialog):
    def __init__(self, contexto: ContextoApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.contexto = contexto
        self.usuario: Usuario | None = None
        self.setWindowTitle("DocVet — Iniciar sesión")

        self.campo_usuario = QLineEdit()
        self.campo_clave = QLineEdit()
        self.campo_clave.setEchoMode(QLineEdit.EchoMode.Password)
        self.mensaje = etiqueta_mensaje()
        self.boton_entrar = QPushButton("Entrar")
        self.boton_entrar.setDefault(True)
        self.boton_entrar.clicked.connect(self._entrar)
        self.boton_olvide = QPushButton("Olvidé mi contraseña")
        self.boton_olvide.setFlat(True)
        self.boton_olvide.setAutoDefault(False)
        self.boton_olvide.clicked.connect(lambda: self.abrir_recuperacion())

        formulario = QFormLayout()
        formulario.addRow("Usuario:", self.campo_usuario)
        formulario.addRow("Contraseña:", self.campo_clave)

        disposicion = QVBoxLayout(self)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_entrar)
        disposicion.addWidget(self.boton_olvide)

    def abrir_recuperacion(self) -> None:
        RecuperarAccesoDialogo(self.contexto, self).exec()

    def _entrar(self) -> None:
        username = self.campo_usuario.text()
        clave = self.campo_clave.text()
        hecho = self.contexto.intentar(
            self, lambda s: autenticar(s, username, clave), mostrar=self.mensaje.setText
        )
        if hecho is None:
            self.campo_clave.clear()
            self.campo_clave.setFocus()
            return
        self.usuario = hecho.valor
        self.accept()


class RecuperarAccesoDialogo(QDialog):
    def __init__(self, contexto: ContextoApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.contexto = contexto
        self.setWindowTitle("Recuperar el acceso")

        aviso = QLabel(_SOLO_PROPIETARIO)
        aviso.setWordWrap(True)
        self.campo_recuperacion = QLineEdit()
        self.campo_recuperacion.setPlaceholderText("XXXX-XXXX-XXXX-XXXX-XXXX")
        self.claves = CamposClaveNueva()
        self.mensaje = etiqueta_mensaje()
        self.boton_aceptar = QPushButton("Cambiar contraseña")
        self.boton_aceptar.setDefault(True)
        self.boton_aceptar.clicked.connect(self._aceptar)

        formulario = QFormLayout()
        formulario.addRow("Clave de recuperación:", self.campo_recuperacion)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(aviso)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.claves)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_aceptar)

    def _aceptar(self) -> None:
        if not self.claves.coinciden():
            self.mensaje.setText(MENSAJE_NO_COINCIDEN)
            return
        clave_recuperacion = self.campo_recuperacion.text()
        nueva = self.claves.clave()
        hecho = self.contexto.intentar(
            self,
            lambda s: recuperar_acceso_propietario(s, clave_recuperacion, nueva),
            mostrar=self.mensaje.setText,
        )
        if hecho is None:
            return
        self.contexto.avisos.mostrar_clave_recuperacion(self, hecho.valor)
        self.contexto.avisos.informar(self, MENSAJE_RECUPERADO)
        self.accept()
