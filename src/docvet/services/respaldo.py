"""Copia de seguridad en Drive: cuándo corresponde, hacerla y anotar cómo salió.

La copia sale sin los archivos de análisis y viaja por el script de Apps Script de
los recordatorios, así que usa la misma dirección y la misma clave, aunque los
recordatorios estén desactivados.
"""

import logging
import shutil
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from docvet.auth.permisos import exigir_propietario
from docvet.correo.cliente import ScriptRemoto
from docvet.errores import DocVetError
from docvet.models.recordatorios import ConfigRecordatorios
from docvet.models.respaldo import ConfigRespaldo
from docvet.models.usuario import Usuario
from docvet.respaldo.archivo import TipoCopia, generar_copia, nombre_copia
from docvet.respaldo.herramientas import HerramientasPg
from docvet.services.actor import actor_vigente
from docvet.ui.errores import mensaje_de_error

INTERVALO = timedelta(hours=24)
AVISAR_DESPUES_DE = timedelta(days=3)
_PREFIJO_TEMPORAL = "docvet-respaldo-"
_ABANDONADA_DESPUES_DE = 3600  # segundos

logger = logging.getLogger("docvet")


@dataclass(frozen=True)
class Destino:
    url: str
    clave_secreta: str


class ResultadoRespaldo(StrEnum):
    HECHA = "hecha"
    NO_CORRESPONDE = "no_corresponde"
    FALLIDA = "fallida"


def obtener_config_respaldo(session: Session, actor: Usuario) -> ConfigRespaldo:
    """La configuración. La primera vez la crea, activa."""
    _exigir(session, actor)
    return _leer(session)


def activar_respaldo(session: Session, actor: Usuario, activo: bool) -> ConfigRespaldo:
    actor = _exigir(session, actor)
    config = _leer(session, bloquear=True)
    config.activo = activo
    config.updated_by = actor.id
    session.flush()
    return config


def destino_del_respaldo(session: Session) -> Destino | None:
    """Adónde subir la copia, o ``None`` si no hay dirección o la copia está desactivada."""
    if not _leer(session).activo:
        return None
    recordatorios = session.get(ConfigRecordatorios, 1, populate_existing=True)
    if recordatorios is None or not recordatorios.url:
        return None
    return Destino(recordatorios.url, recordatorios.clave_secreta)


def corresponde_copiar(session: Session, ahora: datetime) -> bool:
    if destino_del_respaldo(session) is None:
        return False
    ultima = _leer(session).ultima_copia
    return ultima is None or ahora - ultima >= INTERVALO


def hay_que_avisar_respaldo(session: Session, ahora: datetime) -> bool:
    """Hace más de 3 días que no hay una copia exitosa (o que se instaló, si nunca hubo)."""
    if destino_del_respaldo(session) is None:
        return False
    config = _leer(session)
    return ahora - (config.ultima_copia or config.created_at) > AVISAR_DESPUES_DE


def barrer_copias_abandonadas(raiz: Path | None = None) -> None:
    """Borra las carpetas de copia que quedaron de un cierre en medio de una copia.

    Al cerrar DocVet el hilo de la copia muere sin limpiar; la copia no está cifrada.
    """
    raiz = raiz or Path(tempfile.gettempdir())
    limite = time.time() - _ABANDONADA_DESPUES_DE
    try:
        candidatas = list(raiz.glob(f"{_PREFIJO_TEMPORAL}*"))
    except OSError:
        return
    for carpeta in candidatas:
        try:
            if carpeta.is_dir() and carpeta.stat().st_mtime < limite:
                shutil.rmtree(carpeta, ignore_errors=True)
        except OSError:
            continue


def respaldar_en_drive(
    fabrica: Callable[[], Session],
    crear_script: Callable[[str, str], ScriptRemoto],
    buscar: Callable[[], HerramientasPg],
    database_url: str,
    ahora: datetime,
    *,
    forzar: bool = False,
    generar: Callable[[str, Path], str] | None = None,
) -> ResultadoRespaldo:
    """Genera la copia, la sube y anota cómo salió.

    ``generar`` escribe la copia en la ruta que recibe y devuelve su revisión; por
    defecto usa ``pg_dump`` (``buscar`` solo se llama ahí).
    """
    if generar is None:
        generar = _generador_real(buscar)
    with _transaccion(fabrica) as session:
        destino = destino_del_respaldo(session)
        if destino is None or not (forzar or corresponde_copiar(session, ahora)):
            return ResultadoRespaldo.NO_CORRESPONDE

    barrer_copias_abandonadas()
    try:
        # La copia se borra al salir; si se cierra DocVet, la barre la próxima vez.
        with tempfile.TemporaryDirectory(prefix=_PREFIJO_TEMPORAL) as carpeta:
            ruta = Path(carpeta) / "copia.zip"
            revision = generar(database_url, ruta)
            nombre = nombre_copia("docvet", ahora, revision)
            version = crear_script(destino.url, destino.clave_secreta).respaldar(
                nombre, ruta.read_bytes()
            )
    except DocVetError as error:
        mensaje = mensaje_de_error(error)
        logger.warning("No se pudo guardar la copia en Drive: %s", mensaje)
        _anotar_error(fabrica, ahora, mensaje)
        return ResultadoRespaldo.FALLIDA
    except Exception as error:
        _anotar_error(fabrica, ahora, mensaje_de_error(error))
        raise

    with _transaccion(fabrica) as session:
        config = _leer(session, bloquear=True)
        config.ultima_copia = config.ultimo_intento = ahora
        config.ultimo_error = None
        config.ultimo_archivo = nombre
        recordatorios = session.get(ConfigRecordatorios, 1, populate_existing=True)
        if recordatorios is not None:
            recordatorios.version_script = version
    return ResultadoRespaldo.HECHA


def _generador_real(buscar: Callable[[], HerramientasPg]) -> Callable[[str, Path], str]:
    def generar(database_url: str, destino: Path) -> str:
        manifiesto = generar_copia(database_url, buscar(), destino, TipoCopia.SIN_ADJUNTOS)
        return manifiesto.revision

    return generar


def _anotar_error(fabrica: Callable[[], Session], ahora: datetime, mensaje: str) -> None:
    with _transaccion(fabrica) as session:
        config = _leer(session, bloquear=True)
        config.ultimo_intento = ahora
        config.ultimo_error = mensaje


@contextmanager
def _transaccion(fabrica: Callable[[], Session]) -> Iterator[Session]:
    with fabrica() as session, session.begin():
        yield session


def _exigir(session: Session, actor: Usuario) -> Usuario:
    vigente = actor_vigente(session, actor)
    exigir_propietario(vigente, "configurar la copia de seguridad")
    return vigente


def _leer(session: Session, *, bloquear: bool = False) -> ConfigRespaldo:
    # Dos PCs pueden necesitarla por primera vez a la vez.
    session.execute(insert(ConfigRespaldo).values(id=1).on_conflict_do_nothing())
    return session.get_one(ConfigRespaldo, 1, with_for_update=bloquear, populate_existing=True)
