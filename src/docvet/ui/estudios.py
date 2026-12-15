"""Sección Estudios: los estudios complementarios del animal y el detalle del elegido."""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QDialog
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.models.estudios import Estudio
from docvet.models.paciente import Paciente
from docvet.services.estudios import anular_estudio, listar_estudios
from docvet.ui.estudio_dialogo import ETIQUETAS_ESTUDIO, EstudioDialogo
from docvet.ui.panel_archivos import PanelArchivos
from docvet.ui.presentacion import formatear_fecha, resumir, texto_anulacion, texto_consulta
from docvet.ui.seccion_detalle import SeccionConDetalle
from docvet.ui.widgets.detalle import Fila
from docvet.ui.widgets.tabla import elegir_id

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario


def filas_estudio(estudio: Estudio) -> list[Fila]:
    """Los datos del estudio, su consulta y sus movimientos. Lee ``consulta``."""
    filas: list[Fila] = []
    if estudio.anulado:
        filas.append(("Anulación", texto_anulacion(estudio)))
    filas += [
        (ETIQUETAS_ESTUDIO["tipo"], estudio.tipo.etiqueta),
        (ETIQUETAS_ESTUDIO["fecha"], formatear_fecha(estudio.fecha)),
        (ETIQUETAS_ESTUDIO["descripcion"], estudio.descripcion),
    ]
    if estudio.interpretacion:
        filas.append((ETIQUETAS_ESTUDIO["interpretacion"], estudio.interpretacion))
    if estudio.consulta is not None:
        filas.append((ETIQUETAS_ESTUDIO["consulta_id"], texto_consulta(estudio.consulta)))
    for movimiento in estudio.movimientos:
        fecha = formatear_fecha(movimiento.created_at.astimezone().date())
        filas.append((f"Movido el {fecha}", movimiento.motivo))
    return filas


class SeccionEstudios(SeccionConDetalle[Estudio]):
    columnas = ("Fecha", "Tipo", "Descripción")
    texto_casilla = "Mostrar anulados"
    texto_nuevo = "+ Nuevo estudio"
    permiso_editar = Permiso.ESTUDIOS_EDITAR

    def __init__(self, sesion: "SesionUsuario", paciente_id: int) -> None:
        super().__init__(sesion, paciente_id)
        self.archivos = PanelArchivos(sesion, self.puede)
        self.panel_derecho.addWidget(self.archivos, 1)
        self.recargar()

    def listar(self, session: Session, *, incluir_anulados: bool) -> list[Estudio]:
        estudios = listar_estudios(
            session, self.sesion.actor, self.paciente_id, incluir_anulados=incluir_anulados
        )
        for estudio in estudios:
            _ = estudio.consulta  # perezosa: fuera de la sesión no se puede leer
        return estudios

    def fila(self, registro: Estudio) -> Sequence[str]:
        return (
            formatear_fecha(registro.fecha),
            registro.tipo.etiqueta,
            resumir(registro.descripcion),
        )

    def filas_detalle(self, registro: Estudio) -> list[Fila]:
        return filas_estudio(registro)

    def descripcion(self, registro: Estudio) -> str:
        return f"el estudio del {formatear_fecha(registro.fecha)}"

    def actualizar_acciones(self, paciente: Paciente, registro: Estudio | None) -> None:
        super().actualizar_acciones(paciente, registro)
        self.archivos.mostrar(
            registro,
            paciente_activo=paciente.activo,
            con_anulados=self.casilla_anulados.isChecked(),
        )

    # --- Acciones ---

    def abrir_dialogo(self, estudio_id: int | None) -> int | None:
        """Devuelve el id del estudio guardado, o ``None`` si se canceló."""
        dialogo = EstudioDialogo(self.sesion, paciente_id=self.paciente_id, estudio_id=estudio_id)
        return dialogo.estudio_id if dialogo.exec() == QDialog.DialogCode.Accepted else None

    def crear(self) -> None:
        estudio_id = self.abrir_dialogo(None)
        if estudio_id is not None:
            elegir_id(self.lista, estudio_id)  # listo para sumarle archivos

    def editar(self, registro: Estudio) -> None:
        self.abrir_dialogo(registro.id)

    def anular(self, session: Session, registro_id: int, motivo: str) -> None:
        anular_estudio(session, self.sesion.actor, registro_id, motivo)
