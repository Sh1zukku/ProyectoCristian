"""Qué recordatorios corresponden según lo cargado en la ficha.

- ``avisos_deseados`` calcula todo lo que debería estar programado. Los servicios
  de clientes y pacientes no saben de recordatorios: un correo corregido, una baja
  o un fallecimiento se reflejan solos en la siguiente comparación.
- Un registro tiene aviso si la casilla está marcada, la próxima fecha es de hoy
  en adelante, no está anulado, el animal está activo y vivo, y el cliente está
  activo, tiene correo y aceptó los recordatorios por correo.
- Cancelar un aviso es desmarcar la casilla de su registro.
"""

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.errores import NoEncontrado
from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta
from docvet.models.paciente import Paciente
from docvet.models.recordatorios import ConfigRecordatorios, EstadoRecordatorio, Recordatorio
from docvet.models.sanidad import Antirrabica, Desparasitacion, TipoDesparasitacion, Vacuna
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente


class TipoRegistro(StrEnum):
    VACUNA = "vacuna"
    ANTIRRABICA = "antirrabica"
    DESPARASITACION = "desparasitacion"
    CONSULTA = "consulta"


type Origen = tuple[TipoRegistro, int]
"""Tipo e id del registro médico que genera el aviso."""


@dataclass(frozen=True)
class AvisoDeseado:
    """Un aviso que debería estar programado, con todo lo que viaja a Google."""

    origen: Origen
    fecha: date
    correo: str
    cliente: str
    animal: str
    motivo: str

    @property
    def huella(self) -> str:
        """Cambia si cambia cualquier dato del correo."""
        datos = [self.fecha.isoformat(), self.correo, self.cliente, self.animal, self.motivo]
        return hashlib.sha256(json.dumps(datos).encode()).hexdigest()


@dataclass(frozen=True)
class AvisoAnterior:
    origen: Origen
    fecha: date
    descripcion: str


@dataclass(frozen=True)
class _Tipo:
    modelo: type
    proxima: str  # columna con la próxima fecha
    permiso: Permiso
    motivo: Callable[[Any], str]  # cómo se nombra en el correo
    descripcion: Callable[[Any], str]  # cómo se nombra dentro de DocVet


_MOTIVO_DESPARASITACION = {
    TipoDesparasitacion.INTERNA: "desparasitación interna",
    TipoDesparasitacion.EXTERNA: "tratamiento contra pulgas y garrapatas",
}

_TIPOS: dict[TipoRegistro, _Tipo] = {
    TipoRegistro.VACUNA: _Tipo(
        Vacuna,
        "fecha_proxima_dosis",
        Permiso.SANIDAD_EDITAR,
        lambda vacuna: "vacunación",
        lambda vacuna: f"Vacuna {vacuna.nombre_comercial}",
    ),
    TipoRegistro.ANTIRRABICA: _Tipo(
        Antirrabica,
        "fecha_proximo_refuerzo",
        Permiso.SANIDAD_EDITAR,
        lambda antirrabica: "refuerzo de la vacuna antirrábica",
        lambda antirrabica: f"Antirrábica {antirrabica.marca_comercial}",
    ),
    TipoRegistro.DESPARASITACION: _Tipo(
        Desparasitacion,
        "fecha_proximo_tratamiento",
        Permiso.SANIDAD_EDITAR,
        lambda desparasitacion: _MOTIVO_DESPARASITACION[desparasitacion.tipo],
        lambda desparasitacion: (
            f"Desparasitación {desparasitacion.tipo.value} {desparasitacion.marca_comercial}"
        ),
    ),
    TipoRegistro.CONSULTA: _Tipo(
        Consulta,
        "fecha_control",
        Permiso.CLINICA_EDITAR,
        lambda consulta: "control veterinario",
        lambda consulta: f"Control de la consulta del {_fecha(consulta.fecha_consulta)}",
    ),
}


