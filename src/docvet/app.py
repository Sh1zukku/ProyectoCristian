"""Arranque de la app de escritorio (``python -m docvet``).

1. Carga la configuración y verifica que la base responda y tenga las tablas.
2. Si no hay usuarios, abre el asistente de primer arranque; si no, el login.
3. Hay una sola ventana, con una pestaña por usuario que entra. Al cerrarse la
   última sesión, vuelve el login.
"""

import logging
import os
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import TracebackType

import psycopg
from dotenv import load_dotenv
from PySide6.QtCore import QLibraryInfo, QLocale, QStandardPaths, QTranslator
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QWidget
from sqlalchemy import Connection, Engine, inspect
from sqlalchemy.exc import OperationalError

from docvet.config import ENV_CONFIG_PATH, ConfigError, Settings, load_settings
from docvet.db.sesion import crear_engine, crear_fabrica_de_sesiones
from docvet.errores import ErrorDeArranque
from docvet.models.usuario import Usuario
from docvet.respaldo.arranque import preparar_base
from docvet.respaldo.herramientas import buscar_herramientas
from docvet.services.autenticacion import hay_usuarios
from docvet.ubicaciones import carpeta_configuracion, carpeta_respaldos_locales, empaquetado
from docvet.ui.archivos import Archivos, ArchivosQt
from docvet.ui.avisos import Avisos, AvisosQt
from docvet.ui.contexto import ContextoApp
from docvet.ui.errores import MENSAJE_INESPERADO
from docvet.ui.login import LoginDialogo
from docvet.ui.primer_arranque import PrimerArranqueDialogo
from docvet.ui.respaldador import Respaldador
from docvet.ui.segundo_plano import EjecutorHilo
from docvet.ui.sincronizador import Sincronizador
from docvet.ui.ventana_principal import VentanaPrincipal


def mensaje_sin_conexion(carpeta: Path) -> str:
    return (
        "No se pudo conectar a la base de datos. Revisá DOCVET_DATABASE_URL en el archivo "
        f"{carpeta / '.env'} (o [database] url en {carpeta / 'config.toml'}) "
        "y que PostgreSQL esté funcionando."
    )


MENSAJE_SIN_TABLAS = (
    "La base de datos no tiene todas las tablas de DocVet. Ejecutá: uv run alembic upgrade head"
)


def cargar_entorno(carpeta: Path) -> None:
    """Lee el ``.env`` de la carpeta (como las migraciones), sin pisar lo ya definido."""
    load_dotenv(carpeta / ".env", override=False)


def verificar_base(conectable: Engine | Connection, carpeta: Path) -> None:
    try:
        if isinstance(conectable, Engine):
            with conectable.connect() as conexion:
                _verificar_tablas(conexion)
        else:
            _verificar_tablas(conectable)
    except OperationalError as error:
        raise ErrorDeArranque(mensaje_sin_conexion(carpeta)) from error


def _verificar_tablas(conexion: Connection) -> None:
    # La segunda es la más nueva: sin ella, falta aplicar las últimas migraciones.
    if not all(inspect(conexion).has_table(tabla) for tabla in ("usuario", "config_respaldo")):
        raise ErrorDeArranque(MENSAJE_SIN_TABLAS)


def preparar_contexto(
    settings: Settings, avisos: Avisos, archivos: Archivos, carpeta: Path
) -> ContextoApp:
    engine = crear_engine(settings.database_url)
    verificar_base(engine, carpeta)
    return ContextoApp(
        settings=settings,
        fabrica=crear_fabrica_de_sesiones(engine),
        avisos=avisos,
        archivos=archivos,
        ejecutor=EjecutorHilo(),
    )


def abrir_contexto(
    settings: Settings,
    avisos: Avisos,
    archivos: Archivos,
    carpeta: Path,
    *,
    empaquetado: bool,
) -> ContextoApp:
    """Solo el ejecutable prepara la base; en desarrollo se usa Alembic a mano."""
    if empaquetado:
        try:
            preparar_base(
                settings.database_url,
                lambda: buscar_herramientas(settings.pg_bin),
                carpeta_respaldos_locales(),
                avisar=lambda texto: avisos.informar(None, texto),
                ahora=datetime.now().astimezone(),
            )
        except (OperationalError, psycopg.OperationalError) as error:
            raise ErrorDeArranque(mensaje_sin_conexion(carpeta)) from error
    return preparar_contexto(settings, avisos, archivos, carpeta)


