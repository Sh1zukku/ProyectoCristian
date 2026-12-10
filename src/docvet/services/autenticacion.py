"""Primer arranque y login."""

from typing import NamedTuple

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.auth.hashing import (
    hashear_clave,
    necesita_rehash,
    verificar_clave,
    verificar_contra_señuelo,
)
from docvet.auth.recuperacion import generar_clave_recuperacion, normalizar_clave_recuperacion
from docvet.db.restricciones import restriccion_violada
from docvet.errores import CredencialesInvalidas, PrimerArranqueYaRealizado
from docvet.models.usuario import UQ_UNICO_PROPIETARIO, Usuario
from docvet.services.esquemas import NuevoUsuario, normalizar_username

_MENSAJE_CREDENCIALES = "Usuario o contraseña incorrectos."


class PropietarioCreado(NamedTuple):
    propietario: Usuario
    # Se muestra una sola vez para anotarla en papel: no se puede volver a leer.
    clave_recuperacion: str


def hay_usuarios(session: Session) -> bool:
    return bool(session.scalar(select(exists(select(Usuario.id)))))


def crear_propietario_inicial(session: Session, datos: NuevoUsuario) -> PropietarioCreado:
    if hay_usuarios(session):
        raise PrimerArranqueYaRealizado("El propietario ya fue creado.")
    clave_recuperacion = generar_clave_recuperacion()
    propietario = Usuario(
        username=datos.username,
        nombre=datos.nombre,
        password_hash=hashear_clave(datos.clave.get_secret_value()),
        clave_recuperacion_hash=hashear_clave_recuperacion(clave_recuperacion),
        es_propietario=True,
        es_veterinario=True,
        activo=True,
    )
    session.flush()
    try:
        # Savepoint: si otra PC creó el propietario al mismo tiempo, la
        # restricción de la BD lo detecta y la sesión sigue usable.
        with session.begin_nested():
            session.add(propietario)
    except IntegrityError as error:
        if restriccion_violada(error) == UQ_UNICO_PROPIETARIO:
            raise PrimerArranqueYaRealizado("El propietario ya fue creado.") from error
        raise
    return PropietarioCreado(propietario, clave_recuperacion)


def autenticar(session: Session, username: str, clave: str) -> Usuario:
    usuario = session.scalars(
        select(Usuario).where(Usuario.username == normalizar_username(username))
    ).one_or_none()

    if usuario is None:
        verificar_contra_señuelo(clave)
        raise CredencialesInvalidas(_MENSAJE_CREDENCIALES)
    if not verificar_clave(usuario.password_hash, clave) or not usuario.activo:
        raise CredencialesInvalidas(_MENSAJE_CREDENCIALES)

    if necesita_rehash(usuario.password_hash):
        usuario.password_hash = hashear_clave(clave)
        session.flush()
    return usuario


def hashear_clave_recuperacion(clave_recuperacion: str) -> str:
    return hashear_clave(normalizar_clave_recuperacion(clave_recuperacion))
