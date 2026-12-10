from datetime import UTC, date, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.db.restricciones import restriccion_violada
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.sanidad import (
    CK_ANTIRRABICA_ANULACION,
    CK_ANTIRRABICA_PROXIMA,
    CK_DESPARASITACION_ANULACION,
    CK_DESPARASITACION_PROXIMA,
    CK_VACUNA_ANULACION,
    CK_VACUNA_PROXIMA,
    Antirrabica,
    Desparasitacion,
    TipoDesparasitacion,
    Vacuna,
)

HOY = date(2026, 12, 10)


@pytest.fixture
def paciente(db_session: Session) -> Paciente:
    cliente = Cliente(nombre="María", apellido="Pérez")
    paciente = Paciente(nombre="Firulais", especie="Canino", cliente=cliente)
    db_session.add(paciente)
    db_session.flush()
    return paciente


def _vacuna(paciente: Paciente, **datos: object) -> Vacuna:
    return Vacuna(paciente=paciente, nombre_comercial="Nobivac", fecha_aplicacion=HOY, **datos)


def _antirrabica(paciente: Paciente, **datos: object) -> Antirrabica:
    return Antirrabica(
        paciente=paciente,
        marca_comercial="Rabisin",
        principio_activo="Virus inactivado",
        fecha_administracion=HOY,
        dosis="1 ml",
        **datos,
    )


def _desparasitacion(paciente: Paciente, **datos: object) -> Desparasitacion:
    return Desparasitacion(
        paciente=paciente,
        tipo=TipoDesparasitacion.INTERNA,
        marca_comercial="Total Full",
        principio_activo="Praziquantel",
        fecha_administracion=HOY,
        dosis="1 comprimido",
        **datos,
    )


# (fábrica, campo de la próxima fecha, CHECK de próxima fecha, CHECK de anulación)
TIPOS = [
    pytest.param(
        _vacuna, "fecha_proxima_dosis", CK_VACUNA_PROXIMA, CK_VACUNA_ANULACION, id="vacuna"
    ),
    pytest.param(
        _antirrabica,
        "fecha_proximo_refuerzo",
        CK_ANTIRRABICA_PROXIMA,
        CK_ANTIRRABICA_ANULACION,
        id="antirrabica",
    ),
    pytest.param(
        _desparasitacion,
        "fecha_proximo_tratamiento",
        CK_DESPARASITACION_PROXIMA,
        CK_DESPARASITACION_ANULACION,
        id="desparasitacion",
    ),
]


def test_una_vacuna_se_guarda_con_los_opcionales_vacios(
    db_session: Session, paciente: Paciente
) -> None:
    vacuna = _vacuna(paciente)
    db_session.add(vacuna)
    db_session.flush()
    db_session.expire_all()

    leida = db_session.get(Vacuna, vacuna.id)

    assert leida is not None
    assert leida.anulado is False
    assert (leida.laboratorio, leida.numero_lote, leida.fecha_proxima_dosis) == (None, None, None)
    assert leida.paciente.nombre == "Firulais"


@pytest.mark.parametrize(("fabrica", "campo", "ck_proxima", "ck_anulacion"), TIPOS)
def test_proxima_fecha_igual_a_la_aplicacion_viola_el_check(
    db_session: Session, paciente: Paciente, fabrica, campo, ck_proxima, ck_anulacion
) -> None:
    db_session.add(fabrica(paciente, **{campo: HOY}))

    with pytest.raises(IntegrityError) as error:
        db_session.flush()

    assert restriccion_violada(error.value) == ck_proxima


@pytest.mark.parametrize(("fabrica", "campo", "ck_proxima", "ck_anulacion"), TIPOS)
def test_anulado_sin_motivo_viola_el_check(
    db_session: Session, paciente: Paciente, fabrica, campo, ck_proxima, ck_anulacion
) -> None:
    db_session.add(fabrica(paciente, anulado=True))

    with pytest.raises(IntegrityError) as error:
        db_session.flush()

    assert restriccion_violada(error.value) == ck_anulacion


def test_motivo_sin_marcar_anulado_viola_el_check(db_session: Session, paciente: Paciente) -> None:
    db_session.add(
        _vacuna(
            paciente,
            anulado=False,
            motivo_anulacion="Error de carga",
            anulado_at=datetime.now(UTC),
        )
    )

    with pytest.raises(IntegrityError) as error:
        db_session.flush()

    assert restriccion_violada(error.value) == CK_VACUNA_ANULACION


def test_tipo_de_desparasitacion_invalido_viola_el_check(
    db_session: Session, paciente: Paciente
) -> None:
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO desparasitacion (paciente_id, tipo, marca_comercial,"
                " principio_activo, fecha_administracion, dosis)"
                " VALUES (:paciente_id, 'otro', 'X', 'Y', :fecha, '1')"
            ),
            {"paciente_id": paciente.id, "fecha": HOY},
        )
