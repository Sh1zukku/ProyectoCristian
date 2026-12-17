"""Sección Historia clínica: las consultas del animal y el detalle de la elegida."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.models.clinica import Consulta, EstadoSistema
from docvet.services.clinica import anular_consulta, listar_consultas
from docvet.services.recordatorios import Origen, TipoRegistro, textos_de_estado
from docvet.ui.consulta_pestana import ETIQUETAS_CONSULTA, GRUPOS_CONSULTA
from docvet.ui.presentacion import formatear_decimal, formatear_fecha, resumir, texto_anulacion
from docvet.ui.seccion_detalle import DatosLista, SeccionConDetalle
from docvet.ui.widgets.detalle import Fila

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

_ESTADOS = {
    EstadoSistema.ANORMAL: "anormal",
    EstadoSistema.NORMAL: "normal",
    EstadoSistema.NO_EVALUADO: "no evaluado",
}


@dataclass(frozen=True)
class DatosClinica(DatosLista[Consulta]):
    recordatorios: dict[Origen, str]  # cómo está el de cada consulta


def filas_consulta(consulta: Consulta, recordatorio: str = "") -> list[Fila]:
    """Los datos cargados, en el orden de la pestaña de consulta. Lee ``veterinario``.

    ``recordatorio`` es el estado del de la fecha de control; vacío si no hay fecha.
    """
    filas: list[Fila] = []
    if consulta.anulado:
        filas.append(("Anulación", texto_anulacion(consulta)))
    filas.append((ETIQUETAS_CONSULTA["fecha_consulta"], formatear_fecha(consulta.fecha_consulta)))
    filas.append((ETIQUETAS_CONSULTA["veterinario_id"], consulta.veterinario.nombre))
    for grupo, etiquetas in GRUPOS_CONSULTA.items():
        del_grupo: list[Fila] = [
            (etiqueta, _texto(valor))
            for campo, etiqueta in etiquetas.items()
            if (valor := getattr(consulta, campo)) is not None
        ]
        if grupo == "Examen":
            del_grupo += _filas_sistemas(consulta)
        if grupo == "Plan" and recordatorio:
            del_grupo.append(("Recordatorio", recordatorio))
        if del_grupo:
            filas += [(grupo, None), *del_grupo]
    return filas


def _filas_sistemas(consulta: Consulta) -> list[Fila]:
    """Con su propia fila los anormales y los que tienen hallazgos; el resto, agrupados."""
    filas: list[Fila] = []
    agrupados: dict[EstadoSistema, list[str]] = {
        EstadoSistema.NORMAL: [],
        EstadoSistema.NO_EVALUADO: [],
    }
    sistemas = consulta.sistemas_en_orden
    for fila in sistemas:
        etiqueta = fila.sistema.etiqueta
        if fila.hallazgos:
            filas.append((f"{etiqueta} ({_ESTADOS[fila.estado]})", fila.hallazgos))
        else:
            agrupados[fila.estado].append(etiqueta)
    if agrupados[EstadoSistema.NORMAL]:
        filas.append(("Normales", ", ".join(agrupados[EstadoSistema.NORMAL])))
    sin_evaluar = agrupados[EstadoSistema.NO_EVALUADO]
    if sin_evaluar:
        todos = len(sin_evaluar) == len(sistemas)
        filas.append(("No evaluados", "Todos" if todos else ", ".join(sin_evaluar)))
    return filas


def _texto(valor: object) -> str:
    if isinstance(valor, Decimal):
        return formatear_decimal(valor)
    return formatear_fecha(valor) if isinstance(valor, date) else str(valor)


class SeccionClinica(SeccionConDetalle[Consulta]):
    columnas = ("Fecha", "Motivo", "Veterinario")
    columna_estirada = "Motivo"
    texto_casilla = "Mostrar anuladas"
    texto_nuevo = "+ Nueva consulta"
    permiso_editar = Permiso.CLINICA_EDITAR

    def __init__(self, sesion: "SesionUsuario", paciente_id: int) -> None:
        super().__init__(sesion, paciente_id)
        self.boton_nueva = self.boton_nuevo
        self.recargar()

    def leer(self, session: Session) -> DatosClinica:
        datos = super().leer(session)
        textos = textos_de_estado(session, self.sesion.actor, self.paciente_id, date.today())
        return DatosClinica(datos.paciente, datos.registros, textos)

    def listar(self, session: Session, *, incluir_anulados: bool) -> list[Consulta]:
        consultas = listar_consultas(
            session, self.sesion.actor, self.paciente_id, incluir_anulados=incluir_anulados
        )
        for consulta in consultas:
            _ = consulta.veterinario.nombre  # perezosa: fuera de la sesión no se puede leer
        return consultas

    def fila(self, registro: Consulta) -> Sequence[str]:
        return (
            formatear_fecha(registro.fecha_consulta),
            resumir(registro.motivo_consulta),
            registro.veterinario.nombre,
        )

    def filas_detalle(self, registro: Consulta) -> list[Fila]:
        datos = self.datos
        assert isinstance(datos, DatosClinica)
        recordatorio = datos.recordatorios.get((TipoRegistro.CONSULTA, registro.id), "")
        return filas_consulta(registro, recordatorio)

    def descripcion(self, registro: Consulta) -> str:
        return f"la consulta del {formatear_fecha(registro.fecha_consulta)}"

    def crear(self) -> None:
        self.sesion.abrir_consulta(self.paciente_id)

    def editar(self, registro: Consulta) -> None:
        self.sesion.abrir_consulta(self.paciente_id, registro.id)

    def anular(self, session: Session, registro_id: int, motivo: str) -> None:
        anular_consulta(session, self.sesion.actor, registro_id, motivo)
