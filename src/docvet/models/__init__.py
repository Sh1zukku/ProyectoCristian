"""Modelos ORM. Importar este paquete registra todas las tablas en Base.metadata."""

from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente, Sexo
from docvet.models.usuario import PermisoUsuario, Usuario

__all__ = ["Cliente", "Paciente", "PermisoUsuario", "Sexo", "Usuario"]
