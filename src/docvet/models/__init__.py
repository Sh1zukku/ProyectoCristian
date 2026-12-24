"""Modelos ORM. Importar este paquete registra todas las tablas en Base.metadata."""

from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta, ConsultaSistema, EstadoSistema, SistemaCorporal
from docvet.models.estudios import Estudio, EstudioAdjunto, EstudioMovimiento, TipoEstudio
from docvet.models.paciente import Paciente, Sexo
from docvet.models.recordatorios import ConfigRecordatorios, EstadoRecordatorio, Recordatorio
from docvet.models.respaldo import ConfigRespaldo
from docvet.models.sanidad import Antirrabica, Desparasitacion, TipoDesparasitacion, Vacuna
from docvet.models.usuario import PermisoUsuario, Usuario
from docvet.models.whatsapp import AvisoWhatsapp

__all__ = [
    "Antirrabica",
    "AvisoWhatsapp",
    "Cliente",
    "ConfigRecordatorios",
    "ConfigRespaldo",
    "Consulta",
    "ConsultaSistema",
    "Desparasitacion",
    "EstadoRecordatorio",
    "EstadoSistema",
    "Estudio",
    "EstudioAdjunto",
    "EstudioMovimiento",
    "Paciente",
    "PermisoUsuario",
    "Recordatorio",
    "Sexo",
    "SistemaCorporal",
    "TipoDesparasitacion",
    "TipoEstudio",
    "Usuario",
    "Vacuna",
]
