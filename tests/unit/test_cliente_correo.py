"""El cliente HTTP del script de Google, contra un servidor local."""

import base64
import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from uuid import UUID

import pytest

from docvet.correo import cliente as modulo
from docvet.correo.cliente import (
    ClienteScript,
    DatosEnvio,
    Respuesta,
    Resultado,
    texto_del_script,
    validar_url,
    version_incluida,
)
from docvet.errores import (
    CopiaDemasiadoGrande,
    DatosInvalidos,
    ErrorDeCorreo,
    ScriptDesactualizado,
)
from docvet.services.recordatorios import AvisoDeseado, TipoRegistro

SECRETA = "una-clave-muy-secreta"
ENVIO = DatosEnvio(nombre="San Roque", telefono=None, hora=7)
A, B, C = (UUID(int=n) for n in (1, 2, 3))
AVISO = AvisoDeseado(
    (TipoRegistro.VACUNA, 1),
    date(2027, 3, 12),
    "maria@ejemplo.com",
    "María",
    "Ñandú",
    "vacunación",
)

SIN_CONEXION = "No se pudo conectar con Google. Revisá la conexión a internet."
NO_ESPERADA = (
    "Google no respondió como se esperaba. Revisá que la aplicación web tenga acceso para"
    " «Cualquier usuario»."
)
OTRA_CLAVE = "El script no reconoce a DocVet. Copialo de nuevo y volvé a publicarlo."
ERROR_DEL_SCRIPT = "El script de Gmail informó un error."


