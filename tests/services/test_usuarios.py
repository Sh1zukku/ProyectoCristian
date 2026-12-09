import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.auth.hashing import verificar_clave
from docvet.auth.permisos import Permiso, tiene_permiso
from docvet.errores import (
    DatosInvalidos,
    NoEncontrado,
    OperacionNoPermitida,
    PermisoDenegado,
    UsuarioDuplicado,
)
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import autenticar
from docvet.services.esquemas import NuevoUsuario
from docvet.services.usuarios import (
    asignar_permisos,
    crear_usuario,
    dar_de_baja,
    listar_usuarios,
    reactivar,
    resetear_clave,
)

NUEVO = NuevoUsuario(username="ana", nombre="Ana Pérez", clave="clave-de-ana")


# --- Alta ---


def test_el_propietario_crea_un_usuario_que_solo_puede_leer(
    db_session: Session, propietario: Usuario
) -> None:
    ana = crear_usuario(db_session, propietario, NUEVO)

    assert ana.id is not None
    assert ana.es_propietario is False
    assert ana.activo is True
    assert ana.permisos == []
    assert not any(tiene_permiso(ana, permiso) for permiso in Permiso)


def test_el_usuario_creado_puede_iniciar_sesion(db_session: Session, propietario: Usuario) -> None:
    ana = crear_usuario(db_session, propietario, NUEVO)

    assert autenticar(db_session, "ana", "clave-de-ana") is ana


def test_el_alta_registra_quien_creo_el_usuario(db_session: Session, propietario: Usuario) -> None:
    ana = crear_usuario(db_session, propietario, NUEVO)

    assert ana.created_by == propietario.id
    assert ana.updated_by == propietario.id


def test_no_se_puede_repetir_el_username(db_session: Session, propietario: Usuario) -> None:
    crear_usuario(db_session, propietario, NUEVO)
    repetido = NuevoUsuario(username="ANA", nombre="Otra Ana", clave="otra-clave-1")

    with pytest.raises(UsuarioDuplicado, match="ana"):
        crear_usuario(db_session, propietario, repetido)


def test_un_usuario_duplicado_no_rompe_la_sesion(db_session: Session, propietario: Usuario) -> None:
    crear_usuario(db_session, propietario, NUEVO)
    with pytest.raises(UsuarioDuplicado):
        crear_usuario(db_session, propietario, NUEVO)

    otro = NuevoUsuario(username="beto", nombre="Beto", clave="clave-de-beto")
    assert crear_usuario(db_session, propietario, otro).id is not None


def test_otros_errores_de_integridad_no_se_disfrazan_de_usuario_duplicado(
    db_session: Session, propietario: Usuario
) -> None:
    # Un cambio pendiente inválido (nombre NULL) de otra parte de la sesión.
    db_session.add(Usuario(username="roto", nombre=None, password_hash="h"))

    with pytest.raises(IntegrityError):
        crear_usuario(db_session, propietario, NUEVO)


def test_un_empleado_no_puede_crear_usuarios(db_session: Session, empleado: Usuario) -> None:
    with pytest.raises(PermisoDenegado):
        crear_usuario(db_session, empleado, NUEVO)


# --- Listado ---


def test_el_propietario_lista_todos_los_usuarios_por_nombre(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    ana = crear_usuario(db_session, propietario, NUEVO)
    dar_de_baja(db_session, propietario, ana.id)

    assert listar_usuarios(db_session, propietario) == [ana, propietario, empleado]


def test_un_empleado_no_puede_listar_usuarios(db_session: Session, empleado: Usuario) -> None:
    with pytest.raises(PermisoDenegado):
        listar_usuarios(db_session, empleado)


# --- Permisos ---


def test_asignar_permisos_habilita_esas_acciones(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(
        db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR, Permiso.SANIDAD_EDITAR}
    )

    assert tiene_permiso(empleado, Permiso.CLINICA_EDITAR)
    assert tiene_permiso(empleado, Permiso.SANIDAD_EDITAR)
    assert not tiene_permiso(empleado, Permiso.ESTUDIOS_EDITAR)


def test_asignar_permisos_reemplaza_los_anteriores(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR})

    asignar_permisos(db_session, propietario, empleado.id, {Permiso.ESTUDIOS_EDITAR})
    db_session.expire_all()

    assert [p.permiso for p in empleado.permisos] == [Permiso.ESTUDIOS_EDITAR]


def test_asignar_un_conjunto_vacio_deja_al_usuario_en_solo_lectura(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR})

    asignar_permisos(db_session, propietario, empleado.id, set())

    assert empleado.permisos == []


def test_reasignar_un_permiso_que_ya_tenia_no_falla(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR})

    asignar_permisos(
        db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR, Permiso.SANIDAD_EDITAR}
    )

    assert {p.permiso for p in empleado.permisos} == {
        Permiso.CLINICA_EDITAR,
        Permiso.SANIDAD_EDITAR,
    }


