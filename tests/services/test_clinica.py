"""Servicio de historia clínica: consultas con su examen por sistemas."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import (
    ClienteSinRecordatorios,
    ConsultaModificada,
    DatosInvalidos,
    NoEncontrado,
    OperacionNoPermitida,
    PermisoDenegado,
)
from docvet.models.clinica import Consulta, EstadoSistema, SistemaCorporal
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clinica import (
    anular_consulta,
    editar_consulta,
    listar_consultas,
    obtener_consulta,
    registrar_consulta,
)
from docvet.services.esquemas import DatosConsulta, DatosSistema, NuevoUsuario
from docvet.services.pacientes import dar_de_baja_paciente, marcar_fallecido
from docvet.services.registros_medicos import marcar_anulado
from docvet.services.usuarios import crear_usuario, dar_de_baja, definir_veterinario

ConPermisos = Callable[..., Usuario]

FECHA = date(2026, 12, 5)
OTITIS = DatosSistema(estado=EstadoSistema.ANORMAL, hallazgos="Otitis externa")


def _datos(veterinario: Usuario, **cambios: object) -> DatosConsulta:
    datos = {
        "fecha_consulta": FECHA,
        "veterinario_id": veterinario.id,
        "motivo_consulta": "Se rasca las orejas",
        "peso_kg": Decimal("12.5"),
        "sistemas": {SistemaCorporal.OIDOS: OTITIS},
    }
    return DatosConsulta(**{**datos, **cambios})


def _veterinario(
    db_session: Session, propietario: Usuario, username: str = "vet2", *, activo: bool = True
) -> Usuario:
    usuario = crear_usuario(
        db_session,
        propietario,
        NuevoUsuario(username=username, nombre="Dr. Otro", clave="clave-1234"),
    )
    definir_veterinario(db_session, propietario, usuario.id, es_veterinario=True)
    if not activo:
        dar_de_baja(db_session, propietario, usuario.id)
    return usuario


@pytest.fixture
def consulta(db_session: Session, propietario: Usuario, paciente: Paciente) -> Consulta:
    return registrar_consulta(db_session, propietario, paciente.id, _datos(propietario))


# --- Alta ---


def test_registrar_consulta_con_permiso_guarda_datos_auditoria_y_12_sistemas(
    db_session: Session, propietario: Usuario, paciente: Paciente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLINICA_EDITAR)

    consulta = registrar_consulta(db_session, empleado, paciente.id, _datos(propietario))

    assert consulta.id is not None
    assert consulta.paciente_id == paciente.id
    assert consulta.veterinario_id == propietario.id
    assert consulta.created_by == consulta.updated_by == empleado.id
    assert consulta.motivo_consulta == "Se rasca las orejas"
    assert consulta.peso_kg == Decimal("12.5")
    assert consulta.version == 1
    assert consulta.anulado is False
    estados = {fila.sistema: (fila.estado, fila.hallazgos) for fila in consulta.sistemas}
    assert len(estados) == 12
    assert estados.pop(SistemaCorporal.OIDOS) == (EstadoSistema.ANORMAL, "Otitis externa")
    assert set(estados.values()) == {(EstadoSistema.NO_EVALUADO, None)}


def test_registrar_y_editar_consulta_con_control_sin_consentimiento_falla(
    db_session: Session, propietario: Usuario, paciente_sin_consentimiento: Paciente
) -> None:
    con_control = _datos(propietario, fecha_control=date(2027, 1, 5), enviar_recordatorio=True)
    with pytest.raises(ClienteSinRecordatorios):
        registrar_consulta(db_session, propietario, paciente_sin_consentimiento.id, con_control)

    sin_aviso = _datos(propietario, fecha_control=date(2027, 1, 5), enviar_recordatorio=False)
    consulta = registrar_consulta(
        db_session, propietario, paciente_sin_consentimiento.id, sin_aviso
    )
    with pytest.raises(ClienteSinRecordatorios):
        editar_consulta(
            db_session, propietario, consulta.id, con_control, version_esperada=consulta.version
        )
    assert consulta.enviar_recordatorio is False


def test_registrar_consulta_sin_control_no_exige_consentimiento(
    db_session: Session, propietario: Usuario, paciente_sin_consentimiento: Paciente
) -> None:
    consulta = registrar_consulta(
        db_session, propietario, paciente_sin_consentimiento.id, _datos(propietario)
    )

    assert consulta.id is not None


def test_registrar_consulta_sin_permiso_lanza_permiso_denegado(
    db_session: Session, propietario: Usuario, paciente: Paciente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.SANIDAD_EDITAR)

    with pytest.raises(PermisoDenegado):
        registrar_consulta(db_session, empleado, paciente.id, _datos(propietario))


def test_registrar_consulta_paciente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        registrar_consulta(db_session, propietario, 999_999, _datos(propietario))


def test_registrar_consulta_paciente_dado_de_baja_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id)

    with pytest.raises(OperacionNoPermitida):
        registrar_consulta(db_session, propietario, paciente.id, _datos(propietario))


def test_registrar_consulta_antes_del_nacimiento_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    datos = _datos(propietario, fecha_consulta=date(2020, 3, 14))

    with pytest.raises(
        DatosInvalidos, match="La fecha de la consulta es anterior al nacimiento del paciente"
    ):
        registrar_consulta(db_session, propietario, paciente.id, datos)


def test_registrar_consulta_despues_del_fallecimiento_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 4))

    with pytest.raises(DatosInvalidos, match="posterior al fallecimiento"):
        registrar_consulta(db_session, propietario, paciente.id, _datos(propietario))


def test_registrar_consulta_el_dia_del_fallecimiento_es_valido(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=FECHA)

    consulta = registrar_consulta(db_session, propietario, paciente.id, _datos(propietario))

    assert consulta.fecha_consulta == FECHA


def test_registrar_consulta_con_veterinario_que_no_es_veterinario_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, empleado: Usuario, paciente: Paciente
) -> None:
    with pytest.raises(DatosInvalidos, match="veterinario"):
        registrar_consulta(db_session, propietario, paciente.id, _datos(empleado))


def test_registrar_consulta_con_veterinario_inactivo_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    inactivo = _veterinario(db_session, propietario, activo=False)

    with pytest.raises(DatosInvalidos, match="veterinario"):
        registrar_consulta(db_session, propietario, paciente.id, _datos(inactivo))


def test_registrar_consulta_con_veterinario_inexistente_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    datos = _datos(propietario, veterinario_id=999_999)

    with pytest.raises(DatosInvalidos, match="veterinario"):
        registrar_consulta(db_session, propietario, paciente.id, datos)


def test_registrar_consulta_con_otro_veterinario_activo(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    otro = _veterinario(db_session, propietario)

    consulta = registrar_consulta(db_session, propietario, paciente.id, _datos(otro))

    assert consulta.veterinario.nombre == "Dr. Otro"


# --- Lectura ---


def test_obtener_consulta_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        obtener_consulta(db_session, propietario, 999_999)


def test_obtener_consulta_devuelve_sistemas_en_orden(
    db_session: Session, empleado: Usuario, consulta: Consulta
) -> None:
    db_session.expire_all()

    leida = obtener_consulta(db_session, empleado, consulta.id)

    assert [fila.sistema for fila in leida.sistemas_en_orden] == list(SistemaCorporal)


def test_listar_consultas_ordena_por_fecha_e_id_descendente_y_oculta_anuladas(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    vieja = registrar_consulta(
        db_session, propietario, paciente.id, _datos(propietario, fecha_consulta=date(2026, 1, 2))
    )
    primera = registrar_consulta(db_session, propietario, paciente.id, _datos(propietario))
    segunda = registrar_consulta(db_session, propietario, paciente.id, _datos(propietario))
    anulada = registrar_consulta(db_session, propietario, paciente.id, _datos(propietario))
    marcar_anulado(anulada, propietario, "Paciente equivocado")
    db_session.flush()

    listadas = listar_consultas(db_session, propietario, paciente.id)
    todas = listar_consultas(db_session, propietario, paciente.id, incluir_anulados=True)

    assert [c.id for c in listadas] == [segunda.id, primera.id, vieja.id]
    assert [c.id for c in todas] == [anulada.id, segunda.id, primera.id, vieja.id]


def test_listar_consultas_paciente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        listar_consultas(db_session, propietario, 999_999)


def test_listar_consultas_funciona_con_paciente_dado_de_baja(
    db_session: Session, propietario: Usuario, empleado: Usuario, consulta: Consulta
) -> None:
    dar_de_baja_paciente(db_session, propietario, consulta.paciente_id)

    assert listar_consultas(db_session, empleado, consulta.paciente_id) == [consulta]


# --- Edición ---


def test_editar_consulta_reemplaza_datos_y_sistemas_e_incrementa_version(
    db_session: Session, propietario: Usuario, consulta: Consulta, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLINICA_EDITAR)
    normal = DatosSistema(estado=EstadoSistema.NORMAL)
    datos = _datos(
        propietario,
        motivo_consulta="Control",
        peso_kg=None,
        diagnostico_final="Otitis resuelta",
        sistemas={SistemaCorporal.OIDOS: normal, SistemaCorporal.OJOS: normal},
    )

    editada = editar_consulta(db_session, empleado, consulta.id, datos, version_esperada=1)

    assert editada.motivo_consulta == "Control"
    assert editada.peso_kg is None
    assert editada.diagnostico_final == "Otitis resuelta"
    assert editada.version == 2
    assert editada.updated_by == empleado.id
    assert editada.created_by == propietario.id
    estados = {fila.sistema: fila.estado for fila in editada.sistemas}
    assert estados[SistemaCorporal.OIDOS] == estados[SistemaCorporal.OJOS] == EstadoSistema.NORMAL


def test_editar_consulta_sistemas_omitidos_quedan_no_evaluados_y_siguen_siendo_12(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    datos = _datos(propietario, sistemas={})

    editar_consulta(db_session, propietario, consulta.id, datos, version_esperada=1)
    db_session.expire_all()

    leida = obtener_consulta(db_session, propietario, consulta.id)
    assert len(leida.sistemas) == 12
    oidos = next(f for f in leida.sistemas if f.sistema == SistemaCorporal.OIDOS)
    assert (oidos.estado, oidos.hallazgos) == (EstadoSistema.NO_EVALUADO, None)


def test_editar_consulta_con_version_vieja_lanza_consulta_modificada_sin_cambios(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    editar_consulta(
        db_session,
        propietario,
        consulta.id,
        _datos(propietario, motivo_consulta="Primera edición"),
        version_esperada=1,
    )

    with pytest.raises(ConsultaModificada, match="Otra persona modificó esta consulta"):
        editar_consulta(
            db_session,
            propietario,
            consulta.id,
            _datos(propietario, motivo_consulta="Segunda edición"),
            version_esperada=1,
        )

    assert consulta.motivo_consulta == "Primera edición"
    assert consulta.version == 2


def test_editar_consulta_detecta_cambio_hecho_por_otra_pc(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    # Otra PC editó la consulta: la versión cambió en la base, no en esta sesión.
    # SQL directo: no actualiza el objeto que la sesión tiene en memoria.
    db_session.execute(
        text("UPDATE consulta SET version = version + 1 WHERE id = :id"), {"id": consulta.id}
    )
    assert consulta.version == 1

    with pytest.raises(ConsultaModificada):
        editar_consulta(
            db_session, propietario, consulta.id, _datos(propietario), version_esperada=1
        )


def test_editar_consulta_conserva_veterinario_inactivo_si_no_cambia(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    otro = _veterinario(db_session, propietario)
    consulta = registrar_consulta(db_session, propietario, paciente.id, _datos(otro))
    dar_de_baja(db_session, propietario, otro.id)

    editada = editar_consulta(
        db_session,
        propietario,
        consulta.id,
        _datos(otro, motivo_consulta="Corregido"),
        version_esperada=1,
    )

    assert editada.veterinario_id == otro.id
    assert editada.motivo_consulta == "Corregido"


def test_editar_consulta_cambiar_a_un_no_veterinario_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, empleado: Usuario, consulta: Consulta
) -> None:
    with pytest.raises(DatosInvalidos, match="veterinario"):
        editar_consulta(db_session, propietario, consulta.id, _datos(empleado), version_esperada=1)


def test_editar_consulta_anulada_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    anular_consulta(db_session, propietario, consulta.id, "Error de carga")

    with pytest.raises(OperacionNoPermitida, match="anulada"):
        editar_consulta(
            db_session, propietario, consulta.id, _datos(propietario), version_esperada=2
        )


def test_editar_consulta_rechazada_no_deja_cambios(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    marcar_fallecido(db_session, propietario, consulta.paciente_id, fecha=FECHA)
    datos = _datos(propietario, motivo_consulta="Otro", fecha_consulta=date(2026, 12, 6))

    with pytest.raises(DatosInvalidos):
        editar_consulta(db_session, propietario, consulta.id, datos, version_esperada=1)

    assert consulta.motivo_consulta == "Se rasca las orejas"
    assert consulta.version == 1


def test_editar_consulta_sin_permiso_lanza_permiso_denegado(
    db_session: Session, propietario: Usuario, consulta: Consulta, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.SANIDAD_EDITAR, Permiso.REGISTROS_ANULAR)

    with pytest.raises(PermisoDenegado):
        editar_consulta(db_session, empleado, consulta.id, _datos(propietario), version_esperada=1)


def test_editar_consulta_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        editar_consulta(db_session, propietario, 999_999, _datos(propietario), version_esperada=1)


# --- Anulación ---


def test_anular_consulta_registra_motivo_quien_y_cuando_e_incrementa_version(
    db_session: Session, consulta: Consulta, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.REGISTROS_ANULAR)

    anulada = anular_consulta(db_session, empleado, consulta.id, "  Paciente equivocado ")

    assert anulada.anulado is True
    assert anulada.motivo_anulacion == "Paciente equivocado"
    assert anulada.anulado_by == anulada.updated_by == empleado.id
    assert anulada.anulado_at is not None
    assert anulada.version == 2
    assert len(anulada.sistemas) == 12


def test_anular_consulta_motivo_vacio_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    with pytest.raises(DatosInvalidos):
        anular_consulta(db_session, propietario, consulta.id, "   ")

    assert consulta.anulado is False


def test_anular_consulta_ya_anulada_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    anular_consulta(db_session, propietario, consulta.id, "Error de carga")

    with pytest.raises(OperacionNoPermitida):
        anular_consulta(db_session, propietario, consulta.id, "Otra vez")


def test_anular_consulta_sin_permiso_lanza_permiso_denegado(
    db_session: Session, consulta: Consulta, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLINICA_EDITAR)

    with pytest.raises(PermisoDenegado):
        anular_consulta(db_session, empleado, consulta.id, "Error de carga")


def test_anular_consulta_de_paciente_dado_de_baja_esta_permitido(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    dar_de_baja_paciente(db_session, propietario, consulta.paciente_id)

    assert anular_consulta(db_session, propietario, consulta.id, "Error").anulado is True


def test_obtener_consulta_anulada_la_devuelve(
    db_session: Session, propietario: Usuario, empleado: Usuario, consulta: Consulta
) -> None:
    anular_consulta(db_session, propietario, consulta.id, "Error de carga")

    assert obtener_consulta(db_session, empleado, consulta.id).anulado is True


def test_editar_consulta_conserva_veterinario_desmarcado_si_no_cambia(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    otro = _veterinario(db_session, propietario)
    consulta = registrar_consulta(db_session, propietario, paciente.id, _datos(otro))
    definir_veterinario(db_session, propietario, otro.id, es_veterinario=False)

    editada = editar_consulta(
        db_session, propietario, consulta.id, _datos(otro), version_esperada=1
    )

    assert editada.veterinario_id == otro.id


# --- Recordatorio ---


def test_la_consulta_se_recuerda_por_defecto_y_se_puede_desmarcar_al_editar(
    db_session: Session, propietario: Usuario, consulta: Consulta
) -> None:
    assert consulta.enviar_recordatorio is True

    sin_aviso = _datos(propietario, enviar_recordatorio=False)
    editar_consulta(
        db_session, propietario, consulta.id, sin_aviso, version_esperada=consulta.version
    )
    db_session.refresh(consulta)

    assert consulta.enviar_recordatorio is False
