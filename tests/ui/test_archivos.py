"""Archivos en disco: qué se puede abrir, lectura con tope y carpeta temporal."""

import sys
from pathlib import Path

import pytest

from docvet.ui import archivos
from docvet.ui.archivos import (
    Temporales,
    formatear_tamano,
    guardar_descarga,
    leer_hasta,
    se_puede_abrir,
)
from tests.ui.soporte import zona

solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="La marca es de Windows")


@pytest.fixture
def disco_sin_marcas(monkeypatch: pytest.MonkeyPatch) -> None:
    """Como un pendrive FAT32, que no admite la marca de internet."""

    def fallar(ruta: Path) -> None:
        raise OSError("el disco no admite la marca")

    monkeypatch.setattr(archivos, "marcar_de_internet", fallar)


@pytest.mark.parametrize(
    ("nombre", "se_abre"),
    [
        ("placa.JPG", True),
        ("informe.pdf", True),
        ("informe.pdf.exe", False),
        ("x.bat", False),
        ("x.html", False),
        ("sin_extension", False),
        ("informe.exe.", False),
        (".pdf", False),
    ],
)
def test_se_puede_abrir(nombre: str, se_abre: bool):
    assert se_puede_abrir(nombre) is se_abre


def test_leer_hasta_no_lee_de_mas(tmp_path: Path):
    ruta = tmp_path / "grande.bin"
    ruta.write_bytes(b"x" * 100)
    assert len(leer_hasta(ruta, 10)) == 11
    assert len(leer_hasta(ruta, 200)) == 100


@pytest.mark.parametrize("nombre", ["CON.pdf", "a" * 250 + ".pdf", "Luna & Sol (1).pdf"])
def test_temporales_nombres_dificiles(nombre: str):
    temporales = Temporales()
    try:
        ruta = temporales.guardar(7, nombre, b"hola")
        assert ruta.read_bytes() == b"hola"
        assert ruta.suffix == ".pdf" and ruta.name.startswith("7-")
    finally:
        temporales.limpiar()


def test_temporales_dos_veces_el_mismo_no_chocan():
    temporales = Temporales()
    try:
        primera = temporales.guardar(7, "a.pdf", b"1")
        segunda = temporales.guardar(7, "a.pdf", b"2")
        assert primera != segunda
        assert (primera.read_bytes(), segunda.read_bytes()) == (b"1", b"2")
    finally:
        temporales.limpiar()


def test_limpiar_borra_la_carpeta():
    temporales = Temporales()
    temporales.limpiar()  # sin haberla usado no falla
    ruta = temporales.guardar(7, "a.pdf", b"1")
    temporales.limpiar()
    assert not ruta.exists() and not ruta.parent.parent.exists()
    otra = temporales.guardar(7, "a.pdf", b"1")  # se puede volver a usar
    assert otra.exists()
    temporales.limpiar()


@pytest.mark.parametrize(
    ("cantidad", "texto"), [(512, "512 B"), (1536, "1,5 KB"), (2048, "2 KB"), (3_355_443, "3,2 MB")]
)
def test_formatear_tamano(cantidad: int, texto: str):
    assert formatear_tamano(cantidad) == texto


def test_la_copia_temporal_es_de_solo_lectura_y_se_borra_igual():
    """Lo que se guardara encima se perdería al salir: el programa tiene que avisar."""
    temporales = Temporales()
    ruta = temporales.guardar(7, "informe.docx", b"1")
    with pytest.raises(PermissionError):
        ruta.write_bytes(b"2")
    temporales.limpiar()
    assert not ruta.exists()


@solo_windows
def test_lo_que_se_abre_lleva_la_marca_de_internet():
    """Sin ella, Word no usa la vista protegida."""
    temporales = Temporales()
    try:
        ruta = temporales.guardar(7, "informe.doc", b"1")
        assert "ZoneId=3" in zona(ruta)
    finally:
        temporales.limpiar()


@solo_windows
def test_lo_que_se_descarga_lleva_la_marca_de_internet(tmp_path: Path):
    """Sin ella, Windows no avisa antes de ejecutar un programa."""
    destino = tmp_path / "x.exe"
    guardar_descarga(destino, b"contenido")
    assert destino.read_bytes() == b"contenido"
    assert "ZoneId=3" in zona(destino)


@pytest.mark.usefixtures("disco_sin_marcas")
def test_si_el_disco_no_admite_la_marca_se_descarga_igual(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    destino = tmp_path / "a.pdf"
    guardar_descarga(destino, b"1")
    assert destino.read_bytes() == b"1"
    assert "marca" in caplog.text


@pytest.mark.usefixtures("disco_sin_marcas")
def test_si_no_se_puede_marcar_no_se_abre():
    temporales = Temporales()
    try:
        with pytest.raises(OSError, match="no admite la marca"):
            temporales.guardar(7, "a.pdf", b"1")
    finally:
        temporales.limpiar()
