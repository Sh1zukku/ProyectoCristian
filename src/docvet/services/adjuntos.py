"""Archivos adjuntos de los estudios: agregar, leer, anular y eliminar.

- Agregar requiere ``estudios.editar``; anular, ``registros.anular``; leer, solo
  estar activo. Eliminar es exclusivo del propietario.
- Se puede agregar un archivo en cualquier momento a un estudio no anulado de un
  paciente activo (un animal fallecido sigue activo). Agregar, anular o eliminar
  un archivo no cambia la versión del estudio: no pisa su texto.
- El contenido se carga solo al leerlo, y se verifica contra su SHA-256.
- Un archivo equivocado se anula. Después, el propietario puede eliminarlo: se
  vacía el contenido y se conservan el nombre, el tipo, el tamaño y el hash como
  constancia.
"""

import hashlib
import mimetypes
from datetime import UTC, datetime
from pathlib import PureWindowsPath

from sqlalchemy import select
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.errores import (
    AdjuntoCorrupto,
    DatosInvalidos,
    NoEncontrado,
    OperacionNoPermitida,
    PermisoDenegado,
)
from docvet.models.estudios import Estudio, EstudioAdjunto
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.estudios import exigir_mismo_paciente, obtener_estudio_bloqueado
from docvet.services.registros_medicos import marcar_anulado, paciente_para_cargar

_MB = 1024 * 1024
_LARGO_NOMBRE = 255
_MIME_GENERICO = "application/octet-stream"
_CARACTERES_PROHIBIDOS = set('<>:"|?*')


