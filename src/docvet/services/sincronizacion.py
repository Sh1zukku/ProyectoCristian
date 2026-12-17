"""Deja en Google los recordatorios que corresponden: programa, mueve y cancela.

Compara lo que debería estar programado (``avisos_deseados``) con lo último que
confirmó Google (tabla ``recordatorio``) y manda solo las diferencias.

- Cada aviso conserva su clave. Si la respuesta se pierde, el reintento usa la
  misma y no lo duplica.
- Antes de llamar, lo que se va a mandar queda ``pendiente`` con su fecha nueva.
  Así, aunque la respuesta se pierda, se sabe qué puede haber en Google.
- No hay ninguna transacción abierta mientras se espera a Google.
- Un bloqueo en PostgreSQL evita que dos PCs comuniquen a la vez.
"""

import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import batched
from uuid import UUID

from sqlalchemy import Connection, func, or_, select
from sqlalchemy.orm import Session

from docvet.correo.cliente import DatosEnvio, Respuesta, Resultado, ScriptRemoto
from docvet.errores import ErrorDeCorreo
from docvet.models.recordatorios import ConfigRecordatorios, EstadoRecordatorio, Recordatorio
from docvet.services.config_recordatorios import dejar_pendientes
from docvet.services.recordatorios import (
    AvisoDeseado,
    Origen,
    TipoRegistro,
    avisos_deseados,
    origen_de,
)

_AVISOS_POR_PEDIDO = 100
_PAUSA = 0.5  # segundos entre intentos de tomar el turno
_SIN_CONSTANCIA = "No hay constancia del envío"
_OTRA_PC = "Otra PC se está comunicando con Google. Probá de nuevo en un minuto."
_DEMORA_PARA_AVISAR = timedelta(hours=1)

# Identifica el turno entre todos los bloqueos de la base. El número no significa nada.
_BLOQUEO = 7_041_216

_SIN_ENVIAR = (EstadoRecordatorio.PENDIENTE, EstadoRecordatorio.PROGRAMADO)


@dataclass(frozen=True)
class Resumen:
    comunicado: bool
    ocupado: bool  # otra PC estaba comunicando
    cambios: int  # avisos que cambiaron de estado
    pendientes: int
    error: str | None


_NADA = Resumen(comunicado=False, ocupado=False, cambios=0, pendientes=0, error=None)
_OCUPADO = Resumen(comunicado=False, ocupado=True, cambios=0, pendientes=0, error=None)


@dataclass
class _Diferencias:
    guardar: list[tuple[Recordatorio | None, AvisoDeseado]] = field(default_factory=list)
    cancelar: list[Recordatorio] = field(default_factory=list)
    consultar: list[Recordatorio] = field(default_factory=list)


@dataclass(frozen=True)
class _Tarea:
    """Algo para decirle a Google. Con ``aviso`` es guardar."""

    accion: str
    clave: UUID
    aviso: AvisoDeseado | None = None


@dataclass(frozen=True)
class _Cuenta:
    url: str
    clave_secreta: str
    envio: DatosEnvio


def sincronizar(
    fabrica: Callable[[], Session],
    crear_script: Callable[[str, str], ScriptRemoto],
    hoy: date,
) -> Resumen:
    """Comunica las diferencias. Un error de conexión no se lanza: va en el resumen."""
    with _turno(fabrica) as tomado:
        return _comunicar(fabrica, crear_script, hoy) if tomado else _OCUPADO


def vaciar_cuenta(
    fabrica: Callable[[], Session],
    crear_script: Callable[[str, str], ScriptRemoto],
    hoy: date,
    *,
    espera: float = 30,
) -> None:
    """Saca de la cuenta de Gmail actual lo que todavía no se envió, antes de dejarla.

    Primero se comunica, para enterarse de lo que ya salió: si no, la cuenta nueva
    lo repetiría. Lanza ``ErrorDeCorreo`` si no se pudo.
    """
    with _turno(fabrica, espera) as tomado:
        if not tomado:
            raise ErrorDeCorreo(_OTRA_PC)
        resumen = _comunicar(fabrica, crear_script, hoy)
        if resumen.error is not None:
            raise ErrorDeCorreo(resumen.error)
        with _transaccion(fabrica) as session:
            cuenta = _cuenta(session)
            if cuenta is None:
                return
            # Antes de llamar: si la respuesta se pierde, no se da por programado
            # algo que la cuenta ya no tiene.
            dejar_pendientes(session)
        crear_script(cuenta.url, cuenta.clave_secreta).vaciar()


def contar_pendientes(session: Session, hoy: date) -> int:
    """Cuántos avisos falta programar, mover o cancelar en Google."""
    if _cuenta(session) is None:
        return 0
    diferencias = _comparar(session, hoy)
    return len(diferencias.guardar) + len(diferencias.cancelar)


