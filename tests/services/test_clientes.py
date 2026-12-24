from collections.abc import Callable

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import ClienteDuplicado, NoEncontrado, PermisoDenegado
from docvet.models.cliente import Cliente
from docvet.models.usuario import Usuario
from docvet.services.clientes import (
    crear_cliente,
    dar_de_baja_cliente,
    editar_cliente,
    obtener_cliente,
    reactivar_cliente,
)
from docvet.services.esquemas import DatosCliente
from docvet.services.usuarios import asignar_permisos, dar_de_baja
from tests.services.conftest import DATOS_CLIENTE

ConPermisos = Callable[..., Usuario]


# --- Alta ---


def test_crear_cliente_con_permiso_registra_auditoria(
    db_session: Session, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLIENTES_EDITAR)

    cliente = crear_cliente(db_session, empleado, DATOS_CLIENTE)

    assert cliente.id is not None
    assert cliente.apellido == "Pérez"
    assert cliente.activo is True
    assert cliente.created_by == cliente.updated_by == empleado.id


def test_crear_cliente_sin_permiso_lanza_permiso_denegado(
    db_session: Session, empleado: Usuario
) -> None:
    with pytest.raises(PermisoDenegado):
        crear_cliente(db_session, empleado, DATOS_CLIENTE)


def test_el_propietario_crea_clientes_sin_permisos_asignados(
    db_session: Session, propietario: Usuario
) -> None:
    cliente = crear_cliente(db_session, propietario, DATOS_CLIENTE)

    assert cliente.created_by == propietario.id


def test_el_dni_se_guarda_solo_con_digitos(db_session: Session, propietario: Usuario) -> None:
    datos = DatosCliente(nombre="Ana", apellido="Gómez", dni_cuit="20-12345678-9")

    cliente = crear_cliente(db_session, propietario, datos)

    assert cliente.dni_cuit == "20123456789"


def test_dni_repetido_lanza_cliente_duplicado_y_la_sesion_sigue_usable(
    db_session: Session, propietario: Usuario
) -> None:
    crear_cliente(db_session, propietario, DatosCliente(nombre="A", apellido="B", dni_cuit="123"))

    with pytest.raises(ClienteDuplicado):
        crear_cliente(
            db_session, propietario, DatosCliente(nombre="C", apellido="D", dni_cuit="1-2-3")
        )

    otro = crear_cliente(db_session, propietario, DatosCliente(nombre="E", apellido="F"))
    assert otro.id is not None


def test_editar_con_el_dni_de_otro_cliente_lanza_cliente_duplicado(
    db_session: Session, propietario: Usuario
) -> None:
    crear_cliente(db_session, propietario, DatosCliente(nombre="A", apellido="B", dni_cuit="123"))
    otro = crear_cliente(db_session, propietario, DatosCliente(nombre="C", apellido="D"))

    with pytest.raises(ClienteDuplicado):
        editar_cliente(
            db_session, propietario, otro.id, DatosCliente(nombre="C", apellido="D", dni_cuit="123")
        )


def test_textos_vacios_se_guardan_como_none(db_session: Session, propietario: Usuario) -> None:
    datos = DatosCliente(nombre="Ana", apellido="Gómez", dni_cuit="  ", correo="", calle="   ")

    primero = crear_cliente(db_session, propietario, datos)
    segundo = crear_cliente(db_session, propietario, datos)

    assert primero.dni_cuit is None
    assert primero.correo is None
    assert primero.calle is None
    assert segundo.id != primero.id


def test_los_textos_se_recortan(db_session: Session, propietario: Usuario) -> None:
    datos = DatosCliente(nombre="  Ana ", apellido=" Gómez", localidad=" Córdoba  ")

    cliente = crear_cliente(db_session, propietario, datos)

    assert (cliente.nombre, cliente.apellido, cliente.localidad) == ("Ana", "Gómez", "Córdoba")


def test_correo_invalido_lanza_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosCliente(nombre="Ana", apellido="Gómez", correo="sin-arroba")


def test_dni_con_mas_de_11_digitos_lanza_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosCliente(nombre="Ana", apellido="Gómez", dni_cuit="123456789012")


def test_texto_demasiado_largo_lanza_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosCliente(nombre="Ana", apellido="Gómez", cp="12345678901")


def test_apellido_vacio_lanza_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosCliente(nombre="Ana", apellido="  ")


# --- Edición, baja y reactivación ---


def test_editar_cliente_reemplaza_los_datos_y_actualiza_updated_by(
    db_session: Session, cliente: Cliente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLIENTES_EDITAR)
    nuevos = DatosCliente(nombre="María José", apellido="Pérez", correo="mj@example.com")

    editado = editar_cliente(db_session, empleado, cliente.id, nuevos)

    assert editado.nombre == "María José"
    assert editado.correo == "mj@example.com"
    assert editado.telefono is None
    assert editado.updated_by == empleado.id
    assert editado.created_by != empleado.id


