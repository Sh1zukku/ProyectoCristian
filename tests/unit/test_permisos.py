import pytest

from docvet.auth.permisos import (
    Permiso,
    exigir_lectura,
    exigir_permiso,
    exigir_propietario,
    puede_leer,
    tiene_permiso,
)
from docvet.errores import PermisoDenegado
from docvet.models.usuario import PermisoUsuario, Usuario


def usuario(*permisos: Permiso, es_propietario: bool = False, activo: bool = True) -> Usuario:
    return Usuario(
        username="u",
        nombre="U",
        password_hash="h",
        es_propietario=es_propietario,
        activo=activo,
        permisos=[PermisoUsuario(permiso=p) for p in permisos],
    )


# --- Lectura ---


def test_un_usuario_activo_sin_permisos_puede_leer() -> None:
    assert puede_leer(usuario()) is True
    exigir_lectura(usuario())  # no lanza


def test_un_usuario_inactivo_no_puede_leer() -> None:
    inactivo = usuario(activo=False)

    assert puede_leer(inactivo) is False
    with pytest.raises(PermisoDenegado):
        exigir_lectura(inactivo)


# --- Usuario nuevo: solo lectura ---


@pytest.mark.parametrize("permiso", list(Permiso))
def test_un_usuario_nuevo_no_tiene_ningun_permiso_de_edicion(permiso: Permiso) -> None:
    assert tiene_permiso(usuario(), permiso) is False


# --- Propietario: todo ---


@pytest.mark.parametrize("permiso", list(Permiso))
def test_el_propietario_tiene_todos_los_permisos_sin_asignarlos(permiso: Permiso) -> None:
    assert tiene_permiso(usuario(es_propietario=True), permiso) is True


def test_el_propietario_inactivo_no_tiene_permisos() -> None:
    assert (
        tiene_permiso(usuario(es_propietario=True, activo=False), Permiso.CLINICA_EDITAR) is False
    )


# --- Permisos asignados ---


def test_un_permiso_asignado_habilita_solo_esa_accion() -> None:
    veterinario = usuario(Permiso.CLINICA_EDITAR)

    assert tiene_permiso(veterinario, Permiso.CLINICA_EDITAR) is True
    assert tiene_permiso(veterinario, Permiso.ESTUDIOS_EDITAR) is False


def test_un_usuario_inactivo_pierde_sus_permisos_asignados() -> None:
    assert tiene_permiso(usuario(Permiso.CLINICA_EDITAR, activo=False), Permiso.CLINICA_EDITAR) is (
        False
    )


def test_exigir_permiso_no_lanza_si_lo_tiene() -> None:
    exigir_permiso(usuario(Permiso.SANIDAD_EDITAR), Permiso.SANIDAD_EDITAR)


def test_exigir_permiso_lanza_permiso_denegado_con_el_permiso_faltante() -> None:
    with pytest.raises(PermisoDenegado, match=r"sanidad\.editar"):
        exigir_permiso(usuario(), Permiso.SANIDAD_EDITAR)


# --- Gestión de usuarios: solo propietario ---


def test_exigir_propietario_no_lanza_para_el_propietario() -> None:
    exigir_propietario(usuario(es_propietario=True))


def test_exigir_propietario_lanza_aunque_tenga_todos_los_permisos() -> None:
    with pytest.raises(PermisoDenegado):
        exigir_propietario(usuario(*Permiso))


def test_exigir_propietario_lanza_si_el_propietario_esta_inactivo() -> None:
    with pytest.raises(PermisoDenegado):
        exigir_propietario(usuario(es_propietario=True, activo=False))