def hay_que_avisar(session: Session, hoy: date, ahora: datetime) -> bool:
    """Si hay algo sin comunicar y hace más de una hora que no se habla con Google."""
    config = session.get(ConfigRecordatorios, 1)
    if config is None or not config.activo:
        return False
    if ahora - (config.ultima_comunicacion or config.created_at) <= _DEMORA_PARA_AVISAR:
        return False
    return config.ultimo_error is not None or contar_pendientes(session, hoy) > 0


# --- Comparar ---


def _comparar(session: Session, hoy: date) -> _Diferencias:
    deseados = {aviso.origen: aviso for aviso in avisos_deseados(session, hoy)}
    filas = _filas(session, deseados)
    diferencias = _Diferencias()
    for origen, aviso in deseados.items():
        fila = filas.pop(origen, None)
        if fila is None or _hay_que_guardar(fila, aviso):
            diferencias.guardar.append((fila, aviso))
        elif fila.estado is EstadoRecordatorio.PROGRAMADO and aviso.fecha == hoy:
            diferencias.consultar.append(fila)
    # Las que quedan no corresponden más, o su fecha ya pasó.
    for fila in filas.values():
        if fila.fecha >= hoy:
            diferencias.cancelar.append(fila)
        else:
            diferencias.consultar.append(fila)
    return diferencias


def _hay_que_guardar(fila: Recordatorio, aviso: AvisoDeseado) -> bool:
    match fila.estado:
        case EstadoRecordatorio.PENDIENTE | EstadoRecordatorio.CANCELADO:
            return True
        case EstadoRecordatorio.ENVIADO:
            return fila.fecha != aviso.fecha
        case EstadoRecordatorio.PROGRAMADO | EstadoRecordatorio.FALLIDO:
            return fila.huella != aviso.huella


def _filas(session: Session, deseados: dict[Origen, AvisoDeseado]) -> dict[Origen, Recordatorio]:
    """Las que tienen algo sin enviar y las de los registros que tienen aviso."""
    ids: dict[TipoRegistro, list[int]] = {}
    for tipo, registro_id in deseados:
        ids.setdefault(tipo, []).append(registro_id)
    condiciones = [
        getattr(Recordatorio, f"{tipo.value}_id").in_(de_ese_tipo)
        for tipo, de_ese_tipo in ids.items()
    ]
    consulta = (
        select(Recordatorio)
        .where(or_(Recordatorio.estado.in_(_SIN_ENVIAR), *condiciones))
        .order_by(Recordatorio.id)
    )
    return {origen_de(fila): fila for fila in session.scalars(consulta)}


# --- Comunicar ---


def _comunicar(
    fabrica: Callable[[], Session],
    crear_script: Callable[[str, str], ScriptRemoto],
    hoy: date,
) -> Resumen:
    """Con el turno ya tomado."""
    with _transaccion(fabrica) as session:
        cuenta = _cuenta(session)
        if cuenta is None:
            return _NADA
        tareas = _preparar(session, hoy)

    script = crear_script(cuenta.url, cuenta.clave_secreta)
    cambios, error = 0, None
    # Sin diferencias se llama igual: lleva la configuración y prueba la conexión.
    for grupo in list(batched(tareas, _AVISOS_POR_PEDIDO)) or [()]:
        try:
            respuesta = _llamar(script, cuenta.envio, grupo)
        except ErrorDeCorreo as fallo:
            error = str(fallo)
            break
        with _transaccion(fabrica) as session:
            # Si en el medio cambió la cuenta, lo que contestó la anterior no vale.
            if _cuenta(session, bloquear=True) != cuenta:
                break
            cambios += _aplicar(session, grupo, respuesta, hoy)
    else:
        with _transaccion(fabrica) as session:
            _anotar_comunicacion(session, respuesta.version)
            pendientes = contar_pendientes(session, hoy)
        return Resumen(True, False, cambios, pendientes, None)

    with _transaccion(fabrica) as session:
        if error is not None:
            _leer_config(session).ultimo_error = error
        return Resumen(False, False, cambios, contar_pendientes(session, hoy), error)


def _preparar(session: Session, hoy: date) -> list[_Tarea]:
    """Las tareas, con las cancelaciones primero. Crea las filas que falten."""
    diferencias = _comparar(session, hoy)
    tareas = [_Tarea("cancelar", fila.clave) for fila in diferencias.cancelar]
    nuevas = []
    for fila, aviso in diferencias.guardar:
        if fila is None:
            tipo, registro_id = aviso.origen
            fila = Recordatorio(**{f"{tipo.value}_id": registro_id})
            session.add(fila)
        fila.fecha = aviso.fecha
        fila.estado = EstadoRecordatorio.PENDIENTE
        fila.huella = fila.detalle = fila.enviado_at = None
        nuevas.append((fila, aviso))
    session.flush()  # asigna las claves
    tareas += [_Tarea("guardar", fila.clave, aviso) for fila, aviso in nuevas]
    tareas += [_Tarea("consultar", fila.clave) for fila in diferencias.consultar]
    return tareas


