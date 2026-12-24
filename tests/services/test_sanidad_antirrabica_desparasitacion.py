"""Antirrábica y desparasitaciones. Las reglas comunes ya se prueban con las vacunas
(test_sanidad_vacunas.py): acá se verifica que cada tipo las aplique."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import (
    ClienteSinRecordatorios,
    DatosInvalidos,
    OperacionNoPermitida,
    PermisoDenegado,
)
from docvet.models.paciente import Paciente
from docvet.models.sanidad import TipoDesparasitacion
from docvet.models.usuario import Usuario
from docvet.services import sanidad
from docvet.services.esquemas import DatosAntirrabica, DatosDesparasitacion
from docvet.services.pacientes import dar_de_baja_paciente, marcar_fallecido

ConPermisos = Callable[..., Usuario]


def _antirrabica(fecha: date = date(2026, 12, 1), marca: str = "Rabisin") -> DatosAntirrabica:
    return DatosAntirrabica(
        marca_comercial=marca,
        principio_activo="Virus rábico inactivado",
        fecha_administracion=fecha,
        dosis="1 ml",
        fecha_proximo_refuerzo=date(2027, 12, 1),
    )


def _desparasitacion(
    fecha: date = date(2026, 12, 1),
    marca: str = "Total Full",
    tipo: TipoDesparasitacion = TipoDesparasitacion.INTERNA,
) -> DatosDesparasitacion:
    return DatosDesparasitacion(
        tipo=tipo,
        marca_comercial=marca,
        principio_activo="Praziquantel",
        fecha_administracion=fecha,
        dosis="1 comprimido",
    )


@dataclass(frozen=True)
class Tipo:
    datos: Callable[..., Any]
    registrar: Callable[..., Any]
    editar: Callable[..., Any]
    anular: Callable[..., Any]
    listar: Callable[..., Any]


TIPOS = [
    pytest.param(
        Tipo(
            _antirrabica,
            sanidad.registrar_antirrabica,
            sanidad.editar_antirrabica,
            sanidad.anular_antirrabica,
            sanidad.listar_antirrabicas,
        ),
        id="antirrabica",
    ),
    pytest.param(
        Tipo(
            _desparasitacion,
            sanidad.registrar_desparasitacion,
            sanidad.editar_desparasitacion,
            sanidad.anular_desparasitacion,
            sanidad.listar_desparasitaciones,
        ),
        id="desparasitacion",
    ),
]


def test_registrar_antirrabica_guarda_los_datos_y_la_auditoria(
    db_session: Session, paciente: Paciente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.SANIDAD_EDITAR)

    antirrabica = sanidad.registrar_antirrabica(db_session, empleado, paciente.id, _antirrabica())

    assert (antirrabica.marca_comercial, antirrabica.dosis) == ("Rabisin", "1 ml")
    assert antirrabica.fecha_proximo_refuerzo == date(2027, 12, 1)
    assert antirrabica.created_by == antirrabica.updated_by == empleado.id
    assert sanidad.obtener_antirrabica(db_session, empleado, antirrabica.id) is antirrabica


def test_registrar_desparasitacion_interna_y_externa(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    interna = sanidad.registrar_desparasitacion(
        db_session, propietario, paciente.id, _desparasitacion(date(2026, 11, 1))
    )
    externa = sanidad.registrar_desparasitacion(
        db_session,
        propietario,
        paciente.id,
        _desparasitacion(date(2026, 12, 1), "Bravecto", TipoDesparasitacion.EXTERNA),
    )

    assert sanidad.listar_desparasitaciones(db_session, propietario, paciente.id) == [
        externa,
        interna,
    ]
    assert externa.tipo is TipoDesparasitacion.EXTERNA
    assert sanidad.obtener_desparasitacion(db_session, propietario, interna.id) is interna


@pytest.mark.parametrize(
    ("registrar", "editar", "datos"),
    [
        pytest.param(
            sanidad.registrar_antirrabica,
            sanidad.editar_antirrabica,
            _antirrabica(),
            id="antirrabica",
        ),
        pytest.param(
            sanidad.registrar_desparasitacion,
            sanidad.editar_desparasitacion,
            _desparasitacion().model_copy(update={"fecha_proximo_tratamiento": date(2027, 3, 1)}),
            id="desparasitacion",
        ),
    ],
)
def test_recordatorio_sin_consentimiento_falla_al_registrar_y_al_editar(
    db_session: Session,
    propietario: Usuario,
    paciente_sin_consentimiento: Paciente,
    registrar: Callable[..., Any],
    editar: Callable[..., Any],
    datos: Any,
) -> None:
    with pytest.raises(ClienteSinRecordatorios):
        registrar(db_session, propietario, paciente_sin_consentimiento.id, datos)

    sin_aviso = datos.model_copy(update={"enviar_recordatorio": False})
    registro = registrar(db_session, propietario, paciente_sin_consentimiento.id, sin_aviso)
    with pytest.raises(ClienteSinRecordatorios):
        editar(db_session, propietario, registro.id, datos)
    assert registro.enviar_recordatorio is False


@pytest.mark.parametrize("tipo", TIPOS)
def test_requiere_sanidad_editar(
    db_session: Session, paciente: Paciente, con_permisos: ConPermisos, tipo: Tipo
) -> None:
    empleado = con_permisos(Permiso.CLINICA_EDITAR)

    with pytest.raises(PermisoDenegado):
        tipo.registrar(db_session, empleado, paciente.id, tipo.datos())


@pytest.mark.parametrize("tipo", TIPOS)
def test_rechaza_paciente_dado_de_baja(
    db_session: Session, propietario: Usuario, paciente: Paciente, tipo: Tipo
) -> None:
    dar_de_baja_paciente(db_session, propietario, paciente.id)

    with pytest.raises(OperacionNoPermitida):
        tipo.registrar(db_session, propietario, paciente.id, tipo.datos())


@pytest.mark.parametrize("tipo", TIPOS)
def test_rechaza_fecha_posterior_al_fallecimiento(
    db_session: Session, propietario: Usuario, paciente: Paciente, tipo: Tipo
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 11, 30))

    with pytest.raises(DatosInvalidos):
        tipo.registrar(db_session, propietario, paciente.id, tipo.datos(date(2026, 12, 1)))


@pytest.mark.parametrize("tipo", TIPOS)
def test_anular_requiere_registros_anular_y_oculta_del_listado(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    con_permisos: ConPermisos,
    tipo: Tipo,
) -> None:
    registro = tipo.registrar(db_session, propietario, paciente.id, tipo.datos())
    empleado = con_permisos(Permiso.SANIDAD_EDITAR)
    with pytest.raises(PermisoDenegado):
        tipo.anular(db_session, empleado, registro.id, "Error")

    empleado = con_permisos(Permiso.REGISTROS_ANULAR)
    anulado = tipo.anular(db_session, empleado, registro.id, "Error")

    assert (anulado.anulado, anulado.anulado_by) == (True, empleado.id)
    assert tipo.listar(db_session, propietario, paciente.id) == []
    assert tipo.listar(db_session, propietario, paciente.id, incluir_anulados=True) == [registro]


@pytest.mark.parametrize("tipo", TIPOS)
def test_editar_reemplaza_datos(
    db_session: Session, propietario: Usuario, paciente: Paciente, tipo: Tipo
) -> None:
    registro = tipo.registrar(db_session, propietario, paciente.id, tipo.datos())

    editado = tipo.editar(
        db_session, propietario, registro.id, tipo.datos(date(2026, 10, 1), "Otra marca")
    )

    assert (editado.marca_comercial, editado.fecha_administracion) == (
        "Otra marca",
        date(2026, 10, 1),
    )


@pytest.mark.parametrize("tipo", TIPOS)
def test_editar_anulado_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente, tipo: Tipo
) -> None:
    registro = tipo.registrar(db_session, propietario, paciente.id, tipo.datos())
    tipo.anular(db_session, propietario, registro.id, "Error")

    with pytest.raises(OperacionNoPermitida):
        tipo.editar(db_session, propietario, registro.id, tipo.datos())


@pytest.mark.parametrize("tipo", TIPOS)
def test_se_recuerda_por_defecto_y_se_puede_desmarcar_al_editar(
    db_session: Session, propietario: Usuario, paciente: Paciente, tipo: Tipo
) -> None:
    registro = tipo.registrar(db_session, propietario, paciente.id, tipo.datos())
    assert registro.enviar_recordatorio is True

    sin_aviso = tipo.datos().model_copy(update={"enviar_recordatorio": False})
    tipo.editar(db_session, propietario, registro.id, sin_aviso)
    db_session.refresh(registro)

    assert registro.enviar_recordatorio is False
