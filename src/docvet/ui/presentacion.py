"""Cómo se presentan los usuarios y los permisos en pantalla."""

from docvet.auth.permisos import Permiso
from docvet.models.usuario import Usuario

# Colores oscuros: el nombre del usuario va en blanco encima.
PALETA: tuple[str, ...] = (
    "#2e7d5b",  # verde
    "#3b5ba5",  # azul
    "#8e3b8a",  # violeta
    "#b3541e",  # naranja tostado
    "#00727a",  # verde azulado
    "#a12d4b",  # bordó
    "#5a6b1f",  # oliva
    "#4a4e69",  # gris pizarra
)

ETIQUETAS_PERMISO: dict[Permiso, str] = {
    Permiso.CLIENTES_EDITAR: "Editar clientes",
    Permiso.PACIENTES_EDITAR: "Editar animales",
    Permiso.SANIDAD_EDITAR: "Cargar y editar sanidad",
    Permiso.CLINICA_EDITAR: "Cargar y editar consultas",
    Permiso.ESTUDIOS_EDITAR: "Cargar y editar estudios",
    Permiso.REGISTROS_ANULAR: "Anular registros",
}


def color_de_usuario(usuario_id: int) -> str:
    return PALETA[usuario_id % len(PALETA)]


def rol_de(usuario: Usuario) -> str:
    if usuario.es_propietario:
        return "Propietario"
    if usuario.es_veterinario:
        return "Veterinario"
    return "Usuario"
