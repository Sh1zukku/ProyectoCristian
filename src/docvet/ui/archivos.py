"""Archivos en el disco de esta PC: elegirlos, leerlos, abrirlos y guardarlos.

Los diálogos pasan por un ``Archivos``, como los modales por ``Avisos``: los tests
lo reemplazan por un doble que no bloquea ni abre programas.
"""

import logging
import stat
import sys
import tempfile
from pathlib import Path, PureWindowsPath
from typing import Protocol

from PySide6.QtCore import QStandardPaths, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QWidget

# Abrir un adjunto lo entrega al programa que tenga asociado Windows: un .exe o un
# .bat se ejecutaría. Solo se abren estas extensiones; el resto se descarga.
EXTENSIONES_ABRIBLES: frozenset[str] = frozenset(
    {
        *(".pdf", ".txt", ".csv", ".rtf", ".doc", ".docx", ".odt", ".xls", ".xlsx", ".ods"),
        *(".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic", ".dcm"),
        *(".mp4", ".avi", ".mov", ".mkv", ".wmv", ".webm", ".mp3", ".wav"),
    }
)
_TODOS = "Todos los archivos (*)"
_LARGO_NOMBRE = 80
_KB = 1024
_ZONA_INTERNET = "[ZoneTransfer]\r\nZoneId=3\r\n"

logger = logging.getLogger("docvet")


class Archivos(Protocol):
    def elegir_para_adjuntar(self, parent: QWidget | None) -> list[Path]:
        """Vacía si se canceló."""
        ...

    def elegir_destino(self, parent: QWidget | None, nombre: str) -> Path | None:
        """Dónde guardar ``nombre``, o ``None`` si se canceló."""
        ...

    def abrir(self, ruta: Path) -> bool:
        """Falso si no hay ningún programa asociado."""
        ...

    def abrir_enlace(self, url: str) -> bool:
        """Abre ``url`` en el programa que corresponda (el navegador, WhatsApp)."""
        ...


class ArchivosQt:
    """Implementación real, con los diálogos del sistema."""

    def elegir_para_adjuntar(self, parent: QWidget | None) -> list[Path]:
        rutas, _ = QFileDialog.getOpenFileNames(parent, "Agregar archivos", "", _TODOS)
        return [Path(ruta) for ruta in rutas]

    def elegir_destino(self, parent: QWidget | None, nombre: str) -> Path | None:
        descargas = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation
        )
        sugerido = str(Path(descargas) / nombre)
        ruta, _ = QFileDialog.getSaveFileName(parent, "Descargar archivo", sugerido, _TODOS)
        return Path(ruta) if ruta else None

    def abrir(self, ruta: Path) -> bool:
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta)))

    def abrir_enlace(self, url: str) -> bool:
        return QDesktopServices.openUrl(QUrl(url))


def leer_hasta(ruta: Path, max_bytes: int) -> bytes:
    """Lee un byte más que el máximo: alcanza para rechazar el archivo por su tamaño,
    sin cargar varios GB en memoria."""
    with ruta.open("rb") as archivo:
        return archivo.read(max_bytes + 1)


def se_puede_abrir(nombre: str) -> bool:
    """Cuenta solo la última extensión: ``informe.pdf.exe`` es un programa."""
    return PureWindowsPath(nombre).suffix.lower() in EXTENSIONES_ABRIBLES


def marcar_de_internet(ruta: Path) -> None:
    """Pone la marca con que Windows señala lo que llegó por internet o por correo.

    La base guarda solo el contenido, así que la original se pierde, y no se sabe si la
    tenía: se marca todo. Con ella, Office abre en vista protegida y Windows avisa antes
    de ejecutar un programa. Da ``OSError`` si el disco no la admite (un pendrive FAT32).
    """
    if sys.platform == "win32":
        Path(f"{ruta}:Zone.Identifier").write_bytes(_ZONA_INTERNET.encode("ascii"))


def guardar_descarga(destino: Path, contenido: bytes) -> None:
    destino.write_bytes(contenido)
    try:
        marcar_de_internet(destino)
    except OSError:
        # El archivo ya está completo: no se pierde la descarga por la marca.
        logger.warning("La descarga quedó sin la marca de internet", exc_info=True)


class Temporales:
    """Copias de los adjuntos que se abren. Se borran al salir de la app."""

    def __init__(self) -> None:
        self._carpeta: tempfile.TemporaryDirectory[str] | None = None

    def guardar(self, adjunto_id: int, nombre: str, contenido: bytes) -> Path:
        if self._carpeta is None:
            self._carpeta = tempfile.TemporaryDirectory(
                prefix="docvet-", ignore_cleanup_errors=True
            )
        # Una subcarpeta por vez: el mismo archivo puede seguir abierto en otro programa.
        subcarpeta = Path(tempfile.mkdtemp(dir=self._carpeta.name))
        original = PureWindowsPath(nombre)
        # Con el id adelante no queda un nombre reservado de Windows (``CON.pdf``), y
        # cortado no pasa el largo máximo de una ruta.
        ruta = subcarpeta / f"{adjunto_id}-{original.stem[:_LARGO_NOMBRE]}{original.suffix}"
        ruta.write_bytes(contenido)
        marcar_de_internet(ruta)  # si falla, no se abre: queda la opción de descargarlo
        # De solo lectura: lo que se guardara encima se perdería al salir, sin aviso.
        ruta.chmod(stat.S_IREAD)
        return ruta

    def limpiar(self) -> None:
        """Borra lo que no esté en uso."""
        if self._carpeta is not None:
            self._carpeta.cleanup()
            self._carpeta = None


def formatear_tamano(cantidad: int) -> str:
    if cantidad < _KB:
        return f"{cantidad} B"
    valor, unidad = cantidad / _KB, "KB"
    if valor >= _KB:
        valor, unidad = valor / _KB, "MB"
    return f"{valor:.1f}".removesuffix(".0").replace(".", ",") + f" {unidad}"
