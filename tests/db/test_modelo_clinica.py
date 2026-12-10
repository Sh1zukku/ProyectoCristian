from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.db.restricciones import restriccion_violada
from docvet.models.cliente import Cliente
from docvet.models.clinica import (
    CK_CONSULTA_ANULACION,
    CK_CONSULTA_CONTROL,
    CK_CONSULTA_MEDICIONES,
    CK_SISTEMA_HALLAZGOS,
    Consulta,
    ConsultaSistema,
    EstadoSistema,
    SistemaCorporal,
)
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario

HOY = date(2026, 12, 10)


@pytest.fixture
def paciente(db_session: Session) -> Paciente:
    cliente = Cliente(nombre="María", apellido="Pérez")
    paciente = Paciente(nombre="Firulais", especie="Canino", cliente=cliente)
    db_session.add(paciente)
    db_session.flush()
    return paciente


@pytest.fixture
def veterinario(db_session: Session) -> Usuario:
    usuario = Usuario(username="vet", nombre="Dra. Vet", password_hash="x", es_veterinario=True)
    db_session.add(usuario)
    db_session.flush()
    return usuario


def _consulta(paciente: Paciente, veterinario: Usuario, **datos: object) -> Consulta:
    return Consulta(
        paciente=paciente,
        veterinario=veterinario,
        fecha_consulta=HOY,
        motivo_consulta="Vómitos",
        **datos,
    )


def _violacion(db_session: Session) -> str | None:
    with pytest.raises(IntegrityError) as error:
        db_session.flush()
    return restriccion_violada(error.value)


def test_consulta_minima_se_guarda_con_version_1_y_no_anulada(
    db_session: Session, paciente: Paciente, veterinario: Usuario
) -> None:
    consulta = _consulta(paciente, veterinario)
    db_session.add(consulta)
    db_session.flush()
    db_session.expire_all()

    leida = db_session.get(Consulta, consulta.id)

    assert leida is not None
    assert leida.version == 1
    assert leida.anulado is False
    assert leida.veterinario.nombre == "Dra. Vet"
    assert leida.sistemas == []


def test_fecha_control_igual_a_la_consulta_viola_ck_consulta_control(
    db_session: Session, paciente: Paciente, veterinario: Usuario
) -> None:
    db_session.add(_consulta(paciente, veterinario, fecha_control=HOY))

    assert _violacion(db_session) == CK_CONSULTA_CONTROL


def test_peso_cero_viola_ck_consulta_mediciones(
    db_session: Session, paciente: Paciente, veterinario: Usuario
) -> None:
    db_session.add(_consulta(paciente, veterinario, peso_kg=Decimal(0)))

    assert _violacion(db_session) == CK_CONSULTA_MEDICIONES


def test_tllc_cero_es_valido(db_session: Session, paciente: Paciente, veterinario: Usuario) -> None:
    consulta = _consulta(paciente, veterinario, tllc_seg=Decimal(0))
    db_session.add(consulta)
    db_session.flush()

    assert consulta.id is not None


def test_consulta_anulada_sin_motivo_viola_ck_consulta_anulacion(
    db_session: Session, paciente: Paciente, veterinario: Usuario
) -> None:
    db_session.add(_consulta(paciente, veterinario, anulado=True))

    assert _violacion(db_session) == CK_CONSULTA_ANULACION


def test_sistema_anormal_sin_hallazgos_viola_ck_sistema_hallazgos(
    db_session: Session, paciente: Paciente, veterinario: Usuario
) -> None:
    consulta = _consulta(paciente, veterinario)
    consulta.sistemas.append(
        ConsultaSistema(sistema=SistemaCorporal.OIDOS, estado=EstadoSistema.ANORMAL)
    )
    db_session.add(consulta)

    assert _violacion(db_session) == CK_SISTEMA_HALLAZGOS


def test_dos_filas_del_mismo_sistema_en_una_consulta_fallan(
    db_session: Session, paciente: Paciente, veterinario: Usuario
) -> None:
    consulta = _consulta(paciente, veterinario)
    db_session.add(consulta)
    db_session.flush()
    insertar = text(
        "INSERT INTO consulta_sistema (consulta_id, sistema, estado) VALUES (:id, 'ojos', 'normal')"
    )
    db_session.execute(insertar, {"id": consulta.id})

    with pytest.raises(IntegrityError):
        db_session.execute(insertar, {"id": consulta.id})


def test_estado_invalido_viola_su_check(
    db_session: Session, paciente: Paciente, veterinario: Usuario
) -> None:
    consulta = _consulta(paciente, veterinario)
    db_session.add(consulta)
    db_session.flush()

    with pytest.raises(IntegrityError) as error:
        db_session.execute(
            text(
                "INSERT INTO consulta_sistema (consulta_id, sistema, estado)"
                " VALUES (:id, 'ojos', 'raro')"
            ),
            {"id": consulta.id},
        )

    assert restriccion_violada(error.value) == "ck_consulta_sistema_estado_sistema_valido"


def test_sistemas_en_orden_respeta_el_catalogo(
    db_session: Session, paciente: Paciente, veterinario: Usuario
) -> None:
    consulta = _consulta(paciente, veterinario)
    for sistema in reversed(SistemaCorporal):
        consulta.sistemas.append(ConsultaSistema(sistema=sistema, estado=EstadoSistema.NORMAL))
    db_session.add(consulta)
    db_session.flush()
    db_session.expire_all()

    leida = db_session.get(Consulta, consulta.id)

    assert leida is not None
    assert [fila.sistema for fila in leida.sistemas_en_orden] == list(SistemaCorporal)


def test_etiquetas_de_los_sistemas() -> None:
    assert len(SistemaCorporal) == 12
    assert SistemaCorporal.BOCA_DIENTES.etiqueta == "Boca y dientes"
    assert SistemaCorporal.MUSCULOESQUELETICO.etiqueta == "Musculoesquelético"
