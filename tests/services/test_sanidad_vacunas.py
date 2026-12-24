"""Servicio de vacunas. Además prueba las reglas comunes a todo el historial sanitario."""

from collections.abc import Callable
from datetime import date

import pytest
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import (
    ClienteSinRecordatorios,
    DatosInvalidos,
    NoEncontrado,
    OperacionNoPermitida,
    PermisoDenegado,
)
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.sanidad import Vacuna
from docvet.models.usuario import Usuario
from docvet.services.esquemas import DatosPaciente, DatosVacuna
from docvet.services.pacientes import crear_paciente, dar_de_baja_paciente, marcar_fallecido
from docvet.services.sanidad import (
    anular_vacuna,
    editar_vacuna,
    listar_vacunas,
    obtener_vacuna,
    registrar_vacuna,
)

ConPermisos = Callable[..., Usuario]

NOBIVAC = DatosVacuna(
    nombre_comercial="Nobivac DHPPi",
    laboratorio="MSD",
    numero_lote="A123",
    fecha_aplicacion=date(2026, 12, 1),
    fecha_proxima_dosis=date(2027, 12, 1),
)


def _vacuna_del(fecha: date, nombre: str = "Nobivac DHPPi") -> DatosVacuna:
    return DatosVacuna(nombre_comercial=nombre, fecha_aplicacion=fecha)


@pytest.fixture
def vacuna(db_session: Session, propietario: Usuario, paciente: Paciente) -> Vacuna:
    return registrar_vacuna(db_session, propietario, paciente.id, NOBIVAC)


# --- Alta ---


def test_registrar_vacuna_con_permiso_registra_auditoria(
    db_session: Session, paciente: Paciente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.SANIDAD_EDITAR)

    vacuna = registrar_vacuna(db_session, empleado, paciente.id, NOBIVAC)

    assert vacuna.id is not None
    assert vacuna.paciente_id == paciente.id
    assert (vacuna.nombre_comercial, vacuna.laboratorio, vacuna.numero_lote) == (
        "Nobivac DHPPi",
        "MSD",
        "A123",
    )
    assert vacuna.fecha_proxima_dosis == date(2027, 12, 1)
    assert vacuna.anulado is False
    assert vacuna.created_by == vacuna.updated_by == empleado.id


def test_registrar_vacuna_con_recordatorio_sin_consentimiento_falla(
    db_session: Session, propietario: Usuario, paciente_sin_consentimiento: Paciente
) -> None:
    with pytest.raises(ClienteSinRecordatorios, match="no quiere recordatorios"):
        registrar_vacuna(db_session, propietario, paciente_sin_consentimiento.id, NOBIVAC)

    assert listar_vacunas(db_session, propietario, paciente_sin_consentimiento.id) == []


def test_registrar_vacuna_sin_recordatorio_sin_consentimiento_funciona(
    db_session: Session, propietario: Usuario, paciente_sin_consentimiento: Paciente
) -> None:
    datos = NOBIVAC.model_copy(update={"enviar_recordatorio": False})

    vacuna = registrar_vacuna(db_session, propietario, paciente_sin_consentimiento.id, datos)

    assert vacuna.id is not None


def test_vacuna_sin_proxima_dosis_no_exige_consentimiento(
    db_session: Session, propietario: Usuario, paciente_sin_consentimiento: Paciente
) -> None:
    datos = _vacuna_del(date(2026, 12, 1))
    assert datos.enviar_recordatorio is True

    vacuna = registrar_vacuna(db_session, propietario, paciente_sin_consentimiento.id, datos)

    assert vacuna.id is not None


def test_editar_vacuna_con_recordatorio_sin_consentimiento_falla(
    db_session: Session, propietario: Usuario, paciente_sin_consentimiento: Paciente
) -> None:
    sin_aviso = NOBIVAC.model_copy(update={"enviar_recordatorio": False})
    vacuna = registrar_vacuna(db_session, propietario, paciente_sin_consentimiento.id, sin_aviso)

    with pytest.raises(ClienteSinRecordatorios):
        editar_vacuna(db_session, propietario, vacuna.id, NOBIVAC)

    assert vacuna.enviar_recordatorio is False


