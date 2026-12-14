"""Modelos ORM. Importar este paquete registra todas las tablas en Base.metadata."""

from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta, ConsultaSistema, EstadoSistema, SistemaCorporal
from docvet.models.estudios import Estudio, EstudioAdjunto, EstudioMovimiento, TipoEstudio
from docvet.models.paciente import Paciente, Sexo
from docvet.models.sanidad import Antirrabica, Desparasitacion, TipoDesparasitacion, Vacuna
from docvet.models.usuario import PermisoUsuario, Usuario

__all__ = [
    "Antirrabica",
    "Cliente",
    "Consulta",
    "ConsultaSistema",
    "Desparasitacion",
    "EstadoSistema",
    "Estudio",
    "EstudioAdjunto",
    "EstudioMovimiento",
    "Paciente",
    "PermisoUsuario",
    "Sexo",
    "SistemaCorporal",
    "TipoDesparasitacion",
    "TipoEstudio",
    "Usuario",
    "Vacuna",
]
