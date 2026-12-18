"""Prepara la base al abrir el ejecutable: la crea, o la actualiza con copia previa."""

import contextlib
import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import psycopg
from sqlalchemy import create_engine

from docvet.db.migraciones import (
    EstadoBase,
    actualizar_a_head,
    estado_de_la_base,
    revision_actual,
)
from docvet.errores import ErrorDeArranque, ErrorDeRespaldo
from docvet.respaldo.archivo import (
    TipoCopia,
    conservar_ultimas,
    generar_copia,
    nombre_copia,
    ruta_libre,
    url_libpq,
)
from docvet.respaldo.herramientas import HerramientasPg

MENSAJE_ACTUALIZAR = (
    "DocVet se actualizó y tiene que actualizar la base de datos. "
    "Antes se hace una copia de seguridad."
)
MENSAJE_PROGRAMA_VIEJO = (
    "Este programa es más viejo que la base de datos. Instalá la versión actual de DocVet."
)
_PREFIJO = "antes-de-actualizar"
_COPIAS_A_CONSERVAR = 5
# Distinta de la de la sincronización (services/sincronizacion.py).
_BLOQUEO_MIGRACION = 7_041_217

_log = logging.getLogger(__name__)


def preparar_base(
    database_url: str,
    buscar: Callable[[], HerramientasPg],
    carpeta_respaldos: Path,
    *,
    avisar: Callable[[str], None],
    ahora: datetime,
) -> EstadoBase:
    """Deja la base al día y devuelve el estado en que la encontró.

    Con un bloqueo de PostgreSQL en una conexión aparte: si dos instancias abren a la vez,
    la segunda espera y encuentra la base ya actualizada.
    """
    with psycopg.connect(url_libpq(database_url), autocommit=True) as bloqueo:
        bloqueo.execute("SELECT pg_advisory_lock(%s)", (_BLOQUEO_MIGRACION,))
        try:
            return _preparar(database_url, buscar, carpeta_respaldos, avisar, ahora)
        finally:
            # Si la conexión se cayó, cerrarla libera el bloqueo igual.
            with contextlib.suppress(psycopg.Error):
                bloqueo.execute("SELECT pg_advisory_unlock(%s)", (_BLOQUEO_MIGRACION,))


def _estado_y_revision(database_url: str) -> tuple[EstadoBase, str | None]:
    engine = create_engine(database_url)
    try:
        with engine.connect() as conexion:
            return estado_de_la_base(conexion), revision_actual(conexion)
    finally:
        engine.dispose()


def _preparar(
    database_url: str,
    buscar: Callable[[], HerramientasPg],
    carpeta_respaldos: Path,
    avisar: Callable[[str], None],
    ahora: datetime,
) -> EstadoBase:
    estado, revision = _estado_y_revision(database_url)
    if estado is EstadoBase.NUEVA:
        raise ErrorDeArranque(MENSAJE_PROGRAMA_VIEJO)
    if estado is EstadoBase.VACIA:
        try:
            actualizar_a_head(database_url)
        except Exception as error:
            _log.exception("Falló la creación de las tablas")
            raise ErrorDeArranque(
                f"No se pudieron crear las tablas de la base de datos: {error}"
            ) from error
    elif estado is EstadoBase.VIEJA:
        assert revision is not None
        avisar(MENSAJE_ACTUALIZAR)
        copia = ruta_libre(carpeta_respaldos / nombre_copia(_PREFIJO, ahora, revision))
        try:
            generar_copia(database_url, buscar(), copia, TipoCopia.COMPLETA)
        except (ErrorDeRespaldo, OSError, psycopg.Error) as error:
            raise ErrorDeArranque(
                f"No se pudo hacer la copia antes de actualizar: {error}. La base no se modificó."
            ) from error
        try:
            conservar_ultimas(carpeta_respaldos, f"{_PREFIJO}-", _COPIAS_A_CONSERVAR)
        except OSError as error:  # rotar es secundario: no impide abrir
            _log.warning("No se pudieron borrar las copias viejas: %s", error)
        try:
            actualizar_a_head(database_url)
        except Exception as error:
            _log.exception("Falló la actualización de la base")
            raise ErrorDeArranque(
                f"No se pudo actualizar la base de datos. La copia previa está en {copia}."
            ) from error
    return estado
