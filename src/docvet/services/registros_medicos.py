"""Reglas comunes a todos los registros médicos de un paciente (sanidad,
consultas y estudios).

- Solo se cargan registros en pacientes activos, con una fecha dentro de la vida
  del animal (desde el nacimiento real, si está cargado, hasta el fallecimiento
  inclusive).
- Los registros no se borran: se anulan con un motivo.
- ``rango_fechas_registros`` da las fechas extremas de los registros no anulados,
  para validar la coherencia con el nacimiento y el fallecimiento. Cada tabla de
  registros médicos se agrega a ``_REGISTROS``.
"""

from datetime import UTC, date, datetime

from sqlalchemy import func, select, union_all
from sqlalchemy.orm import Session

from docvet.db.mixins import AnuladoMixin
from docvet.errores import (
    ClienteSinRecordatorios,
    DatosInvalidos,
    NoEncontrado,
    OperacionNoPermitida,
)
from docvet.models.clinica import Consulta
from docvet.models.estudios import Estudio
from docvet.models.paciente import Paciente
from docvet.models.sanidad import Antirrabica, Desparasitacion, Vacuna
from docvet.models.usuario import Usuario

# (modelo, columna con la fecha del registro)
_REGISTROS = [
    (Vacuna, Vacuna.fecha_aplicacion),
    (Antirrabica, Antirrabica.fecha_administracion),
    (Desparasitacion, Desparasitacion.fecha_administracion),
    (Consulta, Consulta.fecha_consulta),
    (Estudio, Estudio.fecha),
]


def paciente_para_cargar(session: Session, paciente_id: int) -> Paciente:
    """Paciente al que se le carga un registro, con su fila bloqueada.

    El bloqueo dura hasta el fin de la transacción: así, con varios puestos, la
    carga no se cruza con un fallecimiento o una fecha de nacimiento en curso.
    """
    paciente = bloquear_paciente(session, paciente_id)
    if not paciente.activo:
        raise OperacionNoPermitida(
            "El paciente está dado de baja: reactivalo para cargarle registros."
        )
    return paciente


def bloquear_paciente(session: Session, paciente_id: int) -> Paciente:
    """El paciente con su fila bloqueada hasta el fin de la transacción, esté activo o no.

    Se relee de la base (``populate_existing``): la copia en memoria de la sesión
    puede estar vieja si otra PC lo dio de baja o marcó su fallecimiento.
    """
    paciente = session.get(Paciente, paciente_id, with_for_update=True, populate_existing=True)
    if paciente is None:
        raise NoEncontrado(f"No existe el paciente {paciente_id}.")
    return paciente


def validar_fecha_en_vida(paciente: Paciente, fecha: date, que: str) -> None:
    """``que`` nombra la fecha en los mensajes, por ejemplo "La fecha de aplicación"."""
    # Solo contra la fecha de nacimiento real: la estimada por edad declarada es aproximada.
    if paciente.fecha_nacimiento is not None and fecha < paciente.fecha_nacimiento:
        raise DatosInvalidos(f"{que} es anterior al nacimiento del paciente.")
    if paciente.fecha_fallecimiento is not None and fecha > paciente.fecha_fallecimiento:
        raise DatosInvalidos(f"{que} es posterior al fallecimiento del paciente.")


def exigir_consentimiento(
    paciente: Paciente, enviar_recordatorio: bool, proxima: date | None
) -> None:
    """Rechaza un recordatorio con próxima fecha para un cliente que no aceptó ninguno.

    Sin próxima fecha no hay nada que recordar: el registro se guarda igual.
    """
    if enviar_recordatorio and proxima is not None and not paciente.cliente.acepta_recordatorios:
        raise ClienteSinRecordatorios(
            "El cliente no quiere recordatorios: activalos en su ficha o desmarcá la casilla."
        )


def marcar_anulado(registro: AnuladoMixin, actor: Usuario, motivo: str) -> None:
    """Anula el registro. No chequea permisos ni hace flush: eso queda a quien llama."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatosInvalidos("Indicá el motivo de la anulación.")
    registro.anulado = True
    registro.motivo_anulacion = motivo
    registro.anulado_at = datetime.now(UTC)
    registro.anulado_by = actor.id
    registro.updated_by = actor.id  # type: ignore[attr-defined]


def rango_fechas_registros(session: Session, paciente_id: int) -> tuple[date, date] | None:
    """Primera y última fecha de los registros no anulados del paciente, o None si no hay."""
    fechas = union_all(
        *(
            select(columna.label("fecha")).where(
                modelo.paciente_id == paciente_id, modelo.anulado.is_(False)
            )
            for modelo, columna in _REGISTROS
        )
    ).subquery()
    primera, ultima = session.execute(
        select(func.min(fechas.c.fecha), func.max(fechas.c.fecha))
    ).one()
    if primera is None:
        return None
    return primera, ultima
