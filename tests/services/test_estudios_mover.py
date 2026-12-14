"""Mover un estudio a otro paciente, dejando constancia de cada movimiento."""

from collections.abc import Callable
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import (
    DatosInvalidos,
    EstudioModificado,
    NoEncontrado,
    OperacionNoPermitida,
    PermisoDenegado,
)
from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta
from docvet.models.estudios import Estudio, EstudioAdjunto, TipoEstudio
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clientes import crear_cliente
from docvet.services.clinica import anular_consulta, registrar_consulta
from docvet.services.esquemas import DatosCliente, DatosConsulta, DatosEstudio
from docvet.services.estudios import anular_estudio, mover_estudio, registrar_estudio
from docvet.services.pacientes import crear_paciente, dar_de_baja_paciente, marcar_fallecido
from tests.services.conftest import FIRULAIS

ConPermisos = Callable[..., Usuario]

FECHA = date(2026, 12, 5)
MOTIVO = "Cargado en el animal equivocado"


def _consulta(session: Session, actor: Usuario, paciente: Paciente) -> Consulta:
    datos = DatosConsulta(fecha_consulta=FECHA, veterinario_id=actor.id, motivo_consulta="Control")
    return registrar_consulta(session, actor, paciente.id, datos)


def _estudio(
    session: Session, actor: Usuario, paciente: Paciente, consulta_id: int | None = None
) -> Estudio:
    datos = DatosEstudio(
        tipo=TipoEstudio.RADIOGRAFIA, fecha=FECHA, descripcion="Rx tórax", consulta_id=consulta_id
    )
    return registrar_estudio(session, actor, paciente.id, datos)


@pytest.fixture
def estudio(db_session: Session, propietario: Usuario, paciente: Paciente) -> Estudio:
    return _estudio(db_session, propietario, paciente)


@pytest.fixture
def otro_paciente(db_session: Session, propietario: Usuario) -> Paciente:
    """Un paciente de otro cliente."""
    otro_cliente: Cliente = crear_cliente(
        db_session, propietario, DatosCliente(nombre="José", apellido="Pérez")
    )
    datos = FIRULAIS.model_copy(update={"nombre": "Rocky", "fecha_nacimiento": date(2019, 1, 1)})
    return crear_paciente(db_session, propietario, otro_cliente.id, datos)


def _mover(session: Session, actor: Usuario, estudio: Estudio, destino: int, **extra: object):
    argumentos: dict[str, object] = {"motivo": MOTIVO, "version_esperada": estudio.version}
    return mover_estudio(session, actor, estudio.id, destino, **{**argumentos, **extra})


# --- Movimiento correcto ---


def test_mover_estudio_a_otro_cliente_cambia_paciente_registra_movimiento_y_version(
    db_session: Session,
    paciente: Paciente,
    otro_paciente: Paciente,
    estudio: Estudio,
    con_permisos: ConPermisos,
) -> None:
    empleado = con_permisos(Permiso.ESTUDIOS_EDITAR)

    movido = _mover(db_session, empleado, estudio, otro_paciente.id)

    assert movido.paciente_id == otro_paciente.id
    assert movido.version == 2
    assert movido.updated_by == empleado.id
    [movimiento] = movido.movimientos
    assert movimiento.paciente_origen_id == paciente.id
    assert movimiento.paciente_destino_id == otro_paciente.id
    assert movimiento.motivo == MOTIVO
    assert movimiento.created_by == empleado.id


def test_mover_estudio_vinculado_sin_consulta_destino_queda_sin_consulta_y_guarda_consulta_origen(
    db_session: Session, propietario: Usuario, paciente: Paciente, otro_paciente: Paciente
) -> None:
    consulta = _consulta(db_session, propietario, paciente)
    estudio = _estudio(db_session, propietario, paciente, consulta.id)

    movido = _mover(db_session, propietario, estudio, otro_paciente.id)

    assert movido.consulta_id is None
    [movimiento] = movido.movimientos
    assert movimiento.consulta_origen_id == consulta.id
    assert movimiento.consulta_destino_id is None


def test_mover_estudio_con_consulta_del_destino_la_vincula(
    db_session: Session,
    propietario: Usuario,
    otro_paciente: Paciente,
    estudio: Estudio,
) -> None:
    consulta = _consulta(db_session, propietario, otro_paciente)

    movido = _mover(
        db_session, propietario, estudio, otro_paciente.id, consulta_destino_id=consulta.id
    )

    assert movido.consulta_id == consulta.id
    assert movido.movimientos[0].consulta_destino_id == consulta.id


def test_mover_estudio_dos_veces_guarda_dos_movimientos_en_orden(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    otro_paciente: Paciente,
    estudio: Estudio,
) -> None:
    _mover(db_session, propietario, estudio, otro_paciente.id)
    movido = _mover(db_session, propietario, estudio, paciente.id, motivo="Era el correcto")

    assert movido.paciente_id == paciente.id
    assert movido.version == 3
    assert [(m.paciente_origen_id, m.paciente_destino_id) for m in movido.movimientos] == [
        (paciente.id, otro_paciente.id),
        (otro_paciente.id, paciente.id),
    ]


