"""Recordatorios por WhatsApp con links wa.me. Lógica sin Qt."""

from __future__ import annotations

import re
import unicodedata
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.auth.permisos import exigir_lectura
from docvet.db.restricciones import restriccion_violada
from docvet.errores import NoEncontrado
from docvet.models.cliente import Cliente
from docvet.models.recordatorios import ConfigRecordatorios
from docvet.models.usuario import Usuario
from docvet.models.whatsapp import UQ_AVISO_CLIENTE_FECHA, AvisoWhatsapp
from docvet.services.actor import actor_vigente
from docvet.services.recordatorios import TipoRegistro, motivo_de, proxima_de, registros_con_aviso


@dataclass(frozen=True)
class AvisoCliente:
    """Todo lo que hay que avisarle a un cliente en una fecha."""

    cliente_id: int
    cliente: str  # «Pérez, María»
    telefono: str | None  # el que se usó, tal como está cargado
    numero: str | None  # formato wa.me, o None
    motivos: tuple[tuple[str, str], ...]  # (animal, motivo), por animal y luego por tipo
    enviado: bool
    enlace: str | None  # None si no hay número


def numero_whatsapp(texto: str | None, internacional: bool) -> str | None:
    """Convierte un teléfono escrito a mano al formato de wa.me (solo dígitos).

    Un argentino válido da ``549`` + 10 dígitos. Un internacional (con ``+``)
    da entre 8 y 15 dígitos, salvo que empiece con ``54``: entonces es argentino y
    se normaliza igual (con el 9 de celular). Sin la marca, un ``+`` de otro país
    da ``None``. Si hay duda, devuelve ``None``.
    """
    digitos = re.sub(r"\D", "", texto or "")
    if internacional and not digitos.startswith("54"):
        return (
            digitos if (texto or "").strip().startswith("+") and 8 <= len(digitos) <= 15 else None
        )
    # Un + seguido de otro país no es argentino: no se convierte en otro número.
    if (texto or "").strip().startswith("+") and not digitos.startswith("54"):
        return None
    for prefijo in ("0054", "54"):
        if digitos.startswith(prefijo) and len(digitos) > 10:
            digitos = digitos.removeprefix(prefijo)
            break
    if len(digitos) == 11 and digitos.startswith("9"):
        digitos = digitos[1:]
    digitos = digitos.removeprefix("0")
    if len(digitos) == 12:
        # «15» después de una característica de 2, 3 o 4 dígitos, solo si la posición es única
        posiciones = [n for n in (2, 3, 4) if digitos[n : n + 2] == "15"]
        digitos = (
            digitos[: posiciones[0]] + digitos[posiciones[0] + 2 :] if len(posiciones) == 1 else ""
        )
    # Ninguna característica empieza con 15: es un celular sin característica.
    return "549" + digitos if len(digitos) == 10 and not digitos.startswith("15") else None


