"""Fechas de los registros médicos de un paciente, para validar su coherencia
con las fechas de nacimiento y de fallecimiento.

Las fases siguientes (consultas, estudios) agregan su tabla a ``_REGISTROS``.
"""

from datetime import date

from sqlalchemy import func, select, union_all
from sqlalchemy.orm import Session

from docvet.models.sanidad import Antirrabica, Desparasitacion, Vacuna

# (modelo, columna con la fecha del registro)
_REGISTROS = [
    (Vacuna, Vacuna.fecha_aplicacion),
    (Antirrabica, Antirrabica.fecha_administracion),
    (Desparasitacion, Desparasitacion.fecha_administracion),
]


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
