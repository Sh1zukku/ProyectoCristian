"""Pacientes (los animales de cada cliente).

Leer está permitido a cualquier usuario activo; el resto requiere
``pacientes.editar``.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.errores import DatosInvalidos, NoEncontrado, OperacionNoPermitida
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import DatosPaciente
from docvet.services.registros_medicos import rango_fechas_registros


def crear_paciente(
    session: Session, actor: Usuario, cliente_id: int, datos: DatosPaciente
) -> Paciente:
    """Agrega un animal al cliente. El cliente tiene que estar activo."""
    actor = _exigir_edicion(session, actor)
    cliente = session.get(Cliente, cliente_id)
    if cliente is None:
        raise NoEncontrado(f"No existe el cliente {cliente_id}.")
    if not cliente.activo:
        raise OperacionNoPermitida("No se pueden agregar animales a un cliente dado de baja.")
    paciente = Paciente(cliente=cliente, created_by=actor.id, updated_by=actor.id)
    _aplicar(paciente, datos)
    session.add(paciente)
    session.flush()
    return paciente


def editar_paciente(
    session: Session, actor: Usuario, paciente_id: int, datos: DatosPaciente
) -> Paciente:
    """Reemplaza los datos del paciente. No cambia baja ni fallecimiento."""
    actor = _exigir_edicion(session, actor)
    paciente = _obtener(session, paciente_id, bloquear=True)
    # Validar antes de tocar el objeto: un error no debe dejar cambios pendientes.
    if paciente.fecha_fallecimiento is not None:
        _validar_fecha_fallecimiento(paciente.fecha_fallecimiento, datos.fecha_nacimiento)
    if datos.fecha_nacimiento is not None:
        rango = rango_fechas_registros(session, paciente.id)
        if rango is not None and datos.fecha_nacimiento > rango[0]:
            raise DatosInvalidos("Hay registros médicos anteriores a la fecha de nacimiento.")
    _aplicar(paciente, datos)
    paciente.updated_by = actor.id
    session.flush()
    return paciente


def dar_de_baja_paciente(
    session: Session, actor: Usuario, paciente_id: int, motivo: str | None = None
) -> Paciente:
    actor = _exigir_edicion(session, actor)
    paciente = _obtener(session, paciente_id)
    paciente.activo = False
    paciente.motivo_baja = (motivo or "").strip() or None
    paciente.updated_by = actor.id
    session.flush()
    return paciente


def reactivar_paciente(session: Session, actor: Usuario, paciente_id: int) -> Paciente:
    actor = _exigir_edicion(session, actor)
    paciente = _obtener(session, paciente_id)
    paciente.activo = True
    paciente.motivo_baja = None
    paciente.updated_by = actor.id
    session.flush()
    return paciente


def marcar_fallecido(
    session: Session,
    actor: Usuario,
    paciente_id: int,
    fallecido: bool = True,
    fecha: date | None = None,
) -> Paciente:
    """Marca al paciente como fallecido (por defecto, con fecha de hoy).

    Con ``fallecido=False`` corrige una marca hecha por error y borra la fecha.
    El paciente sigue en la ficha: no se da de baja.
    """
    actor = _exigir_edicion(session, actor)
    paciente = _obtener(session, paciente_id, bloquear=True)
    if fallecido:
        fecha = fecha or date.today()
        _validar_fecha_fallecimiento(fecha, paciente.fecha_nacimiento)
        rango = rango_fechas_registros(session, paciente.id)
        if rango is not None and fecha < rango[1]:
            raise OperacionNoPermitida(
                "Hay registros médicos posteriores a la fecha de fallecimiento:"
                " corregí la fecha o anulá esos registros."
            )
        paciente.fecha_fallecimiento = fecha
    else:
        paciente.fecha_fallecimiento = None
    paciente.fallecido = fallecido
    paciente.updated_by = actor.id
    session.flush()
    return paciente


def obtener_paciente(session: Session, actor: Usuario, paciente_id: int) -> Paciente:
    exigir_lectura(actor_vigente(session, actor))
    return _obtener(session, paciente_id)


def listar_pacientes(
    session: Session, actor: Usuario, cliente_id: int, *, incluir_inactivos: bool = True
) -> list[Paciente]:
    """Animales del cliente por nombre. Por defecto incluye los dados de baja,
    porque la ficha del cliente los muestra marcados."""
    exigir_lectura(actor_vigente(session, actor))
    if session.get(Cliente, cliente_id) is None:
        raise NoEncontrado(f"No existe el cliente {cliente_id}.")
    consulta = select(Paciente).where(Paciente.cliente_id == cliente_id)
    if not incluir_inactivos:
        consulta = consulta.where(Paciente.activo)
    return list(session.scalars(consulta.order_by(Paciente.nombre, Paciente.id)))


def _aplicar(paciente: Paciente, datos: DatosPaciente) -> None:
    for campo, valor in datos.model_dump().items():
        setattr(paciente, campo, valor)


def _validar_fecha_fallecimiento(fecha: date, fecha_nacimiento: date | None) -> None:
    if fecha > date.today():
        raise DatosInvalidos("La fecha de fallecimiento no puede ser posterior a hoy.")
    # Solo contra la fecha de nacimiento real: la estimada por edad declarada es aproximada.
    if fecha_nacimiento is not None and fecha < fecha_nacimiento:
        raise DatosInvalidos("La fecha de fallecimiento es anterior al nacimiento.")


def _exigir_edicion(session: Session, actor: Usuario) -> Usuario:
    vigente = actor_vigente(session, actor)
    exigir_permiso(vigente, Permiso.PACIENTES_EDITAR)
    return vigente


def _obtener(session: Session, paciente_id: int, *, bloquear: bool = False) -> Paciente:
    """Con ``bloquear``, toma la fila del paciente hasta el fin de la transacción,
    para validar contra sus registros médicos sin cruzarse con otro puesto."""
    paciente = session.get(Paciente, paciente_id, with_for_update=bloquear)
    if paciente is None:
        raise NoEncontrado(f"No existe el paciente {paciente_id}.")
    return paciente
