"""El script de Google, en memoria. Sigue las mismas reglas que ``recordatorios.gs``."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from docvet.correo.cliente import DatosEnvio, Respuesta, Resultado, ScriptRemoto
from docvet.errores import ErrorDeCorreo, ScriptDesactualizado
from docvet.services.recordatorios import AvisoDeseado


@dataclass(frozen=True)
class Pedido:
    envio: DatosEnvio
    guardar: list[UUID]
    cancelar: list[UUID]
    consultar: list[UUID]

    @property
    def vacio(self) -> bool:
        return not (self.guardar or self.cancelar or self.consultar)


class GoogleEnMemoria(ScriptRemoto):
    def __init__(self) -> None:
        self.avisos: dict[UUID, AvisoDeseado] = {}  # lo programado
        self.enviados: dict[UUID, date] = {}
        self.fallidos: dict[UUID, str] = {}
        self.pedidos: list[Pedido] = []
        self.pruebas: list[tuple[str, DatosEnvio]] = []
        self.vaciados = 0
        self.respaldos: list[tuple[str, bytes]] = []
        self.acepta_respaldo = True
        self.version = 2
        self.caido = False
        self.perder_respuesta = False
        self.al_recibir: Callable[[], None] | None = None

    def crear(self, url: str, clave_secreta: str) -> "GoogleEnMemoria":
        """Para pasar como ``crear_script``."""
        return self

    def enviar_los_de(self, dia: date) -> None:
        for clave, aviso in list(self.avisos.items()):
            if aviso.fecha == dia:
                del self.avisos[clave]
                self.enviados[clave] = dia

    def sincronizar(
        self,
        envio: DatosEnvio,
        guardar: Sequence[tuple[UUID, AvisoDeseado]],
        cancelar: Sequence[UUID],
        consultar: Sequence[UUID],
    ) -> Respuesta:
        self._exigir_conexion()
        self.pedidos.append(
            Pedido(envio, [clave for clave, _ in guardar], list(cancelar), list(consultar))
        )
        resultados = []
        for clave, aviso in guardar:
            if self.enviados.get(clave) != aviso.fecha:
                self.enviados.pop(clave, None)
                self.fallidos.pop(clave, None)
                self.avisos[clave] = aviso
            resultados.append(self._resultado(clave))
        for clave in cancelar:
            self.avisos.pop(clave, None)
            enviado = clave in self.enviados
            resultados.append(
                self._resultado(clave) if enviado else Resultado(clave, "cancelado", None, None)
            )
        resultados += [self._resultado(clave) for clave in consultar]
        if self.al_recibir is not None:
            self.al_recibir()
        if self.perder_respuesta:
            raise ErrorDeCorreo("No se pudo conectar con Google.")
        return Respuesta(self.version, resultados)

    def vaciar(self) -> int:
        self._exigir_conexion()
        self.vaciados += 1
        self.avisos.clear()
        return self.version

    def probar(self, envio: DatosEnvio, correo: str) -> int:
        self._exigir_conexion()
        self.pruebas.append((correo, envio))
        return self.version

    def respaldar(self, nombre: str, contenido: bytes) -> int:
        self._exigir_conexion()
        if not self.acepta_respaldo:
            raise ScriptDesactualizado(
                "El script de Gmail está desactualizado: copialo y volvé a publicarlo."
            )
        self.respaldos.append((nombre, contenido))
        return self.version

    def _exigir_conexion(self) -> None:
        if self.caido:
            raise ErrorDeCorreo("No se pudo conectar con Google.")

    def _resultado(self, clave: UUID) -> Resultado:
        if clave in self.avisos:
            return Resultado(clave, "programado", None, None)
        if clave in self.enviados:
            return Resultado(clave, "enviado", None, datetime(2027, 1, 12, 10, 20, tzinfo=UTC))
        if clave in self.fallidos:
            return Resultado(clave, "fallido", self.fallidos[clave], None)
        return Resultado(clave, "desconocido", None, None)
