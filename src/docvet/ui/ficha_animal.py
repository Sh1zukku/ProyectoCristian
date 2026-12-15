"""Ficha de un animal: encabezado, acciones y las secciones médicas."""

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
)
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.services.clientes import obtener_cliente
from docvet.services.edad import calcular_edad
from docvet.services.pacientes import (
    dar_de_baja_paciente,
    marcar_fallecido,
    obtener_paciente,
    reactivar_paciente,
)
from docvet.ui.ficha import Ficha
from docvet.ui.formularios import etiqueta_marca, etiqueta_valor
from docvet.ui.historia_clinica import SeccionClinica
from docvet.ui.paciente_dialogo import FallecimientoDialogo, PacienteDialogo
from docvet.ui.presentacion import (
    describir_edad,
    describir_sexo,
    estado_paciente,
    nombre_cliente,
    sin_atajo,
)
from docvet.ui.sanidad import SeccionSanidad

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

_SECCIONES = ("Estudios",)
_SECCION_PENDIENTE = "Esta sección llega en la próxima versión."


@dataclass(frozen=True)
class DatosFichaAnimal:
    paciente: Paciente
    cliente: Cliente


class FichaAnimal(Ficha[DatosFichaAnimal]):
    def __init__(self, sesion: "SesionUsuario", paciente_id: int) -> None:
        super().__init__(sesion)
        self.paciente_id = paciente_id

        self.encabezado = etiqueta_valor()
        self.encabezado.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.enlace_cliente = QPushButton()
        self.enlace_cliente.setFlat(True)
        self.enlace_cliente.setCursor(Qt.CursorShape.PointingHandCursor)
        self.enlace_cliente.setStyleSheet(
            "QPushButton { color: palette(link); text-decoration: underline; "
            "border: none; padding: 2px 0; text-align: left; }"
        )
        self.enlace_cliente.clicked.connect(self._abrir_cliente)
        self.marca_estado = etiqueta_marca()

        self.boton_editar = QPushButton("Editar datos")
        self.boton_baja = QPushButton("Dar de baja")
        self.boton_reactivar = QPushButton("Reactivar")
        self.boton_fallecido = QPushButton("Marcar fallecido")
        self.boton_quitar_fallecido = QPushButton("Quitar marca de fallecido")
        self.boton_editar.clicked.connect(lambda: self.abrir_edicion())
        self.boton_baja.clicked.connect(self._dar_de_baja)
        self.boton_reactivar.clicked.connect(self._reactivar)
        self.boton_fallecido.clicked.connect(lambda: self.abrir_fallecimiento())
        self.boton_quitar_fallecido.clicked.connect(self._quitar_fallecido)

        acciones = QHBoxLayout()
        for boton in (
            self.boton_editar,
            self.boton_baja,
            self.boton_reactivar,
            self.boton_fallecido,
            self.boton_quitar_fallecido,
        ):
            boton.hide()  # hasta leer los datos
            acciones.addWidget(boton)
        acciones.addStretch()

        self.sanidad = SeccionSanidad(sesion, paciente_id)
        self.clinica = SeccionClinica(sesion, paciente_id)
        self.secciones = QTabWidget()
        self.secciones.addTab(self.sanidad, "Sanidad")
        self.secciones.addTab(self.clinica, "Historia clínica")
        for seccion in _SECCIONES:
            pendiente = QLabel(_SECCION_PENDIENTE)
            pendiente.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.secciones.addTab(pendiente, seccion)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.estado)
        disposicion.addWidget(self.encabezado)
        disposicion.addWidget(self.enlace_cliente, 0, Qt.AlignmentFlag.AlignLeft)
        disposicion.addWidget(self.marca_estado)
        disposicion.addLayout(acciones)
        disposicion.addWidget(self.secciones, 1)

        self.recargar()

    # --- Datos ---

    def leer(self, session: Session) -> DatosFichaAnimal:
        actor = self.sesion.actor
        paciente = obtener_paciente(session, actor, self.paciente_id)
        return DatosFichaAnimal(paciente, obtener_cliente(session, actor, paciente.cliente_id))

    def titulo(self) -> str:
        if self.datos is None:
            return "Animal"
        return f"{self.datos.paciente.nombre} ({self.datos.cliente.apellido})"

    def mostrar(self, datos: DatosFichaAnimal) -> None:
        paciente = datos.paciente
        raza = f", {paciente.raza}" if paciente.raza else ""
        partes = (
            paciente.nombre,
            f"{paciente.especie}{raza}",
            describir_sexo(paciente.sexo, paciente.castrado),
            describir_edad(calcular_edad(paciente, date.today())),
        )
        self.encabezado.setText(" · ".join(partes))
        self.enlace_cliente.setText(sin_atajo(f"Cliente: {nombre_cliente(datos.cliente)}"))
        marca = estado_paciente(paciente)
        self.marca_estado.setText(marca)
        self.marca_estado.setVisible(bool(marca))

        edita = self.puede(Permiso.PACIENTES_EDITAR)
        for boton in (self.boton_editar, self.boton_baja, self.boton_reactivar):
            boton.setVisible(edita)
        self.boton_baja.setEnabled(paciente.activo)
        self.boton_reactivar.setEnabled(not paciente.activo)
        self.boton_fallecido.setVisible(edita and not paciente.fallecido)
        self.boton_quitar_fallecido.setVisible(edita and paciente.fallecido)

    # --- Acciones ---

    def abrir_edicion(self) -> bool:
        dialogo = PacienteDialogo(self.sesion, paciente_id=self.paciente_id)
        return dialogo.exec() == QDialog.DialogCode.Accepted

    def abrir_fallecimiento(self) -> bool:
        dialogo = FallecimientoDialogo(self.sesion, self.paciente_id)
        return dialogo.exec() == QDialog.DialogCode.Accepted

    def _abrir_cliente(self) -> None:
        if self.datos is not None:
            self.sesion.abrir_cliente(self.datos.cliente.id)

    def _dar_de_baja(self) -> None:
        if self.datos is None:
            return
        motivo = self.sesion.contexto.avisos.pedir_motivo(
            self, f"Motivo de la baja de {self.datos.paciente.nombre} (opcional):"
        )
        if motivo is None:
            return
        actor = self.sesion.actor
        self.ejecutar(lambda s: dar_de_baja_paciente(s, actor, self.paciente_id, motivo))

    def _reactivar(self) -> None:
        actor = self.sesion.actor
        self.ejecutar(lambda s: reactivar_paciente(s, actor, self.paciente_id))

    def _quitar_fallecido(self) -> None:
        if self.datos is None or not self.sesion.contexto.avisos.confirmar(
            self, f"¿Quitar la marca de fallecido de {self.datos.paciente.nombre}?"
        ):
            return
        actor = self.sesion.actor
        self.ejecutar(lambda s: marcar_fallecido(s, actor, self.paciente_id, False))
