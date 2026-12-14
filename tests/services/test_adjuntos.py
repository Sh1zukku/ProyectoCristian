"""Adjuntos de los estudios: agregar, leer, anular y eliminar."""

import hashlib
from collections.abc import Callable
from datetime import date

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import (
    AdjuntoCorrupto,
    DatosInvalidos,
    EstudioModificado,
    NoEncontrado,
    OperacionNoPermitida,
    PermisoDenegado,
)
from docvet.models.estudios import Estudio, EstudioAdjunto, TipoEstudio
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.adjuntos import (
    agregar_adjunto,
    anular_adjunto,
    eliminar_adjunto,
    leer_contenido_adjunto,
)
from docvet.services.esquemas import DatosEstudio
from docvet.services.estudios import anular_estudio, listar_estudios, registrar_estudio
from docvet.services.pacientes import crear_paciente, dar_de_baja_paciente, marcar_fallecido
from tests.services.conftest import FIRULAIS

ConPermisos = Callable[..., Usuario]

PDF = b"%PDF-1.4 prueba"
MAX = 1024
FECHA = date(2026, 12, 5)


@pytest.fixture
def estudio(db_session: Session, propietario: Usuario, paciente: Paciente) -> Estudio:
    datos = DatosEstudio(tipo=TipoEstudio.LABORATORIO, fecha=FECHA, descripcion="Hemograma")
    return registrar_estudio(db_session, propietario, paciente.id, datos)


def _agregar(
    session: Session,
    actor: Usuario,
    estudio: Estudio,
    nombre: str = "informe.pdf",
    contenido: bytes = PDF,
    **extra: object,
) -> EstudioAdjunto:
    return agregar_adjunto(session, actor, estudio.id, nombre, contenido, max_bytes=MAX, **extra)


@pytest.fixture
def adjunto(db_session: Session, propietario: Usuario, estudio: Estudio) -> EstudioAdjunto:
    return _agregar(db_session, propietario, estudio)


@pytest.fixture
def adjunto_anulado(
    db_session: Session, propietario: Usuario, adjunto: EstudioAdjunto
) -> EstudioAdjunto:
    return anular_adjunto(db_session, propietario, adjunto.id, "Es de otro paciente")


# --- Agregar ---


def test_agregar_adjunto_guarda_metadatos_sha256_y_contenido(
    db_session: Session, estudio: Estudio, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.ESTUDIOS_EDITAR)

    adjunto = _agregar(db_session, empleado, estudio)

    assert adjunto.id is not None
    assert adjunto.estudio_id == estudio.id
    assert adjunto.nombre_archivo == "informe.pdf"
    assert adjunto.mime_type == "application/pdf"
    assert adjunto.tamano_bytes == len(PDF)
    assert adjunto.sha256 == hashlib.sha256(PDF).hexdigest()
    assert adjunto.created_by == empleado.id
    assert leer_contenido_adjunto(db_session, empleado, adjunto.id) == PDF


