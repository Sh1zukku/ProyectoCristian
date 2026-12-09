"""Cuenta propia: cambio de contraseña y recuperación de acceso del propietario.

La clave de recuperación sirve una sola vez: cada uso (y cada regeneración)
entrega una nueva, que la interfaz muestra para anotar en papel.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from docvet.auth.hashing import hashear_clave, verificar_clave, verificar_contra_señuelo
from docvet.auth.permisos import exigir_lectura, exigir_propietario
from docvet.auth.recuperacion import generar_clave_recuperacion, normalizar_clave_recuperacion
from docvet.errores import CredencialesInvalidas
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.autenticacion import hashear_clave_recuperacion
from docvet.services.esquemas import validar_clave

_MENSAJE_RECUPERACION = "La clave de recuperación no es válida."


def recuperar_acceso_propietario(
    session: Session, clave_recuperacion: str, nueva_clave: str
) -> str:
    """Sin iniciar sesión: define una contraseña nueva para el propietario.

    Devuelve la nueva clave de recuperación (la usada deja de servir).
    """
    clave = validar_clave(nueva_clave)  # antes de consumir la clave de recuperación
    propietario = session.scalars(select(Usuario).where(Usuario.es_propietario)).one_or_none()
    if propietario is None or propietario.clave_recuperacion_hash is None:
        verificar_contra_señuelo(clave_recuperacion)
        raise CredencialesInvalidas(_MENSAJE_RECUPERACION)
    _verificar_recuperacion(propietario, clave_recuperacion)
    _establecer_clave(session, propietario, clave.get_secret_value())
    return _rotar_recuperacion(session, propietario)


def cambiar_clave_propia(
    session: Session, actor: Usuario, clave_actual: str, nueva_clave: str
) -> None:
    """Cualquier usuario activo cambia su propia contraseña indicando la actual."""
    actor = actor_vigente(session, actor)
    exigir_lectura(actor)
    clave = validar_clave(nueva_clave)
    _verificar_clave_actual(actor, clave_actual)
    _establecer_clave(session, actor, clave.get_secret_value())


def cambiar_clave_con_recuperacion(
    session: Session, actor: Usuario, clave_recuperacion: str, nueva_clave: str
) -> str:
    """El propietario conectado cambia su contraseña con la clave de recuperación.

    Devuelve la nueva clave de recuperación.
    """
    actor = actor_vigente(session, actor)
    exigir_propietario(actor)
    clave = validar_clave(nueva_clave)
    _verificar_recuperacion(actor, clave_recuperacion)
    _establecer_clave(session, actor, clave.get_secret_value())
    return _rotar_recuperacion(session, actor)


def regenerar_clave_recuperacion(session: Session, actor: Usuario, clave_actual: str) -> str:
    """El propietario genera una clave de recuperación nueva (p. ej. perdió el papel)."""
    actor = actor_vigente(session, actor)
    exigir_propietario(actor)
    _verificar_clave_actual(actor, clave_actual)
    return _rotar_recuperacion(session, actor)


def _verificar_clave_actual(usuario: Usuario, clave_actual: str) -> None:
    if not verificar_clave(usuario.password_hash, clave_actual):
        raise CredencialesInvalidas("La contraseña actual es incorrecta.")


def _verificar_recuperacion(propietario: Usuario, clave_recuperacion: str) -> None:
    hash_ = propietario.clave_recuperacion_hash
    normalizada = normalizar_clave_recuperacion(clave_recuperacion)
    if hash_ is None or not verificar_clave(hash_, normalizada):
        raise CredencialesInvalidas(_MENSAJE_RECUPERACION)


def _establecer_clave(session: Session, usuario: Usuario, clave: str) -> None:
    usuario.password_hash = hashear_clave(clave)
    usuario.updated_by = usuario.id
    session.flush()


def _rotar_recuperacion(session: Session, usuario: Usuario) -> str:
    nueva = generar_clave_recuperacion()
    usuario.clave_recuperacion_hash = hashear_clave_recuperacion(nueva)
    usuario.updated_by = usuario.id
    session.flush()
    return nueva