def test_asignar_permisos_registra_quien_los_asigno(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR})

    assert empleado.permisos[0].created_by == propietario.id
    assert empleado.updated_by == propietario.id


def test_un_empleado_no_puede_asignarse_permisos(db_session: Session, empleado: Usuario) -> None:
    with pytest.raises(PermisoDenegado):
        asignar_permisos(db_session, empleado, empleado.id, set(Permiso))

    assert empleado.permisos == []


def test_un_empleado_con_todos_los_permisos_tampoco_gestiona_usuarios(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, set(Permiso))

    with pytest.raises(PermisoDenegado):
        crear_usuario(db_session, empleado, NUEVO)


def test_un_permiso_invalido_se_rechaza_sin_tocar_los_actuales(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR})

    with pytest.raises(DatosInvalidos, match=r"clinica\.editr"):
        asignar_permisos(db_session, propietario, empleado.id, ["clinica.editar", "clinica.editr"])

    assert [p.permiso for p in empleado.permisos] == [Permiso.CLINICA_EDITAR]


def test_asignar_permisos_acepta_los_valores_como_texto(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, ["clinica.editar"])

    assert tiene_permiso(empleado, Permiso.CLINICA_EDITAR)


def test_asignar_permisos_conserva_los_permisos_que_esta_version_no_conoce(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    # Una versión más nueva de la app (en otra PC) asignó un permiso de stock.
    db_session.execute(
        text("INSERT INTO permiso_usuario (usuario_id, permiso) VALUES (:id, 'stock.editar')"),
        {"id": empleado.id},
    )
    db_session.expire_all()

    asignar_permisos(db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR})
    db_session.expire_all()

    guardados = db_session.scalars(
        text("SELECT permiso FROM permiso_usuario WHERE usuario_id = :id ORDER BY permiso"),
        {"id": empleado.id},
    ).all()
    assert guardados == ["clinica.editar", "stock.editar"]


# --- Baja y reactivación ---


def test_un_usuario_dado_de_baja_no_puede_entrar_ni_leer(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    from docvet.auth.permisos import puede_leer
    from docvet.errores import CredencialesInvalidas

    dar_de_baja(db_session, propietario, empleado.id)

    assert empleado.activo is False
    assert puede_leer(empleado) is False
    with pytest.raises(CredencialesInvalidas):
        autenticar(db_session, "empleado", "clave-empleado")


def test_el_propietario_no_puede_darse_de_baja_a_si_mismo(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(OperacionNoPermitida):
        dar_de_baja(db_session, propietario, propietario.id)

    assert propietario.activo is True


def test_reactivar_devuelve_el_acceso_con_sus_permisos(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR})
    dar_de_baja(db_session, propietario, empleado.id)

    reactivar(db_session, propietario, empleado.id)

    assert empleado.activo is True
    assert tiene_permiso(empleado, Permiso.CLINICA_EDITAR)
    assert empleado.updated_by == propietario.id


def test_un_empleado_no_puede_dar_de_baja_ni_reactivar(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    with pytest.raises(PermisoDenegado):
        dar_de_baja(db_session, empleado, propietario.id)
    with pytest.raises(PermisoDenegado):
        reactivar(db_session, empleado, empleado.id)


# --- Reseteo de clave ---


def test_resetear_la_clave_permite_entrar_solo_con_la_nueva(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    from docvet.errores import CredencialesInvalidas

    resetear_clave(db_session, propietario, empleado.id, "clave-nueva-123")

    assert verificar_clave(empleado.password_hash, "clave-nueva-123")
    assert autenticar(db_session, "empleado", "clave-nueva-123") is empleado
    with pytest.raises(CredencialesInvalidas):
        autenticar(db_session, "empleado", "clave-empleado")


def test_la_clave_reseteada_debe_cumplir_el_largo_minimo(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    with pytest.raises(ValidationError):
        resetear_clave(db_session, propietario, empleado.id, "corta")


def test_un_empleado_no_puede_resetear_claves(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    with pytest.raises(PermisoDenegado):
        resetear_clave(db_session, empleado, propietario.id, "clave-robada-123")


# --- Usuario inexistente ---


@pytest.mark.parametrize(
    "operacion",
    [
        lambda s, a: asignar_permisos(s, a, 999_999, set()),
        lambda s, a: dar_de_baja(s, a, 999_999),
        lambda s, a: reactivar(s, a, 999_999),
        lambda s, a: resetear_clave(s, a, 999_999, "clave-nueva-123"),
    ],
    ids=["asignar_permisos", "dar_de_baja", "reactivar", "resetear_clave"],
)
def test_operar_sobre_un_usuario_inexistente_da_no_encontrado(
    db_session: Session, propietario: Usuario, operacion
) -> None:
    with pytest.raises(NoEncontrado):
        operacion(db_session, propietario)
