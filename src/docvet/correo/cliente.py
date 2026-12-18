"""Habla por HTTPS con el script de Google que guarda y envía los recordatorios.

La clave secreta va en el cuerpo del pedido, nunca en la dirección. Los errores
no llevan ni la clave ni datos de los clientes: se pueden mostrar y registrar.
"""

import base64
import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from http.client import HTTPException, HTTPMessage
from importlib.resources import files
from typing import IO, Any, Protocol
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from docvet.errores import (
    CopiaDemasiadoGrande,
    DatosInvalidos,
    ErrorDeCorreo,
    ScriptDesactualizado,
)
from docvet.services.recordatorios import AvisoDeseado

# El script responde con una redirección al segundo. Los tests los reemplazan.
DESTINOS_PERMITIDOS = frozenset(
    {"https://script.google.com", "https://script.googleusercontent.com"}
)

_DIRECCION = re.compile(r"https://script\.google\.com/macros/s/[\w-]+/exec", re.ASCII)

_SIN_CONEXION = "No se pudo conectar con Google. Revisá la conexión a internet."
_NO_ESPERADA = (
    "Google no respondió como se esperaba. Revisá que la aplicación web tenga acceso para"
    " «Cualquier usuario»."
)
_OTRA_CLAVE = "El script no reconoce a DocVet. Copialo de nuevo y volvé a publicarlo."
_ERROR_DEL_SCRIPT = "El script de Gmail informó un error."
_DESACTUALIZADO = "El script de Gmail está desactualizado: copialo y volvé a publicarlo."
_COPIA_GRANDE = "La copia pesa más de 20 MB y Google podría no aceptarla. Avisá al técnico."

# Google rechaza pedidos más grandes; el tope va sobre el texto base64, que es lo que viaja.
MAX_RESPALDO_BASE64 = 20 * 1024 * 1024
_ESPERA_RESPALDO = 300


@dataclass(frozen=True)
class DatosEnvio:
    """Lo que el correo dice de la veterinaria, y desde qué hora sale."""

    nombre: str
    telefono: str | None
    hora: int


@dataclass(frozen=True)
class Resultado:
    clave: UUID
    estado: str
    detalle: str | None
    enviado_at: datetime | None


@dataclass(frozen=True)
class Respuesta:
    version: int
    resultados: list[Resultado]


class ScriptRemoto(Protocol):
    """El script instalado en una cuenta de Gmail. Repetir un pedido da el mismo resultado."""

    def sincronizar(
        self,
        envio: DatosEnvio,
        guardar: Sequence[tuple[UUID, AvisoDeseado]],
        cancelar: Sequence[UUID],
        consultar: Sequence[UUID],
    ) -> Respuesta: ...

    def vaciar(self) -> int:
        """Borra los avisos sin enviar. Devuelve la versión del script."""
        ...

    def probar(self, envio: DatosEnvio, correo: str) -> int:
        """Envía un correo de prueba. Devuelve la versión del script."""
        ...

    def respaldar(self, nombre: str, contenido: bytes) -> int:
        """Guarda una copia en el Drive de la cuenta. Devuelve la versión del script."""
        ...


def validar_url(url: str) -> str:
    url = url.strip()
    if not _DIRECCION.fullmatch(url):
        raise DatosInvalidos(
            "La dirección tiene que empezar con https://script.google.com/ y terminar en /exec."
        )
    return url


def texto_del_script(clave_secreta: str) -> str:
    """El script listo para pegar en la cuenta de Gmail, con su clave."""
    return _fuente().replace("__CLAVE_SECRETA__", clave_secreta)


def version_incluida() -> int:
    encontrada = re.search(r"^const VERSION = (\d+);", _fuente(), re.MULTILINE)
    assert encontrada is not None
    return int(encontrada[1])


def _fuente() -> str:
    return files("docvet.correo").joinpath("recordatorios.gs").read_text(encoding="utf-8")


