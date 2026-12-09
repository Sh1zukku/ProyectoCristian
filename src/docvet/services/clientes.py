"""Clientes: alta, edición, baja lógica, reactivación, lectura y búsqueda.

Leer está permitido a cualquier usuario activo; el resto requiere
``clientes.editar``.
"""

import re

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.db.restricciones import restriccion_violada
from docvet.errores import ClienteDuplicado, NoEncontrado
from docvet.models.cliente import UQ_DNI_CUIT, Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import DatosCliente


def crear_cliente(session: Session, actor: Usuario, datos: DatosCliente) -> Cliente:
    actor = _exigir_edicion(session, actor)
    cliente = Cliente(created_by=actor.id)
    _guardar(session, actor, cliente, datos, nuevo=True)
    return cliente


def editar_cliente(
    session: Session, actor: Usuario, cliente_id: int, datos: DatosCliente
) -> Cliente:
    """Reemplaza los datos del cliente. No cambia su estado de baja."""
    actor = _exigir_edicion(session, actor)
    cliente = _obtener(session, cliente_id)
    _guardar(session, actor, cliente, datos, nuevo=False)
    return cliente


def dar_de_baja_cliente(
    session: Session, actor: Usuario, cliente_id: int, motivo: str | None = None
) -> Cliente:
    actor = _exigir_edicion(session, actor)
    cliente = _obtener(session, cliente_id)
    cliente.activo = False
    cliente.motivo_baja = (motivo or "").strip() or None
    cliente.updated_by = actor.id
    session.flush()
    return cliente


def reactivar_cliente(session: Session, actor: Usuario, cliente_id: int) -> Cliente:
    actor = _exigir_edicion(session, actor)
    cliente = _obtener(session, cliente_id)
    cliente.activo = True
    cliente.motivo_baja = None
    cliente.updated_by = actor.id
    session.flush()
    return cliente


def obtener_cliente(session: Session, actor: Usuario, cliente_id: int) -> Cliente:
    """Devuelve el cliente, también si está dado de baja."""
    exigir_lectura(actor_vigente(session, actor))
    return _obtener(session, cliente_id)


def buscar_clientes(
    session: Session,
    actor: Usuario,
    texto: str,
    *,
    incluir_inactivos: bool = False,
    limite: int = 50,
) -> list[Cliente]:
    """Busca por apellido, nombre, nombre de mascota, teléfono o DNI/CUIT.

    Cada palabra del texto tiene que coincidir con alguno de esos datos. No
    distingue mayúsculas ni acentos. Los teléfonos y el DNI/CUIT se comparan
    solo por dígitos, y solo si hay al menos 3. Con texto vacío devuelve
    los primeros clientes en orden alfabético.
    """
    exigir_lectura(actor_vigente(session, actor))
    consulta = select(Cliente)
    if not incluir_inactivos:
        consulta = consulta.where(Cliente.activo)
    texto = texto.strip()
    if texto:
        consulta = consulta.where(_coincide(texto))
    consulta = consulta.order_by(
        _normalizado(Cliente.apellido), _normalizado(Cliente.nombre), Cliente.id
    ).limit(limite)
    return list(session.scalars(consulta))


def _coincide(texto: str) -> ColumnElement[bool]:
    """Cada palabra debe coincidir con el apellido, el nombre, el nombre de
    alguna mascota, un teléfono o el DNI/CUIT (así "maria perez" encuentra a
    María Pérez). Además, todos los dígitos del texto juntos se buscan en los
    teléfonos y el DNI/CUIT (así "555 12" encuentra 351 555-1234)."""
    por_palabra = and_(*(_coincide_palabra(palabra) for palabra in texto.split()))
    return or_(por_palabra, *_coincide_numeros(texto))


def _coincide_palabra(palabra: str) -> ColumnElement[bool]:
    patron = func.unaccent(func.lower(f"%{_escapar_like(palabra)}%"))
    return or_(
        _normalizado(Cliente.apellido).like(patron, escape="\\"),
        _normalizado(Cliente.nombre).like(patron, escape="\\"),
        exists().where(
            Paciente.cliente_id == Cliente.id,
            _normalizado(Paciente.nombre).like(patron, escape="\\"),
        ),
        *_coincide_numeros(palabra),
    )


def _coincide_numeros(texto: str) -> list[ColumnElement[bool]]:
    """Teléfonos y DNI/CUIT, comparando solo dígitos (desde 3)."""
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) < 3:
        return []
    patron = f"%{digitos}%"
    return [
        Cliente.dni_cuit.like(patron),  # ya se guarda solo con dígitos
        *(
            func.regexp_replace(columna, r"\D", "", "g").like(patron)
            for columna in (Cliente.telefono, Cliente.telefono_alternativo)
        ),
    ]


def _normalizado(columna: ColumnElement[str]) -> ColumnElement[str]:
    return func.unaccent(func.lower(columna))


def _escapar_like(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _guardar(
    session: Session, actor: Usuario, cliente: Cliente, datos: DatosCliente, *, nuevo: bool
) -> None:
    session.flush()  # que el savepoint de abajo no cargue con cambios ajenos
    try:
        # Savepoint: si el DNI/CUIT está repetido, la sesión sigue usable.
        with session.begin_nested():
            for campo, valor in datos.model_dump().items():
                setattr(cliente, campo, valor)
            cliente.updated_by = actor.id
            if nuevo:
                session.add(cliente)
    except IntegrityError as error:
        if restriccion_violada(error) == UQ_DNI_CUIT:
            if not nuevo:
                session.refresh(cliente)  # descartar los datos que no se guardaron
            raise ClienteDuplicado(
                f"Ya existe un cliente con DNI/CUIT {datos.dni_cuit}."
            ) from error
        raise


def _exigir_edicion(session: Session, actor: Usuario) -> Usuario:
    vigente = actor_vigente(session, actor)
    exigir_permiso(vigente, Permiso.CLIENTES_EDITAR)
    return vigente


def _obtener(session: Session, cliente_id: int) -> Cliente:
    cliente = session.get(Cliente, cliente_id)
    if cliente is None:
        raise NoEncontrado(f"No existe el cliente {cliente_id}.")
    return cliente
