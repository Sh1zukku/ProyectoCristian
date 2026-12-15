"""Alta y edición de un animal, y marca de fallecimiento."""

from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
)
from sqlalchemy.orm import Session

from docvet.models.paciente import Paciente, Sexo
from docvet.services.esquemas import DatosPaciente
from docvet.services.pacientes import (
    crear_paciente,
    editar_paciente,
    marcar_fallecido,
    obtener_paciente,
)
from docvet.ui.formularios import construir, etiqueta_mensaje
from docvet.ui.presentacion import formatear_fecha

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

ETIQUETAS_PACIENTE: dict[str, str] = {
    "nombre": "Nombre",
    "especie": "Especie",
    "raza": "Raza",
    "color": "Color",
    "sexo": "Sexo",
    "castrado": "Castrado",
    "fecha_nacimiento": "Fecha de nacimiento",
    "edad_declarada_anios": "Años",
    "edad_declarada_meses": "Meses",
    "edad_declarada_fecha": "Fecha en que se declaró la edad",
}


def _campo_fecha() -> QDateEdit:
    """Fecha con calendario; arranca en hoy y no acepta fechas futuras."""
    campo = QDateEdit(QDate.currentDate())
    campo.setCalendarPopup(True)
    campo.setDisplayFormat("dd/MM/yyyy")
    campo.setMaximumDate(QDate.currentDate())
    return campo


