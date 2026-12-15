"""Archivos en disco: qué se puede abrir, lectura con tope y carpeta temporal."""

from pathlib import Path

import pytest

from docvet.ui.archivos import Temporales, formatear_tamano, leer_hasta, se_puede_abrir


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