def _sin_acentos(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _orden_cliente(aviso: "AvisoCliente") -> tuple[str, str, int]:
    apellido, _, nombre = aviso.cliente.partition(", ")
    return _sin_acentos(apellido), _sin_acentos(nombre), aviso.cliente_id


def avisos_whatsapp(session: Session, actor: Usuario, fecha: date, hoy: date) -> list[AvisoCliente]:
    """Los avisos de ``fecha`` agrupados por cliente, ordenados por apellido y nombre."""
    exigir_lectura(actor_vigente(session, actor))
    veterinaria = session.scalar(select(ConfigRecordatorios.nombre_veterinaria)) or None
    grupos: dict[int, tuple[Cliente, list[tuple[int, int, int, str, str]]]] = {}
    for orden, clase in enumerate(TipoRegistro):
        filas = registros_con_aviso(
            session, clase, proxima_de(clase) == fecha, Cliente.recordatorios_por_whatsapp
        )
        for registro, paciente, cliente in filas:
            motivo = motivo_de(clase, registro)
            grupos.setdefault(cliente.id, (cliente, []))[1].append(
                (paciente.id, orden, registro.id, paciente.nombre, motivo)
            )
    enviados = set(
        session.scalars(
            select(AvisoWhatsapp.cliente_id).where(
                AvisoWhatsapp.fecha == fecha, AvisoWhatsapp.enviado
            )
        )
    )
    avisos = []
    for cliente, filas in grupos.values():
        motivos = tuple((animal, motivo) for *_, animal, motivo in sorted(filas))
        telefono, numero = _telefono_de(cliente)
        enlace = None
        if numero is not None:
            texto = texto_mensaje(cliente.nombre, veterinaria, fecha, hoy, motivos)
            enlace = enlace_whatsapp(numero, texto)
        avisos.append(
            AvisoCliente(
                cliente_id=cliente.id,
                cliente=f"{cliente.apellido}, {cliente.nombre}",
                telefono=telefono,
                numero=numero,
                motivos=motivos,
                enviado=cliente.id in enviados,
                enlace=enlace,
            )
        )
    return sorted(avisos, key=_orden_cliente)


def marcar_enviado(
    session: Session, actor: Usuario, cliente_id: int, fecha: date, enviado: bool
) -> None:
    """Marca (o desmarca) como enviados los avisos de un cliente en una fecha.

    Alcanza con poder leer. La fila de ``(cliente, fecha)`` se crea la primera vez
    y después se conserva.
    """
    actor = actor_vigente(session, actor)
    exigir_lectura(actor)
    if session.get(Cliente, cliente_id) is None:
        raise NoEncontrado(f"No existe el cliente {cliente_id}.")
    aviso = _buscar_aviso(session, cliente_id, fecha)
    if aviso is None:
        session.flush()  # que el savepoint de abajo no cargue con cambios ajenos
        try:
            # Savepoint: si otra PC la creó a la vez, la sesión sigue usable.
            with session.begin_nested():
                session.add(
                    AvisoWhatsapp(
                        cliente_id=cliente_id,
                        fecha=fecha,
                        enviado=enviado,
                        created_by=actor.id,
                        updated_by=actor.id,
                    )
                )
            return
        except IntegrityError as error:
            if restriccion_violada(error) != UQ_AVISO_CLIENTE_FECHA:
                raise
            aviso = _buscar_aviso(session, cliente_id, fecha)
            if aviso is None:  # pragma: no cover
                raise
    aviso.enviado = enviado
    aviso.updated_by = actor.id
    session.flush()


def _buscar_aviso(session: Session, cliente_id: int, fecha: date) -> AvisoWhatsapp | None:
    return session.scalar(
        select(AvisoWhatsapp)
        .where(AvisoWhatsapp.cliente_id == cliente_id, AvisoWhatsapp.fecha == fecha)
        .with_for_update()
    )


def texto_mensaje(
    nombre: str,
    veterinaria: str | None,
    fecha: date,
    hoy: date,
    motivos: Sequence[tuple[str, str]],
) -> str:
    """El mensaje que se le manda al cliente."""
    saludo = f"Hola {nombre}, te escribimos de {veterinaria}." if veterinaria else f"Hola {nombre}."
    lineas = [
        saludo,
        f"Te recordamos que {_cuando(fecha, hoy)}, le toca a:",
        *(f"- {animal}: {motivo}" for animal, motivo in motivos),
        "¡Te esperamos!",
    ]
    return "\n".join(lineas)


def enlace_whatsapp(numero: str, texto: str) -> str:
    return f"https://wa.me/{numero}?text={urllib.parse.quote(texto, safe='')}"


def _cuando(fecha: date, hoy: date) -> str:
    texto = fecha.strftime("%d/%m/%Y")
    if fecha == hoy:
        return f"hoy, {texto}"
    if fecha == hoy + timedelta(days=1):
        return f"mañana, {texto}"
    return f"el {texto}"


def _telefono_de(cliente: Cliente) -> tuple[str | None, str | None]:
    """El teléfono a usar y su número de wa.me: el principal si sirve, si no el alternativo."""
    candidatos = [
        (cliente.telefono, cliente.telefono_internacional),
        (cliente.telefono_alternativo, cliente.telefono_alternativo_internacional),
    ]
    for telefono, internacional in candidatos:
        numero = numero_whatsapp(telefono, internacional)
        if numero is not None:
            return telefono, numero
    cargados = [telefono for telefono, _ in candidatos if telefono]
    return (cargados[0] if cargados else None), None
