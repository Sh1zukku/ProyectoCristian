"""Alta y edición de un cliente."""

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from docvet.models.cliente import Cliente
from docvet.services.clientes import crear_cliente, editar_cliente, obtener_cliente
from docvet.services.esquemas import DatosCliente
from docvet.ui.formularios import construir, etiqueta_mensaje

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

ETIQUETAS_CLIENTE: dict[str, str] = {
    "nombre": "Nombre",
    "apellido": "Apellido",
    "dni_cuit": "DNI/CUIT",
    "observaciones": "Observaciones",
    "calle": "Calle",
    "numero": "Número",
    "localidad": "Localidad",
    "provincia": "Provincia",
    "cp": "Código postal",
    "telefono": "Teléfono",
    "telefono_alternativo": "Teléfono alternativo",
    "correo": "Correo",
}


class ClienteDialogo(QDialog):
    """Sin ``cliente_id`` da de alta. Al editar, lee el cliente de la base al abrirse."""

    def __init__(self, sesion: "SesionUsuario", cliente_id: int | None = None) -> None:
        super().__init__(sesion)
        self.sesion = sesion
        self.cliente_id = cliente_id
        self.setWindowTitle("Nuevo cliente" if cliente_id is None else "Editar cliente")
        self.setMinimumWidth(460)

        self.campos: dict[str, QLineEdit] = {}
        self.campo_observaciones = QPlainTextEdit()
        self.campo_observaciones.setTabChangesFocus(True)
        self.campo_observaciones.setFixedHeight(70)
        self.mensaje = etiqueta_mensaje()
        self.boton_guardar = QPushButton("Guardar")
        self.boton_guardar.setDefault(True)
        self.boton_guardar.clicked.connect(self._guardar)

        self.internacional: dict[str, QCheckBox] = {}
        self.casilla_recordatorios = QCheckBox("Quiere recordatorios")
        self.casilla_correo = QCheckBox("Por correo")
        self.casilla_whatsapp = QCheckBox("Por WhatsApp")
        self.casilla_recordatorios.toggled.connect(self._cambio_principal)
        self.casilla_correo.toggled.connect(self._cambio_canal)
        self.casilla_whatsapp.toggled.connect(self._cambio_canal)
        self._fijar_consentimiento(False, False)

        formulario = QFormLayout()
        for clave, etiqueta in ETIQUETAS_CLIENTE.items():
            if clave == "observaciones":
                formulario.addRow(f"{etiqueta}:", self.campo_observaciones)
            elif clave in ("telefono", "telefono_alternativo"):
                self.campos[clave] = QLineEdit()
                self.internacional[clave] = QCheckBox("Número internacional")
                fila = QHBoxLayout()
                fila.addWidget(self.campos[clave], 1)
                fila.addWidget(self.internacional[clave])
                formulario.addRow(f"{etiqueta}:", fila)
            else:
                self.campos[clave] = QLineEdit()
                formulario.addRow(f"{etiqueta}:", self.campos[clave])

        canales = QHBoxLayout()
        canales.setContentsMargins(24, 0, 0, 0)
        canales.addWidget(self.casilla_correo)
        canales.addWidget(self.casilla_whatsapp)
        canales.addStretch()
        consentimiento = QWidget()
        columna = QVBoxLayout(consentimiento)
        columna.setContentsMargins(0, 0, 0, 0)
        columna.addWidget(self.casilla_recordatorios)
        columna.addLayout(canales)
        formulario.addRow("Recordatorios:", consentimiento)

        disposicion = QVBoxLayout(self)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_guardar)

        if cliente_id is not None:
            self._cargar(cliente_id)

    def _fijar_consentimiento(self, correo: bool, whatsapp: bool) -> None:
        """Pone las tres casillas de una vez, sin que se disparen entre sí."""
        quiere = correo or whatsapp
        for casilla, valor in (
            (self.casilla_recordatorios, quiere),
            (self.casilla_correo, correo),
            (self.casilla_whatsapp, whatsapp),
        ):
            casilla.blockSignals(True)
            casilla.setChecked(valor)
            casilla.blockSignals(False)
        self.casilla_correo.setEnabled(quiere)
        self.casilla_whatsapp.setEnabled(quiere)

    def _cambio_principal(self, marcada: bool) -> None:
        self._fijar_consentimiento(marcada, marcada)

    def _cambio_canal(self, _marcada: bool) -> None:
        self._fijar_consentimiento(
            self.casilla_correo.isChecked(), self.casilla_whatsapp.isChecked()
        )

    def _cargar(self, cliente_id: int) -> None:
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: obtener_cliente(s, actor, cliente_id), mostrar=self.mensaje.setText
        )
        if hecho is None:
            self.boton_guardar.setEnabled(False)
            return
        for clave, campo in self.campos.items():
            campo.setText(getattr(hecho.valor, clave) or "")
        self.campo_observaciones.setPlainText(hecho.valor.observaciones or "")
        for clave, casilla in self.internacional.items():
            casilla.setChecked(getattr(hecho.valor, f"{clave}_internacional"))
        self._fijar_consentimiento(
            hecho.valor.recordatorios_por_correo, hecho.valor.recordatorios_por_whatsapp
        )

    def _guardar(self) -> None:
        self.mensaje.clear()
        valores = {clave: campo.text() for clave, campo in self.campos.items()}
        valores["observaciones"] = self.campo_observaciones.toPlainText()
        valores["recordatorios_por_correo"] = self.casilla_correo.isChecked()
        valores["recordatorios_por_whatsapp"] = self.casilla_whatsapp.isChecked()
        for clave, casilla in self.internacional.items():
            valores[f"{clave}_internacional"] = casilla.isChecked()
        datos = construir(DatosCliente, valores, ETIQUETAS_CLIENTE)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            return
        actor = self.sesion.actor
        cliente_id = self.cliente_id

        def guardar(session: Session) -> Cliente:
            if cliente_id is None:
                return crear_cliente(session, actor, datos)
            return editar_cliente(session, actor, cliente_id, datos)

        hecho = self.sesion.intentar(guardar, mostrar=self.mensaje.setText)
        if hecho is None:
            return
        self.cliente_id = hecho.valor.id
        self.sesion.datos_modificados.emit()
        self.accept()
