"""Arranque de la app: verificación de la base y elección de la primera pantalla."""

import logging
import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QTranslator
from PySide6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

from docvet import app as modulo_app
from docvet.app import (
    ErrorDeArranque,
    abrir_contexto,
    cargar_entorno,
    crear_excepthook,
    hay_que_hacer_primer_arranque,
    instalar_traduccion,
    mensaje_sin_conexion,
    verificar_base,
)
from docvet.config import Settings
from docvet.db.sesion import crear_engine
from docvet.models.usuario import Usuario
from docvet.ui.contexto import ContextoApp
from docvet.ui.errores import MENSAJE_INESPERADO
from tests.ui.soporte import AvisosFalsos


def test_verificar_base_ok(engine: Engine, tmp_path: Path):
    verificar_base(engine, tmp_path)


def test_verificar_base_sin_conexion(test_database_url: str, tmp_path: Path):
    url = make_url(test_database_url).set(database="docvet_no_existe_test")
    otro = crear_engine(url.render_as_string(hide_password=False))
    try:
        with pytest.raises(ErrorDeArranque, match="No se pudo conectar"):
            verificar_base(otro, tmp_path)
    finally:
        otro.dispose()


@pytest.mark.parametrize("tabla", ["usuario", "config_respaldo"])
def test_verificar_base_sin_tablas(engine: Engine, tabla: str, tmp_path: Path):
    # Sin «config_respaldo», la base es de una versión anterior y falta migrarla.
    with engine.connect() as conexion:
        transaccion = conexion.begin()
        conexion.execute(text(f"ALTER TABLE {tabla} RENAME TO otra"))
        try:
            with pytest.raises(ErrorDeArranque, match="alembic upgrade head"):
                verificar_base(conexion, tmp_path)
        finally:
            transaccion.rollback()


def test_el_mensaje_sin_conexion_nombra_la_carpeta(tmp_path):
    assert str(tmp_path / ".env") in mensaje_sin_conexion(tmp_path)
    assert str(tmp_path / "config.toml") in mensaje_sin_conexion(tmp_path)


def test_sin_usuarios_hay_que_hacer_primer_arranque(contexto: ContextoApp):
    assert hay_que_hacer_primer_arranque(contexto) is True


def test_con_propietario_no_hay_primer_arranque(contexto: ContextoApp, propietario: Usuario):
    assert hay_que_hacer_primer_arranque(contexto) is False


def test_cargar_entorno_lee_el_env_sin_pisar_lo_definido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    (tmp_path / ".env").write_text(
        "DOCVET_DATABASE_URL=postgresql://desde-env/x\nDOCVET_PRUEBA_7A=del-archivo\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DOCVET_DATABASE_URL", raising=False)
    monkeypatch.setenv("DOCVET_PRUEBA_7A", "ya-definida")
    cargar_entorno(tmp_path)
    assert os.environ["DOCVET_DATABASE_URL"] == "postgresql://desde-env/x"
    assert os.environ["DOCVET_PRUEBA_7A"] == "ya-definida"


def test_cargar_entorno_sin_archivo_no_falla(tmp_path: Path):
    cargar_entorno(tmp_path)


def test_excepthook_registra_y_muestra_el_mensaje_generico(caplog: pytest.LogCaptureFixture):
    avisos = AvisosFalsos()
    gancho = crear_excepthook(avisos)
    try:
        raise RuntimeError("detalle interno")
    except RuntimeError as e:
        with caplog.at_level(logging.ERROR, logger="docvet"):
            gancho(type(e), e, e.__traceback__)
    assert avisos.errores == [MENSAJE_INESPERADO]
    assert "detalle interno" in caplog.text


def test_excepthook_no_encadena_avisos(caplog: pytest.LogCaptureFixture):
    """Un error que se repite mientras el aviso está abierto solo va al log."""
    avisos = AvisosFalsos()
    gancho = crear_excepthook(avisos)

    def mostrar(parent: object, texto: str) -> None:
        avisos.errores.append(texto)
        segundo = ValueError("segundo error")
        gancho(ValueError, segundo, None)

    avisos.error = mostrar  # type: ignore[method-assign]
    with caplog.at_level(logging.ERROR, logger="docvet"):
        gancho(RuntimeError, RuntimeError("primero"), None)
        assert len(avisos.errores) == 1
        assert "segundo error" in caplog.text
        gancho(RuntimeError, RuntimeError("otro, más tarde"), None)
    assert len(avisos.errores) == 2


def test_excepthook_deja_pasar_ctrl_c(monkeypatch: pytest.MonkeyPatch):
    recibidos: list[type[BaseException]] = []
    monkeypatch.setattr(sys, "__excepthook__", lambda tipo, valor, traza: recibidos.append(tipo))
    avisos = AvisosFalsos()
    crear_excepthook(avisos)(KeyboardInterrupt, KeyboardInterrupt(), None)
    assert recibidos == [KeyboardInterrupt] and avisos.errores == []


def test_los_botones_de_qt_salen_en_castellano(qapp: QApplication):
    assert instalar_traduccion(qapp) is True
    traductor = qapp.findChild(QTranslator)
    assert traductor is not None
    try:
        boton = QMessageBox.StandardButton
        cuadro = QMessageBox()
        cuadro.setStandardButtons(boton.Yes | boton.No | boton.Cancel)
        textos = {b.text().replace("&", "") for b in cuadro.buttons()}
        assert textos == {"Sí", "No", "Cancelar"}
    finally:
        qapp.removeTranslator(traductor)
        traductor.deleteLater()


def _settings(url: str) -> Settings:
    return Settings(database_url=url)


def test_en_desarrollo_no_se_prepara_la_base(
    test_database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def no_debe_llamarse(*_args, **_kwargs):
        raise AssertionError("en desarrollo no se prepara la base")

    monkeypatch.setattr(modulo_app, "preparar_base", no_debe_llamarse)
    contexto = abrir_contexto(
        _settings(test_database_url), AvisosFalsos(), object(), tmp_path, empaquetado=False
    )
    assert contexto.settings.database_url == test_database_url


def test_empaquetado_prepara_la_base_antes_de_verificarla(
    test_database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    pasos: list[str] = []
    monkeypatch.setattr(modulo_app, "preparar_base", lambda *a, **k: pasos.append("preparar"))
    original = modulo_app.verificar_base
    monkeypatch.setattr(
        modulo_app, "verificar_base", lambda *a, **k: (pasos.append("verificar"), original(*a, **k))
    )
    monkeypatch.setattr(modulo_app, "carpeta_respaldos_locales", lambda: tmp_path / "respaldos")
    abrir_contexto(
        _settings(test_database_url), AvisosFalsos(), object(), tmp_path, empaquetado=True
    )
    assert pasos == ["preparar", "verificar"]
