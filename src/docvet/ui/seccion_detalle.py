"""Base de las secciones con una lista a la izquierda y el detalle del elegido a la derecha."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Protocol

from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.models.paciente import Paciente
from docvet.services.pacientes import obtener_paciente
from docvet.ui.seccion import SeccionAnimal
from docvet.ui.widgets.detalle import Fila, PanelDetalle
from docvet.ui.widgets.tabla import crear_tabla, elegir_id, id_elegido, llenar_tabla

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

_ANCHOS_INICIALES = [380, 480]  # lista y detalle


class RegistroMedico(Protocol):
    id: int
    anulado: bool


@dataclass(frozen=True)
class DatosLista[R]:
    paciente: Paciente
    registros: list[R]


class SeccionConDetalle[R: RegistroMedico](SeccionAnimal[DatosLista[R]]):
    """Siempre hay un registro elegido, si hay alguno: al abrirse, el más reciente."""

    columnas: ClassVar[tuple[str, ...]]
    columna_estirada: ClassVar[str]  # la del texto largo
    texto_casilla: ClassVar[str]
    texto_nuevo: ClassVar[str]
    permiso_editar: ClassVar[Permiso]

    def __init__(self, sesion: "SesionUsuario", paciente_id: int) -> None:
        super().__init__(sesion, paciente_id)
        self.lista = crear_tabla(self.columnas, estirada=self.columna_estirada)
        self.casilla_anulados = QCheckBox(self.texto_casilla)
        self.boton_nuevo = QPushButton(self.texto_nuevo)
        self.detalle = PanelDetalle()
        self.boton_editar = QPushButton("Editar")
        self.boton_anular = QPushButton("Anular")
        for boton in (self.boton_nuevo, self.boton_editar, self.boton_anular):
            boton.hide()  # hasta leer los datos
        self.casilla_anulados.toggled.connect(lambda _: self.recargar())
        self.boton_nuevo.clicked.connect(lambda: self.crear())
        self.boton_editar.clicked.connect(lambda: self._editar_elegido())
        self.boton_anular.clicked.connect(lambda: self._anular_elegido())
        self.lista.itemSelectionChanged.connect(self._mostrar_elegido)
        self.lista.itemDoubleClicked.connect(lambda _: self._editar_elegido())

        izquierda = QWidget()
        panel_izquierdo = QVBoxLayout(izquierda)
        panel_izquierdo.setContentsMargins(0, 0, 0, 0)
        encabezado = QHBoxLayout()
        encabezado.addWidget(self.casilla_anulados)
        encabezado.addStretch()
        encabezado.addWidget(self.boton_nuevo)
        panel_izquierdo.addLayout(encabezado)
        panel_izquierdo.addWidget(self.lista, 1)

        derecha = QWidget()
        # Las secciones pueden sumar acciones y paneles debajo del detalle.
        self.panel_derecho = QVBoxLayout(derecha)
        self.panel_derecho.setContentsMargins(0, 0, 0, 0)
        self.acciones = QHBoxLayout()
        self.acciones.addWidget(self.boton_editar)
        self.acciones.addWidget(self.boton_anular)
        self.acciones.addStretch()
        self.panel_derecho.addLayout(self.acciones)
        self.panel_derecho.addWidget(self.detalle, 1)

        self.divisor = QSplitter()
        self.divisor.addWidget(izquierda)
        self.divisor.addWidget(derecha)
        self.divisor.setChildrenCollapsible(False)
        self.divisor.setStretchFactor(1, 1)
        self.divisor.setSizes(_ANCHOS_INICIALES)
        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.estado)
        disposicion.addWidget(self.divisor, 1)

    # --- Lo que define cada sección ---

    def listar(self, session: Session, *, incluir_anulados: bool) -> list[R]:
        """Los registros, con las relaciones que usan ``fila`` y ``filas_detalle`` cargadas."""
        raise NotImplementedError

    def fila(self, registro: R) -> Sequence[str]:
        raise NotImplementedError

    def filas_detalle(self, registro: R) -> list[Fila]:
        raise NotImplementedError

    def descripcion(self, registro: R) -> str:
        """Para los mensajes: «la consulta del 10/12/2026»."""
        raise NotImplementedError

    def crear(self) -> None:
        raise NotImplementedError

    def editar(self, registro: R) -> None:
        raise NotImplementedError

    def anular(self, session: Session, registro_id: int, motivo: str) -> None:
        raise NotImplementedError

    # --- Datos ---

    def leer(self, session: Session) -> DatosLista[R]:
        paciente = obtener_paciente(session, self.sesion.actor, self.paciente_id)
        con_anulados = self.casilla_anulados.isChecked()
        return DatosLista(paciente, self.listar(session, incluir_anulados=con_anulados))

    def mostrar(self, datos: DatosLista[R]) -> None:
        llenar_tabla(self.lista, [(r.id, self.fila(r), r.anulado) for r in datos.registros])
        if id_elegido(self.lista) is None and datos.registros:
            elegir_id(self.lista, datos.registros[0].id)
        self._mostrar_elegido()

    def elegido(self) -> R | None:
        registro_id = id_elegido(self.lista)
        registros = self.datos.registros if self.datos is not None else []
        return next((r for r in registros if r.id == registro_id), None)

    def _mostrar_elegido(self) -> None:
        if self.datos is None:
            return
        registro = self.elegido()
        self.detalle.mostrar([] if registro is None else self.filas_detalle(registro))
        self.actualizar_acciones(self.datos.paciente, registro)

    def actualizar_acciones(self, paciente: Paciente, registro: R | None) -> None:
        edita = self.puede(self.permiso_editar)
        vigente = registro is not None and not registro.anulado
        self.boton_nuevo.setVisible(edita)
        self.boton_nuevo.setEnabled(paciente.activo)
        self.boton_editar.setVisible(edita)
        self.boton_editar.setEnabled(paciente.activo and vigente)
        self.boton_anular.setVisible(self.puede(Permiso.REGISTROS_ANULAR))
        self.boton_anular.setEnabled(vigente)

    # --- Acciones ---

    def _editar_elegido(self) -> None:
        # También llega por el doble clic, que no sabe de permisos.
        registro = self.elegido()
        if registro is None or self.boton_editar.isHidden() or not self.boton_editar.isEnabled():
            return
        self.editar(registro)

    def _anular_elegido(self) -> None:
        registro = self.elegido()
        if registro is None:
            return
        registro_id = registro.id
        motivo = self.sesion.contexto.avisos.pedir_motivo(
            self, f"Motivo para anular {self.descripcion(registro)}:"
        )
        if motivo is not None:
            self.ejecutar(lambda s: self.anular(s, registro_id, motivo))
