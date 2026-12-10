"""Modelos ORM. Importar este paquete registra todas las tablas en Base.metadata."""

from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente, Sexo
from docvet.models.sanidad import Antirrabica, Desparasitacion, TipoDesparasitacion, Vacuna
from docvet.models.usuario import PermisoUsuario, Usuario

__all__ = [
    "Antirrabica",
    "Cliente",
    "Desparasitacion",
    "Paciente",
    "PermisoUsuario",
    "Sexo",
    "TipoDesparasitacion",
    "Usuario",
    "Vacuna",
]