def origen_de(recordatorio: Recordatorio) -> Origen:
    for tipo in TipoRegistro:
        registro_id = getattr(recordatorio, f"{tipo.value}_id")
        if registro_id is not None:
            return tipo, registro_id
    raise ValueError("El recordatorio no tiene registro.")  # lo impide un CHECK


def registros_con_aviso(
    session: Session, clase: TipoRegistro, *condiciones: ColumnElement[bool]
) -> Iterable[tuple[Any, Paciente, Cliente]]:
    """Registros con la casilla marcada, sin anular, de un animal activo y vivo y un cliente activo.

    Suma las condiciones que pase quien llama (fecha, canal). Ordena por id del registro.
    """
    modelo = _TIPOS[clase].modelo
    filas = session.execute(
        select(modelo, Paciente, Cliente)
        .join(Paciente, modelo.paciente_id == Paciente.id)
        .join(Cliente, Paciente.cliente_id == Cliente.id)
        .where(
            modelo.enviar_recordatorio,
            modelo.anulado.is_(False),
            Paciente.activo,
            Paciente.fallecido.is_(False),
            Cliente.activo,
            *condiciones,
        )
        .order_by(modelo.id)
    )
    return [tuple(fila) for fila in filas]


def proxima_de(clase: TipoRegistro) -> InstrumentedAttribute[date]:
    """La columna con la próxima fecha del tipo de registro."""
    tipo = _TIPOS[clase]
    return getattr(tipo.modelo, tipo.proxima)


def motivo_de(clase: TipoRegistro, registro: Any) -> str:
    """Cómo se nombra el registro en el aviso al cliente."""
    return _TIPOS[clase].motivo(registro)


def avisos_deseados(session: Session, hoy: date) -> list[AvisoDeseado]:
    """Todo lo que debería estar programado. No recibe actor: la usa la sincronización."""
    avisos = []
    for clase in _TIPOS:
        filas = registros_con_aviso(
            session,
            clase,
            proxima_de(clase) >= hoy,
            Cliente.correo.is_not(None),
            Cliente.recordatorios_por_correo,
        )
        avisos += [_aviso(clase, *fila) for fila in filas]
    return avisos


def textos_de_estado(
    session: Session, actor: Usuario, paciente_id: int, hoy: date
) -> dict[Origen, str]:
    """Cómo está el aviso de cada registro del animal, para mostrarlo en la ficha."""
    exigir_lectura(actor_vigente(session, actor))
    paciente = session.get(Paciente, paciente_id)
    if paciente is None:
        raise NoEncontrado(f"No existe el paciente {paciente_id}.")
    activos = _configurados(session)
    textos = {}
    for clase, tipo in _TIPOS.items():
        columna = getattr(Recordatorio, f"{clase.value}_id")
        filas = session.execute(
            select(tipo.modelo, Recordatorio)
            .outerjoin(Recordatorio, columna == tipo.modelo.id)
            .where(tipo.modelo.paciente_id == paciente_id)
        )
        for registro, recordatorio in filas:
            textos[clase, registro.id] = _texto(
                clase, registro, paciente, recordatorio, activos=activos, hoy=hoy
            )
    return textos


def recordatorios_activos(session: Session, actor: Usuario) -> bool:
    """Si están configurados. Para cualquier usuario activo, sin mostrar la configuración."""
    exigir_lectura(actor_vigente(session, actor))
    return _configurados(session)


