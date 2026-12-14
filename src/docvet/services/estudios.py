"""Estudios complementarios: alta, edición, anulación, movimiento entre pacientes y listado.

- Leer está permitido a cualquier usuario activo.
- Registrar, editar y mover requieren ``estudios.editar``; anular, ``registros.anular``.
- Las reglas de los registros médicos (paciente activo, fecha dentro de la vida
  del animal, anulación con motivo) están en ``registros_medicos``.
- Un estudio puede vincularse a una consulta del mismo paciente. Si la consulta se
  anula después, el estudio conserva el vínculo y sigue visible.
- Ediciones simultáneas: el estudio tiene una ``version`` que aumenta al editar,
  mover y anular. Editar y mover exigen la versión que el usuario tenía abierta; si
  otra persona lo modificó mientras tanto, se lanza ``EstudioModificado``.
- Los adjuntos están en ``services/adjuntos.py``.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.errores import DatosInvalidos, EstudioModificado, NoEncontrado, OperacionNoPermitida
from docvet.models.clinica import Consulta
from docvet.models.estudios import Estudio, EstudioMovimiento
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import DatosEstudio
from docvet.services.registros_medicos import (
    bloquear_paciente,
    marcar_anulado,
    paciente_para_cargar,
    validar_fecha_en_vida,
)

_QUE_FECHA = "La fecha del estudio"
_MODIFICADO = "Otra persona modificó este estudio. Recargalo y volvé a aplicar tus cambios."


def registrar_estudio(
    session: Session, actor: Usuario, paciente_id: int, datos: DatosEstudio
) -> Estudio:
    actor = _exigir(session, actor, Permiso.ESTUDIOS_EDITAR)
    paciente = paciente_para_cargar(session, paciente_id)
    validar_fecha_en_vida(paciente, datos.fecha, _QUE_FECHA)
    _validar_consulta(session, paciente.id, datos.consulta_id, actual=None)
    estudio = Estudio(paciente=paciente, created_by=actor.id, updated_by=actor.id)
    _aplicar(estudio, datos)
    session.add(estudio)
    session.flush()
    return estudio


def editar_estudio(
    session: Session,
    actor: Usuario,
    estudio_id: int,
    datos: DatosEstudio,
    *,
    version_esperada: int,
) -> Estudio:
    """Reemplaza los datos del estudio.

    ``version_esperada`` es la versión que el usuario tenía abierta al editar.
    """
    actor = _exigir(session, actor, Permiso.ESTUDIOS_EDITAR)
    paciente_id = _obtener(session, estudio_id).paciente_id
    # Mismo orden de bloqueo que al registrar (paciente, después estudio).
    paciente = paciente_para_cargar(session, paciente_id)
    estudio = obtener_estudio_bloqueado(session, estudio_id)
    exigir_mismo_paciente(estudio, paciente_id)
    _exigir_editable(estudio, version_esperada)
    # Validar antes de tocar el objeto: un error no debe dejar cambios pendientes.
    validar_fecha_en_vida(paciente, datos.fecha, _QUE_FECHA)
    _validar_consulta(session, paciente.id, datos.consulta_id, actual=estudio.consulta_id)
    _aplicar(estudio, datos)
    estudio.version += 1
    estudio.updated_by = actor.id
    session.flush()
    return estudio


def mover_estudio(
    session: Session,
    actor: Usuario,
    estudio_id: int,
    paciente_destino_id: int,
    *,
    consulta_destino_id: int | None = None,
    motivo: str,
    version_esperada: int,
) -> Estudio:
    """Pasa el estudio, con sus adjuntos, a otro paciente (de cualquier cliente).

    El paciente de origen puede estar dado de baja: se está corrigiendo un error.
    El destino tiene que estar activo y la fecha del estudio, dentro de su vida.
    Si no se indica una consulta del destino, el estudio queda sin consulta.
    """
    actor = _exigir(session, actor, Permiso.ESTUDIOS_EDITAR)
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatosInvalidos("Indicá el motivo del cambio de paciente.")
    origen_id = _obtener(session, estudio_id).paciente_id
    if paciente_destino_id == origen_id:
        raise DatosInvalidos("El estudio ya es de ese paciente.")
    # Bloquear los dos pacientes siempre en el mismo orden (por id): así dos
    # movimientos cruzados desde distintas PCs no se traban entre sí.
    bloqueados = {
        paciente_id: bloquear_paciente(session, paciente_id)
        for paciente_id in sorted((origen_id, paciente_destino_id))
    }
    destino = bloqueados[paciente_destino_id]
    estudio = obtener_estudio_bloqueado(session, estudio_id)
    # Si otra PC lo movió entre la primera lectura y el bloqueo, la versión ya no coincide.
    _exigir_editable(estudio, version_esperada)
    if not destino.activo:
        raise OperacionNoPermitida(
            "El paciente de destino está dado de baja: reactivalo para pasarle el estudio."
        )
    validar_fecha_en_vida(destino, estudio.fecha, _QUE_FECHA)
    _validar_consulta(session, destino.id, consulta_destino_id, actual=None)

    session.add(
        EstudioMovimiento(
            estudio=estudio,
            paciente_origen_id=estudio.paciente_id,
            paciente_destino_id=destino.id,
            consulta_origen_id=estudio.consulta_id,
            consulta_destino_id=consulta_destino_id,
            motivo=motivo,
            created_by=actor.id,
            updated_by=actor.id,
        )
    )
    estudio.paciente = destino
    estudio.consulta_id = consulta_destino_id
    estudio.version += 1
    estudio.updated_by = actor.id
    session.flush()
    return estudio


def anular_estudio(session: Session, actor: Usuario, estudio_id: int, motivo: str) -> Estudio:
    """Anula el estudio. Sus adjuntos no se tocan: quedan ocultos junto con él."""
    actor = _exigir(session, actor, Permiso.REGISTROS_ANULAR)
    estudio = obtener_estudio_bloqueado(session, estudio_id)
    if estudio.anulado:
        raise OperacionNoPermitida("El estudio ya está anulado.")
    marcar_anulado(estudio, actor, motivo)
    estudio.version += 1
    session.flush()
    return estudio


def obtener_estudio(session: Session, actor: Usuario, estudio_id: int) -> Estudio:
    """Devuelve el estudio aunque esté anulado, con sus adjuntos (sin contenido) y movimientos."""
    exigir_lectura(actor_vigente(session, actor))
    return _obtener(session, estudio_id)


def listar_estudios(
    session: Session, actor: Usuario, paciente_id: int, *, incluir_anulados: bool = False
) -> list[Estudio]:
    """Estudios del paciente, del más reciente al más antiguo. No trae el contenido
    de los adjuntos."""
    exigir_lectura(actor_vigente(session, actor))
    if session.get(Paciente, paciente_id) is None:
        raise NoEncontrado(f"No existe el paciente {paciente_id}.")
    consulta = select(Estudio).where(Estudio.paciente_id == paciente_id)
    if not incluir_anulados:
        consulta = consulta.where(Estudio.anulado.is_(False))
    return list(session.scalars(consulta.order_by(Estudio.fecha.desc(), Estudio.id.desc())))


def obtener_estudio_bloqueado(session: Session, estudio_id: int) -> Estudio:
    """El estudio leído de nuevo de la base y bloqueado hasta el fin de la transacción.

    No sirve la copia en memoria de la sesión: otra PC pudo haberlo modificado.
    No chequea permisos.
    """
    estudio = session.get(Estudio, estudio_id, with_for_update=True, populate_existing=True)
    if estudio is None:
        raise NoEncontrado(f"No existe el estudio {estudio_id}.")
    return estudio


def exigir_mismo_paciente(estudio: Estudio, paciente_id: int) -> None:
    """Después de bloquear: si otra PC movió el estudio, el paciente bloqueado no es el suyo."""
    if estudio.paciente_id != paciente_id:
        raise EstudioModificado(_MODIFICADO)


def _exigir(session: Session, actor: Usuario, permiso: Permiso) -> Usuario:
    vigente = actor_vigente(session, actor)
    exigir_permiso(vigente, permiso)
    return vigente


def _exigir_editable(estudio: Estudio, version_esperada: int) -> None:
    if estudio.anulado:
        raise OperacionNoPermitida("El estudio está anulado.")
    if estudio.version != version_esperada:
        raise EstudioModificado(_MODIFICADO)


def _validar_consulta(
    session: Session, paciente_id: int, consulta_id: int | None, *, actual: int | None
) -> None:
    """La consulta tiene que ser del paciente. Una consulta nueva para el estudio no
    puede estar anulada; la que ya tenía se conserva aunque se haya anulado después."""
    if consulta_id is None:
        return
    consulta = session.get(Consulta, consulta_id)
    if consulta is None or consulta.paciente_id != paciente_id:
        raise DatosInvalidos("La consulta elegida no es de este paciente.")
    if consulta.anulado and consulta_id != actual:
        raise DatosInvalidos("La consulta elegida está anulada.")


def _obtener(session: Session, estudio_id: int) -> Estudio:
    estudio = session.get(Estudio, estudio_id)
    if estudio is None:
        raise NoEncontrado(f"No existe el estudio {estudio_id}.")
    return estudio


def _aplicar(estudio: Estudio, datos: DatosEstudio) -> None:
    for campo, valor in datos.model_dump().items():
        setattr(estudio, campo, valor)
