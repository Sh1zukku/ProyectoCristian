"""Órdenes de administración (``DocVetAdmin.exe``): verificar la instalación y restaurar.

``DocVet.exe`` se arma sin consola y no podría mostrar su salida; por eso estas
órdenes van en un segundo ejecutable con consola.
"""

import argparse
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg
from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from docvet.app import cargar_entorno
from docvet.config import ENV_CONFIG_PATH, ConfigError, Settings, load_settings
from docvet.correo.cliente import version_incluida
from docvet.db.migraciones import estado_de_la_base, revision_del_programa
from docvet.db.sesion import crear_engine
from docvet.errores import DocVetError
from docvet.respaldo.herramientas import buscar_herramientas
from docvet.respaldo.restaurar import restaurar
from docvet.ubicaciones import carpeta_configuracion, carpeta_respaldos_locales
from docvet.ui.archivos import Temporales

_MENSAJE_SIN_CONEXION = (
    "No se pudo conectar a la base de datos. Revisá DOCVET_DATABASE_URL en el archivo .env "
    "(o [database] url en config.toml) y que PostgreSQL esté funcionando."
)


@dataclass(frozen=True)
class Chequeo:
    nombre: str
    ok: bool
    detalle: str


def _chequear(nombre: str, comprobar: Callable[[], str]) -> Chequeo:
    try:
        return Chequeo(nombre, True, comprobar())
    except Exception as error:  # cada chequeo informa su falla y no frena a los demás
        return Chequeo(nombre, False, str(error) or type(error).__name__)


def _base_de_datos(settings: Settings) -> str:
    engine = crear_engine(settings.database_url)
    try:
        with engine.connect() as conexion:
            return f"conecta, estado: {estado_de_la_base(conexion).value}"
    finally:
        engine.dispose()


def _traduccion() -> str:
    _app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    traductor = QTranslator()
    carpeta = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if not traductor.load(QLocale("es_AR"), "qtbase", "_", carpeta):
        raise RuntimeError(f"no se encontró qtbase_es en {carpeta}")
    return "qtbase en castellano"


def _temporales() -> str:
    temporales = Temporales()
    try:
        ruta = temporales.guardar(0, "verificacion.txt", b"ok")
        if not ruta.is_file():
            raise RuntimeError("no se pudo crear el archivo temporal")
        return f"se pueden crear en {ruta.parent.parent.parent}"
    finally:
        temporales.limpiar()


def _carpeta_de_copias(carpeta: Path) -> str:
    carpeta.mkdir(parents=True, exist_ok=True)
    prueba = carpeta / ".verificacion"
    prueba.write_bytes(b"ok")
    prueba.unlink()
    return str(carpeta)


def verificar_instalacion(settings: Settings, carpeta_respaldos: Path) -> list[Chequeo]:
    return [
        Chequeo("Configuración", True, "cargada"),
        _chequear("Base de datos", lambda: _base_de_datos(settings)),
        _chequear("Migraciones", lambda: f"última revisión: {revision_del_programa()}"),
        _chequear("Script de Gmail", lambda: f"versión {version_incluida()}"),
        _chequear("Traducción de Qt", _traduccion),
        _chequear("Archivos temporales", _temporales),
        _chequear("Carpeta de copias", lambda: _carpeta_de_copias(carpeta_respaldos)),
        _chequear(
            "Herramientas de PostgreSQL",
            lambda: buscar_herramientas(settings.pg_bin).version(),
        ),
    ]


def _imprimir(chequeo: Chequeo) -> None:
    print(f"{'✔' if chequeo.ok else '✘'} {chequeo.nombre}: {chequeo.detalle}")


def _cargar_settings(carpeta: Path) -> Settings:
    ruta = None if ENV_CONFIG_PATH in os.environ else carpeta / "config.toml"
    return load_settings(ruta)


def _verificar(carpeta: Path) -> int:
    try:
        settings = _cargar_settings(carpeta)
    except ConfigError as error:
        _imprimir(Chequeo("Configuración", False, str(error)))
        return 1
    chequeos = verificar_instalacion(settings, carpeta_respaldos_locales())
    for chequeo in chequeos:
        _imprimir(chequeo)
    return 0 if all(c.ok for c in chequeos) else 1


def _restaurar(carpeta: Path, archivo: Path, reemplazar: bool) -> int:
    settings = _cargar_settings(carpeta)
    manifiesto = restaurar(
        settings.database_url,
        buscar_herramientas(settings.pg_bin),
        archivo,
        reemplazar=reemplazar,
        carpeta_respaldos=carpeta_respaldos_locales(),
        ahora=datetime.now().astimezone(),
    )
    print(
        f"Copia restaurada: tipo {manifiesto.tipo.value}, "
        f"hecha el {manifiesto.creada:%d/%m/%Y %H:%M}, "
        f"versión de DocVet {manifiesto.version_docvet}, {manifiesto.adjuntos} adjuntos."
    )
    print("Listo. Abrí DocVet y probá la conexión de los recordatorios.")
    return 0


def main(argv: list[str] | None = None) -> int:
    reconfigurar = getattr(sys.stdout, "reconfigure", None)
    if reconfigurar is not None:  # la consola de Windows puede no ser UTF-8
        reconfigurar(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="DocVetAdmin")
    subcomandos = parser.add_subparsers(dest="orden", required=True)
    subcomandos.add_parser("verificar", help="comprueba que la instalación funcione")
    restaurando = subcomandos.add_parser("restaurar", help="restaura una copia de seguridad")
    restaurando.add_argument("archivo", type=Path)
    restaurando.add_argument(
        "--reemplazar", action="store_true", help="pisa los datos que ya haya en la base"
    )
    args = parser.parse_args(argv)

    carpeta = carpeta_configuracion()
    cargar_entorno(carpeta)
    try:
        if args.orden == "verificar":
            return _verificar(carpeta)
        return _restaurar(carpeta, args.archivo, args.reemplazar)
    except (OperationalError, psycopg.OperationalError):
        print(_MENSAJE_SIN_CONEXION)
    except (DocVetError, ConfigError, SQLAlchemyError, psycopg.Error, OSError) as error:
        print(f"No se pudo restaurar: {error}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