def avisos_anteriores(
    session: Session, actor: Usuario, nuevo: Origen, hoy: date
) -> list[AvisoAnterior]:
    """Los otros avisos vigentes del mismo animal y del mismo tipo que el registro nuevo.

    Los incluye aunque el cliente no tenga correo: podría cargarse después.
    """
    exigir_lectura(actor_vigente(session, actor))
    clase, nuevo_id = nuevo
    tipo = _TIPOS[clase]
    registro = _obtener(session, nuevo)
    proxima = getattr(tipo.modelo, tipo.proxima)
    consulta = select(tipo.modelo).where(
        tipo.modelo.paciente_id == registro.paciente_id,
        tipo.modelo.id != nuevo_id,
        tipo.modelo.enviar_recordatorio,
        tipo.modelo.anulado.is_(False),
        proxima >= hoy,
    )
    if clase is TipoRegistro.DESPARASITACION:
        consulta = consulta.where(Desparasitacion.tipo == registro.tipo)
    avisos = []
    for anterior in session.scalars(consulta.order_by(proxima, tipo.modelo.id)):
        fecha = getattr(anterior, tipo.proxima)
        descripcion = f"{tipo.descripcion(anterior)}: {_fecha(fecha)}"
        avisos.append(AvisoAnterior((clase, anterior.id), fecha, descripcion))
    return avisos


def cancelar_avisos(session: Session, actor: Usuario, origenes: Sequence[Origen]) -> None:
    """Desmarca la casilla de esos registros. Los que ya se anularon no se tocan."""
    actor = actor_vigente(session, actor)
    for clase, _ in origenes:
        exigir_permiso(actor, _TIPOS[clase].permiso)
    # En orden fijo, para que dos PCs no se bloqueen entre sí.
    for origen in sorted(origenes):
        registro = _obtener(session, origen, bloquear=True)
        if registro.anulado or not registro.enviar_recordatorio:
            continue
        registro.enviar_recordatorio = False
        registro.updated_by = actor.id
        if isinstance(registro, Consulta):
            registro.version += 1
    session.flush()


def _aviso(
    clase: TipoRegistro, registro: Any, paciente: Paciente, cliente: Cliente
) -> AvisoDeseado:
    tipo = _TIPOS[clase]
    return AvisoDeseado(
        origen=(clase, registro.id),
        fecha=getattr(registro, tipo.proxima),
        correo=cliente.correo or "",
        cliente=cliente.nombre,
        animal=paciente.nombre,
        motivo=tipo.motivo(registro),
    )


def _texto(
    clase: TipoRegistro,
    registro: Any,
    paciente: Paciente,
    recordatorio: Recordatorio | None,
    *,
    activos: bool,
    hoy: date,
) -> str:
    fecha = getattr(registro, _TIPOS[clase].proxima)
    if fecha is None:
        return ""
    estado = recordatorio.estado if recordatorio and recordatorio.fecha == fecha else None
    if recordatorio and estado is EstadoRecordatorio.ENVIADO:
        return "Enviado"
    if recordatorio and estado is EstadoRecordatorio.FALLIDO:
        return f"No se envió: {recordatorio.detalle}"
    if registro.anulado or not registro.enviar_recordatorio:
        return "No"
    if fecha < hoy:
        return "No se envió: la fecha ya pasó"
    if not activos:
        return "Sin configurar"
    cliente = paciente.cliente
    if not cliente.acepta_recordatorios:
        return "El cliente no quiere recordatorios"
    if not cliente.recordatorios_por_correo or not cliente.correo:
        return "Sin correo"
    if paciente.fallecido or not paciente.activo or not cliente.activo:
        return "No"
    huella = _aviso(clase, registro, paciente, cliente).huella
    if recordatorio and estado is EstadoRecordatorio.PROGRAMADO and recordatorio.huella == huella:
        return "Programado"
    return "Pendiente"


def _configurados(session: Session) -> bool:
    return bool(session.scalar(select(ConfigRecordatorios.activo)))


def _obtener(session: Session, origen: Origen, *, bloquear: bool = False) -> Any:
    clase, registro_id = origen
    registro = session.get(
        _TIPOS[clase].modelo, registro_id, with_for_update=bloquear, populate_existing=bloquear
    )
    if registro is None:
        raise NoEncontrado("El registro ya no existe.")
    return registro


def _fecha(fecha: date) -> str:
    return fecha.strftime("%d/%m/%Y")
