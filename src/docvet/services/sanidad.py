"""Historial sanitario: vacunas, antirrábica y desparasitaciones.

- Leer está permitido a cualquier usuario activo.
- Registrar y editar requieren ``sanidad.editar``; anular, ``registros.anular``.
- Los registros no se borran: se anulan con un motivo. Un registro anulado no se
  edita y la anulación no se deshace.
- Solo se cargan registros en pacientes activos, con una fecha de aplicación
  dentro de la vida del animal (desde el nacimiento real, si está cargado,
  hasta el fallecimiento inclusive).
"""

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, exigir_lectura, exigir_permiso
from docvet.errores import NoEncontrado, OperacionNoPermitida
from docvet.models.paciente import Paciente
from docvet.models.sanidad import Antirrabica, Desparasitacion, Vacuna
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.esquemas import DatosAntirrabica, DatosDesparasitacion, DatosVacuna
from docvet.services.registros_medicos import (
    exigir_consentimiento,
    marcar_anulado,
    paciente_para_cargar,
    validar_fecha_en_vida,
)

type RegistroSanitario = Vacuna | Antirrabica | Desparasitacion

# Campo con la fecha de aplicación de cada tipo de registro.
_CAMPO_FECHA: dict[type, str] = {
    Vacuna: "fecha_aplicacion",
    Antirrabica: "fecha_administracion",
    Desparasitacion: "fecha_administracion",
}

# Campo con la próxima fecha (la del recordatorio) de cada tipo de registro.
_CAMPO_PROXIMA: dict[type, str] = {
    Vacuna: "fecha_proxima_dosis",
    Antirrabica: "fecha_proximo_refuerzo",
    Desparasitacion: "fecha_proximo_tratamiento",
}

# Cómo nombrar la fecha en los mensajes de error.
_QUE_FECHA = "La fecha de aplicación"

# Cómo nombrar cada tipo en los mensajes de error.
_NOMBRE: dict[type, str] = {
    Vacuna: "la vacuna",
    Antirrabica: "la antirrábica",
    Desparasitacion: "la desparasitación",
}


# --- Vacunas ---


def registrar_vacuna(
    session: Session, actor: Usuario, paciente_id: int, datos: DatosVacuna
) -> Vacuna:
    return _registrar(session, actor, Vacuna, paciente_id, datos)


def editar_vacuna(session: Session, actor: Usuario, vacuna_id: int, datos: DatosVacuna) -> Vacuna:
    return _editar(session, actor, Vacuna, vacuna_id, datos)


def anular_vacuna(session: Session, actor: Usuario, vacuna_id: int, motivo: str) -> Vacuna:
    return _anular(session, actor, Vacuna, vacuna_id, motivo)


def obtener_vacuna(session: Session, actor: Usuario, vacuna_id: int) -> Vacuna:
    exigir_lectura(actor_vigente(session, actor))
    return _obtener(session, Vacuna, vacuna_id)


def listar_vacunas(
    session: Session, actor: Usuario, paciente_id: int, *, incluir_anulados: bool = False
) -> list[Vacuna]:
    return _listar(session, actor, Vacuna, paciente_id, incluir_anulados)


# --- Antirrábica ---


def registrar_antirrabica(
    session: Session, actor: Usuario, paciente_id: int, datos: DatosAntirrabica
) -> Antirrabica:
    return _registrar(session, actor, Antirrabica, paciente_id, datos)


def editar_antirrabica(
    session: Session, actor: Usuario, antirrabica_id: int, datos: DatosAntirrabica
) -> Antirrabica:
    return _editar(session, actor, Antirrabica, antirrabica_id, datos)


def anular_antirrabica(
    session: Session, actor: Usuario, antirrabica_id: int, motivo: str
) -> Antirrabica:
    return _anular(session, actor, Antirrabica, antirrabica_id, motivo)


def obtener_antirrabica(session: Session, actor: Usuario, antirrabica_id: int) -> Antirrabica:
    exigir_lectura(actor_vigente(session, actor))
    return _obtener(session, Antirrabica, antirrabica_id)


def listar_antirrabicas(
    session: Session, actor: Usuario, paciente_id: int, *, incluir_anulados: bool = False
) -> list[Antirrabica]:
    return _listar(session, actor, Antirrabica, paciente_id, incluir_anulados)


# --- Desparasitaciones ---


def registrar_desparasitacion(
    session: Session, actor: Usuario, paciente_id: int, datos: DatosDesparasitacion
) -> Desparasitacion:
    return _registrar(session, actor, Desparasitacion, paciente_id, datos)


