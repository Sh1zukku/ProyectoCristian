from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from docvet.errores import DatosInvalidos, PermisoDenegado
from docvet.models.paciente import Paciente
from docvet.models.recordatorios import EstadoRecordatorio, Recordatorio
from docvet.models.usuario import Usuario
from docvet.services.config_recordatorios import (
    guardar_config,
    obtener_config,
    regenerar_clave_secreta,
)
from docvet.services.esquemas import DatosRecordatorios, DatosVacuna
from docvet.services.sanidad import registrar_vacuna

URL = "https://script.google.com/macros/s/una/exec"
OTRA_URL = "https://script.google.com/macros/s/otra/exec"
DATOS = DatosRecordatorios(
    activo=True,
    url=URL,
    nombre_veterinaria="Veterinaria San Roque",
    telefono="351 555-1234",
    hora_envio=7,
)


def test_la_primera_vez_se_crea_inactiva_y_con_clave(
    db_session: Session, propietario: Usuario
) -> None:
    config = obtener_config(db_session, propietario)
    clave = config.clave_secreta

    assert (config.activo, config.url, config.hora_envio) == (False, None, 7)
    assert len(clave) >= 40
    assert obtener_config(db_session, propietario).clave_secreta == clave


def test_guardar_y_releer(db_session: Session, propietario: Usuario) -> None:
    guardar_config(db_session, propietario, DATOS)
    db_session.expire_all()

    config = obtener_config(db_session, propietario)

    assert (config.activo, config.url, config.nombre_veterinaria, config.telefono) == (
        True,
        URL,
        "Veterinaria San Roque",
        "351 555-1234",
    )
    assert config.updated_by == propietario.id


def test_solo_el_propietario(db_session: Session, empleado: Usuario) -> None:
    with pytest.raises(PermisoDenegado, match="recordatorios"):
        obtener_config(db_session, empleado)
    with pytest.raises(PermisoDenegado):
        guardar_config(db_session, empleado, DATOS)
    with pytest.raises(PermisoDenegado):
        regenerar_clave_secreta(db_session, empleado)


def test_activar_exige_la_direccion(db_session: Session, propietario: Usuario) -> None:
    with pytest.raises(DatosInvalidos):
        guardar_config(db_session, propietario, DATOS.model_copy(update={"url": None}))

    sin_activar = DATOS.model_copy(update={"url": None, "activo": False})
    assert guardar_config(db_session, propietario, sin_activar).url is None


def test_la_direccion_tiene_que_ser_del_script(db_session: Session, propietario: Usuario) -> None:
    with pytest.raises(DatosInvalidos, match="/exec"):
        guardar_config(db_session, propietario, DATOS.model_copy(update={"url": "https://x.com"}))


@pytest.mark.parametrize("hora", [-1, 20])
def test_hora_fuera_de_rango(hora: int) -> None:
    with pytest.raises(ValidationError):
        DatosRecordatorios(**DATOS.model_dump() | {"hora_envio": hora})


def test_regenerar_la_clave(db_session: Session, propietario: Usuario) -> None:
    vieja = obtener_config(db_session, propietario).clave_secreta

    assert regenerar_clave_secreta(db_session, propietario).clave_secreta != vieja


@pytest.fixture
def filas(db_session: Session, propietario: Usuario, paciente: Paciente) -> dict[str, Recordatorio]:
    """Un aviso programado y otro enviado, con la configuración ya guardada."""
    guardar_config(db_session, propietario, DATOS)
    filas = {}
    for estado in (EstadoRecordatorio.PROGRAMADO, EstadoRecordatorio.ENVIADO):
        datos = DatosVacuna(nombre_comercial="X", fecha_aplicacion=date(2026, 12, 1))
        vacuna = registrar_vacuna(db_session, propietario, paciente.id, datos)
        filas[estado.value] = Recordatorio(
            vacuna_id=vacuna.id, fecha=date(2027, 1, 12), estado=estado, huella="h"
        )
    db_session.add_all(filas.values())
    db_session.flush()
    return filas


@pytest.mark.parametrize("cambio", [{"url": OTRA_URL}, {"activo": False}])
def test_cambiar_de_cuenta_o_desactivar_deja_lo_programado_pendiente(
    db_session: Session, propietario: Usuario, filas: dict[str, Recordatorio], cambio: dict
) -> None:
    guardar_config(db_session, propietario, DATOS.model_copy(update=cambio))
    db_session.expire_all()

    programado, enviado = filas["programado"], filas["enviado"]
    assert (programado.estado, programado.huella) == (EstadoRecordatorio.PENDIENTE, None)
    assert (enviado.estado, enviado.huella) == (EstadoRecordatorio.ENVIADO, "h")


def test_cambiar_otros_datos_no_reprograma(
    db_session: Session, propietario: Usuario, filas: dict[str, Recordatorio]
) -> None:
    datos = DATOS.model_copy(update={"telefono": None, "hora_envio": 9})

    guardar_config(db_session, propietario, datos)
    db_session.expire_all()

    assert filas["programado"].estado is EstadoRecordatorio.PROGRAMADO
