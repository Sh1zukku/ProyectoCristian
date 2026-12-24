from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.db.restricciones import restriccion_violada
from docvet.models.cliente import UQ_DNI_CUIT, Cliente
from docvet.models.paciente import CK_EDAD_UNICA, CK_FALLECIMIENTO, Paciente, Sexo


def _cliente(**datos: object) -> Cliente:
    return Cliente(nombre="María", apellido="Pérez", **datos)


def test_un_cliente_con_animales_se_guarda_y_se_lee(db_session: Session) -> None:
    cliente = _cliente()
    cliente.pacientes.append(Paciente(nombre="Tom", especie="Felino"))
    cliente.pacientes.append(Paciente(nombre="Firulais", especie="Canino"))
    db_session.add(cliente)
    db_session.flush()
    db_session.expire_all()

    leido = db_session.get(Cliente, cliente.id)

    assert leido is not None
    assert [paciente.nombre for paciente in leido.pacientes] == ["Firulais", "Tom"]


def test_el_dni_cuit_no_se_repite(db_session: Session) -> None:
    db_session.add(_cliente(dni_cuit="20123456789"))
    db_session.flush()
    db_session.add(_cliente(dni_cuit="20123456789"))

    with pytest.raises(IntegrityError) as error:
        db_session.flush()

    assert restriccion_violada(error.value) == UQ_DNI_CUIT


def test_varios_clientes_sin_dni_conviven(db_session: Session) -> None:
    db_session.add_all([_cliente(dni_cuit=None), _cliente(dni_cuit=None)])

    db_session.flush()


def test_paciente_no_admite_fecha_de_nacimiento_y_edad_declarada(db_session: Session) -> None:
    cliente = _cliente()
    cliente.pacientes.append(
        Paciente(
            nombre="Tom",
            especie="Felino",
            fecha_nacimiento=date(2020, 1, 1),
            edad_declarada_anios=2,
            edad_declarada_fecha=date(2025, 1, 1),
        )
    )
    db_session.add(cliente)

    with pytest.raises(IntegrityError) as error:
        db_session.flush()

    assert restriccion_violada(error.value) == CK_EDAD_UNICA


def test_paciente_rechaza_sexo_invalido(db_session: Session) -> None:
    cliente = _cliente()
    db_session.add(cliente)
    db_session.flush()

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO paciente (cliente_id, nombre, especie, sexo) "
                "VALUES (:cliente_id, 'Tom', 'Felino', 'otro')"
            ),
            {"cliente_id": cliente.id},
        )


def test_paciente_rechaza_meses_declarados_fuera_de_rango(db_session: Session) -> None:
    cliente = _cliente()
    cliente.pacientes.append(
        Paciente(
            nombre="Tom",
            especie="Felino",
            edad_declarada_anios=1,
            edad_declarada_meses=12,
            edad_declarada_fecha=date(2025, 1, 1),
        )
    )
    db_session.add(cliente)

    with pytest.raises(IntegrityError):
        db_session.flush()


def test_el_paciente_nuevo_esta_activo_y_no_fallecido(db_session: Session) -> None:
    cliente = _cliente()
    paciente = Paciente(nombre="Tom", especie="Felino")
    cliente.pacientes.append(paciente)
    db_session.add(cliente)
    db_session.flush()
    db_session.refresh(paciente)
    db_session.refresh(cliente)

    assert cliente.activo is True
    assert paciente.activo is True
    assert paciente.fallecido is False
    assert paciente.sexo is Sexo.DESCONOCIDO


def test_unaccent_esta_disponible(db_session: Session) -> None:
    assert db_session.scalar(text("SELECT unaccent('Pérez')")) == "Perez"


@pytest.mark.parametrize(
    ("fallecido", "fecha_fallecimiento"),
    [(True, None), (False, date(2026, 1, 1))],
)
def test_fallecido_y_fecha_de_fallecimiento_van_juntos(
    db_session: Session, fallecido: bool, fecha_fallecimiento: date | None
) -> None:
    cliente = _cliente()
    cliente.pacientes.append(
        Paciente(
            nombre="Tom",
            especie="Felino",
            fallecido=fallecido,
            fecha_fallecimiento=fecha_fallecimiento,
        )
    )
    db_session.add(cliente)

    with pytest.raises(IntegrityError) as error:
        db_session.flush()

    assert restriccion_violada(error.value) == CK_FALLECIMIENTO


def test_cliente_nuevo_no_acepta_recordatorios(db_session: Session) -> None:
    cliente = _cliente()
    db_session.add(cliente)
    db_session.flush()
    db_session.refresh(cliente)

    assert cliente.recordatorios_por_correo is False
    assert cliente.recordatorios_por_whatsapp is False
    assert cliente.telefono_internacional is False
    assert cliente.telefono_alternativo_internacional is False
    assert cliente.acepta_recordatorios is False

    cliente.recordatorios_por_whatsapp = True
    assert cliente.acepta_recordatorios is True