def editar_desparasitacion(
    session: Session, actor: Usuario, desparasitacion_id: int, datos: DatosDesparasitacion
) -> Desparasitacion:
    return _editar(session, actor, Desparasitacion, desparasitacion_id, datos)


def anular_desparasitacion(
    session: Session, actor: Usuario, desparasitacion_id: int, motivo: str
) -> Desparasitacion:
    return _anular(session, actor, Desparasitacion, desparasitacion_id, motivo)


def obtener_desparasitacion(
    session: Session, actor: Usuario, desparasitacion_id: int
) -> Desparasitacion:
    exigir_lectura(actor_vigente(session, actor))
    return _obtener(session, Desparasitacion, desparasitacion_id)


def listar_desparasitaciones(
    session: Session, actor: Usuario, paciente_id: int, *, incluir_anulados: bool = False
) -> list[Desparasitacion]:
    return _listar(session, actor, Desparasitacion, paciente_id, incluir_anulados)


# --- Reglas comunes ---


def _registrar[R: RegistroSanitario](
    session: Session, actor: Usuario, modelo: type[R], paciente_id: int, datos: BaseModel
) -> R:
    actor = _exigir(session, actor, Permiso.SANIDAD_EDITAR)
    paciente = paciente_para_cargar(session, paciente_id)
    validar_fecha_en_vida(paciente, getattr(datos, _CAMPO_FECHA[modelo]), _QUE_FECHA)
    _exigir_consentimiento(paciente, modelo, datos)
    registro = modelo(paciente=paciente, created_by=actor.id, updated_by=actor.id)
    _aplicar(registro, datos)
    session.add(registro)
    session.flush()
    return registro


def _editar[R: RegistroSanitario](
    session: Session, actor: Usuario, modelo: type[R], registro_id: int, datos: BaseModel
) -> R:
    actor = _exigir(session, actor, Permiso.SANIDAD_EDITAR)
    registro = _registro_editable(session, modelo, registro_id)
    # Validar antes de tocar el objeto: un error no debe dejar cambios pendientes.
    paciente = paciente_para_cargar(session, registro.paciente_id)
    validar_fecha_en_vida(paciente, getattr(datos, _CAMPO_FECHA[modelo]), _QUE_FECHA)
    _exigir_consentimiento(paciente, modelo, datos)
    _aplicar(registro, datos)
    registro.updated_by = actor.id
    session.flush()
    return registro


def _anular[R: RegistroSanitario](
    session: Session, actor: Usuario, modelo: type[R], registro_id: int, motivo: str
) -> R:
    actor = _exigir(session, actor, Permiso.REGISTROS_ANULAR)
    registro = _registro_editable(session, modelo, registro_id)
    marcar_anulado(registro, actor, motivo)
    session.flush()
    return registro


def _listar[R: RegistroSanitario](
    session: Session, actor: Usuario, modelo: type[R], paciente_id: int, incluir_anulados: bool
) -> list[R]:
    exigir_lectura(actor_vigente(session, actor))
    if session.get(Paciente, paciente_id) is None:
        raise NoEncontrado(f"No existe el paciente {paciente_id}.")
    fecha = getattr(modelo, _CAMPO_FECHA[modelo])
    consulta = select(modelo).where(modelo.paciente_id == paciente_id)
    if not incluir_anulados:
        consulta = consulta.where(modelo.anulado.is_(False))
    return list(session.scalars(consulta.order_by(fecha.desc(), modelo.id.desc())))


def _exigir(session: Session, actor: Usuario, permiso: Permiso) -> Usuario:
    vigente = actor_vigente(session, actor)
    exigir_permiso(vigente, permiso)
    return vigente


def _obtener[R: RegistroSanitario](session: Session, modelo: type[R], registro_id: int) -> R:
    registro = session.get(modelo, registro_id)
    if registro is None:
        raise NoEncontrado(f"No existe {_NOMBRE[modelo]} {registro_id}.")
    return registro


def _registro_editable[R: RegistroSanitario](
    session: Session, modelo: type[R], registro_id: int
) -> R:
    registro = _obtener(session, modelo, registro_id)
    if registro.anulado:
        raise OperacionNoPermitida(f"{_NOMBRE[modelo].capitalize()} está anulada.")
    return registro


def _exigir_consentimiento(paciente: Paciente, modelo: type, datos: BaseModel) -> None:
    exigir_consentimiento(
        paciente, datos.enviar_recordatorio, getattr(datos, _CAMPO_PROXIMA[modelo])
    )


def _aplicar(registro: RegistroSanitario, datos: BaseModel) -> None:
    for campo, valor in datos.model_dump().items():
        setattr(registro, campo, valor)
