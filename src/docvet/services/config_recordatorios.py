"""Configuración de los recordatorios: una sola para todas las PCs. Solo el propietario."""

import secrets

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from docvet.auth.permisos import exigir_propietario
from docvet.correo.cliente import validar_url
from docvet.errores import DatosInvalidos
from docvet.models.recordatorios import ConfigRecordatorios, EstadoRecordatorio, Recordatorio
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import DatosRecordatorios


def obtener_config(session: Session, actor: Usuario) -> ConfigRecordatorios:
    """La configuración. La primera vez la crea, inactiva y con una clave secreta."""
    _exigir(session, actor)
    return _leer(session)


def guardar_config(
    session: Session, actor: Usuario, datos: DatosRecordatorios
) -> ConfigRecordatorios:
    """Con otra dirección, o al desactivar, lo programado vuelve a quedar pendiente.

    Vaciar la cuenta anterior le toca a quien llama, antes de guardar.
    """
    actor = _exigir(session, actor)
    url = direccion_valida(datos)
    config = _leer(session, bloquear=True)
    if url != config.url or not datos.activo:
        dejar_pendientes(session)
    config.activo = datos.activo
    config.url = url
    config.nombre_veterinaria = datos.nombre_veterinaria
    config.telefono = datos.telefono
    config.hora_envio = datos.hora_envio
    config.updated_by = actor.id
    session.flush()
    return config


def direccion_valida(datos: DatosRecordatorios) -> str | None:
    """La dirección del script, o un error si está mal o si falta para activar."""
    if datos.url is not None:
        return validar_url(datos.url)
    if datos.activo:
        raise DatosInvalidos("Para activar los recordatorios, pegá la dirección del script.")
    return None


def dejar_pendientes(session: Session) -> None:
    """Lo programado vuelve a quedar por programar: la cuenta de Gmail ya no lo tiene."""
    session.execute(
        update(Recordatorio)
        .where(Recordatorio.estado == EstadoRecordatorio.PROGRAMADO)
        .values(estado=EstadoRecordatorio.PENDIENTE, huella=None)
    )


def regenerar_clave_secreta(session: Session, actor: Usuario) -> ConfigRecordatorios:
    """La clave vieja deja de servir: hay que copiar y publicar el script de nuevo."""
    actor = _exigir(session, actor)
    config = _leer(session, bloquear=True)
    config.clave_secreta = _clave_nueva()
    config.updated_by = actor.id
    session.flush()
    return config


def _exigir(session: Session, actor: Usuario) -> Usuario:
    vigente = actor_vigente(session, actor)
    exigir_propietario(vigente, "configurar los recordatorios")
    return vigente


def _leer(session: Session, *, bloquear: bool = False) -> ConfigRecordatorios:
    # Dos PCs pueden abrir la pantalla por primera vez a la vez.
    session.execute(
        insert(ConfigRecordatorios)
        .values(id=1, clave_secreta=_clave_nueva(), nombre_veterinaria="")
        .on_conflict_do_nothing()
    )
    return session.get_one(ConfigRecordatorios, 1, with_for_update=bloquear, populate_existing=True)


def _clave_nueva() -> str:
    return secrets.token_urlsafe(32)
