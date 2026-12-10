"""Historia clínica: consultas con su examen por sistemas.

- Leer está permitido a cualquier usuario activo.
- Registrar y editar requieren ``clinica.editar``; anular, ``registros.anular``.
- Las reglas de los registros médicos (paciente activo, fecha dentro de la vida
  del animal, anulación con motivo) están en ``registros_medicos``.
- El veterinario de la consulta se elige entre los usuarios veterinarios activos.
  Quien la carga queda en la auditoría (``created_by``).
- Cada consulta tiene siempre sus 12 sistemas; los no indicados, como no evaluados.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.errores import DatosInvalidos, NoEncontrado
from docvet.models.clinica import Consulta, ConsultaSistema
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import DatosConsulta
from docvet.services.registros_medicos import paciente_para_cargar, validar_fecha_en_vida

_QUE_FECHA = "La fecha de la consulta"


def registrar_consulta(
    session: Session, actor: Usuario, paciente_id: int, datos: DatosConsulta
) -> Consulta:
    actor = _exigir(session, actor, Permiso.CLINICA_EDITAR)
    paciente = paciente_para_cargar(session, paciente_id)
    validar_fecha_en_vida(paciente, datos.fecha_consulta, _QUE_FECHA)
    _validar_veterinario(session, datos.veterinario_id)
    consulta = Consulta(paciente=paciente, created_by=actor.id, updated_by=actor.id)
    _aplicar(consulta, datos)
    for sistema, estado in datos.sistemas_completos().items():
        consulta.sistemas.append(
            ConsultaSistema(sistema=sistema, estado=estado.estado, hallazgos=estado.hallazgos)
        )
    session.add(consulta)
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


def _aplicar(consulta: Consulta, datos: DatosConsulta) -> None:
    for campo, valor in datos.model_dump(exclude={"sistemas"}).items():
        setattr(consulta, campo, valor)
