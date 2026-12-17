"""Sección Sanidad: vacunas, antirrábica y desparasitaciones del animal."""

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
)
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.models.paciente import Paciente
from docvet.services.pacientes import obtener_paciente
from docvet.services.recordatorios import Origen, textos_de_estado
from docvet.ui.presentacion import formatear_fecha, texto_anulacion
from docvet.ui.sanidad_dialogo import SanidadDialogo
from docvet.ui.sanidad_tipos import TIPOS_SANITARIOS, TipoSanitario
from docvet.ui.seccion import SeccionAnimal
from docvet.ui.widgets.tabla import crear_tabla, id_elegido, llenar_tabla

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario


@dataclass(frozen=True)
class DatosSanidad:
    paciente: Paciente
    registros: dict[str, list[Any]]  # por título del tipo
    recordatorios: dict[Origen, str]  # cómo está el de cada registro


class TablaSanitaria(QGroupBox):
    """La tabla de un tipo de registro, con sus botones. La maneja la sección."""

    def __init__(self, tipo: TipoSanitario) -> None:
        super().__init__(tipo.titulo)
        self.tipo = tipo
        self.registros: dict[int, Any] = {}
        self.tabla = crear_tabla([*tipo.etiquetas.values(), "Recordatorio", "Anulación"])
        self.boton_agregar = QPushButton("+ Agregar")
        self.boton_editar = QPushButton("Editar")
        self.boton_anular = QPushButton("Anular")

        acciones = QHBoxLayout()
        for boton in (self.boton_agregar, self.boton_editar, self.boton_anular):
            boton.hide()  # hasta leer los datos
            acciones.addWidget(boton)
        acciones.addStretch()
        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.tabla, 1)
        disposicion.addLayout(acciones)

    def llenar(
        self, registros: list[Any], recordatorios: dict[Origen, str], *, con_anulados: bool
    ) -> None:
        self.registros = {registro.id: registro for registro in registros}
        filas = []
        for registro in registros:
            textos = [_texto(getattr(registro, campo.nombre)) for campo in self.tipo.campos]
            textos += [
                recordatorios.get((self.tipo.registro, registro.id), ""),
                texto_anulacion(registro),
            ]
            filas.append((registro.id, textos, registro.anulado))
        llenar_tabla(self.tabla, filas)
        self.tabla.setColumnHidden(self.tabla.columnCount() - 1, not con_anulados)

    def elegido(self) -> Any | None:
        registro_id = id_elegido(self.tabla)
        return None if registro_id is None else self.registros.get(registro_id)


def _texto(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, date):
        return formatear_fecha(valor)
    # ``TipoDesparasitacion`` es un texto en minúsculas: «Interna» o «Externa».
    return str(valor.value).capitalize() if hasattr(valor, "value") else str(valor)


class SeccionSanidad(SeccionAnimal[DatosSanidad]):
    def __init__(self, sesion: "SesionUsuario", paciente_id: int) -> None:
        super().__init__(sesion, paciente_id)
        self.casilla_anulados = QCheckBox("Mostrar anulados")
        self.casilla_anulados.toggled.connect(lambda _: self.recargar())

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.estado)
        disposicion.addWidget(self.casilla_anulados)
        self.tablas: dict[str, TablaSanitaria] = {}
        for tipo in TIPOS_SANITARIOS:
            tabla = TablaSanitaria(tipo)
            self.tablas[tipo.titulo] = tabla
            self._conectar(tabla)
            disposicion.addWidget(tabla, 1)

        self.recargar()

    def _conectar(self, tabla: TablaSanitaria) -> None:
        tabla.boton_agregar.clicked.connect(lambda: self.abrir_dialogo(tabla.tipo, None))
        tabla.boton_editar.clicked.connect(lambda: self._editar(tabla))
        tabla.boton_anular.clicked.connect(lambda: self._anular(tabla))
        tabla.tabla.itemSelectionChanged.connect(lambda: self._actualizar_botones(tabla))
        tabla.tabla.itemDoubleClicked.connect(lambda _: self._editar(tabla))

    # --- Datos ---

    def leer(self, session: Session) -> DatosSanidad:
        actor = self.sesion.actor
        con_anulados = self.casilla_anulados.isChecked()
        return DatosSanidad(
            paciente=obtener_paciente(session, actor, self.paciente_id),
            registros={
                tipo.titulo: tipo.listar(
                    session, actor, self.paciente_id, incluir_anulados=con_anulados
                )
                for tipo in TIPOS_SANITARIOS
            },
            recordatorios=textos_de_estado(session, actor, self.paciente_id, date.today()),
        )

    def mostrar(self, datos: DatosSanidad) -> None:
        for titulo, tabla in self.tablas.items():
            tabla.llenar(
                datos.registros[titulo],
                datos.recordatorios,
                con_anulados=self.casilla_anulados.isChecked(),
            )
            self._actualizar_botones(tabla)

    def _actualizar_botones(self, tabla: TablaSanitaria) -> None:
        if self.datos is None:
            return
        edita = self.puede(Permiso.SANIDAD_EDITAR)
        activo = self.datos.paciente.activo
        elegido = tabla.elegido()
        vigente = elegido is not None and not elegido.anulado
        tabla.boton_agregar.setVisible(edita)
        tabla.boton_agregar.setEnabled(activo)
        tabla.boton_editar.setVisible(edita)
        tabla.boton_editar.setEnabled(activo and vigente)
        tabla.boton_anular.setVisible(self.puede(Permiso.REGISTROS_ANULAR))
        tabla.boton_anular.setEnabled(vigente)

    # --- Acciones ---

    def abrir_dialogo(self, tipo: TipoSanitario, registro_id: int | None) -> bool:
        dialogo = SanidadDialogo(
            self.sesion, tipo, paciente_id=self.paciente_id, registro_id=registro_id
        )
        return dialogo.exec() == QDialog.DialogCode.Accepted

    def _editar(self, tabla: TablaSanitaria) -> None:
        # También llega por el doble clic, que no sabe de permisos.
        elegido = tabla.elegido()
        if elegido is None or tabla.boton_editar.isHidden() or not tabla.boton_editar.isEnabled():
            return
        self.abrir_dialogo(tabla.tipo, elegido.id)

    def _anular(self, tabla: TablaSanitaria) -> None:
        elegido = tabla.elegido()
        if elegido is None:
            return
        tipo, registro_id = tabla.tipo, elegido.id
        fecha = formatear_fecha(getattr(elegido, tipo.campo_fecha))
        motivo = self.sesion.contexto.avisos.pedir_motivo(
            self, f"Motivo para anular {tipo.nombre} del {fecha}:"
        )
        if motivo is None:
            return
        actor = self.sesion.actor
        self.ejecutar(lambda s: tipo.anular(s, actor, registro_id, motivo))