class _SoloGoogle(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> Request | None:
        # Si la aplicación web pide iniciar sesión, Google manda a otro dominio.
        _exigir_destino(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _exigir_destino(url: str) -> None:
    partes = urlsplit(url)
    if f"{partes.scheme}://{partes.netloc}" not in DESTINOS_PERMITIDOS:
        raise ErrorDeCorreo(_NO_ESPERADA)


class ClienteScript(ScriptRemoto):
    def __init__(self, url: str, clave_secreta: str, *, espera: float = 60) -> None:
        self._url = url
        self._clave_secreta = clave_secreta
        self._espera = espera

    def sincronizar(
        self,
        envio: DatosEnvio,
        guardar: Sequence[tuple[UUID, AvisoDeseado]],
        cancelar: Sequence[UUID],
        consultar: Sequence[UUID],
    ) -> Respuesta:
        datos = self._pedir(
            "sincronizar",
            config=asdict(envio),
            guardar=[_aviso(clave, aviso) for clave, aviso in guardar],
            cancelar=[str(clave) for clave in cancelar],
            consultar=[str(clave) for clave in consultar],
        )
        try:
            return Respuesta(
                int(datos["version"]), [_resultado(fila) for fila in datos["resultados"]]
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ErrorDeCorreo(_NO_ESPERADA) from None

    def vaciar(self) -> int:
        return self._version(self._pedir("vaciar"))

    def probar(self, envio: DatosEnvio, correo: str) -> int:
        return self._version(self._pedir("prueba", correo=correo, config=asdict(envio)))

    def respaldar(self, nombre: str, contenido: bytes) -> int:
        codificado = base64.b64encode(contenido).decode("ascii")
        if len(codificado) > MAX_RESPALDO_BASE64:
            raise CopiaDemasiadoGrande(_COPIA_GRANDE)
        datos = self._pedir(
            "respaldo",
            _espera=_ESPERA_RESPALDO,
            nombre=nombre,
            contenido=codificado,
            sha256=hashlib.sha256(contenido).hexdigest(),
        )
        return self._version(datos)

    def _version(self, datos: dict[str, Any]) -> int:
        try:
            return int(datos["version"])
        except (KeyError, TypeError, ValueError):
            raise ErrorDeCorreo(_NO_ESPERADA) from None

    def _pedir(self, accion: str, *, _espera: float | None = None, **datos: Any) -> dict[str, Any]:
        _exigir_destino(self._url)
        cuerpo = {"clave_secreta": self._clave_secreta, "accion": accion, **datos}
        pedido = Request(
            self._url, json.dumps(cuerpo).encode(), {"Content-Type": "application/json"}
        )
        try:
            with build_opener(_SoloGoogle).open(
                pedido, timeout=_espera or self._espera
            ) as respuesta:
                contenido = respuesta.read()
        except HTTPError:
            raise ErrorDeCorreo(_NO_ESPERADA) from None
        except (OSError, HTTPException):
            raise ErrorDeCorreo(_SIN_CONEXION) from None
        try:
            leido = json.loads(contenido)
        except ValueError:  # incluye los bytes que no son UTF-8
            raise ErrorDeCorreo(_NO_ESPERADA) from None
        if not isinstance(leido, dict):
            raise ErrorDeCorreo(_NO_ESPERADA)
        if leido.get("ok") is not True:
            if leido.get("error") == "pedido" and leido.get("detalle") == "Acción desconocida":
                raise ScriptDesactualizado(_DESACTUALIZADO)
            raise ErrorDeCorreo(_OTRA_CLAVE if leido.get("error") == "clave" else _ERROR_DEL_SCRIPT)
        return leido


def _aviso(clave: UUID, aviso: AvisoDeseado) -> dict[str, str]:
    return {
        "clave": str(clave),
        "fecha": aviso.fecha.isoformat(),
        "correo": aviso.correo,
        "cliente": aviso.cliente,
        "animal": aviso.animal,
        "motivo": aviso.motivo,
    }


def _resultado(fila: dict[str, Any]) -> Resultado:
    enviado_at = fila["enviado_at"]
    return Resultado(
        clave=UUID(fila["clave"]),
        estado=str(fila["estado"]),
        detalle=fila["detalle"],
        enviado_at=datetime.fromisoformat(enviado_at) if enviado_at else None,
    )
