"""Servicio de estudios complementarios: alta, edición, anulación y listado."""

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
from docvet.models.clinica import Consulta
from docvet.models.estudios import Estudio, TipoEstudio
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clinica import anular_consulta, registrar_consulta
from docvet.services.esquemas import DatosConsulta, DatosEstudio
from docvet.services.estudios import (
    anular_estudio,
    editar_estudio,
    listar_estudios,
    obtener_estudio,
    registrar_estudio,
)
from docvet.services.pacientes import crear_paciente, dar_de_baja_paciente, marcar_fallecido
from tests.services.conftest import FIRULAIS

ConPermisos = Callable[..., Usuario]

FECHA = date(2026, 12, 5)


def _datos(**cambios: object) -> DatosEstudio:
    datos = {
        "tipo": TipoEstudio.LABORATORIO,
        "fecha": FECHA,
        "descripcion": "Hemograma y bioquímica",
    }
    return DatosEstudio(**{**datos, **cambios})


def _consulta(session: Session, actor: Usuario, paciente: Paciente) -> Consulta:
    datos = DatosConsulta(fecha_consulta=FECHA, veterinario_id=actor.id, motivo_consulta="Control")
    return registrar_consulta(session, actor, paciente.id, datos)


@pytest.fixture
def estudio(db_session: Session, propietario: Usuario, paciente: Paciente) -> Estudio:
    return registrar_estudio(db_session, propietario, paciente.id, _datos())


@pytest.fixture
def otro_paciente(db_session: Session, propietario: Usuario, paciente: Paciente) -> Paciente:
    datos = FIRULAIS.model_copy(update={"nombre": "Michi"})
    return crear_paciente(db_session, propietario, paciente.cliente_id, datos)


# --- Alta ---


def test_registrar_estudio_con_permiso_guarda_datos_auditoria_y_version_1(
    db_session: Session, paciente: Paciente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.ESTUDIOS_EDITAR)

    estudio = registrar_estudio(
        db_session, empleado, paciente.id, _datos(interpretacion="Anemia leve")
    )

    assert estudio.id is not None
    assert estudio.paciente_id == paciente.id
    assert estudio.tipo == TipoEstudio.LABORATORIO
    assert estudio.descripcion == "Hemograma y bioquímica"
    assert estudio.interpretacion == "Anemia leve"
    assert estudio.consulta_id is None
    assert estudio.version == 1
    assert estudio.created_by == empleado.id
    assert estudio.updated_by == empleado.id


def test_registrar_estudio_sin_permiso_lanza_permiso_denegado(
    db_session: Session, paciente: Paciente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLINICA_EDITAR)

    with pytest.raises(PermisoDenegado):
        registrar_estudio(db_session, empleado, paciente.id, _datos())


def test_registrar_estudio_paciente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        registrar_estudio(db_session, propietario, 999_999, _datos())


def test_registrar_estudio_paciente_dado_de_baja_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id, motivo="Se mudó")

    with pytest.raises(OperacionNoPermitida):
        registrar_estudio(db_session, propietario, paciente.id, _datos())


def test_registrar_estudio_antes_del_nacimiento_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    with pytest.raises(DatosInvalidos, match="La fecha del estudio"):
        registrar_estudio(db_session, propietario, paciente.id, _datos(fecha=date(2020, 1, 1)))


def test_registrar_estudio_despues_del_fallecimiento_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))

    with pytest.raises(DatosInvalidos, match="La fecha del estudio"):
        registrar_estudio(db_session, propietario, paciente.id, _datos())


def test_registrar_estudio_con_consulta_de_otro_paciente_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente, otro_paciente: Paciente
) -> None:
    consulta = _consulta(db_session, propietario, otro_paciente)

    with pytest.raises(DatosInvalidos):
        registrar_estudio(db_session, propietario, paciente.id, _datos(consulta_id=consulta.id))


def test_registrar_estudio_con_consulta_inexistente_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    with pytest.raises(DatosInvalidos):
        registrar_estudio(db_session, propietario, paciente.id, _datos(consulta_id=999_999))


def test_registrar_estudio_con_consulta_anulada_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    consulta = _consulta(db_session, propietario, paciente)
    anular_consulta(db_session, propietario, consulta.id, "Error de carga")

    with pytest.raises(DatosInvalidos):
        registrar_estudio(db_session, propietario, paciente.id, _datos(consulta_id=consulta.id))


