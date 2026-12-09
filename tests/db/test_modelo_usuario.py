from datetime import datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.models.usuario import PermisoUsuario, Usuario


def nuevo_usuario(username: str = "ana") -> Usuario:
    return Usuario(username=username, nombre="Ana Pérez", password_hash="hash")


def test_un_usuario_nuevo_es_activo_y_no_es_propietario(db_session: Session) -> None:
    usuario = nuevo_usuario()
    db_session.add(usuario)
    db_session.flush()

    assert usuario.activo is True
    assert usuario.es_propietario is False
    assert usuario.permisos == []


def test_la_representacion_no_muestra_el_hash_de_la_clave() -> None:
    usuario = Usuario(id=7, username="ana", nombre="Ana", password_hash="$argon2id$secreto")

    assert repr(usuario) == "Usuario(id=7, username='ana')"


def test_el_username_es_unico(db_session: Session) -> None:
    db_session.add(nuevo_usuario("ana"))
    db_session.flush()
    db_session.add(nuevo_usuario("ana"))

    with pytest.raises(IntegrityError):
        db_session.flush()


def test_registra_fechas_de_creacion_y_modificacion(db_session: Session) -> None:
    usuario = nuevo_usuario()
    db_session.add(usuario)
    db_session.flush()
    db_session.refresh(usuario)

    assert isinstance(usuario.created_at, datetime)
    assert usuario.created_at.tzinfo is not None
    assert usuario.updated_at == usuario.created_at


def test_la_fecha_de_modificacion_cambia_al_actualizar(db_session: Session) -> None:
    usuario = nuevo_usuario()
    db_session.add(usuario)
    db_session.flush()
    db_session.refresh(usuario)
    creado = usuario.created_at

    # now() es constante dentro de la transacción del test: se corren las fechas
    # un día atrás para comprobar que el UPDATE vuelve a poner updated_at en now().
    db_session.execute(
        text(
            "UPDATE usuario SET created_at = created_at - interval '1 day', "
            "updated_at = updated_at - interval '1 day' WHERE id = :id"
        ),
        {"id": usuario.id},
    )
    db_session.expire(usuario)
    usuario.nombre = "Ana María Pérez"
    db_session.flush()
    db_session.refresh(usuario)

    assert usuario.updated_at > usuario.created_at
    assert usuario.updated_at == creado


def test_registra_quien_creo_y_modifico_el_usuario(db_session: Session) -> None:
    creador = nuevo_usuario("dueno")
    db_session.add(creador)
    db_session.flush()

    usuario = nuevo_usuario("ana")
    usuario.created_by = creador.id
    usuario.updated_by = creador.id
    db_session.add(usuario)
    db_session.flush()

    assert usuario.created_by == creador.id
    assert usuario.updated_by == creador.id


def test_los_permisos_se_guardan_y_se_leen_como_enum(db_session: Session) -> None:
    usuario = nuevo_usuario()
    usuario.permisos.append(PermisoUsuario(permiso=Permiso.CLINICA_EDITAR))
    db_session.add(usuario)
    db_session.flush()
    db_session.expire_all()

    leido = db_session.scalars(select(Usuario).where(Usuario.username == "ana")).one()

    assert [p.permiso for p in leido.permisos] == [Permiso.CLINICA_EDITAR]
    guardado = db_session.execute(text("SELECT permiso FROM permiso_usuario")).scalar_one()
    assert guardado == "clinica.editar"


def test_un_permiso_no_se_puede_repetir_para_el_mismo_usuario(db_session: Session) -> None:
    usuario = nuevo_usuario()
    usuario.permisos.append(PermisoUsuario(permiso=Permiso.CLINICA_EDITAR))
    usuario.permisos.append(PermisoUsuario(permiso=Permiso.CLINICA_EDITAR))
    db_session.add(usuario)

    with pytest.raises(IntegrityError):
        db_session.flush()


def test_no_acepta_permisos_desconocidos(db_session: Session) -> None:
    usuario = nuevo_usuario()
    usuario.permisos.append(PermisoUsuario(permiso="stock.borrar_todo"))
    db_session.add(usuario)

    with pytest.raises(StatementError):
        db_session.flush()


def test_un_permiso_desconocido_en_la_bd_no_impide_cargar_el_usuario(
    db_session: Session,
) -> None:
    # Lo asignó una versión más nueva de la app desde otra PC.
    usuario = nuevo_usuario()
    db_session.add(usuario)
    db_session.flush()
    db_session.execute(
        text("INSERT INTO permiso_usuario (usuario_id, permiso) VALUES (:id, 'stock.editar')"),
        {"id": usuario.id},
    )
    db_session.expire_all()

    leido = db_session.scalars(select(Usuario).where(Usuario.username == "ana")).one()

    assert [p.permiso for p in leido.permisos] == ["stock.editar"]


def test_un_permiso_desconocido_se_puede_borrar(db_session: Session) -> None:
    usuario = nuevo_usuario()
    db_session.add(usuario)
    db_session.flush()
    db_session.execute(
        text("INSERT INTO permiso_usuario (usuario_id, permiso) VALUES (:id, 'stock.editar')"),
        {"id": usuario.id},
    )
    db_session.expire_all()

    usuario.permisos.clear()
    db_session.flush()

    assert db_session.execute(text("SELECT count(*) FROM permiso_usuario")).scalar_one() == 0


def test_solo_puede_haber_un_propietario(db_session: Session) -> None:
    db_session.add(Usuario(username="uno", nombre="Uno", password_hash="h", es_propietario=True))
    db_session.flush()
    db_session.add(Usuario(username="dos", nombre="Dos", password_hash="h", es_propietario=True))

    with pytest.raises(IntegrityError):
        db_session.flush()


def test_puede_haber_muchos_usuarios_que_no_son_propietarios(db_session: Session) -> None:
    db_session.add_all([nuevo_usuario("uno"), nuevo_usuario("dos"), nuevo_usuario("tres")])

    db_session.flush()


def test_al_quitar_un_permiso_de_la_lista_se_borra_la_fila(db_session: Session) -> None:
    usuario = nuevo_usuario()
    usuario.permisos.append(PermisoUsuario(permiso=Permiso.CLINICA_EDITAR))
    db_session.add(usuario)
    db_session.flush()

    usuario.permisos.clear()
    db_session.flush()

    assert db_session.execute(text("SELECT count(*) FROM permiso_usuario")).scalar_one() == 0
