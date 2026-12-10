"""Usuarios veterinarios: marca, matrícula y listado para elegir en las consultas."""

from collections.abc import Callable

import pytest
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import DatosInvalidos, NoEncontrado, PermisoDenegado
from docvet.models.usuario import Usuario
from docvet.services.esquemas import NuevoUsuario
from docvet.services.usuarios import (
    crear_usuario,
    dar_de_baja,
    definir_veterinario,
    listar_veterinarios,
)

ConPermisos = Callable[..., Usuario]


def _nuevo(db_session: Session, propietario: Usuario, username: str, nombre: str) -> Usuario:
    return crear_usuario(
        db_session, propietario, NuevoUsuario(username=username, nombre=nombre, clave="clave-1234")
    )


def test_el_propietario_inicial_es_veterinario(propietario: Usuario) -> None:
    assert propietario.es_veterinario is True


def test_un_usuario_nuevo_no_es_veterinario(empleado: Usuario) -> None:
    assert empleado.es_veterinario is False
    assert empleado.matricula is None


def test_definir_veterinario_marca_y_guarda_matricula_recortada(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    usuario = definir_veterinario(
        db_session, propietario, empleado.id, es_veterinario=True, matricula="  MP 1234 "
    )

    assert usuario.es_veterinario is True
    assert usuario.matricula == "MP 1234"
    assert usuario.updated_by == propietario.id


def test_definir_veterinario_con_matricula_vacia_guarda_none(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    usuario = definir_veterinario(
        db_session, propietario, empleado.id, es_veterinario=True, matricula="   "
    )

    assert usuario.matricula is None


def test_definir_veterinario_con_matricula_de_mas_de_30_caracteres_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    with pytest.raises(DatosInvalidos):
        definir_veterinario(
            db_session, propietario, empleado.id, es_veterinario=True, matricula="M" * 31
        )


def test_definir_veterinario_puede_desmarcar_al_propietario(
    db_session: Session, propietario: Usuario
) -> None:
    usuario = definir_veterinario(db_session, propietario, propietario.id, es_veterinario=False)

    assert usuario.es_veterinario is False


def test_definir_veterinario_exige_propietario(
    db_session: Session, empleado: Usuario, con_permisos: ConPermisos
) -> None:
    con_permisos(*Permiso)

    with pytest.raises(PermisoDenegado):
        definir_veterinario(db_session, empleado, empleado.id, es_veterinario=True)


def test_definir_veterinario_de_usuario_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        definir_veterinario(db_session, propietario, 999_999, es_veterinario=True)


def test_listar_veterinarios_lo_puede_usar_cualquier_usuario_activo(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    assert listar_veterinarios(db_session, empleado) == [propietario]


def test_listar_veterinarios_ordena_propietario_primero_y_excluye_inactivos_y_no_veterinarios(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    for username, nombre in [("zoe", "Zoe"), ("ana", "Ana"), ("bruno", "Bruno")]:
        usuario = _nuevo(db_session, propietario, username, nombre)
        definir_veterinario(db_session, propietario, usuario.id, es_veterinario=True)
        if username == "bruno":
            dar_de_baja(db_session, propietario, usuario.id)

    nombres = [usuario.nombre for usuario in listar_veterinarios(db_session, empleado)]

    assert nombres == [propietario.nombre, "Ana", "Zoe"]


def test_desmarcar_veterinario_sin_indicar_matricula_la_conserva(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    # Las consultas viejas muestran la matrícula actual: no debe perderse al desmarcar.
    definir_veterinario(db_session, propietario, empleado.id, es_veterinario=True, matricula="MP 1")

    usuario = definir_veterinario(db_session, propietario, empleado.id, es_veterinario=False)

    assert usuario.es_veterinario is False
    assert usuario.matricula == "MP 1"


def test_definir_veterinario_con_matricula_vacia_borra_la_anterior(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    definir_veterinario(db_session, propietario, empleado.id, es_veterinario=True, matricula="MP 1")

    usuario = definir_veterinario(
        db_session, propietario, empleado.id, es_veterinario=True, matricula=""
    )

    assert usuario.matricula is None
