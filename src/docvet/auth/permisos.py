"""Permisos y su verificación.

Reglas:
- Un usuario inactivo no puede hacer nada, ni siquiera leer.
- La lectura está siempre permitida a cualquier usuario activo.
- El propietario tiene todos los permisos de edición sin asignarlos y es el
  único que gestiona usuarios.
- El resto de los usuarios solo edita lo que tenga asignado.
"""

from enum import StrEnum
from typing import TYPE_CHECKING

from docvet.errores import PermisoDenegado

if TYPE_CHECKING:
    from docvet.models.usuario import Usuario


class Permiso(StrEnum):
    CLIENTES_EDITAR = "clientes.editar"
    PACIENTES_EDITAR = "pacientes.editar"
    SANIDAD_EDITAR = "sanidad.editar"
    CLINICA_EDITAR = "clinica.editar"
    ESTUDIOS_EDITAR = "estudios.editar"
    REGISTROS_ANULAR = "registros.anular"


class PermisoDesconocido(str):
    """Permiso guardado en la BD que esta versión de la app no conoce.

    Lo asignó una versión más nueva (por ejemplo, permisos de stock) desde otra
    PC. Se conserva tal cual y no habilita nada en esta versión.
    """

    __slots__ = ()


def puede_leer(usuario: "Usuario") -> bool:
    return bool(usuario.activo)


def tiene_permiso(usuario: "Usuario", permiso: Permiso) -> bool:
    if not usuario.activo:
        return False
    if usuario.es_propietario:
        return True
    return any(asignado.permiso == permiso for asignado in usuario.permisos)


def exigir_lectura(usuario: "Usuario") -> None:
    if not puede_leer(usuario):
        raise PermisoDenegado("El usuario está dado de baja.")


def exigir_permiso(usuario: "Usuario", permiso: Permiso) -> None:
    if not tiene_permiso(usuario, permiso):
        raise PermisoDenegado(f"No tenés el permiso '{permiso}' para esta operación.")


def exigir_propietario(usuario: "Usuario", para: str = "gestionar usuarios") -> None:
    if not (usuario.activo and usuario.es_propietario):
        raise PermisoDenegado(f"Solo el propietario puede {para}.")