def test_registrar_vacuna_sin_permiso_lanza_permiso_denegado(
    db_session: Session, paciente: Paciente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.PACIENTES_EDITAR)

    with pytest.raises(PermisoDenegado):
        registrar_vacuna(db_session, empleado, paciente.id, NOBIVAC)


def test_registrar_vacuna_a_paciente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        registrar_vacuna(db_session, propietario, 999_999, NOBIVAC)


def test_registrar_vacuna_a_paciente_dado_de_baja_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id)

    with pytest.raises(OperacionNoPermitida):
        registrar_vacuna(db_session, propietario, paciente.id, NOBIVAC)


def test_vacuna_anterior_al_nacimiento_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    # Firulais nació el 15/03/2020.
    with pytest.raises(DatosInvalidos):
        registrar_vacuna(db_session, propietario, paciente.id, _vacuna_del(date(2020, 3, 14)))

    vacuna = registrar_vacuna(db_session, propietario, paciente.id, _vacuna_del(date(2020, 3, 15)))

    assert vacuna.fecha_aplicacion == date(2020, 3, 15)


def test_paciente_con_edad_declarada_no_valida_contra_nacimiento(
    db_session: Session, propietario: Usuario, cliente: Cliente
) -> None:
    datos = DatosPaciente(
        nombre="Michi",
        especie="Felino",
        edad_declarada_anios=5,
        edad_declarada_fecha=date.today(),
    )
    michi = crear_paciente(db_session, propietario, cliente.id, datos)

    vacuna = registrar_vacuna(db_session, propietario, michi.id, _vacuna_del(date(2000, 1, 1)))

    assert vacuna.fecha_aplicacion == date(2000, 1, 1)


def test_paciente_fallecido_acepta_hasta_el_dia_del_fallecimiento(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))

    vacuna = registrar_vacuna(db_session, propietario, paciente.id, _vacuna_del(date(2026, 12, 1)))
    assert vacuna.fecha_aplicacion == date(2026, 12, 1)

    with pytest.raises(DatosInvalidos):
        registrar_vacuna(db_session, propietario, paciente.id, _vacuna_del(date(2026, 12, 2)))


# --- Edición ---


def test_editar_vacuna_reemplaza_datos_y_actualiza_auditoria(
    db_session: Session, vacuna: Vacuna, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.SANIDAD_EDITAR)

    editada = editar_vacuna(
        db_session, empleado, vacuna.id, _vacuna_del(date(2026, 11, 30), "Vanguard")
    )

    assert editada.nombre_comercial == "Vanguard"
    assert editada.fecha_aplicacion == date(2026, 11, 30)
    assert (editada.laboratorio, editada.numero_lote, editada.fecha_proxima_dosis) == (
        None,
        None,
        None,
    )
    assert editada.updated_by == empleado.id
    assert editada.created_by != empleado.id


def test_editar_vacuna_sin_permiso_lanza_permiso_denegado(
    db_session: Session, vacuna: Vacuna, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.REGISTROS_ANULAR)

    with pytest.raises(PermisoDenegado):
        editar_vacuna(db_session, empleado, vacuna.id, NOBIVAC)


def test_editar_vacuna_anulada_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, vacuna: Vacuna
) -> None:
    anular_vacuna(db_session, propietario, vacuna.id, "Cargada por error")

    with pytest.raises(OperacionNoPermitida):
        editar_vacuna(db_session, propietario, vacuna.id, NOBIVAC)


def test_editar_vacuna_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        editar_vacuna(db_session, propietario, 999_999, NOBIVAC)


def test_una_edicion_rechazada_no_deja_cambios_pendientes(
    db_session: Session, propietario: Usuario, vacuna: Vacuna
) -> None:
    with pytest.raises(DatosInvalidos):
        editar_vacuna(db_session, propietario, vacuna.id, _vacuna_del(date(2019, 1, 1), "Otra"))

    assert vacuna.nombre_comercial == "Nobivac DHPPi"
    assert vacuna not in db_session.dirty


# --- Anulación ---


