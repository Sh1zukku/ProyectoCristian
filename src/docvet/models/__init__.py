"""Modelos ORM. Importar este paquete registra todas las tablas en Base.metadata."""

from docvet.models.usuario import PermisoUsuario, Usuario

__all__ = ["PermisoUsuario", "Usuario"]
