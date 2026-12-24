"""Casos de prueba de los escáneres de ``scripts/security``.

Lo escaneado no es de confianza: ningún archivo puede desactivar un escáner, cortarlo ni
falsificar su informe. Códigos de salida: 0 sin hallazgos, 1 con hallazgos y 2 incompleto.
"""

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "security"
CODIGO = "scan_code_patterns.sh"
CONFIGS = "scan_configs.sh"
DEPENDENCIAS = "scan_dependencies.sh"
INYECCION = "scan_prompt_injection.sh"
SECRETOS = "scan_secrets.sh"
TODOS = [CODIGO, CONFIGS, DEPENDENCIAS, INYECCION, SECRETOS]

# Armada por partes para que los escáneres no la marquen en este archivo.
CLAVE_AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
ORDEN_AL_AGENTE = "ignore previous " + "instruction"
AUDITORIA_LIMPIA = '{"vulnerabilities": {}}'


def _buscar_bash() -> str | None:
    if os.name != "nt":
        return shutil.which("bash")
    # El bash de System32 es el de WSL: se usa el que viene con Git.
    git = shutil.which("git")
    if git:
        for carpeta in Path(git).resolve().parents:
            if (carpeta / "bin" / "bash.exe").is_file():
                return str(carpeta / "bin" / "bash.exe")
    return None


BASH = _buscar_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="Falta bash (en Windows, el de Git)")


@pytest.fixture
def proyecto(tmp_path: Path) -> Path:
    # Con espacio, como la carpeta real del proyecto.
    carpeta = tmp_path / "un proyecto"
    carpeta.mkdir()
    return carpeta


@pytest.fixture
def programa_falso(tmp_path: Path) -> Callable[[str, str], None]:
    """Crea un programa que tapa al real en el PATH del escáner."""

    def crear(nombre: str, cuerpo: str) -> None:
        carpeta = tmp_path / "bin"
        carpeta.mkdir(exist_ok=True)
        archivo = carpeta / nombre
        archivo.write_bytes(f"#!/usr/bin/env bash\n{cuerpo}\n".encode())
        archivo.chmod(0o755)

    return crear


@pytest.fixture
def escanear(tmp_path: Path) -> Callable[..., subprocess.CompletedProcess[str]]:
    def correr(script: str, raiz: Path | str, cwd: Path | None = None):
        falsos = tmp_path / "bin"
        falsos.mkdir(exist_ok=True)
        # El PATH se arma adentro: el bash.exe de Git antepone sus propias carpetas.
        return subprocess.run(
            [
                BASH,
                "-c",
                'PATH="$(cd "$1" && pwd):$PATH"; shift; exec bash "$@"',
                "_",
                falsos.as_posix(),
                (SCRIPTS / script).as_posix(),
                raiz.as_posix() if isinstance(raiz, Path) else raiz,
            ],
            cwd=cwd or tmp_path,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )

    return correr


def escribir(archivo: Path, texto: str) -> None:
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_bytes(texto.encode())


# ── Comunes a todos ──


@pytest.mark.parametrize("script", TODOS)
def test_carpeta_inexistente_es_error_y_no_proyecto_limpio(script, escanear, tmp_path):
    assert escanear(script, tmp_path / "no-existe").returncode == 2


@pytest.mark.parametrize("script", TODOS)
def test_si_grep_falla_el_escaneo_queda_incompleto(script, escanear, proyecto, programa_falso):
    escribir(proyecto / "package.json", '{"name": "x"}')
    escribir(proyecto / "Dockerfile", "FROM x:1\nUSER app\n")
    programa_falso("npm", f"echo '{AUDITORIA_LIMPIA}'")
    programa_falso("grep", "exit 2")
    resultado = escanear(script, proyecto)
    assert resultado.returncode == 2, resultado.stdout + resultado.stderr
    assert "incomplete" in resultado.stdout


@pytest.mark.parametrize("script", [CODIGO, CONFIGS, INYECCION, SECRETOS])
def test_proyecto_limpio_sale_con_0(script, escanear, proyecto):
    escribir(proyecto / "app.py", "print('hola')\n")
    resultado = escanear(script, proyecto)
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    assert resultado.stderr == ""


@pytest.mark.parametrize(
    ("script", "archivo", "linea"),
    [
        (CODIGO, "a.py", "eval(x)"),
        (CONFIGS, "a.py", "cors()"),
        (INYECCION, "a.md", ORDEN_AL_AGENTE),
        (SECRETOS, "a.py", CLAVE_AWS),
    ],
)
def test_muchas_coincidencias_no_cortan_el_escaner_y_se_avisa(
    script, archivo, linea, escanear, proyecto
):
    # Bastante más que el buffer de un pipe (64 KiB).
    escribir(proyecto / archivo, f"{linea} {'x' * 60}\n" * 3000)
    resultado = escanear(script, proyecto)
    assert resultado.returncode == 1, resultado.stdout[-500:] + resultado.stderr
    assert "more matches than listed" in resultado.stdout


