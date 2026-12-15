"""Alta y edición de un estudio. Los archivos se agregan después, desde la sección."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)
from sqlalchemy.orm import Session

from docvet.errores import EstudioModificado
from docvet.models.clinica import Consulta
from docvet.models.estudios import Estudio, TipoEstudio
from docvet.models.paciente import Paciente
from docvet.services.clinica import listar_consultas
from docvet.services.esquemas import DatosEstudio
from docvet.services.estudios import editar_estudio, obtener_estudio, registrar_estudio
from docvet.services.pacientes import obtener_paciente
from docvet.ui.formularios import construir, etiqueta_mensaje
from docvet.ui.presentacion import texto_consulta
from docvet.ui.widgets.fecha import campo_fecha, fijar_fecha, fijar_tope, leer_fecha, sin_rueda

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

ETIQUETAS_ESTUDIO: dict[str, str] = {
    "tipo": "Tipo",
    "fecha": "Fecha",
    "descripcion": "Descripción",
    "interpretacion": "Interpretación",
    "consulta_id": "Consulta",
}
SIN_CONSULTA = "Sin consulta"


@dataclass(frozen=True)
class _Leido:
    paciente: Paciente
    consultas: list[Consulta]
    estudio: Estudio | None


class EstudioDialogo(QDialog):
    """Sin ``estudio_id`` da de alta. Al editar, lee el estudio de la base al abrirse."""

    def __init__(
        self, sesion: "SesionUsuario", *, paciente_id: int, estudio_id: int | None = None
    ) -> None:
        super().__init__(sesion)
        self.sesion = sesion
        self.paciente_id = paciente_id
        self.estudio_id = estudio_id
        self._version: int | None = None  # ``None`` hasta que se pudo leer
        self.setWindowTitle("Nuevo estudio" if estudio_id is None else "Editar estudio")
        self.setMinimumWidth(520)

        self.combo_tipo = QComboBox()
        for tipo in TipoEstudio:
            self.combo_tipo.addItem(tipo.etiqueta, tipo)
        self.campo_fecha = campo_fecha()
        self.campo_descripcion = _campo_texto()
        self.campo_interpretacion = _campo_texto()
        self.combo_consulta = QComboBox()
        for combo in (self.combo_tipo, self.combo_consulta):
            sin_rueda(combo)
        self.mensaje = etiqueta_mensaje()
        self.boton_guardar = QPushButton("Guardar")
        self.boton_guardar.setDefault(True)
        self.boton_guardar.clicked.connect(self._guardar)

        formulario = QFormLayout()
        for campo, widget in (
            ("tipo", self.combo_tipo),
            ("fecha", self.campo_fecha),
            ("descripcion", self.campo_descripcion),
            ("interpretacion", self.campo_interpretacion),
            ("consulta_id", self.combo_consulta),
        ):
            formulario.addRow(f"{ETIQUETAS_ESTUDIO[campo]}:", widget)
        disposicion = QVBoxLayout(self)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_guardar)

        self.recargar()

    # --- Datos ---

    def recargar(self) -> None:
        """Descarta lo escrito y vuelve a leer. Si no se puede, queda lo que había."""
        hecho = self.sesion.intentar(self._leer, mostrar=self.mensaje.setText)
        if hecho is None:
            self.boton_guardar.setEnabled(self._version is not None)
            return
        self.mensaje.clear()
        self.boton_guardar.setEnabled(True)
        self._mostrar(hecho.valor)

    def _leer(self, session: Session) -> _Leido:
        actor = self.sesion.actor
        estudio = None
        paciente_id = self.paciente_id
        if self.estudio_id is not None:
            estudio = obtener_estudio(session, actor, self.estudio_id)
            paciente_id = estudio.paciente_id  # pudieron haberlo movido
        consultas = listar_consultas(session, actor, paciente_id)
        actual = estudio.consulta if estudio is not None else None
        if actual is not None and actual.anulado:
            consultas.append(actual)  # la que ya tenía se conserva
        return _Leido(obtener_paciente(session, actor, paciente_id), consultas, estudio)

    def _mostrar(self, leido: _Leido) -> None:
        estudio = leido.estudio
        fijar_tope(self.campo_fecha, leido.paciente.fecha_fallecimiento)
        self.combo_consulta.clear()
        self.combo_consulta.addItem(SIN_CONSULTA, None)
        for consulta in leido.consultas:
            self.combo_consulta.addItem(texto_consulta(consulta), consulta.id)
        if estudio is None:
            self._version = 0
            return
        self._version = estudio.version
        self.combo_tipo.setCurrentIndex(self.combo_tipo.findData(estudio.tipo))
        fijar_fecha(self.campo_fecha, estudio.fecha)
        self.campo_descripcion.setPlainText(estudio.descripcion)
        self.campo_interpretacion.setPlainText(estudio.interpretacion or "")
        if estudio.consulta_id is not None:
            self.combo_consulta.setCurrentIndex(self.combo_consulta.findData(estudio.consulta_id))

    # --- Guardar ---

    def _guardar(self) -> None:
        self.mensaje.clear()
        valores = {
            "tipo": self.combo_tipo.currentData(),
            "fecha": leer_fecha(self.campo_fecha),
            "descripcion": self.campo_descripcion.toPlainText(),
            "interpretacion": self.campo_interpretacion.toPlainText(),
            "consulta_id": self.combo_consulta.currentData(),
        }
        datos = construir(DatosEstudio, valores, ETIQUETAS_ESTUDIO)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            return
        actor = self.sesion.actor
        estudio_id, version = self.estudio_id, self._version
        assert version is not None

        def guardar(session: Session) -> int:
            if estudio_id is None:
                return registrar_estudio(session, actor, self.paciente_id, datos).id
            return editar_estudio(session, actor, estudio_id, datos, version_esperada=version).id

        hecho = self.sesion.intentar(
            guardar, mostrar=self.mensaje.setText, al_error=self._al_fallar
        )
        if hecho is None:
            return
        self.estudio_id = hecho.valor
        self.sesion.datos_modificados.emit()
        self.accept()

    def _al_fallar(self, error: Exception) -> None:
        if isinstance(error, EstudioModificado) and self.sesion.confirmar_recarga(self, error):
            self.recargar()


def _campo_texto() -> QPlainTextEdit:
    campo = QPlainTextEdit()
    campo.setTabChangesFocus(True)
    campo.setMinimumHeight(90)
    return campo