def test_agregar_adjunto_extension_desconocida_usa_octet_stream(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    adjunto = _agregar(db_session, propietario, estudio, "datos.xyz123")

    assert adjunto.mime_type == "application/octet-stream"


def test_agregar_adjunto_respeta_mime_type_indicado(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    adjunto = _agregar(
        db_session, propietario, estudio, "estudio.dcm", mime_type="application/dicom"
    )

    assert adjunto.mime_type == "application/dicom"


@pytest.mark.parametrize(
    ("nombre", "esperado"),
    [(r"C:\fotos\rx.jpg", "rx.jpg"), ("/tmp/eco.png", "eco.png"), ("  hemo.pdf ", "hemo.pdf")],
)
def test_agregar_adjunto_quita_carpetas_windows_y_posix(
    db_session: Session, propietario: Usuario, estudio: Estudio, nombre: str, esperado: str
) -> None:
    adjunto = _agregar(db_session, propietario, estudio, nombre)

    assert adjunto.nombre_archivo == esperado


@pytest.mark.parametrize("nombre", ["  ", "C:\\", ""])
def test_agregar_adjunto_nombre_vacio_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, estudio: Estudio, nombre: str
) -> None:
    with pytest.raises(DatosInvalidos):
        _agregar(db_session, propietario, estudio, nombre)


def test_agregar_adjunto_nombre_de_mas_de_255_caracteres_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    with pytest.raises(DatosInvalidos):
        _agregar(db_session, propietario, estudio, "x" * 252 + ".pdf")


# --- Tamaño ---


def test_agregar_adjunto_justo_en_el_limite_se_acepta(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    adjunto = _agregar(db_session, propietario, estudio, contenido=b"x" * MAX)

    assert adjunto.tamano_bytes == MAX


def test_agregar_adjunto_un_byte_mas_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    with pytest.raises(DatosInvalidos, match="supera el máximo"):
        _agregar(db_session, propietario, estudio, contenido=b"x" * (MAX + 1))


def test_agregar_adjunto_mensaje_de_tamano_en_mb(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    limite = 25 * 1024 * 1024

    with pytest.raises(DatosInvalidos, match="máximo de 25 MB"):
        agregar_adjunto(
            db_session, propietario, estudio.id, "rx.jpg", b"x" * (limite + 1), max_bytes=limite
        )


def test_agregar_adjunto_vacio_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    with pytest.raises(DatosInvalidos):
        _agregar(db_session, propietario, estudio, contenido=b"")


# --- Archivo repetido ---


def test_agregar_mismo_archivo_dos_veces_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, estudio: Estudio, adjunto: EstudioAdjunto
) -> None:
    with pytest.raises(DatosInvalidos, match="Ese archivo ya está adjunto a este estudio"):
        _agregar(db_session, propietario, estudio, "copia.pdf")


def test_agregar_mismo_archivo_despues_de_anularlo_se_acepta(
    db_session: Session, propietario: Usuario, estudio: Estudio, adjunto_anulado: EstudioAdjunto
) -> None:
    nuevo = _agregar(db_session, propietario, estudio)

    assert nuevo.id != adjunto_anulado.id


# --- Rechazos al agregar ---


def test_agregar_adjunto_a_estudio_anulado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    anular_estudio(db_session, propietario, estudio.id, "Error")

    with pytest.raises(OperacionNoPermitida):
        _agregar(db_session, propietario, estudio)


def test_agregar_adjunto_paciente_dado_de_baja_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente, estudio: Estudio
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id, motivo="Se mudó")

    with pytest.raises(OperacionNoPermitida):
        _agregar(db_session, propietario, estudio)


def test_agregar_adjunto_paciente_fallecido_se_acepta(
    db_session: Session, propietario: Usuario, paciente: Paciente, estudio: Estudio
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=FECHA)

    adjunto = _agregar(db_session, propietario, estudio, "necropsia.pdf")

    assert adjunto.id is not None


def test_agregar_adjunto_no_cambia_version_del_estudio(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    _agregar(db_session, propietario, estudio)

    assert estudio.version == 1


def test_agregar_adjunto_sin_permiso_lanza_permiso_denegado(
    db_session: Session, estudio: Estudio, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLINICA_EDITAR)

    with pytest.raises(PermisoDenegado):
        _agregar(db_session, empleado, estudio)


def test_agregar_adjunto_a_estudio_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        agregar_adjunto(db_session, propietario, 999_999, "a.pdf", PDF, max_bytes=MAX)


# --- Carga diferida ---


def test_listar_estudios_no_carga_contenido_de_adjuntos(
    db_session: Session, propietario: Usuario, paciente: Paciente, estudio: Estudio
) -> None:
    _agregar(db_session, propietario, estudio)
    _agregar(db_session, propietario, estudio, "otro.pdf", b"otro contenido")
    db_session.expire_all()

    [listado] = listar_estudios(db_session, propietario, paciente.id)

    assert len(listado.adjuntos) == 2
    assert all("contenido" in inspect(a).unloaded for a in listado.adjuntos)


# --- Leer ---


def test_leer_contenido_adjunto_anulado_esta_permitido(
    db_session: Session, empleado: Usuario, adjunto_anulado: EstudioAdjunto
) -> None:
    assert leer_contenido_adjunto(db_session, empleado, adjunto_anulado.id) == PDF


def test_leer_contenido_adjunto_eliminado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, adjunto_anulado: EstudioAdjunto
) -> None:
    eliminar_adjunto(db_session, propietario, adjunto_anulado.id, "Datos de otro cliente")

    with pytest.raises(OperacionNoPermitida):
        leer_contenido_adjunto(db_session, propietario, adjunto_anulado.id)


def test_leer_contenido_adjunto_alterado_lanza_adjunto_corrupto(
    db_session: Session, propietario: Usuario, adjunto: EstudioAdjunto
) -> None:
    db_session.execute(
        text("UPDATE estudio_adjunto SET contenido = 'otro'::bytea WHERE id = :id"),
        {"id": adjunto.id},
    )
    db_session.expire_all()

    with pytest.raises(AdjuntoCorrupto):
        leer_contenido_adjunto(db_session, propietario, adjunto.id)


def test_leer_contenido_adjunto_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        leer_contenido_adjunto(db_session, propietario, 999_999)


# --- Anular ---


def test_anular_adjunto_registra_motivo_quien_y_cuando(
    db_session: Session, adjunto: EstudioAdjunto, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.REGISTROS_ANULAR)

    anulado = anular_adjunto(db_session, empleado, adjunto.id, " Es de otro paciente ")

    assert anulado.anulado is True
    assert anulado.motivo_anulacion == "Es de otro paciente"
    assert anulado.anulado_by == empleado.id
    assert anulado.anulado_at is not None
    assert anulado.eliminado is False


def test_anular_adjunto_motivo_vacio_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, adjunto: EstudioAdjunto
) -> None:
    with pytest.raises(DatosInvalidos):
        anular_adjunto(db_session, propietario, adjunto.id, " ")