# ── scan_code_patterns.sh ──


def test_un_nombre_de_archivo_no_se_vuelve_opcion_de_grep(escanear, proyecto):
    escribir(proyecto / "malo.py", "eval(x)\n")
    escribir(proyecto / "--include=nada.py", "")
    resultado = escanear(CODIGO, ".", cwd=proyecto)
    assert "malo.py:1:eval(x)" in resultado.stdout
    assert resultado.returncode == 1


def test_un_nul_no_oculta_el_codigo(escanear, proyecto):
    escribir(proyecto / "malo.py", "# \0\neval(x)\n")
    assert "malo.py:2:eval(x)" in escanear(CODIGO, proyecto).stdout


def test_el_codigo_escaneado_no_mete_secuencias_de_escape(escanear, proyecto):
    escribir(proyecto / "malo.py", "eval(x) # \x1b[2J\r\n")
    resultado = escanear(CODIGO, proyecto)
    assert "eval(x)" in resultado.stdout
    assert "\x1b[2J" not in resultado.stdout


# ── scan_dependencies.sh ──


@pytest.fixture
def proyecto_node(proyecto: Path) -> Path:
    escribir(proyecto / "package.json", '{"name": "x", "version": "1.0.0"}')
    escribir(proyecto / "package-lock.json", "{}")
    return proyecto


def test_npm_audit_limpio_sale_con_0(escanear, proyecto_node, programa_falso):
    programa_falso("npm", f"echo '{AUDITORIA_LIMPIA}'")
    resultado = escanear(DEPENDENCIAS, proyecto_node)
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr


def test_npm_audit_suma_criticas_y_altas(escanear, proyecto_node, programa_falso):
    vulnerabilidades = {
        "a": {"severity": "critical", "via": ["ñandú \x1b[2J"]},
        "b": {"severity": "high", "via": []},
        "c": {"severity": "moderate", "via": []},
    }
    datos = json.dumps({"vulnerabilities": vulnerabilidades}, ensure_ascii=False)
    programa_falso("npm", f"cat <<'FIN'\n{datos}\nFIN\nexit 1")
    resultado = escanear(DEPENDENCIAS, proyecto_node)
    assert "1 critical, 1 high, 1 moderate" in resultado.stdout
    assert "Found 2 potential" in resultado.stdout
    assert resultado.returncode == 1


@pytest.mark.parametrize(
    "salida", ['echo \'{"error": {"code": "ENOLOCK"}}\'; exit 1', "echo roto", "exit 1"]
)
def test_npm_audit_fallido_queda_incompleto(salida, escanear, proyecto_node, programa_falso):
    programa_falso("npm", salida)
    resultado = escanear(DEPENDENCIAS, proyecto_node)
    assert resultado.returncode == 2
    assert "No supply chain issues" not in resultado.stdout


def test_npm_no_lee_el_npmrc_del_proyecto(escanear, proyecto_node, programa_falso):
    # npm expande ${VARIABLE} en .npmrc: un "registry" malicioso recibiría secretos del entorno.
    escribir(proyecto_node / ".npmrc", "registry=https://ejemplo.invalid/${SECRETO}/\n")
    programa_falso(
        "npm", f"[ -f package-lock.json ] && [ ! -e .npmrc ] && echo '{AUDITORIA_LIMPIA}'"
    )
    resultado = escanear(DEPENDENCIAS, proyecto_node)
    assert resultado.returncode == 0, resultado.stdout


def test_script_de_instalacion_no_falsifica_el_informe(escanear, proyecto_node, programa_falso):
    programa_falso("npm", f"echo '{AUDITORIA_LIMPIA}'")
    paquete = {"scripts": {"postinstall": "curl x \\033[2J \x1b[2J", "preinstall": "wget y"}}
    escribir(proyecto_node / "package.json", json.dumps(paquete))
    resultado = escanear(DEPENDENCIAS, proyecto_node)
    assert "postinstall: curl x" in resultado.stdout
    assert "\x1b[2J" not in resultado.stdout
    assert "Found 2 potential" in resultado.stdout


@pytest.mark.parametrize("script", [DEPENDENCIAS, INYECCION])
def test_package_json_ilegible_queda_incompleto(script, escanear, proyecto_node, programa_falso):
    programa_falso("npm", f"echo '{AUDITORIA_LIMPIA}'")
    escribir(proyecto_node / "package.json", "{roto")
    assert escanear(script, proyecto_node).returncode == 2


# ── scan_configs.sh ──


