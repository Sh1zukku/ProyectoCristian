"""Administración de usuarios y permisos.

Todo requiere ser propietario, salvo ``listar_veterinarios``: cualquier usuario
activo lo necesita para elegir el veterinario de una consulta.
"""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.auth.hashing import hashear_clave
from docvet.auth.permisos import Permiso, exigir_lectura, exigir_propietario
from docvet.db.restricciones import restriccion_violada
from docvet.errores import DatosInvalidos, NoEncontrado, OperacionNoPermitida, UsuarioDuplicado
from docvet.models.usuario import UQ_USERNAME, PermisoUsuario, Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import NuevoUsuario, validar_clave

_LARGO_MATRICULA = 30


def listar_usuarios(session: Session, actor: Usuario) -> list[Usuario]:
    _exigir_propietario(session, actor)
    return list(session.scalars(select(Usuario).order_by(Usuario.nombre, Usuario.id)))


def crear_usuario(session: Session, actor: Usuario, datos: NuevoUsuario) -> Usuario:
    """Crea un usuario sin permisos de edición (solo lectura)."""
    _exigir_propietario(session, actor)
    session.flush()  # que el savepoint de abajo no cargue con cambios ajenos
    usuario = Usuario(
        username=datos.username,
        nombre=datos.nombre,
        password_hash=hashear_clave(datos.clave.get_secret_value()),
        es_propietario=False,
        activo=True,
        created_by=actor.id,
        updated_by=actor.id,
    )
    try:
        # Savepoint: si el username está repetido, la sesión sigue usable.
        with session.begin_nested():
            session.add(usuario)
    except IntegrityError as error:
        if restriccion_violada(error) == UQ_USERNAME:
            raise UsuarioDuplicado(f"Ya existe un usuario '{datos.username}'.") from error
        raise
    return usuario


def asignar_permisos(
    session: Session, actor: Usuario, usuario_id: int, permisos: Iterable[Permiso | str]
) -> Usuario:
    """Reemplaza los permisos del usuario por los indicados.

    Los permisos que esta versión no conoce (asignados por una versión más
    nueva desde otra PC) se conservan.
    """
    actor = _exigir_propietario(session, actor)
    nuevos = _validar_permisos(permisos)
    usuario = _obtener(session, usuario_id)

    for asignado in list(usuario.permisos):
        if isinstance(asignado.permiso, Permiso) and asignado.permiso not in nuevos:
            usuario.permisos.remove(asignado)
    actuales = {asignado.permiso for asignado in usuario.permisos}
    for permiso in sorted(nuevos - actuales):
        usuario.permisos.append(
            PermisoUsuario(permiso=permiso, created_by=actor.id, updated_by=actor.id)
        )

    usuario.updated_by = actor.id
    session.flush()
    return usuario


def dar_de_baja(session: Session, actor: Usuario, usuario_id: int) -> Usuario:
    actor = _exigir_propietario(session, actor)
    if usuario_id == actor.id:
        raise OperacionNoPermitida("No podés darte de baja a vos mismo.")
    return _cambiar_activo(session, actor, usuario_id, activo=False)


def reactivar(session: Session, actor: Usuario, usuario_id: int) -> Usuario:
    actor = _exigir_propietario(session, actor)
    return _cambiar_activo(session, actor, usuario_id, activo=True)


def resetear_clave(session: Session, actor: Usuario, usuario_id: int, nueva_clave: str) -> Usuario:
    actor = _exigir_propietario(session, actor)
    clave = validar_clave(nueva_clave)
    usuario = _obtener(session, usuario_id)
    usuario.password_hash = hashear_clave(clave.get_secret_value())
    usuario.updated_by = actor.id
    session.flush()
    return usuario


def definir_veterinario(
    session: Session,
    actor: Usuario,
    usuario_id: int,
    *,
    es_veterinario: bool,
    matricula: str | None = None,
) -> Usuario:
    """Marca o desmarca al usuario como veterinario.

    - ``matricula=None`` (por defecto) conserva la matrícula actual; un texto vacío
      la borra. Así, desmarcar a un veterinario no le quita la matrícula a sus
      consultas viejas, que muestran la matrícula actual del usuario.
    - Las consultas ya cargadas conservan a su veterinario aunque se lo desmarque.
    """
    actor = _exigir_propietario(session, actor)
    nueva = matricula.strip() or None if matricula is not None else None
    if nueva is not None and len(nueva) > _LARGO_MATRICULA:
        raise DatosInvalidos(f"La matrícula tiene como máximo {_LARGO_MATRICULA} caracteres.")
    usuario = _obtener(session, usuario_id)
    usuario.es_veterinario = es_veterinario
    if matricula is not None:
        usuario.matricula = nueva
    usuario.updated_by = actor.id
    session.flush()
    return usuario


def listar_veterinarios(session: Session, actor: Usuario) -> list[Usuario]:
    """Veterinarios activos: primero el propietario, después por nombre."""
    exigir_lectura(actor_vigente(session, actor))
    consulta = (
        select(Usuario)
        .where(Usuario.activo.is_(True), Usuario.es_veterinario.is_(True))
        .order_by(Usuario.es_propietario.desc(), Usuario.nombre, Usuario.id)
    )
    return list(session.scalars(consulta))


def _cambiar_activo(session: Session, actor: Usuario, usuario_id: int, *, activo: bool) -> Usuario:
    usuario = _obtener(session, usuario_id)
    usuario.activo = activo
    usuario.updated_by = actor.id
    session.flush()
    return usuario


def _exigir_propietario(session: Session, actor: Usuario) -> Usuario:
    vigente = actor_vigente(session, actor)
    exigir_propietario(vigente)
    return vigente


def _validar_permisos(permisos: Iterable[Permiso | str]) -> set[Permiso]:
    try:
        return {Permiso(permiso) for permiso in permisos}
    except ValueError as error:
        raise DatosInvalidos(f"Permiso desconocido: {error}") from error


def _obtener(session: Session, usuario_id: int) -> Usuario:
    usuario = session.get(Usuario, usuario_id)
    if usuario is None:
        raise NoEncontrado(f"No existe el usuario {usuario_id}.")
    return usuario