def test_anular_adjunto_ya_anulado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, adjunto_anulado: EstudioAdjunto
) -> None:
    with pytest.raises(OperacionNoPermitida):
        anular_adjunto(db_session, propietario, adjunto_anulado.id, "Otra vez")


def test_anular_adjunto_de_estudio_anulado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, estudio: Estudio, adjunto: EstudioAdjunto
) -> None:
    anular_estudio(db_session, propietario, estudio.id, "Error")

    with pytest.raises(OperacionNoPermitida):
        anular_adjunto(db_session, propietario, adjunto.id, "Error")


def test_anular_adjunto_sin_permiso_lanza_permiso_denegado(
    db_session: Session, adjunto: EstudioAdjunto, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.ESTUDIOS_EDITAR)

    with pytest.raises(PermisoDenegado):
        anular_adjunto(db_session, empleado, adjunto.id, "Error")


def test_anular_adjunto_de_paciente_dado_de_baja_esta_permitido(
    db_session: Session, propietario: Usuario, paciente: Paciente, adjunto: EstudioAdjunto
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id, motivo="Se mudó")

    anulado = anular_adjunto(db_session, propietario, adjunto.id, "Error")

    assert anulado.anulado is True


def test_anular_adjunto_no_cambia_version_del_estudio(
    db_session: Session, estudio: Estudio, adjunto_anulado: EstudioAdjunto
) -> None:
    assert estudio.version == 1


def test_anular_estudio_no_anula_sus_adjuntos(
    db_session: Session, propietario: Usuario, estudio: Estudio, adjunto: EstudioAdjunto
) -> None:
    anular_estudio(db_session, propietario, estudio.id, "Error")

    assert adjunto.anulado is False


# --- Eliminar ---


def test_eliminar_adjunto_anulado_vacia_contenido_y_conserva_constancia(
    db_session: Session, propietario: Usuario, adjunto_anulado: EstudioAdjunto
) -> None:
    eliminado = eliminar_adjunto(
        db_session, propietario, adjunto_anulado.id, " Datos de otro cliente "
    )
    db_session.expire_all()
    leido = db_session.get(EstudioAdjunto, eliminado.id)

    assert leido.contenido is None
    assert leido.eliminado is True
    assert leido.motivo_eliminacion == "Datos de otro cliente"
    assert leido.eliminado_by == propietario.id
    assert leido.eliminado_at is not None
    assert leido.nombre_archivo == "informe.pdf"
    assert leido.sha256 == hashlib.sha256(PDF).hexdigest()
    assert leido.tamano_bytes == len(PDF)


def test_eliminar_adjunto_sin_anular_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, adjunto: EstudioAdjunto
) -> None:
    with pytest.raises(OperacionNoPermitida, match="Anulá el archivo antes de eliminarlo"):
        eliminar_adjunto(db_session, propietario, adjunto.id, "Error")


