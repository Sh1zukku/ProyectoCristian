"""Colores por usuario, roles y etiquetas de permisos."""

import pytest

from docvet.auth.permisos import Permiso
from docvet.models.usuario import Usuario
from docvet.ui.presentacion import ETIQUETAS_PERMISO, PALETA, color_de_usuario, rol_de


def test_color_de_usuario_es_estable_y_cicla():
    assert len(PALETA) == 8
    assert color_de_usuario(3) == color_de_usuario(11) == PALETA[3]


def test_los_colores_de_la_paleta_son_distintos():
    assert len(set(PALETA)) == 8


@pytest.mark.parametrize(
    ("propietario", "veterinario", "esperado"),
    [(True, True, "Propietario"), (False, True, "Veterinario"), (False, False, "Usuario")],
)
def test_rol_de(propietario: bool, veterinario: bool, esperado: str):
    usuario = Usuario(es_propietario=propietario, es_veterinario=veterinario)
    assert rol_de(usuario) == esperado


def test_hay_etiqueta_para_cada_permiso():
    assert set(ETIQUETAS_PERMISO) == set(Permiso)
    assert ETIQUETAS_PERMISO[Permiso.CLIENTES_EDITAR] == "Editar clientes"
    assert ETIQUETAS_PERMISO[Permiso.REGISTROS_ANULAR] == "Anular registros"