def test_anular_vacuna_registra_motivo_fecha_y_usuario(
    db_session: Session, vacuna: Vacuna, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.REGISTROS_ANULAR)

    anulada = anular_vacuna(db_session, empleado, vacuna.id, "  Cargada en otro animal  ")

    assert anulada.anulado is True
    assert anulada.motivo_anulacion == "Cargada en otro animal"
    assert anulada.anulado_at is not None
    assert anulada.anulado_by == anulada.updated_by == empleado.id


def test_anular_sin_permiso_registros_anular_lanza_permiso_denegado(
    db_session: Session, vacuna: Vacuna, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.SANIDAD_EDITAR)

    with pytest.raises(PermisoDenegado):
        anular_vacuna(db_session, empleado, vacuna.id, "Error")


@pytest.mark.parametrize("motivo", ["", "   "])
def test_anular_con_motivo_vacio_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, vacuna: Vacuna, motivo: str
) -> None:
    with pytest.raises(DatosInvalidos):
        anular_vacuna(db_session, propietario, vacuna.id, motivo)

    assert vacuna.anulado is False


def test_anular_dos_veces_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, vacuna: Vacuna
) -> None:
    anular_vacuna(db_session, propietario, vacuna.id, "Error")

    with pytest.raises(OperacionNoPermitida):
        anular_vacuna(db_session, propietario, vacuna.id, "Otra vez")


def test_paciente_dado_de_baja_permite_listar_y_anular(
    db_session: Session, propietario: Usuario, paciente: Paciente, vacuna: Vacuna
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id)

    assert listar_vacunas(db_session, propietario, paciente.id) == [vacuna]
    assert anular_vacuna(db_session, propietario, vacuna.id, "Error").anulado is True


# --- Lectura ---


def test_listar_vacunas_mas_recientes_primero_y_sin_anuladas(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    vieja = registrar_vacuna(db_session, propietario, paciente.id, _vacuna_del(date(2025, 1, 1)))
    nueva = registrar_vacuna(db_session, propietario, paciente.id, _vacuna_del(date(2026, 1, 1)))
    mismo_dia = registrar_vacuna(
        db_session, propietario, paciente.id, _vacuna_del(date(2026, 1, 1))
    )
    anulada = registrar_vacuna(db_session, propietario, paciente.id, _vacuna_del(date(2026, 6, 1)))
    anular_vacuna(db_session, propietario, anulada.id, "Error")

    assert listar_vacunas(db_session, propietario, paciente.id) == [mismo_dia, nueva, vieja]


def test_listar_vacunas_incluyendo_anuladas(
    db_session: Session, propietario: Usuario, paciente: Paciente, vacuna: Vacuna
) -> None:
    anular_vacuna(db_session, propietario, vacuna.id, "Error")

    assert listar_vacunas(db_session, propietario, paciente.id) == []
    assert listar_vacunas(db_session, propietario, paciente.id, incluir_anulados=True) == [vacuna]


def test_obtener_vacuna_anulada_la_devuelve(
    db_session: Session, propietario: Usuario, vacuna: Vacuna
) -> None:
    anular_vacuna(db_session, propietario, vacuna.id, "Error")

    assert obtener_vacuna(db_session, propietario, vacuna.id) is vacuna


def test_obtener_vacuna_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        obtener_vacuna(db_session, propietario, 999_999)


def test_listar_vacunas_de_paciente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        listar_vacunas(db_session, propietario, 999_999)


def test_cualquier_usuario_activo_puede_leer_vacunas(
    db_session: Session, empleado: Usuario, paciente: Paciente, vacuna: Vacuna
) -> None:
    assert listar_vacunas(db_session, empleado, paciente.id) == [vacuna]
    assert obtener_vacuna(db_session, empleado, vacuna.id) is vacuna


# --- Recordatorio ---


def test_la_vacuna_se_recuerda_por_defecto_y_se_puede_desmarcar_al_editar(
    db_session: Session, propietario: Usuario, vacuna: Vacuna
) -> None:
    assert vacuna.enviar_recordatorio is True

    sin_aviso = NOBIVAC.model_copy(update={"enviar_recordatorio": False})
    editar_vacuna(db_session, propietario, vacuna.id, sin_aviso)
    db_session.refresh(vacuna)

    assert vacuna.enviar_recordatorio is False
