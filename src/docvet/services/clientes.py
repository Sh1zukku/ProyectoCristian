"""Clientes: alta, edición, baja lógica, reactivación, lectura y búsqueda.

Leer está permitido a cualquier usuario activo; el resto requiere
``clientes.editar``.
"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.db.restricciones import restriccion_violada
from docvet.errores import ClienteDuplicado, NoEncontrado
from docvet.models.cliente import UQ_DNI_CUIT, Cliente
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