class PacienteDialogo(QDialog):
    """Con ``cliente_id`` da de alta; con ``paciente_id`` edita lo que hay en la base."""

    def __init__(
        self,
        sesion: "SesionUsuario",
        *,
        cliente_id: int | None = None,
        paciente_id: int | None = None,
    ) -> None:
        if (cliente_id is None) == (paciente_id is None):
            raise ValueError("Se indica cliente_id o paciente_id, uno solo.")
        super().__init__(sesion)
        self.sesion = sesion
        self.paciente_id = paciente_id
        self._cliente_id = cliente_id
        # Años, meses y fecha de la edad declarada que ya estaba guardada.
        self._declarada: tuple[int, int | None, date] | None = None
        self.setWindowTitle("Nuevo animal" if paciente_id is None else "Editar animal")
        self.setMinimumWidth(460)

        self.campo_nombre = QLineEdit()
        self.campo_especie = QLineEdit()
        self.campo_raza = QLineEdit()
        self.campo_color = QLineEdit()
        self.combo_sexo = QComboBox()
        self.combo_sexo.addItem("Macho", Sexo.MACHO)
        self.combo_sexo.addItem("Hembra", Sexo.HEMBRA)
        self.combo_sexo.addItem("No se sabe", Sexo.DESCONOCIDO)
        self.combo_castrado = QComboBox()
        self.combo_castrado.addItem("No se sabe", None)
        self.combo_castrado.addItem("Sí", True)
        self.combo_castrado.addItem("No", False)
        self._elegir_sexo(Sexo.DESCONOCIDO)

        self.opcion_sin_edad = QRadioButton("No se sabe")
        self.opcion_nacimiento = QRadioButton("Fecha de nacimiento")
        self.opcion_edad_declarada = QRadioButton("Edad aproximada")
        self.campo_nacimiento = _campo_fecha()
        self.campo_anios = QSpinBox()
        self.campo_anios.setRange(0, 40)
        self.campo_meses = QSpinBox()
        self.campo_meses.setRange(0, 11)
        # La ficha muestra la edad de hoy, y acá se ve la declarada: aclara de cuándo es.
        self.ayuda_edad = QLabel()
        self.campo_anios.valueChanged.connect(self._mostrar_ayuda_edad)
        self.campo_meses.valueChanged.connect(self._mostrar_ayuda_edad)
        opciones = QButtonGroup(self)
        for opcion in (self.opcion_sin_edad, self.opcion_nacimiento, self.opcion_edad_declarada):
            opciones.addButton(opcion)
            opcion.toggled.connect(self._habilitar_edad)
        self.opcion_sin_edad.setChecked(True)

        self.mensaje = etiqueta_mensaje()
        self.boton_guardar = QPushButton("Guardar")
        self.boton_guardar.setDefault(True)
        self.boton_guardar.clicked.connect(self._guardar)

        aproximada = QHBoxLayout()
        aproximada.addWidget(self.campo_anios)
        aproximada.addWidget(QLabel("años"))
        aproximada.addWidget(self.campo_meses)
        aproximada.addWidget(QLabel("meses"))
        aproximada.addWidget(self.ayuda_edad)
        aproximada.addStretch()

        formulario = QFormLayout()
        formulario.addRow("Nombre:", self.campo_nombre)
        formulario.addRow("Especie:", self.campo_especie)
        formulario.addRow("Raza:", self.campo_raza)
        formulario.addRow("Color:", self.campo_color)
        formulario.addRow("Sexo:", self.combo_sexo)
        formulario.addRow("Castrado:", self.combo_castrado)
        formulario.addRow("Edad:", self.opcion_sin_edad)
        formulario.addRow(self.opcion_nacimiento, self.campo_nacimiento)
        formulario.addRow(self.opcion_edad_declarada, aproximada)

        disposicion = QVBoxLayout(self)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_guardar)

        if paciente_id is not None:
            self._cargar(paciente_id)
        self._mostrar_ayuda_edad()

    def _elegir_sexo(self, sexo: Sexo) -> None:
        self.combo_sexo.setCurrentIndex(self.combo_sexo.findData(sexo))

    def _habilitar_edad(self) -> None:
        self.campo_nacimiento.setEnabled(self.opcion_nacimiento.isChecked())
        self.campo_anios.setEnabled(self.opcion_edad_declarada.isChecked())
        self.campo_meses.setEnabled(self.opcion_edad_declarada.isChecked())

    def _cargar(self, paciente_id: int) -> None:
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: obtener_paciente(s, actor, paciente_id), mostrar=self.mensaje.setText
        )
        if hecho is None:
            self.boton_guardar.setEnabled(False)
            return
        paciente = hecho.valor
        self.campo_nombre.setText(paciente.nombre)
        self.campo_especie.setText(paciente.especie)
        self.campo_raza.setText(paciente.raza or "")
        self.campo_color.setText(paciente.color or "")
        self._elegir_sexo(paciente.sexo)
        self.combo_castrado.setCurrentIndex({None: 0, True: 1, False: 2}[paciente.castrado])
        if paciente.fecha_nacimiento is not None:
            nacimiento = paciente.fecha_nacimiento
            self.opcion_nacimiento.setChecked(True)
            self.campo_nacimiento.setDate(QDate(nacimiento.year, nacimiento.month, nacimiento.day))
        elif (
            paciente.edad_declarada_anios is not None and paciente.edad_declarada_fecha is not None
        ):
            self._declarada = (
                paciente.edad_declarada_anios,
                paciente.edad_declarada_meses,
                paciente.edad_declarada_fecha,
            )
            self.opcion_edad_declarada.setChecked(True)
            self.campo_anios.setValue(paciente.edad_declarada_anios)
            self.campo_meses.setValue(paciente.edad_declarada_meses or 0)

    def _edad_declarada(self) -> tuple[int, int | None, date]:
        """Años, meses y fecha en que se declaró.

        La edad sigue avanzando desde ese día: si no la tocaron, vale la fecha
        original. Declararla hoy de nuevo rejuvenecería al animal.
        """
        anios, meses = self.campo_anios.value(), self.campo_meses.value()
        if self._declarada is not None:
            anios_previos, meses_previos, _ = self._declarada
            if (anios, meses) == (anios_previos, meses_previos or 0):
                return self._declarada
        return anios, meses, date.today()

    def _mostrar_ayuda_edad(self) -> None:
        declarada = self._edad_declarada()[2]
        es_de_hoy = declarada == date.today()
        self.ayuda_edad.setText("(a hoy)" if es_de_hoy else f"(al {formatear_fecha(declarada)})")

    def _valores_de_edad(self) -> dict[str, object]:
        if self.opcion_nacimiento.isChecked():
            return {"fecha_nacimiento": self.campo_nacimiento.date().toPython()}
        if not self.opcion_edad_declarada.isChecked():
            return {}
        anios, meses, fecha = self._edad_declarada()
        return {
            "edad_declarada_anios": anios,
            "edad_declarada_meses": meses,
            "edad_declarada_fecha": fecha,
        }

    def _guardar(self) -> None:
        self.mensaje.clear()
        valores = {
            "nombre": self.campo_nombre.text(),
            "especie": self.campo_especie.text(),
            "raza": self.campo_raza.text(),
            "color": self.campo_color.text(),
            "sexo": self.combo_sexo.currentData(),
            "castrado": self.combo_castrado.currentData(),
            **self._valores_de_edad(),
        }
        datos = construir(DatosPaciente, valores, ETIQUETAS_PACIENTE)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            return
        actor = self.sesion.actor
        cliente_id, paciente_id = self._cliente_id, self.paciente_id

        def guardar(session: Session) -> Paciente:
            if paciente_id is not None:
                return editar_paciente(session, actor, paciente_id, datos)
            assert cliente_id is not None
            return crear_paciente(session, actor, cliente_id, datos)

        hecho = self.sesion.intentar(guardar, mostrar=self.mensaje.setText)
        if hecho is None:
            return
        self.paciente_id = hecho.valor.id
        self.sesion.datos_modificados.emit()
        self.accept()


class FallecimientoDialogo(QDialog):
    def __init__(self, sesion: "SesionUsuario", paciente_id: int) -> None:
        super().__init__(sesion)
        self.sesion = sesion
        self.paciente_id = paciente_id
        self.setWindowTitle("Marcar fallecido")

        self.campo_fecha = _campo_fecha()
        self.mensaje = etiqueta_mensaje()
        self.boton_guardar = QPushButton("Marcar fallecido")
        self.boton_guardar.setDefault(True)
        self.boton_guardar.clicked.connect(self._guardar)

        formulario = QFormLayout()
        formulario.addRow("Fecha de fallecimiento:", self.campo_fecha)
        disposicion = QVBoxLayout(self)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_guardar)

    def _guardar(self) -> None:
        self.mensaje.clear()
        actor = self.sesion.actor
        fecha = self.campo_fecha.date().toPython()
        hecho = self.sesion.intentar(
            lambda s: marcar_fallecido(s, actor, self.paciente_id, True, fecha),
            mostrar=self.mensaje.setText,
        )
        if hecho is None:
            return
        self.sesion.datos_modificados.emit()
        self.accept()
