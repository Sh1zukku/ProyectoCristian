"""El script de Google se prueba fuera de Google, con Node y servicios simulados."""

import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node no está instalado")
def test_script_de_google() -> None:
    resultado = subprocess.run(
        ["node", "--test", "tests/script/recordatorios.test.js"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )

    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
