from datetime import UTC, date, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.db.restricciones import restriccion_violada
from docvet.models.cliente import Cliente
from docvet.models.estudios import (
    CK_ADJUNTO_CONTENIDO,
    CK_ADJUNTO_ELIMINACION,
    CK_ADJUNTO_ELIMINADO_ANULADO,
    CK_ADJUNTO_TAMANO,
    CK_ESTUDIO_ANULACION,
    CK_MOVIMIENTO_DISTINTO,
    UQ_ADJUNTO_SHA_ACTIVO,
    Estudio,
    EstudioAdjunto,
    EstudioMovimiento,
    TipoEstudio,
)
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario

HOY = date(2026, 12, 14)
AHORA = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
SHA = "a" * 64


@pytest.fixture
def paciente(db_session: Session) -> Paciente:
    cliente = Cliente(nombre="María", apellido="Pérez")
    paciente = Paciente(nombre="Firulais", especie="Canino", cliente=cliente)
    db_session.add(paciente)
    db_session.flush()
    return paciente


@pytest.fixture
def usuario(db_session: Session) -> Usuario:
    usuario = Usuario(username="vet", nombre="Dra. Vet", password_hash="x")
    db_session.add(usuario)
    db_session.flush()
    return usuario


@pytest.fixture
def estudio(db_session: Session, paciente: Paciente) -> Estudio:
    estudio = Estudio(
        paciente=paciente, tipo=TipoEstudio.LABORATORIO, fecha=HOY, descripcion="Hemograma"
    )
    db_session.add(estudio)
    db_session.flush()
    return estudio


def _adjunto(estudio: Estudio, **datos: object) -> EstudioAdjunto:
    valores: dict[str, object] = {
        "nombre_archivo": "informe.pdf",
        "mime_type": "application/pdf",
        "tamano_bytes": 3,
        "sha256": SHA,
        "contenido": b"abc",
    }
    return EstudioAdjunto(estudio=estudio, **{**valores, **datos})


def _anulado(usuario: Usuario) -> dict[str, object]:
    return {
        "anulado": True,
        "motivo_anulacion": "Archivo equivocado",
        "anulado_at": AHORA,
        "anulado_by": usuario.id,
    }


def _violacion(db_session: Session) -> str | None:
    with pytest.raises(IntegrityError) as error:
        db_session.flush()
    return restriccion_violada(error.value)


def test_estudio_minimo_se_guarda_con_version_1_sin_adjuntos(
    db_session: Session, estudio: Estudio
) -> None:
    db_session.expire_all()

    leido = db_session.get(Estudio, estudio.id)

    assert leido is not None
    assert leido.version == 1
    assert leido.anulado is False
    assert leido.tipo == TipoEstudio.LABORATORIO
    assert leido.adjuntos == []
    assert leido.movimientos == []


def test_adjunto_valido_se_guarda_no_eliminado(db_session: Session, estudio: Estudio) -> None:
    adjunto = _adjunto(estudio)
    db_session.add(adjunto)
    db_session.flush()

    assert adjunto.eliminado is False


def test_adjunto_tamano_cero_viola_check(db_session: Session, estudio: Estudio) -> None:
    db_session.add(_adjunto(estudio, tamano_bytes=0))

    assert _violacion(db_session) == CK_ADJUNTO_TAMANO


def test_adjunto_sin_contenido_y_no_eliminado_viola_check(
    db_session: Session, estudio: Estudio
) -> None:
    db_session.add(_adjunto(estudio, contenido=None))

    assert _violacion(db_session) == CK_ADJUNTO_CONTENIDO


def test_adjunto_eliminado_sin_anular_viola_check(
    db_session: Session, estudio: Estudio, usuario: Usuario
) -> None:
    db_session.add(
        _adjunto(
            estudio,
            contenido=None,
            eliminado=True,
            motivo_eliminacion="Otro cliente",
            eliminado_at=AHORA,
            eliminado_by=usuario.id,
        )
    )

    assert _violacion(db_session) == CK_ADJUNTO_ELIMINADO_ANULADO


def test_adjunto_eliminado_sin_motivo_viola_check(
    db_session: Session, estudio: Estudio, usuario: Usuario
) -> None:
    db_session.add(
        _adjunto(
            estudio,
            contenido=None,
            eliminado=True,
            eliminado_at=AHORA,
            eliminado_by=usuario.id,
            **_anulado(usuario),
        )
    )

    assert _violacion(db_session) == CK_ADJUNTO_ELIMINACION


def test_adjunto_eliminado_completo_es_valido(
    db_session: Session, estudio: Estudio, usuario: Usuario
) -> None:
    adjunto = _adjunto(
        estudio,
        contenido=None,
        eliminado=True,
        motivo_eliminacion="Otro cliente",
        eliminado_at=AHORA,
        eliminado_by=usuario.id,
        **_anulado(usuario),
    )
    db_session.add(adjunto)
    db_session.flush()

    assert adjunto.id is not None


def test_mismo_sha_activo_dos_veces_en_un_estudio_viola_indice(
    db_session: Session, estudio: Estudio
) -> None:
    db_session.add(_adjunto(estudio))
    db_session.flush()
    db_session.add(_adjunto(estudio, nombre_archivo="copia.pdf"))

    assert _violacion(db_session) == UQ_ADJUNTO_SHA_ACTIVO


def test_mismo_sha_con_el_primero_anulado_es_valido(
    db_session: Session, estudio: Estudio, usuario: Usuario
) -> None:
    db_session.add(_adjunto(estudio, **_anulado(usuario)))
    db_session.flush()
    segundo = _adjunto(estudio)
    db_session.add(segundo)
    db_session.flush()

    assert segundo.id is not None


def test_movimiento_al_mismo_paciente_viola_check(
    db_session: Session, estudio: Estudio, paciente: Paciente
) -> None:
    db_session.add(
        EstudioMovimiento(
            estudio=estudio,
            paciente_origen_id=paciente.id,
            paciente_destino_id=paciente.id,
            motivo="Error",
        )
    )

    assert _violacion(db_session) == CK_MOVIMIENTO_DISTINTO


def test_estudio_anulado_sin_motivo_viola_check(db_session: Session, paciente: Paciente) -> None:
    db_session.add(
        Estudio(
            paciente=paciente,
            tipo=TipoEstudio.OTRO,
            fecha=HOY,
            descripcion="x",
            anulado=True,
        )
    )

    assert _violacion(db_session) == CK_ESTUDIO_ANULACION


def test_tipo_estudio_etiquetas() -> None:
    assert [tipo.etiqueta for tipo in TipoEstudio] == [
        "Laboratorio",
        "Radiografía",
        "Ecografía",
        "Citología",
        "Otro",
    ]
