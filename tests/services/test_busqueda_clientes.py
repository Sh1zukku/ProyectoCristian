import pytest
from sqlalchemy.orm import Session

from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import buscar_clientes, crear_cliente, dar_de_baja_cliente
from docvet.services.esquemas import DatosCliente


@pytest.fixture
def nuevo(db_session: Session, propietario: Usuario):
    def crear(nombre: str, apellido: str, *mascotas: str, **datos: str) -> Cliente:
        cliente = crear_cliente(
            db_session, propietario, DatosCliente(nombre=nombre, apellido=apellido, **datos)
        )
        for mascota in mascotas:
            cliente.pacientes.append(Paciente(nombre=mascota, especie="Canino"))
        db_session.flush()
        return cliente

    return crear


def _ids(clientes: list[Cliente]) -> list[int]:
    return [cliente.id for cliente in clientes]


def test_busca_por_apellido_sin_distinguir_acentos_ni_mayusculas(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    perez = nuevo("María", "Pérez")
    nuevo("Juan", "Gómez")

    assert _ids(buscar_clientes(db_session, propietario, "perez")) == [perez.id]
    assert _ids(buscar_clientes(db_session, propietario, "PÉREZ")) == [perez.id]


def test_busca_por_nombre_parcial(db_session: Session, propietario: Usuario, nuevo) -> None:
    maria = nuevo("María", "Pérez")
    nuevo("Juan", "Gómez")

    assert _ids(buscar_clientes(db_session, propietario, "marí")) == [maria.id]


def test_busca_por_nombre_de_mascota(db_session: Session, propietario: Usuario, nuevo) -> None:
    duenio = nuevo("María", "Pérez", "Firulais")
    nuevo("Juan", "Gómez", "Tom")

    assert _ids(buscar_clientes(db_session, propietario, "firulais")) == [duenio.id]


def test_un_cliente_con_dos_mascotas_que_coinciden_aparece_una_vez(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    duenio = nuevo("María", "Pérez", "Luna", "Lunita")

    assert _ids(buscar_clientes(db_session, propietario, "luna")) == [duenio.id]


def test_busca_por_telefono_ignorando_simbolos(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    cliente = nuevo("María", "Pérez", telefono="351 555-1234")
    alternativo = nuevo("Juan", "Gómez", telefono_alternativo="(0351) 777-9876")

    assert _ids(buscar_clientes(db_session, propietario, "5551234")) == [cliente.id]
    assert _ids(buscar_clientes(db_session, propietario, "555-12")) == [cliente.id]
    assert _ids(buscar_clientes(db_session, propietario, "7779876")) == [alternativo.id]


def test_menos_de_tres_digitos_no_busca_por_telefono(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    nuevo("María", "Pérez", telefono="351 555-1234")

    assert buscar_clientes(db_session, propietario, "35") == []


def test_comodines_se_toman_literales(db_session: Session, propietario: Usuario, nuevo) -> None:
    nuevo("María", "Pérez")
    nuevo("Ana", "axb")

    assert buscar_clientes(db_session, propietario, "%") == []
    assert buscar_clientes(db_session, propietario, "a_b") == []


def test_barra_invertida_se_toma_literal(db_session: Session, propietario: Usuario, nuevo) -> None:
    nuevo("María", "Pérez")

    assert buscar_clientes(db_session, propietario, "\\") == []


def test_los_clientes_dados_de_baja_no_aparecen_salvo_que_se_pida(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    cliente = nuevo("María", "Pérez")
    dar_de_baja_cliente(db_session, propietario, cliente.id)

    assert buscar_clientes(db_session, propietario, "perez") == []
    assert _ids(buscar_clientes(db_session, propietario, "perez", incluir_inactivos=True)) == [
        cliente.id
    ]


def test_texto_vacio_devuelve_los_activos_ordenados_con_limite(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    c = nuevo("Carla", "Zapata")
    a = nuevo("Ana", "Álvarez")
    b = nuevo("Beto", "Gómez")
    dado_de_baja = nuevo("Dani", "Acosta")
    dar_de_baja_cliente(db_session, propietario, dado_de_baja.id)

    assert _ids(buscar_clientes(db_session, propietario, "  ")) == [a.id, b.id, c.id]
    assert _ids(buscar_clientes(db_session, propietario, "", limite=2)) == [a.id, b.id]


def test_el_orden_ignora_acentos_y_mayusculas(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    zeta = nuevo("Ana", "Zapata")
    alvarez = nuevo("Ana", "álvarez")
    perez = nuevo("Ana", "Pérez")

    assert _ids(buscar_clientes(db_session, propietario, "")) == [alvarez.id, perez.id, zeta.id]


def test_cualquier_usuario_activo_puede_buscar(
    db_session: Session, empleado: Usuario, nuevo
) -> None:
    cliente = nuevo("María", "Pérez")

    assert _ids(buscar_clientes(db_session, empleado, "pérez")) == [cliente.id]


def test_busca_por_nombre_y_apellido_juntos_en_cualquier_orden(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    maria = nuevo("María", "Pérez")
    nuevo("María", "Gómez")
    nuevo("Juan", "Pérez")

    assert _ids(buscar_clientes(db_session, propietario, "maria perez")) == [maria.id]
    assert _ids(buscar_clientes(db_session, propietario, "Pérez  María")) == [maria.id]


def test_busca_por_apellido_y_nombre_de_mascota(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    duenio = nuevo("María", "Pérez", "Firulais")
    nuevo("Juan", "Pérez", "Tom")

    assert _ids(buscar_clientes(db_session, propietario, "perez firulais")) == [duenio.id]


def test_telefono_con_espacios_sigue_buscando_por_todos_los_digitos(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    cliente = nuevo("María", "Pérez", telefono="351 555-1234")

    assert _ids(buscar_clientes(db_session, propietario, "555 12")) == [cliente.id]


def test_busca_por_dni_cuit_ignorando_simbolos(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    cliente = nuevo("María", "Pérez", dni_cuit="27-12345678-4")
    nuevo("Juan", "Gómez", dni_cuit="20999888")

    assert _ids(buscar_clientes(db_session, propietario, "27-12345678-4")) == [cliente.id]
    assert _ids(buscar_clientes(db_session, propietario, "12.345.678")) == [cliente.id]
    assert _ids(buscar_clientes(db_session, propietario, "perez 12345678")) == [cliente.id]


def test_menos_de_tres_digitos_no_busca_por_dni(
    db_session: Session, propietario: Usuario, nuevo
) -> None:
    nuevo("María", "Pérez", dni_cuit="27123456784")

    assert buscar_clientes(db_session, propietario, "27") == []