def _llamar(script: ScriptRemoto, envio: DatosEnvio, grupo: tuple[_Tarea, ...]) -> Respuesta:
    return script.sincronizar(
        envio,
        [(tarea.clave, tarea.aviso) for tarea in grupo if tarea.aviso is not None],
        [tarea.clave for tarea in grupo if tarea.accion == "cancelar"],
        [tarea.clave for tarea in grupo if tarea.accion == "consultar"],
    )


def _aplicar(session: Session, grupo: tuple[_Tarea, ...], respuesta: Respuesta, hoy: date) -> int:
    """Guarda lo que contestó Google. Devuelve cuántos avisos cambiaron de estado."""
    tareas = {tarea.clave: tarea for tarea in grupo}
    resultados = {resultado.clave: resultado for resultado in respuesta.resultados}
    filas = session.scalars(select(Recordatorio).where(Recordatorio.clave.in_(tareas)))
    cambios = Counter[bool]()
    for fila in filas:
        resultado = resultados.get(fila.clave)
        if resultado is None:
            continue  # queda como estaba y se reintenta
        antes = (fila.estado, fila.detalle)
        _anotar(fila, tareas[fila.clave], resultado, hoy)
        cambios[(fila.estado, fila.detalle) != antes] += 1
    return cambios[True]


def _anotar(fila: Recordatorio, tarea: _Tarea, resultado: Resultado, hoy: date) -> None:
    estado, detalle = resultado.estado, resultado.detalle
    if estado == "desconocido":
        estado, detalle = EstadoRecordatorio.FALLIDO, _SIN_CONSTANCIA
    elif tarea.accion == "cancelar" and fila.fecha > hoy:
        # Si dice que salió, fue para la fecha que tenía antes: el de ahora no existe.
        estado, detalle = EstadoRecordatorio.CANCELADO, None
    if estado not in set(EstadoRecordatorio):
        return  # un script más nuevo: no se sabe qué quiere decir
    fila.estado = EstadoRecordatorio(estado)
    fila.detalle = detalle if fila.estado is EstadoRecordatorio.FALLIDO else None
    fila.enviado_at = resultado.enviado_at
    if tarea.aviso is not None:
        # La huella de lo que se mandó: si se editó en el medio, la próxima vez es distinta.
        fila.huella = tarea.aviso.huella


# --- Configuración, transacciones y turno ---


def _leer_config(session: Session) -> ConfigRecordatorios:
    return session.get_one(ConfigRecordatorios, 1)


def _cuenta(session: Session, *, bloquear: bool = False) -> _Cuenta | None:
    """La cuenta de Gmail con la que se trabaja, o None si los recordatorios están apagados."""
    config = session.get(ConfigRecordatorios, 1, with_for_update=bloquear, populate_existing=True)
    if config is None or not config.activo or config.url is None:
        return None
    envio = DatosEnvio(config.nombre_veterinaria, config.telefono, config.hora_envio)
    return _Cuenta(config.url, config.clave_secreta, envio)


def _anotar_comunicacion(session: Session, version: int) -> None:
    config = _leer_config(session)
    config.ultima_comunicacion = datetime.now(UTC)
    config.ultimo_error = None
    config.version_script = version


@contextmanager
def _transaccion(fabrica: Callable[[], Session]) -> Iterator[Session]:
    with fabrica() as session, session.begin():
        yield session


@contextmanager
def _turno(fabrica: Callable[[], Session], espera: float = 0) -> Iterator[bool]:
    """Toma el turno entre todas las PCs, o devuelve False si otra lo tiene.

    Con ``espera``, insiste esa cantidad de segundos antes de darse por vencido.

    El bloqueo es de la conexión, no de una transacción: por eso va en una propia,
    que queda sin transacción abierta mientras se espera a Google.
    """
    with fabrica() as session:
        origen = session.get_bind()
    if isinstance(origen, Connection):  # los tests comparten una sola conexión
        try:
            yield bool(origen.scalar(select(func.pg_try_advisory_lock(_BLOQUEO))))
        finally:
            origen.scalar(select(func.pg_advisory_unlock(_BLOQUEO)))
        return
    with origen.connect() as conexion:
        conexion = conexion.execution_options(isolation_level="AUTOCOMMIT")
        limite = time.monotonic() + espera
        while not (tomado := bool(conexion.scalar(select(func.pg_try_advisory_lock(_BLOQUEO))))):
            if time.monotonic() >= limite:
                break
            time.sleep(_PAUSA)
        try:
            yield tomado
        finally:
            if tomado:
                # Cerrar de verdad la conexión suelta el bloqueo, aunque la base se haya cortado.
                conexion.invalidate()