def test_editar_cliente_guarda_canales_y_marcas(
    db_session: Session, propietario: Usuario, cliente: Cliente
) -> None:
    nuevos = DatosCliente(
        nombre="María",
        apellido="Pérez",
        telefono="+598 99 123 456",
        telefono_internacional=True,
        telefono_alternativo="+595 981 123 456",
        telefono_alternativo_internacional=True,
        recordatorios_por_correo=True,
        recordatorios_por_whatsapp=True,
    )

    editar_cliente(db_session, propietario, cliente.id, nuevos)
    db_session.expire_all()

    guardado = db_session.get(Cliente, cliente.id)
    assert guardado is not None
    assert guardado.recordatorios_por_correo is True
    assert guardado.recordatorios_por_whatsapp is True
    assert guardado.telefono_internacional is True
    assert guardado.telefono_alternativo_internacional is True


def test_editar_no_cambia_el_estado_de_baja(
    db_session: Session, propietario: Usuario, cliente: Cliente
) -> None:
    dar_de_baja_cliente(db_session, propietario, cliente.id, "Se mudó")

    editado = editar_cliente(db_session, propietario, cliente.id, DATOS_CLIENTE)

    assert editado.activo is False
    assert editado.motivo_baja == "Se mudó"


def test_editar_sin_permiso_lanza_permiso_denegado(
    db_session: Session, empleado: Usuario, cliente: Cliente
) -> None:
    with pytest.raises(PermisoDenegado):
        editar_cliente(db_session, empleado, cliente.id, DATOS_CLIENTE)


def test_dar_de_baja_con_motivo_y_reactivar(
    db_session: Session, cliente: Cliente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLIENTES_EDITAR)

    dado_de_baja = dar_de_baja_cliente(db_session, empleado, cliente.id, "  Se mudó ")
    assert dado_de_baja.activo is False
    assert dado_de_baja.motivo_baja == "Se mudó"
    assert dado_de_baja.updated_by == empleado.id

    reactivado = reactivar_cliente(db_session, empleado, cliente.id)
    assert reactivado.activo is True
    assert reactivado.motivo_baja is None


def test_dar_de_baja_sin_motivo(
    db_session: Session, propietario: Usuario, cliente: Cliente
) -> None:
    dado_de_baja = dar_de_baja_cliente(db_session, propietario, cliente.id, "   ")

    assert dado_de_baja.activo is False
    assert dado_de_baja.motivo_baja is None


def test_dar_de_baja_sin_permiso_lanza_permiso_denegado(
    db_session: Session, empleado: Usuario, cliente: Cliente
) -> None:
    with pytest.raises(PermisoDenegado):
        dar_de_baja_cliente(db_session, empleado, cliente.id)


@pytest.mark.parametrize("operacion", ["editar", "baja", "reactivar"])
def test_operar_sobre_un_cliente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario, operacion: str
) -> None:
    acciones = {
        "editar": lambda: editar_cliente(db_session, propietario, 999_999, DATOS_CLIENTE),
        "baja": lambda: dar_de_baja_cliente(db_session, propietario, 999_999),
        "reactivar": lambda: reactivar_cliente(db_session, propietario, 999_999),
    }

    with pytest.raises(NoEncontrado):
        acciones[operacion]()


# --- Lectura ---


def test_cualquier_usuario_activo_puede_leer_un_cliente(
    db_session: Session, empleado: Usuario, cliente: Cliente
) -> None:
    assert obtener_cliente(db_session, empleado, cliente.id) is cliente


def test_obtener_cliente_dado_de_baja(
    db_session: Session, propietario: Usuario, cliente: Cliente
) -> None:
    dar_de_baja_cliente(db_session, propietario, cliente.id)

    assert obtener_cliente(db_session, propietario, cliente.id).activo is False


def test_obtener_cliente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        obtener_cliente(db_session, propietario, 999_999)


def test_un_usuario_dado_de_baja_no_puede_leer_clientes(
    db_session: Session, propietario: Usuario, empleado: Usuario, cliente: Cliente
) -> None:
    dar_de_baja(db_session, propietario, empleado.id)

    with pytest.raises(PermisoDenegado):
        obtener_cliente(db_session, empleado, cliente.id)


def test_el_permiso_quitado_desde_otra_pc_rige_de_inmediato(
    db_session: Session, propietario: Usuario, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLIENTES_EDITAR)
    asignar_permisos(db_session, propietario, empleado.id, [])

    with pytest.raises(PermisoDenegado):
        crear_cliente(db_session, empleado, DATOS_CLIENTE)
