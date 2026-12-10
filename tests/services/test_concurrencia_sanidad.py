"""Varios puestos contra la misma base: registrar en la sanidad y marcar el
fallecimiento se serializan bloqueando la fila del paciente.

Estos tests confirman datos de verdad (dos conexiones), así que limpian las
tablas al terminar.
"""

from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from docvet.models.usuario import Usuario
from docvet.services.autenticacion import crear_propietario_inicial
from docvet.services.clientes import crear_cliente
from docvet.services.esquemas import DatosCliente, DatosVacuna
from docvet.services.pacientes import crear_paciente, editar_paciente, marcar_fallecido
from docvet.services.sanidad import registrar_vacuna
from tests.services.conftest import DATOS_PROPIETARIO, FIRULAIS

VACUNA = DatosVacuna(nombre_comercial="Nobivac", fecha_aplicacion=date(2026, 12, 5))


@pytest.fixture
def datos_confirmados(engine: Engine) -> Iterator[tuple[int, int]]:
    """Propietario y paciente confirmados en la base. Devuelve (actor_id, paciente_id)."""
    try:
        with Session(engine) as session:
            propietario = crear_propietario_inicial(session, DATOS_PROPIETARIO).propietario
            cliente = crear_cliente(
                session, propietario, DatosCliente(nombre="María", apellido="Pérez")
            )
            paciente = crear_paciente(session, propietario, cliente.id, FIRULAIS)
            ids = (propietario.id, paciente.id)
            session.commit()
        yield ids
    finally:
        with engine.begin() as conexion:
            conexion.execute(text("TRUNCATE usuario, cliente RESTART IDENTITY CASCADE"))


def _bloqueada(session: Session) -> None:
    """Hace que la sesión falle enseguida si espera un bloqueo."""
    session.execute(text("SET LOCAL lock_timeout = '300ms'"))


def test_marcar_fallecido_espera_a_un_registro_en_curso(
    engine: Engine, datos_confirmados: tuple[int, int]
) -> None:
    actor_id, paciente_id = datos_confirmados
    with Session(engine) as puesto_a, Session(engine) as puesto_b:
        registrar_vacuna(puesto_b, puesto_b.get_one(Usuario, actor_id), paciente_id, VACUNA)

        _bloqueada(puesto_a)
        with pytest.raises(OperationalError, match="lock timeout"):
            marcar_fallecido(
                puesto_a, puesto_a.get_one(Usuario, actor_id), paciente_id, fecha=date(2026, 12, 1)
            )


def test_registrar_espera_a_un_fallecimiento_en_curso(
    engine: Engine, datos_confirmados: tuple[int, int]
) -> None:
    actor_id, paciente_id = datos_confirmados
    with Session(engine) as puesto_a, Session(engine) as puesto_b:
        marcar_fallecido(
            puesto_a, puesto_a.get_one(Usuario, actor_id), paciente_id, fecha=date(2026, 12, 1)
        )

        _bloqueada(puesto_b)
        with pytest.raises(OperationalError, match="lock timeout"):
            registrar_vacuna(puesto_b, puesto_b.get_one(Usuario, actor_id), paciente_id, VACUNA)


def test_editar_nacimiento_espera_a_un_registro_en_curso(
    engine: Engine, datos_confirmados: tuple[int, int]
) -> None:
    actor_id, paciente_id = datos_confirmados
    with Session(engine) as puesto_a, Session(engine) as puesto_b:
        registrar_vacuna(puesto_b, puesto_b.get_one(Usuario, actor_id), paciente_id, VACUNA)

        _bloqueada(puesto_a)
        datos = FIRULAIS.model_copy(update={"fecha_nacimiento": date(2026, 12, 6)})
        with pytest.raises(OperationalError, match="lock timeout"):
            editar_paciente(puesto_a, puesto_a.get_one(Usuario, actor_id), paciente_id, datos)
