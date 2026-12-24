"""Historia clínica: consultas con su examen por sistemas.

- Leer está permitido a cualquier usuario activo.
- Registrar y editar requieren ``clinica.editar``; anular, ``registros.anular``.
- Las reglas de los registros médicos (paciente activo, fecha dentro de la vida
  del animal, anulación con motivo) están en ``registros_medicos``.
- El veterinario de la consulta se elige entre los usuarios veterinarios activos.
  Quien la carga queda en la auditoría (``created_by``).
- Cada consulta tiene siempre sus 12 sistemas; los no indicados, como no evaluados.
- Ediciones simultáneas: la consulta tiene una ``version`` que aumenta en cada
  edición y anulación. Editar exige la versión que el usuario tenía abierta; si
  otra persona la modificó mientras tanto, se lanza ``ConsultaModificada``.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.errores import ConsultaModificada, DatosInvalidos, NoEncontrado, OperacionNoPermitida
from docvet.models.clinica import Consulta, ConsultaSistema
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import DatosConsulta
from docvet.services.registros_medicos import (
    exigir_consentimiento,
    marcar_anulado,
    paciente_para_cargar,
    validar_fecha_en_vida,
)

_QUE_FECHA = "La fecha de la consulta"


def registrar_consulta(
    session: Session, actor: Usuario, paciente_id: int, datos: DatosConsulta
) -> Consulta:
    actor = _exigir(session, actor, Permiso.CLINICA_EDITAR)
    paciente = paciente_para_cargar(session, paciente_id)
    validar_fecha_en_vida(paciente, datos.fecha_consulta, _QUE_FECHA)
    exigir_consentimiento(paciente, datos.enviar_recordatorio, datos.fecha_control)
    _validar_veterinario(session, datos.veterinario_id)
    consulta = Consulta(paciente=paciente, created_by=actor.id, updated_by=actor.id)
    _aplicar(consulta, datos)
    session.add(consulta)
    session.flush()
    return consulta


def editar_consulta(
    session: Session,
    actor: Usuario,
    consulta_id: int,
    datos: DatosConsulta,
    *,
    version_esperada: int,
) -> Consulta:
    """Reemplaza los datos y los sistemas de la consulta.

    ``version_esperada`` es la versión que el usuario tenía abierta al editar.
    """
    actor = _exigir(session, actor, Permiso.CLINICA_EDITAR)
    paciente_id = _obtener(session, consulta_id).paciente_id
    # Mismo orden de bloqueo que al registrar (paciente, después consulta).
    paciente = paciente_para_cargar(session, paciente_id)
    consulta = _obtener_actualizada(session, consulta_id)
    if consulta.anulado:
        raise OperacionNoPermitida("La consulta está anulada.")
    if consulta.version != version_esperada:
        raise ConsultaModificada(
            "Otra persona modificó esta consulta. Recargala y volvé a aplicar tus cambios."
        )
    # Validar antes de tocar el objeto: un error no debe dejar cambios pendientes.
    validar_fecha_en_vida(paciente, datos.fecha_consulta, _QUE_FECHA)
    exigir_consentimiento(paciente, datos.enviar_recordatorio, datos.fecha_control)
    if datos.veterinario_id != consulta.veterinario_id:
        _validar_veterinario(session, datos.veterinario_id)
    _aplicar(consulta, datos)
    consulta.version += 1
    consulta.updated_by = actor.id
    session.flush()
    return consulta


def anular_consulta(session: Session, actor: Usuario, consulta_id: int, motivo: str) -> Consulta:
    actor = _exigir(session, actor, Permiso.REGISTROS_ANULAR)
    consulta = _obtener_actualizada(session, consulta_id)
    if consulta.anulado:
        raise OperacionNoPermitida("La consulta ya está anulada.")
    marcar_anulado(consulta, actor, motivo)
    consulta.version += 1
    session.flush()
    return consulta


def obtener_consulta(session: Session, actor: Usuario, consulta_id: int) -> Consulta:
    """Devuelve la consulta aunque esté anulada."""
    exigir_lectura(actor_vigente(session, actor))
    return _obtener(session, consulta_id)


def listar_consultas(
    session: Session, actor: Usuario, paciente_id: int, *, incluir_anulados: bool = False
) -> list[Consulta]:
    """Consultas del paciente, de la más reciente a la más antigua."""
    exigir_lectura(actor_vigente(session, actor))
    if session.get(Paciente, paciente_id) is None:
        raise NoEncontrado(f"No existe el paciente {paciente_id}.")
    consulta = select(Consulta).where(Consulta.paciente_id == paciente_id)
    if not incluir_anulados:
        consulta = consulta.where(Consulta.anulado.is_(False))
    orden = (Consulta.fecha_consulta.desc(), Consulta.id.desc())
    return list(session.scalars(consulta.order_by(*orden)))


def _exigir(session: Session, actor: Usuario, permiso: Permiso) -> Usuario:
    vigente = actor_vigente(session, actor)
    exigir_permiso(vigente, permiso)
    return vigente


def _validar_veterinario(session: Session, veterinario_id: int) -> None:
    veterinario = session.get(Usuario, veterinario_id)
    if veterinario is None or not veterinario.activo or not veterinario.es_veterinario:
        raise DatosInvalidos("El veterinario elegido no es un veterinario activo.")


def _obtener(session: Session, consulta_id: int) -> Consulta:
    consulta = session.get(Consulta, consulta_id)
    if consulta is None:
        raise NoEncontrado(f"No existe la consulta {consulta_id}.")
    return consulta


def _obtener_actualizada(session: Session, consulta_id: int) -> Consulta:
    """La consulta leída de nuevo de la base y bloqueada hasta el fin de la transacción.

    No sirve la copia en memoria de la sesión: otra PC pudo haberla modificado.
    """
    consulta = session.get(Consulta, consulta_id, with_for_update=True, populate_existing=True)
    if consulta is None:
        raise NoEncontrado(f"No existe la consulta {consulta_id}.")
    return consulta


def _aplicar(consulta: Consulta, datos: DatosConsulta) -> None:
    """Copia los datos y deja los 12 sistemas: actualiza los que hay y crea los que faltan."""
    for campo, valor in datos.model_dump(exclude={"sistemas"}).items():
        setattr(consulta, campo, valor)
    filas = {fila.sistema: fila for fila in consulta.sistemas}
    for sistema, dato in datos.sistemas_completos().items():
        fila = filas.get(sistema)
        if fila is None:
            fila = ConsultaSistema(sistema=sistema)
            consulta.sistemas.append(fila)
        fila.estado = dato.estado
        fila.hallazgos = dato.hallazgos
