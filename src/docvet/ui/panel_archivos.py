"""Archivos del estudio elegido: agregar, abrir, descargar, anular y eliminar."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.models.estudios import Estudio, EstudioAdjunto
from docvet.services.adjuntos import (
    agregar_adjunto,
    anular_adjunto,
    eliminar_adjunto,
    leer_contenido_adjunto,
)
from docvet.ui.archivos import formatear_tamano, guardar_descarga, leer_hasta, se_puede_abrir
from docvet.ui.presentacion import formatear_fecha, texto_anulacion
from docvet.ui.widgets.tabla import crear_tabla, id_elegido, llenar_tabla

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

_COLUMNAS = ("Archivo", "Tamaño", "Agregado", "Estado")
MENSAJE_NO_SE_ABRE = (
    "Por seguridad, DocVet no abre este tipo de archivo. Descargalo si confiás en su origen."
)
MENSAJE_SIN_PROGRAMA = (
    "No hay ningún programa para abrir este archivo. Descargalo y abrilo desde la carpeta."
)
MENSAJE_NO_SE_PREPARO = "No se pudo preparar el archivo para abrirlo."
MENSAJE_NO_SE_GUARDO = "No se pudo guardar el archivo en esa carpeta."


class PanelArchivos(QWidget):
    """Lo maneja la sección Estudios, que le pasa el estudio elegido en cada recarga."""

    def __init__(self, sesion: "SesionUsuario", puede: Callable[[Permiso], bool]) -> None:
        super().__init__()
        self.sesion = sesion
        self._puede = puede
        self._estudio: Estudio | None = None
        self._paciente_activo = False

        self.tabla = crear_tabla(_COLUMNAS)
        self.boton_agregar = QPushButton("Agregar archivo(s)…")
        self.boton_abrir = QPushButton("Abrir")
        self.boton_descargar = QPushButton("Descargar…")
        self.boton_anular = QPushButton("Anular")
        self.boton_eliminar = QPushButton("Eliminar")
        self.boton_agregar.clicked.connect(lambda: self._agregar())
        self.boton_abrir.clicked.connect(lambda: self._abrir())
        self.boton_descargar.clicked.connect(lambda: self._descargar())
        self.boton_anular.clicked.connect(lambda: self._anular())
        self.boton_eliminar.clicked.connect(lambda: self._eliminar())
        self.tabla.itemSelectionChanged.connect(self._actualizar_botones)
        self.tabla.itemDoubleClicked.connect(lambda _: self._abrir())

        encabezado = QHBoxLayout()
        encabezado.addWidget(QLabel("<b>Archivos</b>"))
        encabezado.addStretch()
        encabezado.addWidget(self.boton_agregar)
        acciones = QHBoxLayout()
        for boton in (
            self.boton_abrir,
            self.boton_descargar,
            self.boton_anular,
            self.boton_eliminar,
        ):
            acciones.addWidget(boton)
        acciones.addStretch()
        disposicion = QVBoxLayout(self)
        disposicion.setContentsMargins(0, 0, 0, 0)
        disposicion.addLayout(encabezado)
        disposicion.addWidget(self.tabla, 1)
        disposicion.addLayout(acciones)
        self._actualizar_botones()

    # --- Datos ---

    def mostrar(
        self, estudio: Estudio | None, *, paciente_activo: bool, con_anulados: bool
    ) -> None:
        self._estudio = estudio
        self._paciente_activo = paciente_activo
        adjuntos = []
        if estudio is not None:
            # Si el estudio está anulado ya se eligió verlo: se ven todos sus archivos.
            todos = con_anulados or estudio.anulado
            adjuntos = [a for a in estudio.adjuntos if todos or not a.anulado]
        llenar_tabla(self.tabla, [(a.id, _textos(a), a.anulado) for a in adjuntos])
        self._actualizar_botones()

    def elegido(self) -> EstudioAdjunto | None:
        adjunto_id = id_elegido(self.tabla)
        adjuntos = self._estudio.adjuntos if self._estudio is not None else []
        return next((a for a in adjuntos if a.id == adjunto_id), None)

    def _actualizar_botones(self) -> None:
        estudio, adjunto = self._estudio, self.elegido()
        estudio_vigente = estudio is not None and not estudio.anulado
        con_contenido = adjunto is not None and not adjunto.eliminado
        anulado = adjunto is not None and adjunto.anulado
        self.boton_agregar.setVisible(self._puede(Permiso.ESTUDIOS_EDITAR))
        self.boton_agregar.setEnabled(estudio_vigente and self._paciente_activo)
        self.boton_abrir.setEnabled(con_contenido)
        self.boton_descargar.setEnabled(con_contenido)
        self.boton_anular.setVisible(self._puede(Permiso.REGISTROS_ANULAR))
        self.boton_anular.setEnabled(con_contenido and estudio_vigente and not anulado)
        self.boton_eliminar.setVisible(self.sesion.actor.es_propietario)
        self.boton_eliminar.setEnabled(con_contenido and (anulado or not estudio_vigente))

    # --- Agregar ---

    def _agregar(self) -> None:
        if self._estudio is None:
            return
        estudio_id = self._estudio.id
        contexto, actor = self.sesion.contexto, self.sesion.actor
        maximo = contexto.settings.max_adjunto_bytes
        agregados = 0
        fallas: list[str] = []
        for ruta in contexto.archivos.elegir_para_adjuntar(self):
            try:
                contenido = leer_hasta(ruta, maximo)
            except OSError:
                fallas.append(f"{ruta.name}: no se pudo leer.")
                continue

            # Cada uno en su transacción: si uno falla, los demás se guardan igual.
            def agregar(
                session: Session, nombre: str = ruta.name, contenido: bytes = contenido
            ) -> None:
                agregar_adjunto(session, actor, estudio_id, nombre, contenido, max_bytes=maximo)

            def anotar(mensaje: str, nombre: str = ruta.name) -> None:
                fallas.append(f"{nombre}: {mensaje}")

            if self.sesion.intentar(agregar, mostrar=anotar) is not None:
                agregados += 1
            if self.sesion.cerrada:  # dieron de baja al usuario, y ya se avisó
                return
        if agregados:
            self.sesion.datos_modificados.emit()
        if fallas and not self.sesion.cerrada:
            lista = "\n".join(fallas)
            contexto.avisos.error(self, f"No se agregaron estos archivos:\n\n{lista}")

    # --- Abrir y descargar ---

    def _leer(self, adjunto_id: int) -> bytes | None:
        actor = self.sesion.actor
        hecho = self.sesion.intentar(lambda s: leer_contenido_adjunto(s, actor, adjunto_id))
        return None if hecho is None else hecho.valor

    def _abrir(self) -> None:
        # También llega por el doble clic, que no sabe si está eliminado.
        adjunto = self.elegido()
        if adjunto is None or adjunto.eliminado:
            return
        contexto = self.sesion.contexto
        if not se_puede_abrir(adjunto.nombre_archivo):
            contexto.avisos.informar(self, MENSAJE_NO_SE_ABRE)
            return
        contenido = self._leer(adjunto.id)
        if contenido is None:
            return
        try:
            ruta = contexto.temporales.guardar(adjunto.id, adjunto.nombre_archivo, contenido)
        except OSError:
            contexto.avisos.error(self, MENSAJE_NO_SE_PREPARO)
            return
        if not contexto.archivos.abrir(ruta):
            contexto.avisos.error(self, MENSAJE_SIN_PROGRAMA)

    def _descargar(self) -> None:
        adjunto = self.elegido()
        if adjunto is None:
            return
        contexto = self.sesion.contexto
        destino = contexto.archivos.elegir_destino(self, adjunto.nombre_archivo)
        if destino is None:
            return
        contenido = self._leer(adjunto.id)
        if contenido is None:
            return
        try:
            guardar_descarga(destino, contenido)
        except OSError:
            contexto.avisos.error(self, MENSAJE_NO_SE_GUARDO)

    # --- Anular y eliminar ---

    def _anular(self) -> None:
        adjunto = self.elegido()
        if adjunto is None:
            return
        adjunto_id = adjunto.id
        motivo = self.sesion.contexto.avisos.pedir_motivo(
            self, f"Motivo para anular «{adjunto.nombre_archivo}»:"
        )
        if motivo is None:
            return
        actor = self.sesion.actor
        self._ejecutar(lambda s: anular_adjunto(s, actor, adjunto_id, motivo))

    def _eliminar(self) -> None:
        adjunto = self.elegido()
        if adjunto is None:
            return
        adjunto_id, nombre = adjunto.id, adjunto.nombre_archivo
        avisos = self.sesion.contexto.avisos
        if not avisos.confirmar(
            self,
            f"¿Eliminar «{nombre}»? Su contenido no se puede recuperar.",
            aceptar="Eliminar",
        ):
            return
        motivo = avisos.pedir_motivo(self, f"Motivo para eliminar «{nombre}»:")
        if motivo is None:
            return
        actor = self.sesion.actor
        self._ejecutar(lambda s: eliminar_adjunto(s, actor, adjunto_id, motivo))

    def _ejecutar(self, accion: Callable[[Session], object]) -> None:
        if self.sesion.intentar(accion) is not None:
            self.sesion.datos_modificados.emit()


def _textos(adjunto: EstudioAdjunto) -> tuple[str, ...]:
    return (
        adjunto.nombre_archivo,
        formatear_tamano(adjunto.tamano_bytes),
        formatear_fecha(adjunto.created_at.astimezone().date()),
        _estado(adjunto),
    )


def _estado(adjunto: EstudioAdjunto) -> str:
    if adjunto.eliminado and adjunto.eliminado_at is not None:
        fecha = formatear_fecha(adjunto.eliminado_at.astimezone().date())
        return f"Eliminado el {fecha}: {adjunto.motivo_eliminacion}"
    return texto_anulacion(adjunto)
