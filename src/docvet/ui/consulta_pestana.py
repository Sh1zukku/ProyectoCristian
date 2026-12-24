"""Pestaña para cargar o editar una consulta.

Es un borrador: no se recarga sola y avisa si se la cierra con cambios. Va al lado
de la ficha para poder mirar el historial mientras se escribe.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from docvet.errores import ConsultaModificada
from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta, SistemaCorporal
from docvet.models.paciente import Paciente
from docvet.services.clientes import obtener_cliente
from docvet.services.clinica import editar_consulta, obtener_consulta, registrar_consulta
from docvet.services.esquemas import DatosConsulta
from docvet.services.pacientes import obtener_paciente
from docvet.services.recordatorios import TipoRegistro, recordatorios_activos
from docvet.services.usuarios import listar_veterinarios
from docvet.ui.formularios import construir, etiqueta_mensaje, etiqueta_valor
from docvet.ui.presentacion import formatear_decimal, formatear_fecha, nombre_cliente
from docvet.ui.widgets.examen_sistemas import ExamenSistemas
from docvet.ui.widgets.fecha import (
    CampoFechaOpcional,
    actualizar_tope,
    campo_fecha,
    fijar_fecha,
    fijar_tope,
    leer_fecha,
    sin_rueda,
)
from docvet.ui.widgets.recordatorio import CasillaRecordatorio

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

# Los campos de cada sub-pestaña, en orden (los sistemas van aparte, en Examen).
GRUPOS_CONSULTA: dict[str, dict[str, str]] = {
    "Anamnesis": {
        "motivo_consulta": "Motivo",
        "historia": "Historia",
        "relato_propietario": "Relato del propietario",
    },
    "Examen": {
        "peso_kg": "Peso (kg)",
        "temperatura_c": "Temperatura (°C)",
        "frecuencia_cardiaca": "FC (lat/min)",
        "frecuencia_respiratoria": "FR (resp/min)",
        "tllc_seg": "TLLC (s)",
        "mucosas": "Mucosas",
    },
    "Evaluación": {
        "diagnosticos_diferenciales": "Diagnósticos diferenciales",
        "diagnostico_provisorio": "Diagnóstico provisorio",
        "diagnostico_final": "Diagnóstico final",
    },
    "Plan": {
        "plan_diagnostico": "Plan diagnóstico",
        "plan_terapeutico": "Plan terapéutico",
        "pronostico": "Pronóstico",
        "indicaciones_propietario": "Indicaciones al propietario",
        "fecha_control": "Fecha de control",
    },
}
_ETIQUETAS_SISTEMAS = {f"sistemas.{s.value}": s.etiqueta for s in SistemaCorporal}
ETIQUETAS_CONSULTA: dict[str, str] = {
    "fecha_consulta": "Fecha",
    "veterinario_id": "Veterinario",
    **{campo: etiqueta for grupo in GRUPOS_CONSULTA.values() for campo, etiqueta in grupo.items()},
    **_ETIQUETAS_SISTEMAS,
}
_NUMERICOS = frozenset(GRUPOS_CONSULTA["Examen"]) - {"mucosas"}
_YA_NO_ESTA = " (ya no está activo como veterinario)"
MENSAJE_SIN_VETERINARIOS = "No hay veterinarios activos. El propietario los define en Usuarios."


@dataclass(frozen=True)
class _Leido:
    paciente: Paciente
    cliente: Cliente
    veterinarios: list[tuple[int, str]]
    consulta: Consulta | None
    # El de la consulta, que puede no estar más en la lista.
    veterinario: tuple[int, str] | None
    recordatorios: bool  # si están configurados
    por_correo: bool
    por_whatsapp: bool


class ConsultaPestana(QWidget):
    """Sin ``consulta_id`` carga una consulta nueva."""

    def __init__(
        self, sesion: "SesionUsuario", paciente_id: int, consulta_id: int | None = None
    ) -> None:
        super().__init__()
        self.sesion = sesion
        self.paciente_id = paciente_id
        self.consulta_id = consulta_id
        self._titulo = "Consulta"
        self._version = 0
        self._fallecimiento: date | None = None
        # Lo que había al abrir; ``None`` hasta que se pudo leer.
        self._al_abrir: dict[str, object] | None = None
        self._cargando = False

        # Dos animales pueden llamarse igual: dice también de quién es.
        self.etiqueta_paciente = etiqueta_valor()
        self.campo_fecha = campo_fecha()
        self.combo_veterinario = QComboBox()
        sin_rueda(self.combo_veterinario)
        self.campos: dict[str, QWidget] = {}
        self.examen = ExamenSistemas()
        self.recordatorio = CasillaRecordatorio()  # el de la fecha de control
        self.subpestanas = QTabWidget()
        self.mensaje = etiqueta_mensaje()
        self.boton_guardar = QPushButton("Guardar consulta")
        self.boton_guardar.clicked.connect(self._guardar)

        for grupo, campos in GRUPOS_CONSULTA.items():
            for campo in campos:
                self.campos[campo] = _crear_campo(campo, grupo)
            self.subpestanas.addTab(self._armar_grupo(grupo), grupo)

        cabecera = QHBoxLayout()
        for campo, widget in (
            ("fecha_consulta", self.campo_fecha),
            ("veterinario_id", self.combo_veterinario),
        ):
            cabecera.addWidget(QLabel(f"{ETIQUETAS_CONSULTA[campo]}:"))
            cabecera.addWidget(widget)
        cabecera.addStretch()
        pie = QHBoxLayout()
        pie.addWidget(self.mensaje, 1)
        pie.addWidget(self.boton_guardar)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.etiqueta_paciente)
        disposicion.addLayout(cabecera)
        disposicion.addWidget(self.subpestanas, 1)
        disposicion.addLayout(pie)

        self._conectar_cambios()
        self.sesion.actor_actualizado.connect(self._actualizar_tope)
        self.recargar()

    # --- Armado ---

    def _armar_grupo(self, grupo: str) -> QWidget:
        pagina = QWidget()
        etiquetas = GRUPOS_CONSULTA[grupo]
        disposicion = QVBoxLayout(pagina)
        if grupo == "Examen":
            disposicion.addLayout(self._armar_mediciones(etiquetas))
            disposicion.addWidget(self.examen)
            disposicion.addStretch()
            desplazable = QScrollArea()
            desplazable.setWidgetResizable(True)
            desplazable.setFrameShape(QScrollArea.Shape.NoFrame)
            desplazable.setWidget(pagina)
            return desplazable
        for campo, etiqueta in etiquetas.items():
            widget = self.campos[campo]
            if isinstance(widget, CampoFechaOpcional):
                fila = QHBoxLayout()
                fila.addWidget(QLabel(f"{etiqueta}:"))
                fila.addWidget(widget)
                fila.addStretch()
                disposicion.addLayout(fila)
                self.recordatorio.seguir(widget)
                disposicion.addWidget(self.recordatorio)
            else:
                disposicion.addWidget(QLabel(f"{etiqueta}:"))
                disposicion.addWidget(widget, 1)
        return pagina

    def _armar_mediciones(self, etiquetas: dict[str, str]) -> QGridLayout:
        grilla = QGridLayout()
        por_fila = 3
        for indice, (campo, etiqueta) in enumerate(etiquetas.items()):
            formulario = QFormLayout()
            formulario.addRow(f"{etiqueta}:", self.campos[campo])
            grilla.addLayout(formulario, indice // por_fila, indice % por_fila)
        return grilla

    def _conectar_cambios(self) -> None:
        self.campo_fecha.dateChanged.connect(lambda _: self._cambio())
        self.combo_veterinario.currentIndexChanged.connect(lambda _: self._cambio())
        self.examen.cambio.connect(self._cambio)
        self.recordatorio.cambio.connect(self._cambio)
        self.sesion.datos_modificados.connect(self._releer_consentimiento)
        for widget in self.campos.values():
            if isinstance(widget, QPlainTextEdit | QLineEdit):
                widget.textChanged.connect(lambda *_: self._cambio())
            elif isinstance(widget, CampoFechaOpcional):
                widget.cambio.connect(self._cambio)

    # --- Datos ---

    def titulo(self) -> str:
        return self._titulo

    def recargar(self) -> None:
        """Descarta lo escrito y vuelve a leer de la base.

        Si no se puede leer, lo escrito queda como estaba.
        """
        hecho = self.sesion.intentar(self._leer, mostrar=self.mensaje.setText)
        if hecho is None:
            self.boton_guardar.setEnabled(self._al_abrir is not None)
            return
        self._cargando = True
        try:
            self._mostrar(hecho.valor)
        finally:
            self._cargando = False
        self._al_abrir = self.valores()
        hay_veterinario = self.combo_veterinario.count() > 0
        self.mensaje.setText("" if hay_veterinario else MENSAJE_SIN_VETERINARIOS)
        self.boton_guardar.setEnabled(hay_veterinario)
        self._cambio()

    def _leer(self, session: Session) -> _Leido:
        actor = self.sesion.actor
        consulta, veterinario = None, None
        if self.consulta_id is not None:
            consulta = obtener_consulta(session, actor, self.consulta_id)
            veterinario = (consulta.veterinario_id, consulta.veterinario.nombre)
        paciente = obtener_paciente(session, actor, self.paciente_id)
        cliente = obtener_cliente(session, actor, paciente.cliente_id)
        return _Leido(
            paciente=paciente,
            cliente=cliente,
            veterinarios=[(v.id, v.nombre) for v in listar_veterinarios(session, actor)],
            consulta=consulta,
            veterinario=veterinario,
            recordatorios=recordatorios_activos(session, actor),
            por_correo=cliente.recordatorios_por_correo,
            por_whatsapp=cliente.recordatorios_por_whatsapp,
        )

    def _releer_consentimiento(self) -> None:
        """Si cambió el consentimiento del cliente, actualiza solo la casilla.

        Es un borrador que no recarga con ``datos_modificados``: no se toca nada más.
        """
        if self._al_abrir is None:
            return
        hecho = self.sesion.intentar(self._leer, mostrar=self.mensaje.setText)
        if hecho is None:
            return
        leido = hecho.valor
        self._cargando = True
        try:
            self.recordatorio.mostrar(
                leido.cliente.correo,
                leido.recordatorios,
                por_correo=leido.por_correo,
                por_whatsapp=leido.por_whatsapp,
            )
        finally:
            self._cargando = False

    def _mostrar(self, leido: _Leido) -> None:
        consulta = leido.consulta
        # Después del fallecimiento no hay consultas.
        self._fallecimiento = leido.paciente.fecha_fallecimiento
        fijar_tope(self.campo_fecha, self._fallecimiento)
        raza = f", {leido.paciente.raza}" if leido.paciente.raza else ""
        self.etiqueta_paciente.setText(
            f"{leido.paciente.nombre} · {leido.paciente.especie}{raza} · "
            f"Cliente: {nombre_cliente(leido.cliente)}"
        )
        self.combo_veterinario.clear()
        for veterinario_id, nombre in leido.veterinarios:
            self.combo_veterinario.addItem(nombre, veterinario_id)
        if consulta is None:
            self._titulo = f"{leido.paciente.nombre} · Consulta nueva"
            self._version = 0
        else:
            self._titulo = (
                f"{leido.paciente.nombre} · Consulta {formatear_fecha(consulta.fecha_consulta)}"
            )
            self._version = consulta.version
            fijar_fecha(self.campo_fecha, consulta.fecha_consulta)
        if leido.veterinario is not None:
            self._elegir_veterinario(*leido.veterinario)
        for campo, widget in self.campos.items():
            _fijar(widget, None if consulta is None else getattr(consulta, campo))
        self.recordatorio.fijar(consulta is None or consulta.enviar_recordatorio)
        self.recordatorio.mostrar(
            leido.cliente.correo,
            leido.recordatorios,
            por_correo=leido.por_correo,
            por_whatsapp=leido.por_whatsapp,
        )
        self.examen.fijar([] if consulta is None else consulta.sistemas)

    def _actualizar_tope(self) -> None:
        """Si la pestaña quedó abierta desde ayer, hoy también se puede elegir.

        Corre al activarse la ventana. La fecha de un borrador no se toca; la de una
        consulta nueva sin empezar pasa a hoy.
        """
        if self._al_abrir is None:
            return
        sin_empezar = self.consulta_id is None and not self.tiene_cambios()
        if actualizar_tope(self.campo_fecha, self._fallecimiento) and sin_empezar:
            fijar_tope(self.campo_fecha, self._fallecimiento)
            self._al_abrir = self.valores()
            self._cambio()

    def _elegir_veterinario(self, veterinario_id: int, nombre: str) -> None:
        indice = self.combo_veterinario.findData(veterinario_id)
        if indice < 0:
            # No se elige otro en silencio: la atendió esta persona.
            self.combo_veterinario.addItem(f"{nombre}{_YA_NO_ESTA}", veterinario_id)
            indice = self.combo_veterinario.count() - 1
        self.combo_veterinario.setCurrentIndex(indice)

    def valores(self) -> dict[str, object]:
        valores: dict[str, object] = {
            "fecha_consulta": leer_fecha(self.campo_fecha),
            "veterinario_id": self.combo_veterinario.currentData(),
        }
        for campo, widget in self.campos.items():
            if isinstance(widget, QPlainTextEdit):
                valores[campo] = widget.toPlainText()
            elif isinstance(widget, CampoFechaOpcional):
                valores[campo] = widget.valor()
            elif isinstance(widget, QLineEdit):
                texto = widget.text()
                if campo in _NUMERICOS:
                    valores[campo] = texto.strip().replace(",", ".") or None
                else:
                    valores[campo] = texto
        valores["sistemas"] = self.examen.valores()
        valores["enviar_recordatorio"] = self.recordatorio.valor()
        return valores

    def tiene_cambios(self) -> bool:
        return self._al_abrir is not None and self.valores() != self._al_abrir

    def _cambio(self) -> None:
        if not self._cargando:
            self.sesion.titular(self, self.titulo())

    # --- Guardar ---

    def _guardar(self) -> None:
        self.mensaje.clear()
        datos = construir(DatosConsulta, self.valores(), ETIQUETAS_CONSULTA)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            self._ir_al_error(datos)
            return
        actor = self.sesion.actor
        consulta_id, version = self.consulta_id, self._version

        def guardar(session: Session) -> Consulta:
            if consulta_id is None:
                return registrar_consulta(session, actor, self.paciente_id, datos)
            return editar_consulta(session, actor, consulta_id, datos, version_esperada=version)

        hecho = self.sesion.intentar(
            guardar, mostrar=self.mensaje.setText, al_error=self._al_fallar
        )
        if hecho is None:
            return
        self._al_abrir = self.valores()  # ya no hay cambios: se cierra sin preguntar
        sesion = self.sesion
        if consulta_id is None:
            sesion.preguntar_avisos_anteriores((TipoRegistro.CONSULTA, hecho.valor.id))
        sesion.datos_modificados.emit()
        if sesion.cerrada:
            return
        sesion.cerrar_pestana(sesion.pestanas.indexOf(self))
        sesion.abrir_paciente(self.paciente_id)

    def _al_fallar(self, error: Exception) -> None:
        if isinstance(error, ConsultaModificada) and self.sesion.confirmar_recarga(self, error):
            self.recargar()

    def _ir_al_error(self, mensajes: str) -> None:
        """Muestra la sub-pestaña del primer error; si es de la cabecera, no cambia."""
        primero = mensajes.split("\n", 1)[0]
        for indice, (grupo, etiquetas) in enumerate(GRUPOS_CONSULTA.items()):
            nombres = list(etiquetas.values())
            if grupo == "Examen":
                nombres += _ETIQUETAS_SISTEMAS.values()
            # El error de la fecha de control compara dos campos: no empieza con «Campo:».
            if any(primero.startswith(f"{nombre}:") for nombre in nombres) or (
                grupo == "Plan" and primero.startswith("La fecha de control")
            ):
                self.subpestanas.setCurrentIndex(indice)
                return


def _crear_campo(campo: str, grupo: str) -> QWidget:
    if campo == "fecha_control":
        return CampoFechaOpcional()
    if grupo == "Examen":
        return QLineEdit()
    texto = QPlainTextEdit()
    texto.setTabChangesFocus(True)
    return texto


def _fijar(widget: QWidget, valor: object) -> None:
    if isinstance(widget, CampoFechaOpcional):
        widget.fijar(valor)  # type: ignore[arg-type]
    elif isinstance(widget, QPlainTextEdit):
        widget.setPlainText(str(valor or ""))
    elif isinstance(widget, QLineEdit):
        widget.setText(_texto_medicion(valor))


def _texto_medicion(valor: object) -> str:
    if valor is None:
        return ""
    return formatear_decimal(valor) if isinstance(valor, Decimal) else str(valor)