def agregar_adjunto(
    session: Session,
    actor: Usuario,
    estudio_id: int,
    nombre_archivo: str,
    contenido: bytes,
    *,
    max_bytes: int,
    mime_type: str | None = None,
) -> EstudioAdjunto:
    """Adjunta un archivo al estudio.

    ``max_bytes`` lo pasa quien llama, desde ``Settings.max_adjunto_bytes``.
    Si no se indica ``mime_type``, se deduce de la extensión del nombre.
    """
    actor = actor_vigente(session, actor)
    exigir_permiso(actor, Permiso.ESTUDIOS_EDITAR)
    nombre = _nombre_limpio(nombre_archivo)
    if not contenido:
        raise DatosInvalidos("El archivo está vacío.")
    if len(contenido) > max_bytes:
        raise DatosInvalidos(f"El archivo supera el máximo de {max_bytes / _MB:g} MB.")

    estudio = session.get(Estudio, estudio_id)
    if estudio is None:
        raise NoEncontrado(f"No existe el estudio {estudio_id}.")
    # Mismo orden de bloqueo que al editar el estudio (paciente, después estudio).
    paciente = paciente_para_cargar(session, estudio.paciente_id)
    estudio = obtener_estudio_bloqueado(session, estudio_id)
    exigir_mismo_paciente(estudio, paciente.id)
    if estudio.anulado:
        raise OperacionNoPermitida("El estudio está anulado.")

    sha256 = hashlib.sha256(contenido).hexdigest()
    repetido = session.scalar(
        select(EstudioAdjunto.id).where(
            EstudioAdjunto.estudio_id == estudio.id,
            EstudioAdjunto.sha256 == sha256,
            EstudioAdjunto.anulado.is_(False),
        )
    )
    if repetido is not None:
        raise DatosInvalidos("Ese archivo ya está adjunto a este estudio.")

    adjunto = EstudioAdjunto(
        estudio=estudio,
        nombre_archivo=nombre,
        mime_type=mime_type or mimetypes.guess_type(nombre)[0] or _MIME_GENERICO,
        tamano_bytes=len(contenido),
        sha256=sha256,
        contenido=contenido,
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(adjunto)
    session.flush()
    # Que el binario no quede en memoria en la sesión: se carga solo al leerlo.
    session.expire(adjunto, ["contenido"])
    return adjunto


def leer_contenido_adjunto(session: Session, actor: Usuario, adjunto_id: int) -> bytes:
    """Contenido del archivo, verificado contra su hash. Los anulados también se leen."""
    exigir_lectura(actor_vigente(session, actor))
    # Todo de la base en una sola lectura: la copia en la sesión puede estar vieja
    # (otra PC pudo eliminar el archivo).
    fila = session.execute(
        select(EstudioAdjunto.eliminado, EstudioAdjunto.sha256, EstudioAdjunto.contenido).where(
            EstudioAdjunto.id == adjunto_id
        )
    ).one_or_none()
    if fila is None:
        raise NoEncontrado(f"No existe el archivo {adjunto_id}.")
    eliminado, sha256, contenido = fila
    if eliminado:
        raise OperacionNoPermitida("El archivo fue eliminado.")
    if contenido is None or hashlib.sha256(contenido).hexdigest() != sha256:
        raise AdjuntoCorrupto(
            "El archivo está dañado: su contenido no coincide con el que se guardó."
        )
    return contenido


def anular_adjunto(
    session: Session, actor: Usuario, adjunto_id: int, motivo: str
) -> EstudioAdjunto:
    """Oculta el archivo con un motivo. Se permite aunque el paciente esté dado de baja."""
    actor = actor_vigente(session, actor)
    exigir_permiso(actor, Permiso.REGISTROS_ANULAR)
    adjunto = _obtener_bloqueado(session, adjunto_id)
    if adjunto.anulado:
        raise OperacionNoPermitida("El archivo ya está anulado.")
    if adjunto.estudio.anulado:
        raise OperacionNoPermitida("El estudio está anulado: sus archivos ya están ocultos.")
    marcar_anulado(adjunto, actor, motivo)
    session.flush()
    return adjunto


def eliminar_adjunto(
    session: Session, actor: Usuario, adjunto_id: int, motivo: str
) -> EstudioAdjunto:
    """Borra el contenido de un archivo anulado (o de un estudio anulado).

    Solo el propietario. Quedan el nombre, el tipo, el tamaño y el hash, y quién,
    cuándo y por qué lo eliminó.

    PostgreSQL no borra los bytes del disco al instante: quedan hasta el próximo
    ``VACUUM`` y en las copias de seguridad que ya existan.
    """
    actor = actor_vigente(session, actor)
    if not (actor.activo and actor.es_propietario):
        raise PermisoDenegado("Solo el propietario puede eliminar archivos.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatosInvalidos("Indicá el motivo de la eliminación.")
    adjunto = _obtener_bloqueado(session, adjunto_id)
    if adjunto.eliminado:
        raise OperacionNoPermitida("El archivo ya fue eliminado.")
    if not adjunto.anulado:
        if not adjunto.estudio.anulado:
            raise OperacionNoPermitida("Anulá el archivo antes de eliminarlo.")
        # Su estudio está anulado: se anula en el mismo paso (lo exige la base).
        marcar_anulado(adjunto, actor, motivo)
    adjunto.contenido = None
    adjunto.eliminado = True
    adjunto.motivo_eliminacion = motivo
    adjunto.eliminado_at = datetime.now(UTC)
    adjunto.eliminado_by = actor.id
    adjunto.updated_by = actor.id
    session.flush()
    return adjunto


def _nombre_limpio(nombre_archivo: str) -> str:
    """El nombre sin carpetas (``PureWindowsPath`` entiende ``\\`` y ``/``)."""
    nombre = PureWindowsPath((nombre_archivo or "").strip()).name.strip()
    if not nombre:
        raise DatosInvalidos("Indicá el nombre del archivo.")
    # La fase 7 extrae el archivo a una carpeta temporal con este nombre.
    if nombre in (".", "..") or any(c in _CARACTERES_PROHIBIDOS or ord(c) < 32 for c in nombre):
        raise DatosInvalidos("El nombre del archivo no es válido.")
    if len(nombre) > _LARGO_NOMBRE:
        raise DatosInvalidos(f"El nombre del archivo tiene como máximo {_LARGO_NOMBRE} caracteres.")
    return nombre


def _obtener_bloqueado(session: Session, adjunto_id: int) -> EstudioAdjunto:
    """El adjunto leído de nuevo de la base y bloqueado hasta el fin de la transacción."""
    adjunto = session.get(EstudioAdjunto, adjunto_id, with_for_update=True, populate_existing=True)
    if adjunto is None:
        raise NoEncontrado(f"No existe el archivo {adjunto_id}.")
    return adjunto
