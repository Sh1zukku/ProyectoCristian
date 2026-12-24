"""Alta y edición de un registro sanitario, del tipo que sea."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from docvet.models.paciente import Paciente
from docvet.models.sanidad import TipoDesparasitacion
from docvet.services.pacientes import obtener_paciente
from docvet.services.recordatorios import recordatorios_activos
from docvet.ui.formularios import construir, etiqueta_mensaje
from docvet.ui.sanidad_tipos import ClaseCampo, TipoSanitario
from docvet.ui.widgets.fecha import (
    CampoFechaOpcional,
    campo_fecha,
    fijar_fecha,
    leer_fecha,
    sin_rueda,
)
from docvet.ui.widgets.recordatorio import CasillaRecordatorio

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario


@dataclass(frozen=True)
class _Leido:
    paciente: Paciente
    registro: Any | None  # ``None`` en un alta
    correo: str | None
    recordatorios: bool  # si están configurados
    por_correo: bool
    por_whatsapp: bool


class SanidadDialogo(QDialog):
    """Sin ``registro_id`` da de alta. Lee de la base al abrirse, no de la ficha."""

    def __init__(
        self,
        sesion: "SesionUsuario",
        tipo: TipoSanitario,
        *,
        paciente_id: int,
        registro_id: int | None = None,
    ) -> None:
        super().__init__(sesion)
        self.sesion = sesion
        self.tipo = tipo
        self.paciente_id = paciente_id
        self.registro_id = registro_id
        self.setWindowTitle(f"{'Agregar' if registro_id is None else 'Editar'}: {tipo.titulo}")
        self.setMinimumWidth(420)

        self.mensaje = etiqueta_mensaje()
        self.boton_guardar = QPushButton("Guardar")
        self.boton_guardar.setDefault(True)
        self.boton_guardar.clicked.connect(self._guardar)

        leido = self._leer()
        paciente = leido.paciente if leido is not None else None
        registro = leido.registro if leido is not None else None
        self.boton_guardar.setEnabled(leido is not None)

        formulario = QFormLayout()
        self.campos: dict[str, QWidget] = {}
        self.recordatorio = CasillaRecordatorio()
        for campo in tipo.campos:
            widget = _crear_campo(campo.clase, paciente)
            if registro is not None:
                _fijar(widget, getattr(registro, campo.nombre))
            self.campos[campo.nombre] = widget
            formulario.addRow(f"{campo.etiqueta}:", widget)
            if isinstance(widget, CampoFechaOpcional):
                self.recordatorio.seguir(widget)
                formulario.addRow("", self.recordatorio)
        if leido is not None:
            self.recordatorio.mostrar(
                leido.correo,
                leido.recordatorios,
                por_correo=leido.por_correo,
                por_whatsapp=leido.por_whatsapp,
            )
        if registro is not None:
            self.recordatorio.fijar(registro.enviar_recordatorio)

        disposicion = QVBoxLayout(self)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_guardar)

    def _leer(self) -> _Leido | None:
        actor = self.sesion.actor

        def leer(session: Session) -> _Leido:
            paciente = obtener_paciente(session, actor, self.paciente_id)
            registro = None
            if self.registro_id is not None:
                registro = self.tipo.obtener(session, actor, self.registro_id)
            return _Leido(
                paciente=paciente,
                registro=registro,
                correo=paciente.cliente.correo,
                recordatorios=recordatorios_activos(session, actor),
                por_correo=paciente.cliente.recordatorios_por_correo,
                por_whatsapp=paciente.cliente.recordatorios_por_whatsapp,
            )

        hecho = self.sesion.intentar(leer, mostrar=self.mensaje.setText)
        return None if hecho is None else hecho.valor

    def _guardar(self) -> None:
        self.mensaje.clear()
        valores = {nombre: _valor(widget) for nombre, widget in self.campos.items()}
        valores["enviar_recordatorio"] = self.recordatorio.valor()
        datos = construir(self.tipo.modelo, valores, self.tipo.etiquetas)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            return
        actor = self.sesion.actor
        registro_id = self.registro_id

        def guardar(session: Session) -> int:
            if registro_id is None:
                return self.tipo.registrar(session, actor, self.paciente_id, datos).id
            return self.tipo.editar(session, actor, registro_id, datos).id

        hecho = self.sesion.intentar(guardar, mostrar=self.mensaje.setText)
        if hecho is None:
            return
        self.registro_id = hecho.valor
        if registro_id is None:
            self.sesion.preguntar_avisos_anteriores((self.tipo.registro, hecho.valor), self)
        self.sesion.datos_modificados.emit()
        self.accept()


def _crear_campo(clase: ClaseCampo, paciente: Paciente | None) -> QWidget:
    if clase == "fecha":
        # Después del fallecimiento no hay registros.
        return campo_fecha(paciente.fecha_fallecimiento if paciente is not None else None)
    if clase == "fecha_opcional":
        return CampoFechaOpcional()
    if clase == "tipo":
        combo = QComboBox()
        for tipo in TipoDesparasitacion:
            combo.addItem(tipo.value.capitalize(), tipo)
        sin_rueda(combo)
        return combo
    return QLineEdit()


def _fijar(widget: QWidget, valor: Any) -> None:
    if isinstance(widget, QDateEdit):
        fijar_fecha(widget, valor)
    elif isinstance(widget, CampoFechaOpcional):
        widget.fijar(valor)
    elif isinstance(widget, QComboBox):
        widget.setCurrentIndex(widget.findData(valor))
    elif isinstance(widget, QLineEdit):
        widget.setText(valor or "")


def _valor(widget: QWidget) -> object:
    if isinstance(widget, QDateEdit):
        return leer_fecha(widget)
    if isinstance(widget, CampoFechaOpcional):
        return widget.valor()
    if isinstance(widget, QComboBox):
        return widget.currentData()
    assert isinstance(widget, QLineEdit)
    return widget.text()
