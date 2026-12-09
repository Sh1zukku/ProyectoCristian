"""El actor se vuelve a leer de la BD en cada operación: los cambios hechos desde
otra PC (baja, permisos) rigen de inmediato, sin esperar a que cierre sesión."""

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, tiene_permiso
from docvet.errores import PermisoDenegado
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import NuevoUsuario
from docvet.services.usuarios import asignar_permisos, crear_usuario

NUEVO = NuevoUsuario(username="ana", nombre="Ana", clave="clave-de-ana")


def test_actor_vigente_ve_permisos_quitados_desde_otra_pc(
    db_session: Session, propietario: Usuario, empleado: Usuario
) -> None:
    asignar_permisos(db_session, propietario, empleado.id, {Permiso.CLINICA_EDITAR})
    db_session.execute(
        text("DELETE FROM permiso_usuario WHERE usuario_id = :id"), {"id": empleado.id}
    )

    vigente = actor_vigente(db_session, empleado)

    assert not tiene_permiso(vigente, Permiso.CLINICA_EDITAR)


def test_actor_vigente_ve_la_baja_hecha_desde_otra_pc(
    db_session: Session, empleado: Usuario
) -> None:
    db_session.execute(
        text("UPDATE usuario SET activo = false WHERE id = :id"), {"id": empleado.id}
    )

    assert actor_vigente(db_session, empleado).activo is False


def test_un_actor_que_ya_no_existe_es_permiso_denegado(db_session: Session) -> None:
    fantasma = Usuario(id=999_999, username="x", nombre="x", password_hash="h", activo=True)

    with pytest.raises(PermisoDenegado):
        actor_vigente(db_session, fantasma)


def test_un_propietario_dado_de_baja_desde_otra_pc_no_gestiona_usuarios(
    db_session: Session, propietario: Usuario
) -> None:
    db_session.execute(
        text("UPDATE usuario SET activo = false WHERE id = :id"), {"id": propietario.id}
    )

    with pytest.raises(PermisoDenegado):
        crear_usuario(db_session, propietario, NUEVO)
