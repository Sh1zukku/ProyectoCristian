"""Cálculo de la edad de un paciente. Funciones puras, sin acceso a la BD."""

import calendar
from dataclasses import dataclass
from datetime import date

from docvet.models.paciente import Paciente


@dataclass(frozen=True)
class Edad:
    anios: int
    meses: int


def calcular_edad(paciente: Paciente, hoy: date) -> Edad | None:
    """Edad en años y meses cumplidos a la fecha ``hoy``.

    Usa la fecha de nacimiento si existe. Si no, estima el nacimiento a partir
    de la edad declarada y la fecha en que se declaró, así la edad sigue
    avanzando sola. Sin ninguno de los dos datos devuelve ``None``.

    La edad de un fallecido se calcula hasta la fecha de fallecimiento.
    """
    nacimiento = _fecha_de_nacimiento(paciente)
    if nacimiento is None:
        return None
    if paciente.fallecido and paciente.fecha_fallecimiento is not None:
        hoy = min(hoy, paciente.fecha_fallecimiento)
    total = (hoy.year - nacimiento.year) * 12 + (hoy.month - nacimiento.month)
    if hoy.day < nacimiento.day:
        total -= 1
    total = max(total, 0)
    return Edad(total // 12, total % 12)


def restar_meses(fecha: date, meses: int) -> date:
    """Resta meses; si el día no existe en el mes resultante, usa el último."""
    indice = fecha.year * 12 + (fecha.month - 1) - meses
    anio, mes = divmod(indice, 12)
    mes += 1
    dia = min(fecha.day, calendar.monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def _fecha_de_nacimiento(paciente: Paciente) -> date | None:
    if paciente.fecha_nacimiento is not None:
        return paciente.fecha_nacimiento
    if paciente.edad_declarada_anios is None or paciente.edad_declarada_fecha is None:
        return None
    meses = paciente.edad_declarada_anios * 12 + (paciente.edad_declarada_meses or 0)
    return restar_meses(paciente.edad_declarada_fecha, meses)
