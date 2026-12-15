"""Ficha de un cliente: sus datos, en solo lectura, y sus animales."""

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, tiene_permiso
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.services.clientes import dar_de_baja_cliente, obtener_cliente, reactivar_cliente
from docvet.services.edad import calcular_edad
from docvet.services.pacientes import listar_pacientes
from docvet.ui.cliente_dialogo import ETIQUETAS_CLIENTE, ClienteDialogo
from docvet.ui.ficha import Ficha
from docvet.ui.formularios import etiqueta_marca, etiqueta_valor
from docvet.ui.paciente_dialogo import PacienteDialogo
from docvet.ui.presentacion import (
    describir_edad,
    describir_sexo,
    estado_paciente,
    nombre_cliente,
)

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

_COLUMNAS = ("Nombre", "Especie", "Raza", "Sexo", "Edad", "Estado")
_GRUPOS: dict[str, tuple[str, ...]] = {
    "Datos personales": ("nombre", "apellido", "dni_cuit", "observaciones"),
    "Domicilio": ("calle", "numero", "localidad", "provincia", "cp"),
    "Contacto": ("telefono", "telefono_alternativo", "correo"),
}
_SIN_DATO = "—"


@dataclass(frozen=True)
class DatosFichaCliente:
    cliente: Cliente
    pacientes: list[Paciente]


class FichaCliente(Ficha[DatosFichaCliente]):
    def __init__(self, sesion: "SesionUsuario", cliente_id: int) -> None:
        super().__init__(sesion)
        self.cliente_id = cliente_id

        self.marca_baja = etiqueta_marca()
        self.boton_editar = QPushButton("Editar")
        self.boton_baja = QPushButton("Dar de baja")
        self.boton_reactivar = QPushButton("Reactivar")
        self.boton_nuevo_animal = QPushButton("+ Nuevo animal")
        self.boton_editar.clicked.connect(lambda: self.abrir_edicion())
        self.boton_baja.clicked.connect(self._dar_de_baja)
        self.boton_reactivar.clicked.connect(self._reactivar)
        self.boton_nuevo_animal.clicked.connect(lambda: self.abrir_nuevo_animal())

        acciones = QHBoxLayout()
        for boton in (self.boton_editar, self.boton_baja, self.boton_reactivar):
            boton.hide()  # hasta leer los datos
            acciones.addWidget(boton)
        acciones.addStretch()

        self.valores: dict[str, QLabel] = {}
        grupos = QHBoxLayout()
        for nombre, claves in _GRUPOS.items():
            grupo = QGroupBox(nombre)
            formulario = QFormLayout(grupo)
            for clave in claves:
                self.valores[clave] = etiqueta_valor()
                formulario.addRow(f"{ETIQUETAS_CLIENTE[clave]}:", self.valores[clave])
            grupos.addWidget(grupo, 1)

        self.tabla_animales = QTableWidget(0, len(_COLUMNAS))
        self.tabla_animales.setHorizontalHeaderLabels(_COLUMNAS)
        self.tabla_animales.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla_animales.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla_animales.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla_animales.verticalHeader().setVisible(False)
        self.tabla_animales.horizontalHeader().setSectionResizeMode(
            len(_COLUMNAS) - 1, QHeaderView.ResizeMode.Stretch
        )
        self.tabla_animales.itemDoubleClicked.connect(self._abrir_animal)

        self.boton_nuevo_animal.hide()
        encabezado_animales = QHBoxLayout()
        encabezado_animales.addWidget(QLabel("<b>Animales</b>"))
        encabezado_animales.addStretch()
        encabezado_animales.addWidget(self.boton_nuevo_animal)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.estado)
        disposicion.addWidget(self.marca_baja)
        disposicion.addLayout(acciones)
        disposicion.addLayout(grupos)
        disposicion.addLayout(encabezado_animales)
        disposicion.addWidget(self.tabla_animales, 1)

        self.recargar()

    # --- Datos ---

    def leer(self, session: Session) -> DatosFichaCliente:
        actor = self.sesion.actor
        return DatosFichaCliente(
            cliente=obtener_cliente(session, actor, self.cliente_id),
            pacientes=listar_pacientes(session, actor, self.cliente_id),
        )

    def titulo(self) -> str:
        return "Cliente" if self.datos is None else nombre_cliente(self.datos.cliente)

    def mostrar(self, datos: DatosFichaCliente) -> None:
        cliente = datos.cliente
        for clave, etiqueta in self.valores.items():
            etiqueta.setText(getattr(cliente, clave) or _SIN_DATO)
        motivo = f" — {cliente.motivo_baja}" if cliente.motivo_baja else ""
        self.marca_baja.setText(f"DADO DE BAJA{motivo}")
        self.marca_baja.setVisible(not cliente.activo)
        self._mostrar_animales(datos.pacientes)

        edita_clientes = tiene_permiso(self.sesion.actor, Permiso.CLIENTES_EDITAR)
        for boton in (self.boton_editar, self.boton_baja, self.boton_reactivar):
            boton.setVisible(edita_clientes)
        self.boton_baja.setEnabled(cliente.activo)
        self.boton_reactivar.setEnabled(not cliente.activo)
        self.boton_nuevo_animal.setVisible(
            tiene_permiso(self.sesion.actor, Permiso.PACIENTES_EDITAR)
        )
        self.boton_nuevo_animal.setEnabled(cliente.activo)

    def _mostrar_animales(self, pacientes: list[Paciente]) -> None:
        hoy = date.today()
        self.tabla_animales.setRowCount(len(pacientes))
        for fila, paciente in enumerate(pacientes):
            valores = (
                paciente.nombre,
                paciente.especie,
                paciente.raza or "",
                describir_sexo(paciente.sexo, paciente.castrado),
                describir_edad(calcular_edad(paciente, hoy)),
                estado_paciente(paciente),
            )
            for columna, valor in enumerate(valores):
                item = QTableWidgetItem(valor)
                item.setData(Qt.ItemDataRole.UserRole, paciente.id)
                self.tabla_animales.setItem(fila, columna, item)
        self.tabla_animales.resizeColumnsToContents()

    # --- Acciones ---

    def abrir_edicion(self) -> bool:
        dialogo = ClienteDialogo(self.sesion, self.cliente_id)
        return dialogo.exec() == QDialog.DialogCode.Accepted

    def abrir_nuevo_animal(self) -> bool:
        dialogo = PacienteDialogo(self.sesion, cliente_id=self.cliente_id)
        return dialogo.exec() == QDialog.DialogCode.Accepted

    def _abrir_animal(self, item: QTableWidgetItem) -> None:
        self.sesion.abrir_paciente(item.data(Qt.ItemDataRole.UserRole))

    def _dar_de_baja(self) -> None:
        motivo = self.sesion.contexto.avisos.pedir_motivo(
            self, f"Motivo de la baja de {self.titulo()} (opcional):"
        )
        if motivo is None:
            return
        actor = self.sesion.actor
        self.ejecutar(lambda s: dar_de_baja_cliente(s, actor, self.cliente_id, motivo))

    def _reactivar(self) -> None:
        actor = self.sesion.actor
        self.ejecutar(lambda s: reactivar_cliente(s, actor, self.cliente_id))