def test_eliminar_adjunto_de_estudio_anulado_lo_anula_y_elimina(
    db_session: Session, propietario: Usuario, estudio: Estudio, adjunto: EstudioAdjunto
) -> None:
    anular_estudio(db_session, propietario, estudio.id, "Error")

    eliminado = eliminar_adjunto(db_session, propietario, adjunto.id, "Datos de otro cliente")

    assert eliminado.anulado is True
    assert eliminado.motivo_anulacion == "Datos de otro cliente"
    assert eliminado.eliminado is True


def test_eliminar_adjunto_por_empleado_con_todos_los_permisos_lanza_permiso_denegado(
    db_session: Session, adjunto_anulado: EstudioAdjunto, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(*Permiso)

    with pytest.raises(PermisoDenegado, match="Solo el propietario puede eliminar archivos"):
        eliminar_adjunto(db_session, empleado, adjunto_anulado.id, "Error")


def test_eliminar_adjunto_ya_eliminado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, adjunto_anulado: EstudioAdjunto
) -> None:
    eliminar_adjunto(db_session, propietario, adjunto_anulado.id, "Error")

    with pytest.raises(OperacionNoPermitida):
        eliminar_adjunto(db_session, propietario, adjunto_anulado.id, "Otra vez")


def test_eliminar_adjunto_motivo_vacio_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, adjunto_anulado: EstudioAdjunto
) -> None:
    with pytest.raises(DatosInvalidos):
        eliminar_adjunto(db_session, propietario, adjunto_anulado.id, "  ")


def test_eliminar_adjunto_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        eliminar_adjunto(db_session, propietario, 999_999, "Error")


def test_listar_estudios_despues_de_eliminar_muestra_adjunto_marcado(
    db_session: Session, propietario: Usuario, paciente: Paciente, adjunto_anulado: EstudioAdjunto
) -> None:
    eliminar_adjunto(db_session, propietario, adjunto_anulado.id, "Datos de otro cliente")
    db_session.expire_all()

    [listado] = listar_estudios(db_session, propietario, paciente.id)

    [adjunto] = listado.adjuntos
    assert adjunto.eliminado is True
    assert adjunto.nombre_archivo == "informe.pdf"
    assert adjunto.sha256 == hashlib.sha256(PDF).hexdigest()


# --- Otra PC y datos viejos en la sesión (revisión final) ---


def test_agregar_adjunto_con_estudio_movido_por_otra_pc_lanza_estudio_modificado(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
) -> None:
    datos = FIRULAIS.model_copy(update={"nombre": "Rocky"})
    otro = crear_paciente(db_session, propietario, paciente.cliente_id, datos)
    # Otra PC mueve el estudio y da de baja al destino; esta sesión conserva la copia vieja.
    db_session.execute(
        text("UPDATE estudio SET paciente_id = :p WHERE id = :e"), {"p": otro.id, "e": estudio.id}
    )
    db_session.execute(text("UPDATE paciente SET activo = false WHERE id = :p"), {"p": otro.id})

    with pytest.raises(EstudioModificado):
        _agregar(db_session, propietario, estudio)


def test_leer_contenido_adjunto_eliminado_por_otra_pc_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, adjunto_anulado: EstudioAdjunto
) -> None:
    db_session.execute(
        text(
            "UPDATE estudio_adjunto SET contenido = NULL, eliminado = true,"
            " motivo_eliminacion = 'x', eliminado_at = now(), eliminado_by = :u WHERE id = :id"
        ),
        {"u": propietario.id, "id": adjunto_anulado.id},
    )

    with pytest.raises(OperacionNoPermitida):
        leer_contenido_adjunto(db_session, propietario, adjunto_anulado.id)


@pytest.mark.parametrize("nombre", ["..", ".", "dir/..", "a\x00b.pdf", "rx?.jpg", 'a"b.pdf'])
def test_agregar_adjunto_nombre_no_valido_como_archivo_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, estudio: Estudio, nombre: str
) -> None:
    with pytest.raises(DatosInvalidos):
        _agregar(db_session, propietario, estudio, nombre)


def test_agregar_adjunto_no_deja_el_contenido_cargado_en_la_sesion(
    db_session: Session, propietario: Usuario, paciente: Paciente, estudio: Estudio
) -> None:
    _agregar(db_session, propietario, estudio)

    [listado] = listar_estudios(db_session, propietario, paciente.id)

    assert all("contenido" in inspect(a).unloaded for a in listado.adjuntos)
