from datetime import date
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.db.restricciones import restriccion_violada
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.recordatorios import (
    CK_CONFIG_HORA,
    CK_CONFIG_UNA_FILA,
    CK_UN_SOLO_REGISTRO,
    ConfigRecordatorios,
    EstadoRecordatorio,
    Recordatorio,
)
from docvet.models.sanidad import Vacuna
from docvet.models.usuario import Usuario

APLICADA = date(2026, 12, 10)
PROXIMA = date(2027, 1, 10)


@pytest.fixture
def paciente(db_session: Session) -> Paciente:
    cliente = Cliente(nombre="María", apellido="Pérez")
    paciente = Paciente(nombre="Firulais", especie="Canino", cliente=cliente)
    db_session.add(paciente)
    db_session.flush()
    return paciente


@pytest.fixture
def vacunas(db_session: Session, paciente: Paciente) -> list[Vacuna]:
    vacunas = [
        Vacuna(paciente=paciente, nombre_comercial=nombre, fecha_aplicacion=APLICADA)
        for nombre in ("Nobivac", "Quíntuple")
    ]
    db_session.add_all(vacunas)
    db_session.flush()
    return vacunas


def _restriccion_al_guardar(db_session: Session, fila: object) -> str | None:
    db_session.add(fila)
    with pytest.raises(IntegrityError) as error:
        db_session.flush()
    return restriccion_violada(error.value)


def test_un_recordatorio_nace_pendiente_y_con_su_clave(
    db_session: Session, vacunas: list[Vacuna]
) -> None:
    recordatorio = Recordatorio(vacuna_id=vacunas[0].id, fecha=PROXIMA)
    db_session.add(recordatorio)
    db_session.flush()
    db_session.refresh(recordatorio)

    assert isinstance(recordatorio.clave, UUID)
    assert recordatorio.estado is EstadoRecordatorio.PENDIENTE
    assert (recordatorio.huella, recordatorio.detalle, recordatorio.enviado_at) == (
        None,
        None,
        None,
    )


def test_sin_registro_viola_el_check(db_session: Session) -> None:
    assert _restriccion_al_guardar(db_session, Recordatorio(fecha=PROXIMA)) == CK_UN_SOLO_REGISTRO


def test_con_dos_registros_viola_el_check(
    db_session: Session, paciente: Paciente, vacunas: list[Vacuna]
) -> None:
    antirrabica_id = db_session.scalar(
        text(
            "INSERT INTO antirrabica (paciente_id, marca_comercial, principio_activo,"
            " fecha_administracion, dosis) VALUES (:paciente, 'X', 'Y', :fecha, '1') RETURNING id"
        ),
        {"paciente": paciente.id, "fecha": APLICADA},
    )
    recordatorio = Recordatorio(
        vacuna_id=vacunas[0].id, antirrabica_id=antirrabica_id, fecha=PROXIMA
    )

    assert _restriccion_al_guardar(db_session, recordatorio) == CK_UN_SOLO_REGISTRO


def test_un_registro_tiene_un_solo_recordatorio(db_session: Session, vacunas: list[Vacuna]) -> None:
    db_session.add(Recordatorio(vacuna_id=vacunas[0].id, fecha=PROXIMA))
    db_session.add(Recordatorio(vacuna_id=vacunas[1].id, fecha=PROXIMA))
    db_session.flush()

    repetido = Recordatorio(vacuna_id=vacunas[0].id, fecha=PROXIMA)

    assert _restriccion_al_guardar(db_session, repetido) == "uq_recordatorio_vacuna_id"


def _config(**datos: object) -> ConfigRecordatorios:
    return ConfigRecordatorios(
        **{"clave_secreta": "secreta", "nombre_veterinaria": "San Roque", **datos}
    )


def test_la_configuracion_sale_a_las_siete_e_inactiva_por_defecto(db_session: Session) -> None:
    config = _config()
    db_session.add(config)
    db_session.flush()
    db_session.refresh(config)

    assert (config.id, config.hora_envio, config.activo) == (1, 7, False)


def test_la_configuracion_es_una_sola_fila(db_session: Session) -> None:
    assert _restriccion_al_guardar(db_session, _config(id=2)) == CK_CONFIG_UNA_FILA


@pytest.mark.parametrize("hora", [-1, 20])
def test_hora_de_envio_fuera_de_rango_viola_el_check(db_session: Session, hora: int) -> None:
    assert _restriccion_al_guardar(db_session, _config(hora_envio=hora)) == CK_CONFIG_HORA


@pytest.mark.parametrize(
    ("tabla", "columnas", "valores"),
    [
        ("vacuna", "nombre_comercial, fecha_aplicacion", "'X', :fecha"),
        (
            "antirrabica",
            "marca_comercial, principio_activo, fecha_administracion, dosis",
            "'X', 'Y', :fecha, '1'",
        ),
        (
            "desparasitacion",
            "tipo, marca_comercial, principio_activo, fecha_administracion, dosis",
            "'interna', 'X', 'Y', :fecha, '1'",
        ),
        (
            "consulta",
            "veterinario_id, motivo_consulta, fecha_consulta",
            ":veterinario, 'X', :fecha",
        ),
    ],
)
def test_lo_cargado_antes_de_migrar_no_se_recuerda(
    db_session: Session, paciente: Paciente, tabla: str, columnas: str, valores: str
) -> None:
    # Las filas que ya existían toman el valor por defecto de la columna en la base.
    veterinario = Usuario(username="vet", nombre="Vet", password_hash="x", es_veterinario=True)
    db_session.add(veterinario)
    db_session.flush()

    recuerda = db_session.scalar(
        text(
            f"INSERT INTO {tabla} (paciente_id, {columnas}) VALUES (:paciente, {valores})"
            " RETURNING enviar_recordatorio"
        ),
        {"paciente": paciente.id, "fecha": APLICADA}
        | ({"veterinario": veterinario.id} if tabla == "consulta" else {}),
    )

    assert recuerda is False
