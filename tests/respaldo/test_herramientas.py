import shutil
import subprocess
from pathlib import Path

import pytest

from docvet.errores import ErrorDeRespaldo
from docvet.respaldo.herramientas import HerramientasPg, buscar_herramientas


def test_elige_la_version_mas_alta(tmp_path):
    for version in ("9", "16", "17"):
        (tmp_path / version / "bin").mkdir(parents=True)
        (tmp_path / version / "bin" / "pg_dump.exe").touch()
    assert buscar_herramientas(None, tmp_path).bin == tmp_path / "17" / "bin"


def test_bin_configurado_inexistente_da_mensaje_claro(tmp_path):
    with pytest.raises(ErrorDeRespaldo, match=r"\[respaldo\] bin"):
        buscar_herramientas(tmp_path / "nada", tmp_path)


def test_sin_postgres_instalado_lo_dice(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(ErrorDeRespaldo, match="Instalá PostgreSQL"):
        buscar_herramientas(None, tmp_path)


def test_la_clave_va_por_pgpassword_y_no_en_los_argumentos(monkeypatch):
    visto = {}

    def falso(args, **kw):
        visto.update(args=args, env=kw["env"])
        return subprocess.CompletedProcess(args, 0, b"ok", b"")

    monkeypatch.setattr(subprocess, "run", falso)
    HerramientasPg(Path("C:/pg")).ejecutar(
        "pg_dump", "postgresql+psycopg://u:secreta@h:5433/db", ["--version"]
    )
    assert "secreta" not in " ".join(map(str, visto["args"]))
    assert visto["env"]["PGPASSWORD"] == "secreta"
    assert visto["args"][1:9] == ["-h", "h", "-p", "5433", "-U", "u", "-d", "db"]


def test_un_error_no_filtra_la_clave(monkeypatch):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda a, **k: subprocess.CompletedProcess(a, 1, b"", b"FATAL: algo secreta"),
    )
    with pytest.raises(ErrorDeRespaldo) as e:
        HerramientasPg(Path("C:/pg")).ejecutar("pg_dump", "postgresql+psycopg://u:secreta@h/db", [])
    assert "secreta" not in str(e.value) and "FATAL: algo" in str(e.value)


def test_version_con_bin_inexistente_da_error_de_respaldo(tmp_path):
    with pytest.raises(ErrorDeRespaldo):
        HerramientasPg(tmp_path / "nada").version()


def test_herramientas_reales_responden(herramientas_pg):
    assert "pg_dump" in herramientas_pg.version()
