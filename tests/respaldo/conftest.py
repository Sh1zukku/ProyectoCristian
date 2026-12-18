"""Base aparte con datos reales para las pruebas de copia y restauración."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from docvet.db.migraciones import actualizar_a_head
from docvet.models.estudios import TipoEstudio
from docvet.services.adjuntos import agregar_adjunto, anular_adjunto, eliminar_adjunto
from docvet.services.autenticacion import crear_propietario_inicial
from docvet.services.clientes import crear_cliente
from docvet.services.esquemas import DatosCliente, DatosEstudio, DatosPaciente, NuevoUsuario
from docvet.services.estudios import registrar_estudio
from docvet.services.pacientes import crear_paciente
from tests.conftest import crear_base_aparte

CONTENIDO_DE_PRUEBA = b"%PDF-1.4 contenido-secreto-del-informe " + b"0123456789" * 50
MAX_BYTES = 1024 * 1024


@dataclass(frozen=True)
class BaseConDatos:
    url: str
    engine: Engine
    propietario_id: int
    paciente_id: int
    estudio_id: int


@pytest.fixture
def base_con_datos(test_database_url: str, engine: Engine) -> Iterator[BaseConDatos]:
    """Base migrada con un cliente, un animal, un estudio y dos adjuntos (uno eliminado)."""
    with crear_base_aparte(test_database_url, "docvet_copia_test") as (base, url):
        actualizar_a_head(url)
        with Session(base) as session:
            propietario = crear_propietario_inicial(
                session, NuevoUsuario(username="dueno", nombre="Dra. Vet", clave="clave-dueno")
            ).propietario
            cliente = crear_cliente(
                session, propietario, DatosCliente(nombre="María", apellido="Pérez")
            )
            paciente = crear_paciente(
                session, propietario, cliente.id, DatosPaciente(nombre="Firulais", especie="Perro")
            )
            estudio = registrar_estudio(
                session,
                propietario,
                paciente.id,
                DatosEstudio(
                    tipo=TipoEstudio.LABORATORIO, fecha=date(2026, 12, 5), descripcion="Hemograma"
                ),
            )
            agregar_adjunto(
                session,
                propietario,
                estudio.id,
                "informe.pdf",
                CONTENIDO_DE_PRUEBA,
                max_bytes=MAX_BYTES,
            )
            borrado = agregar_adjunto(
                session,
                propietario,
                estudio.id,
                "viejo.pdf",
                b"%PDF-1.4 viejo",
                max_bytes=MAX_BYTES,
            )
            anular_adjunto(session, propietario, borrado.id, "Es de otro paciente")
            eliminar_adjunto(session, propietario, borrado.id, "Pedido del cliente")
            session.commit()
            ids = (propietario.id, paciente.id, estudio.id)
        yield BaseConDatos(url, base, *ids)