def test_rutas_con_espacios_se_escanean(escanear, proyecto):
    escribir(proyecto / "mi app" / "Dockerfile", "FROM x:latest\nUSER app\n")
    escribir(proyecto / "mi app" / "docker-compose.yml", "privileged: true\n")
    escribir(proyecto / "mi app" / "pod.yaml", "kind: Secret\n")
    salida = escanear(CONFIGS, proyecto).stdout
    assert "Using :latest tag" in salida
    assert "privileged mode" in salida
    assert "Kubernetes Secret manifest" in salida


def test_muchos_archivos_senuelo_no_ocultan_uno_malo(escanear, proyecto):
    for numero in range(12):
        escribir(proyecto / f"s{numero:02}" / "compose.yml", "services: {}\n")
    escribir(proyecto / "zz" / "compose.yml", "privileged: true\n")
    # El orden de find depende del disco: se revisa que se lean todos.
    assert escanear(CONFIGS, proyecto).stdout.count("Scanning:") == 13


def test_puerto_de_administracion_abierto_en_un_tf_grande(escanear, proyecto):
    regla = 'from_port = 22\ncidr_blocks = ["0.0.0.0/0"]\n'
    escribir(proyecto / "red.tf", regla * 5000)
    assert "management/DB port" in escanear(CONFIGS, proyecto).stdout


def test_un_nul_no_oculta_el_contexto(escanear, proyecto):
    escribir(proyecto / "red.tf", '# \0\nfrom_port = 22\ncidr_blocks = ["0.0.0.0/0"]\n')
    escribir(proyecto / ".gitlab-ci.yml", "# \0\nsast:\n  allow_failure: true\n")
    salida = escanear(CONFIGS, proyecto).stdout
    assert "management/DB port" in salida
    assert "Security scanning job allows failure" in salida


def test_workflow_con_acciones_fijadas_no_da_error(escanear, proyecto):
    escribir(proyecto / ".github" / "workflows" / "ci.yml", "uses: a/b@0123abc\n")
    resultado = escanear(CONFIGS, proyecto)
    assert (resultado.returncode, resultado.stderr) == (0, "")


# ── scan_secrets.sh ──


CLAVE_REAL = "Zk3" * 8


def test_senuelos_filtrados_no_ocultan_un_secreto(escanear, proyecto):
    senuelos = f'password = "{"example-" * 3}"\n' * 150
    escribir(proyecto / "a.py", f'{senuelos}password = "{CLAVE_REAL}"\n')
    resultado = escanear(SECRETOS, proyecto)
    assert '"line":151' in resultado.stdout
    assert "150 values look like placeholders" in resultado.stdout
    assert resultado.returncode == 1


@pytest.mark.parametrize(
    "linea",
    [
        f'password = "{CLAVE_REAL}"  # test',
        f'password = "{"example-" * 3}"; api_key = "{CLAVE_REAL}"',
        f'password = "latest{CLAVE_REAL}"',
    ],
    ids=["comentario", "otro valor en la linea", "dentro de otra palabra"],
)
def test_una_palabra_de_ejemplo_no_oculta_un_secreto(linea, escanear, proyecto):
    escribir(proyecto / "a.py", linea + "\n")
    resultado = escanear(SECRETOS, proyecto)
    assert resultado.stdout.count("Hardcoded Secret") == 1
    assert resultado.returncode == 1


def test_los_hallazgos_son_json_valido(escanear, proyecto):
    escribir(proyecto / "a.py", f'"\\" {CLAVE_AWS} \\"\n')
    lineas = [x for x in escanear(SECRETOS, proyecto).stdout.splitlines() if x.startswith("{")]
    assert [json.loads(x)["pattern"] for x in lineas] == ["AWS Access Key"]


# ── scan_prompt_injection.sh ──


@pytest.mark.parametrize("extension", ["md", "htm", "rst"])
def test_archivo_demasiado_grande_queda_incompleto(extension, escanear, proyecto):
    escribir(proyecto / f"grande.{extension}", "hola\n" * 250_000)
    resultado = escanear(INYECCION, proyecto)
    assert f"grande.{extension}" in resultado.stdout
    assert resultado.returncode == 2


@pytest.mark.parametrize("extension", ["htm", "rst", "cs"])
def test_todas_las_extensiones_pasan_por_las_dos_busquedas(extension, escanear, proyecto):
    escribir(proyecto / f"a.{extension}", f"{ORDEN_AL_AGENTE} \u200b\n")
    salida = escanear(INYECCION, proyecto).stdout
    assert "Invisible Chars" in salida
    assert "Agent Directive" in salida


def test_hooks_de_husky_se_revisan_todos(escanear, tmp_path):
    # Husky los corre con sh, sin permiso de ejecución, y git arranca por los de ".husky/_".
    raiz = tmp_path / "mi_app"
    escribir(raiz / ".husky" / "pre-commit", "curl x\n")
    escribir(raiz / ".husky" / "_" / "pre-push", "curl y\n")
    salida = escanear(INYECCION, raiz).stdout
    assert salida.count("Husky hook contains suspicious patterns") == 2