def test_mover_estudio_conserva_sus_adjuntos(
    db_session: Session, propietario: Usuario, otro_paciente: Paciente, estudio: Estudio
) -> None:
    adjunto = EstudioAdjunto(
        estudio=estudio,
        nombre_archivo="rx.jpg",
        mime_type="image/jpeg",
        tamano_bytes=3,
        sha256="b" * 64,
        contenido=b"abc",
    )
    db_session.add(adjunto)
    db_session.flush()

    movido = _mover(db_session, propietario, estudio, otro_paciente.id)

    assert [a.id for a in movido.adjuntos] == [adjunto.id]


def test_mover_estudio_desde_paciente_dado_de_baja_esta_permitido(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    otro_paciente: Paciente,
    estudio: Estudio,
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id, motivo="Se mudó")

    movido = _mover(db_session, propietario, estudio, otro_paciente.id)

    assert movido.paciente_id == otro_paciente.id


# --- Rechazos por el destino ---


def test_mover_estudio_al_mismo_paciente_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente, estudio: Estudio
) -> None:
    with pytest.raises(DatosInvalidos):
        _mover(db_session, propietario, estudio, paciente.id)


def test_mover_estudio_a_paciente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    with pytest.raises(NoEncontrado):
        _mover(db_session, propietario, estudio, 999_999)


def test_mover_estudio_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario, otro_paciente: Paciente
) -> None:
    with pytest.raises(NoEncontrado):
        mover_estudio(
            db_session, propietario, 999_999, otro_paciente.id, motivo=MOTIVO, version_esperada=1
        )


def test_mover_estudio_a_paciente_dado_de_baja_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, otro_paciente: Paciente, estudio: Estudio
) -> None:
    dar_de_baja_paciente(db_session, propietario, otro_paciente.id, motivo="Se mudó")

    with pytest.raises(OperacionNoPermitida):
        _mover(db_session, propietario, estudio, otro_paciente.id)


def test_mover_estudio_fuera_de_la_vida_del_destino_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, otro_paciente: Paciente, estudio: Estudio
) -> None:
    marcar_fallecido(db_session, propietario, otro_paciente.id, fecha=date(2026, 12, 1))

    with pytest.raises(DatosInvalidos, match="La fecha del estudio"):
        _mover(db_session, propietario, estudio, otro_paciente.id)


# --- Rechazos por la consulta ---


def test_mover_estudio_con_consulta_de_otro_paciente_lanza_datos_invalidos(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    otro_paciente: Paciente,
    estudio: Estudio,
) -> None:
    consulta_del_origen = _consulta(db_session, propietario, paciente)

    with pytest.raises(DatosInvalidos):
        _mover(
            db_session,
            propietario,
            estudio,
            otro_paciente.id,
            consulta_destino_id=consulta_del_origen.id,
        )


def test_mover_estudio_con_consulta_destino_anulada_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, otro_paciente: Paciente, estudio: Estudio
) -> None:
    consulta = _consulta(db_session, propietario, otro_paciente)
    anular_consulta(db_session, propietario, consulta.id, "Error")

    with pytest.raises(DatosInvalidos):
        _mover(db_session, propietario, estudio, otro_paciente.id, consulta_destino_id=consulta.id)


# --- Rechazos por el estudio o el pedido ---


def test_mover_estudio_anulado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, otro_paciente: Paciente, estudio: Estudio
) -> None:
    anular_estudio(db_session, propietario, estudio.id, "Error")

    with pytest.raises(OperacionNoPermitida):
        _mover(db_session, propietario, estudio, otro_paciente.id)


def test_mover_estudio_con_version_vieja_lanza_estudio_modificado_sin_movimiento(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    otro_paciente: Paciente,
    estudio: Estudio,
) -> None:
    with pytest.raises(EstudioModificado):
        _mover(db_session, propietario, estudio, otro_paciente.id, version_esperada=7)

    assert estudio.paciente_id == paciente.id
    assert estudio.movimientos == []


@pytest.mark.parametrize("motivo", ["", "   "])
def test_mover_estudio_motivo_vacio_lanza_datos_invalidos(
    db_session: Session,
    propietario: Usuario,
    otro_paciente: Paciente,
    estudio: Estudio,
    motivo: str,
) -> None:
    with pytest.raises(DatosInvalidos):
        _mover(db_session, propietario, estudio, otro_paciente.id, motivo=motivo)


def test_mover_estudio_sin_permiso_lanza_permiso_denegado(
    db_session: Session, otro_paciente: Paciente, estudio: Estudio, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLINICA_EDITAR, Permiso.REGISTROS_ANULAR)

    with pytest.raises(PermisoDenegado):
        _mover(db_session, empleado, estudio, otro_paciente.id)


# --- Fechas ---


def test_marcar_fallecido_del_origen_despues_de_mover_ya_no_lo_considera(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    otro_paciente: Paciente,
    estudio: Estudio,
) -> None:
    _mover(db_session, propietario, estudio, otro_paciente.id)

    fallecido = marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))

    assert fallecido.fallecido is True


def test_mover_estudio_a_paciente_dado_de_baja_por_otra_pc_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, otro_paciente: Paciente, estudio: Estudio
) -> None:
    # Otra PC da de baja al destino; esta sesión conserva la copia vieja del paciente.
    db_session.execute(
        text("UPDATE paciente SET activo = false WHERE id = :p"), {"p": otro_paciente.id}
    )

    with pytest.raises(OperacionNoPermitida):
        _mover(db_session, propietario, estudio, otro_paciente.id)