def instalar_traduccion(app: QApplication) -> bool:
    """Los textos propios de Qt («Sí», «Cancelar», los menús de edición…) en castellano."""
    traductor = QTranslator(app)
    carpeta = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if not traductor.load(QLocale("es_AR"), "qtbase", "_", carpeta):
        traductor.deleteLater()
        return False
    return app.installTranslator(traductor)


def hay_que_hacer_primer_arranque(contexto: ContextoApp) -> bool:
    with contexto.transaccion() as session:
        return not hay_usuarios(session)


def _configurar_log() -> None:
    carpeta = Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )
    carpeta.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=carpeta / "docvet.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        encoding="utf-8",
    )


def crear_excepthook(
    avisos: Avisos,
) -> Callable[[type[BaseException], BaseException, TracebackType | None], None]:
    """Para los errores que nadie atrapó (por ejemplo, dentro de un slot de Qt):
    van al log y se muestra el mensaje genérico. Sin esto solo irían a la consola."""
    mostrando = False

    def gancho(
        tipo: type[BaseException], valor: BaseException, traza: TracebackType | None
    ) -> None:
        nonlocal mostrando
        if issubclass(tipo, KeyboardInterrupt):
            sys.__excepthook__(tipo, valor, traza)
            return
        logging.getLogger("docvet").error("Error no capturado", exc_info=(tipo, valor, traza))
        if mostrando:  # el error se repite con el aviso abierto: no encadenar cuadros
            return
        mostrando = True
        try:
            avisos.error(None, MENSAJE_INESPERADO)
        finally:
            mostrando = False

    return gancho


def main(argv: list[str] | None = None) -> int:
    app = QApplication.instance() or QApplication(sys.argv if argv is None else argv)
    assert isinstance(app, QApplication)
    app.setApplicationName("DocVet")
    app.setStyle("Fusion")
    # Sin sesiones se oculta la ventana y vuelve el login: la app sale de forma explícita.
    app.setQuitOnLastWindowClosed(False)
    _configurar_log()
    if not instalar_traduccion(app):
        logging.getLogger("docvet").warning("No se encontró la traducción de Qt al castellano")
    carpeta = carpeta_configuracion()
    cargar_entorno(carpeta)
    avisos = AvisosQt()
    sys.excepthook = crear_excepthook(avisos)

    try:
        ruta_config = None if ENV_CONFIG_PATH in os.environ else carpeta / "config.toml"
        contexto = abrir_contexto(
            load_settings(ruta_config), avisos, ArchivosQt(), carpeta, empaquetado=empaquetado()
        )
    except (ConfigError, ErrorDeArranque) as error:
        QMessageBox.critical(None, "DocVet", str(error))
        return 1

    def pedir_login(parent: QWidget | None) -> Usuario | None:
        dialogo = LoginDialogo(contexto, parent)
        return dialogo.usuario if dialogo.exec() == QDialog.DialogCode.Accepted else None

    def al_quedar_vacio() -> None:
        usuario = pedir_login(None)
        if usuario is None:
            app.quit()
        else:
            ventana.abrir(usuario)

    ventana = VentanaPrincipal(contexto, pedir_login=pedir_login, al_quedar_vacio=al_quedar_vacio)
    sincronizador = Sincronizador(contexto)
    ventana.conectar(sincronizador)
    respaldador = Respaldador(contexto)
    ventana.conectar_respaldador(respaldador)

    usuario: Usuario | None = None
    if hay_que_hacer_primer_arranque(contexto):
        dialogo = PrimerArranqueDialogo(contexto)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            usuario = dialogo.usuario
        elif hay_que_hacer_primer_arranque(contexto):
            return 0  # se canceló el asistente
    if usuario is None:
        usuario = pedir_login(None)
    if usuario is None:
        return 0
    ventana.abrir(usuario)
    sincronizador.iniciar()
    respaldador.iniciar()
    try:
        return app.exec()
    finally:
        respaldador.cerrar()
        sincronizador.cerrar()  # si se salió desde el login, sin cerrar la ventana
        contexto.temporales.limpiar()