class ServidorFalso:
    """Responde como el script: al POST con una redirección, y al GET con el resultado."""

    def __init__(self) -> None:
        self.pedidos: list[tuple[str, str, bytes]] = []
        self.respuesta: Any = {"ok": True, "version": 1, "resultados": []}
        self.estado = 200
        self.destino: str | None = None  # a dónde redirige; None es a sí mismo
        self.demora = 0.0
        falso = self

        class Manejador(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                cuerpo = self.rfile.read(int(self.headers["Content-Length"]))
                falso.pedidos.append(("POST", self.path, cuerpo))
                time.sleep(falso.demora)
                self.send_response(302)
                self.send_header("Location", falso.destino or f"{falso.origen}/resultado")
                self.end_headers()

            def do_GET(self) -> None:
                falso.pedidos.append(("GET", self.path, b""))
                datos = falso.respuesta
                if not isinstance(datos, bytes):
                    datos = json.dumps(datos).encode()
                self.send_response(falso.estado)
                self.end_headers()
                self.wfile.write(datos)

            def log_message(self, *args: object) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self.origen = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def cerrar(self) -> None:
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def crear_servidor() -> Iterator[Callable[[], ServidorFalso]]:
    servidores: list[ServidorFalso] = []

    def crear() -> ServidorFalso:
        servidores.append(ServidorFalso())
        return servidores[-1]

    yield crear
    for servidor in servidores:
        servidor.cerrar()


@pytest.fixture
def servidor(
    crear_servidor: Callable[[], ServidorFalso], monkeypatch: pytest.MonkeyPatch
) -> ServidorFalso:
    servidor = crear_servidor()
    monkeypatch.setattr(modulo, "DESTINOS_PERMITIDOS", frozenset({servidor.origen}))
    return servidor


def _script(servidor: ServidorFalso, espera: float = 10) -> ClienteScript:
    return ClienteScript(f"{servidor.origen}/exec", SECRETA, espera=espera)


def test_sincronizar_manda_el_pedido_y_lee_la_respuesta(servidor: ServidorFalso) -> None:
    servidor.respuesta = {
        "ok": True,
        "version": 3,
        "resultados": [
            {"clave": str(A), "estado": "programado", "detalle": None, "enviado_at": None},
            {
                "clave": str(B),
                "estado": "enviado",
                "detalle": "algo",
                "enviado_at": "2027-03-12T10:20:00.000Z",
            },
        ],
    }

    respuesta = _script(servidor).sincronizar(ENVIO, [(A, AVISO)], [B], [C])

    [(metodo, ruta, cuerpo), _] = servidor.pedidos
    assert (metodo, ruta) == ("POST", "/exec")  # la clave no va en la dirección
    assert json.loads(cuerpo) == {
        "clave_secreta": SECRETA,
        "accion": "sincronizar",
        "config": {"nombre": "San Roque", "telefono": None, "hora": 7},
        "guardar": [
            {
                "clave": str(A),
                "fecha": "2027-03-12",
                "correo": "maria@ejemplo.com",
                "cliente": "María",
                "animal": "Ñandú",
                "motivo": "vacunación",
            }
        ],
        "cancelar": [str(B)],
        "consultar": [str(C)],
    }
    assert respuesta == Respuesta(
        3,
        [
            Resultado(A, "programado", None, None),
            Resultado(B, "enviado", "algo", datetime(2027, 3, 12, 10, 20, tzinfo=UTC)),
        ],
    )


def test_vaciar_y_probar_devuelven_la_version(servidor: ServidorFalso) -> None:
    servidor.respuesta = {"ok": True, "version": 2}
    script = _script(servidor)

    assert script.vaciar() == 2
    assert script.probar(ENVIO, "dueno@ejemplo.com") == 2

    enviados = [json.loads(cuerpo) for metodo, _, cuerpo in servidor.pedidos if metodo == "POST"]
    assert enviados[0] == {"clave_secreta": SECRETA, "accion": "vaciar"}
    assert enviados[1] == {
        "clave_secreta": SECRETA,
        "accion": "prueba",
        "correo": "dueno@ejemplo.com",
        "config": {"nombre": "San Roque", "telefono": None, "hora": 7},
    }


def test_sigue_la_redireccion_con_get(servidor: ServidorFalso) -> None:
    _script(servidor).vaciar()

    assert [(metodo, ruta) for metodo, ruta, _ in servidor.pedidos] == [
        ("POST", "/exec"),
        ("GET", "/resultado"),
    ]


def test_no_sigue_una_redireccion_a_otro_dominio(
    servidor: ServidorFalso, crear_servidor: Callable[[], ServidorFalso]
) -> None:
    # También es lo que hace Google si la aplicación web pide iniciar sesión.
    otro = crear_servidor()
    servidor.destino = f"{otro.origen}/robar"

    with pytest.raises(ErrorDeCorreo, match="Cualquier usuario"):
        _script(servidor).vaciar()

    assert otro.pedidos == []


def test_no_llama_a_una_direccion_que_no_es_de_google(
    crear_servidor: Callable[[], ServidorFalso],
) -> None:
    otro = crear_servidor()

    with pytest.raises(ErrorDeCorreo):
        _script(otro).vaciar()

    assert otro.pedidos == []


@pytest.mark.parametrize(
    ("estado", "respuesta", "mensaje"),
    [
        (200, b"<html>Iniciar sesi\xc3\xb3n</html>", NO_ESPERADA),
        (200, b"\xff\xfe", NO_ESPERADA),
        (404, b"No existe", NO_ESPERADA),
        (200, [], NO_ESPERADA),
        (200, {"ok": True}, NO_ESPERADA),
        (200, {"ok": True, "version": 1, "resultados": [{"clave": "x"}]}, NO_ESPERADA),
        (200, {"ok": False, "error": "clave", "detalle": ""}, OTRA_CLAVE),
        (200, {"ok": False, "error": "pedido", "detalle": ""}, ERROR_DEL_SCRIPT),
        (200, {"ok": False, "error": "interno", "detalle": "x"}, ERROR_DEL_SCRIPT),
    ],
)
def test_mensajes(servidor: ServidorFalso, estado: int, respuesta: Any, mensaje: str) -> None:
    servidor.estado, servidor.respuesta = estado, respuesta

    with pytest.raises(ErrorDeCorreo) as error:
        _script(servidor).sincronizar(ENVIO, [], [], [])

    assert str(error.value) == mensaje


def test_sin_conexion(servidor: ServidorFalso) -> None:
    script = _script(servidor)
    servidor.cerrar()

    with pytest.raises(ErrorDeCorreo) as error:
        script.vaciar()

    assert str(error.value) == SIN_CONEXION


def test_una_demora_excesiva_es_falta_de_conexion(servidor: ServidorFalso) -> None:
    servidor.demora = 1

    with pytest.raises(ErrorDeCorreo) as error:
        _script(servidor, espera=0.1).vaciar()

    assert str(error.value) == SIN_CONEXION


def test_el_error_no_lleva_la_clave_secreta(
    servidor: ServidorFalso, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    servidor.respuesta = {"ok": False, "error": "interno", "detalle": f"falló {SECRETA}"}
    script = _script(servidor)

    with pytest.raises(ErrorDeCorreo) as error:
        script.sincronizar(ENVIO, [(A, AVISO)], [], [])
    logging.getLogger("docvet").error("Falló", exc_info=error.value)

    for dato in (SECRETA, "maria@ejemplo.com", "María"):
        assert dato not in str(error.value)
        assert dato not in caplog.text
    assert SECRETA not in repr(script)


# --- La dirección ---


def test_una_direccion_valida_se_devuelve_sin_espacios() -> None:
    url = "https://script.google.com/macros/s/AKfy-cb_x1/exec"

    assert validar_url(f"  {url}\n") == url


@pytest.mark.parametrize(
    "url",
    [
        "http://script.google.com/macros/s/x/exec",
        "https://script.google.com/macros/s/x/dev",
        "https://script.google.com/home/projects/x/edit",
        "https://script.google.com.malo.com/macros/s/x/exec",
        "https://malo.com/https://script.google.com/macros/s/x/exec",
        "https://script.google.com@malo.com/macros/s/x/exec",
        "https://script.google.com/macros/s/x/exec?a=1",
        "",
    ],
)
def test_direcciones_rechazadas(url: str) -> None:
    with pytest.raises(DatosInvalidos) as error:
        validar_url(url)

    assert str(error.value) == (
        "La dirección tiene que empezar con https://script.google.com/ y terminar en /exec."
    )


# --- El script del paquete ---


def test_el_script_lleva_la_clave() -> None:
    texto = texto_del_script(SECRETA)

    assert f"CLAVE_SECRETA = '{SECRETA}'" in texto
    assert "__CLAVE_SECRETA__" not in texto
    assert "function doPost" in texto


def test_version_incluida() -> None:
    assert version_incluida() == 2


def test_respaldar_envia_base64_y_hash(servidor: ServidorFalso) -> None:
    servidor.respuesta = {"ok": True, "version": 2, "archivo": "a.zip"}
    contenido = bytes(range(256)) * 3

    assert _script(servidor).respaldar("a.zip", contenido) == 2

    [(metodo, ruta, cuerpo), _] = servidor.pedidos
    assert (metodo, ruta) == ("POST", "/exec")
    assert json.loads(cuerpo) == {
        "clave_secreta": SECRETA,
        "accion": "respaldo",
        "nombre": "a.zip",
        "contenido": base64.b64encode(contenido).decode(),
        "sha256": hashlib.sha256(contenido).hexdigest(),
    }


def test_script_v1_se_lee_como_desactualizado(servidor: ServidorFalso) -> None:
    servidor.respuesta = {"ok": False, "error": "pedido", "detalle": "Acción desconocida"}

    with pytest.raises(ScriptDesactualizado) as error:
        _script(servidor).respaldar("a.zip", b"x")

    assert str(error.value) == (
        "El script de Gmail está desactualizado: copialo y volvé a publicarlo."
    )
    assert isinstance(error.value, ErrorDeCorreo)


def test_otro_error_del_script_no_es_desactualizado(servidor: ServidorFalso) -> None:
    servidor.respuesta = {"ok": False, "error": "pedido", "detalle": "Hash distinto"}

    with pytest.raises(ErrorDeCorreo) as error:
        _script(servidor).respaldar("a.zip", b"x")

    assert not isinstance(error.value, ScriptDesactualizado)
    assert str(error.value) == ERROR_DEL_SCRIPT


def test_copia_de_mas_de_20mb_no_se_envia(servidor: ServidorFalso) -> None:
    with pytest.raises(CopiaDemasiadoGrande) as error:
        _script(servidor).respaldar("a.zip", b"x" * (16 * 1024 * 1024))

    assert str(error.value) == (
        "La copia pesa más de 20 MB y Google podría no aceptarla. Avisá al técnico."
    )
    assert servidor.pedidos == []


def test_respaldar_espera_300_segundos(
    servidor: ServidorFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    servidor.respuesta = {"ok": True, "version": 2, "archivo": "a.zip"}
    esperas: list[float | None] = []
    construir = modulo.build_opener

    def espiar(*manejadores: Any) -> Any:
        abridor = construir(*manejadores)
        abrir = abridor.open
        abridor.open = lambda pedido, *a, timeout=None, **k: (  # type: ignore[method-assign]
            esperas.append(timeout),
            abrir(pedido, *a, timeout=timeout, **k),
        )[1]
        return abridor

    monkeypatch.setattr(modulo, "build_opener", espiar)

    _script(servidor, espera=10).respaldar("a.zip", b"x")
    _script(servidor, espera=10).vaciar()

    assert esperas == [300, 300, 10, 10]  # cada pedido y su redirección