def test_registrar_estudio_con_consulta_del_paciente_la_vincula(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    consulta = _consulta(db_session, propietario, paciente)

    estudio = registrar_estudio(
        db_session, propietario, paciente.id, _datos(consulta_id=consulta.id)
    )

    assert estudio.consulta_id == consulta.id


# --- Listar y obtener ---


def test_listar_estudios_ordena_por_fecha_e_id_descendente_y_oculta_anulados(
    db_session: Session, propietario: Usuario, paciente: Paciente, empleado: Usuario
) -> None:
    viejo = registrar_estudio(db_session, propietario, paciente.id, _datos(fecha=date(2026, 1, 1)))
    primero = registrar_estudio(db_session, propietario, paciente.id, _datos())
    segundo = registrar_estudio(db_session, propietario, paciente.id, _datos())
    anulado = registrar_estudio(db_session, propietario, paciente.id, _datos())
    anular_estudio(db_session, propietario, anulado.id, "Duplicado")

    visibles = listar_estudios(db_session, empleado, paciente.id)
    todos = listar_estudios(db_session, empleado, paciente.id, incluir_anulados=True)

    assert [e.id for e in visibles] == [segundo.id, primero.id, viejo.id]
    assert [e.id for e in todos] == [anulado.id, segundo.id, primero.id, viejo.id]


def test_listar_estudios_paciente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        listar_estudios(db_session, propietario, 999_999)


def test_listar_estudios_funciona_con_paciente_dado_de_baja(
    db_session: Session, propietario: Usuario, paciente: Paciente, estudio: Estudio
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id, motivo="Se mudó")

    assert [e.id for e in listar_estudios(db_session, propietario, paciente.id)] == [estudio.id]


def test_obtener_estudio_anulado_lo_devuelve(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    anular_estudio(db_session, propietario, estudio.id, "Error")

    obtenido = obtener_estudio(db_session, propietario, estudio.id)

    assert obtenido.anulado is True


def test_obtener_estudio_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        obtener_estudio(db_session, propietario, 999_999)


# --- Editar ---


def test_editar_estudio_reemplaza_datos_e_incrementa_version(
    db_session: Session, paciente: Paciente, estudio: Estudio, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.ESTUDIOS_EDITAR)
    datos = _datos(tipo=TipoEstudio.RADIOGRAFIA, descripcion="Rx tórax", interpretacion="Normal")

    editado = editar_estudio(db_session, empleado, estudio.id, datos, version_esperada=1)

    assert editado.tipo == TipoEstudio.RADIOGRAFIA
    assert editado.descripcion == "Rx tórax"
    assert editado.interpretacion == "Normal"
    assert editado.version == 2
    assert editado.updated_by == empleado.id


def test_editar_estudio_con_version_vieja_lanza_estudio_modificado_sin_cambios(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    editar_estudio(db_session, propietario, estudio.id, _datos(), version_esperada=1)

    with pytest.raises(EstudioModificado, match="Otra persona modificó este estudio"):
        editar_estudio(
            db_session, propietario, estudio.id, _datos(descripcion="Pisado"), version_esperada=1
        )

    db_session.expire_all()
    assert db_session.get(Estudio, estudio.id).descripcion == "Hemograma y bioquímica"


def test_editar_estudio_detecta_cambio_hecho_por_otra_pc(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    # Otra PC sube la versión directamente en la base; la copia en memoria queda vieja.
    db_session.execute(text("UPDATE estudio SET version = 5 WHERE id = :id"), {"id": estudio.id})

    with pytest.raises(EstudioModificado):
        editar_estudio(db_session, propietario, estudio.id, _datos(), version_esperada=1)


def test_editar_estudio_anulado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    anular_estudio(db_session, propietario, estudio.id, "Error")

    with pytest.raises(OperacionNoPermitida):
        editar_estudio(db_session, propietario, estudio.id, _datos(), version_esperada=2)


def test_editar_estudio_conserva_consulta_anulada_si_no_cambia(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    consulta = _consulta(db_session, propietario, paciente)
    estudio = registrar_estudio(
        db_session, propietario, paciente.id, _datos(consulta_id=consulta.id)
    )
    anular_consulta(db_session, propietario, consulta.id, "Error de carga")

    editado = editar_estudio(
        db_session,
        propietario,
        estudio.id,
        _datos(consulta_id=consulta.id, interpretacion="Normal"),
        version_esperada=1,
    )

    assert editado.consulta_id == consulta.id


def test_editar_estudio_cambiar_a_consulta_anulada_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente, estudio: Estudio
) -> None:
    consulta = _consulta(db_session, propietario, paciente)
    anular_consulta(db_session, propietario, consulta.id, "Error de carga")

    with pytest.raises(DatosInvalidos):
        editar_estudio(
            db_session, propietario, estudio.id, _datos(consulta_id=consulta.id), version_esperada=1
        )


def test_editar_estudio_rechazado_no_deja_cambios(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    with pytest.raises(DatosInvalidos):
        editar_estudio(
            db_session,
            propietario,
            estudio.id,
            _datos(descripcion="Nuevo", fecha=date(2019, 1, 1)),
            version_esperada=1,
        )

    assert estudio.descripcion == "Hemograma y bioquímica"
    assert estudio.version == 1


def test_editar_estudio_sin_permiso_lanza_permiso_denegado(
    db_session: Session, estudio: Estudio, empleado: Usuario
) -> None:
    with pytest.raises(PermisoDenegado):
        editar_estudio(db_session, empleado, estudio.id, _datos(), version_esperada=1)


def test_editar_estudio_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        editar_estudio(db_session, propietario, 999_999, _datos(), version_esperada=1)


# --- Anular ---


def test_anular_estudio_registra_motivo_e_incrementa_version(
    db_session: Session, estudio: Estudio, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.REGISTROS_ANULAR)

    anulado = anular_estudio(db_session, empleado, estudio.id, "  Paciente equivocado ")

    assert anulado.anulado is True
    assert anulado.motivo_anulacion == "Paciente equivocado"
    assert anulado.anulado_by == empleado.id
    assert anulado.anulado_at is not None
    assert anulado.version == 2


def test_anular_estudio_motivo_vacio_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    with pytest.raises(DatosInvalidos):
        anular_estudio(db_session, propietario, estudio.id, "  ")


def test_anular_estudio_ya_anulado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, estudio: Estudio
) -> None:
    anular_estudio(db_session, propietario, estudio.id, "Error")

    with pytest.raises(OperacionNoPermitida):
        anular_estudio(db_session, propietario, estudio.id, "Otra vez")


def test_anular_estudio_sin_permiso_lanza_permiso_denegado(
    db_session: Session, estudio: Estudio, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.ESTUDIOS_EDITAR)

    with pytest.raises(PermisoDenegado):
        anular_estudio(db_session, empleado, estudio.id, "Error")


# --- Consulta anulada después ---


def test_estudio_de_consulta_anulada_conserva_vinculo_y_sigue_listado(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    consulta = _consulta(db_session, propietario, paciente)
    estudio = registrar_estudio(
        db_session, propietario, paciente.id, _datos(consulta_id=consulta.id)
    )

    anular_consulta(db_session, propietario, consulta.id, "Error de carga")

    listados = listar_estudios(db_session, propietario, paciente.id)
    assert [e.id for e in listados] == [estudio.id]
    assert listados[0].consulta_id == consulta.id


def test_registrar_estudio_paciente_dado_de_baja_por_otra_pc_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    db_session.execute(text("UPDATE paciente SET activo = false WHERE id = :p"), {"p": paciente.id})

    with pytest.raises(OperacionNoPermitida):
        registrar_estudio(db_session, propietario, paciente.id, _datos())


def test_editar_estudio_movido_por_otra_pc_lanza_estudio_modificado(
    db_session: Session, propietario: Usuario, otro_paciente: Paciente, estudio: Estudio
) -> None:
    db_session.execute(
        text("UPDATE estudio SET paciente_id = :p WHERE id = :e"),
        {"p": otro_paciente.id, "e": estudio.id},
    )
    db_session.execute(
        text("UPDATE paciente SET activo = false WHERE id = :p"), {"p": otro_paciente.id}
    )

    with pytest.raises(EstudioModificado):
        editar_estudio(db_session, propietario, estudio.id, _datos(), version_esperada=1)
