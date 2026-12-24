"""Avisos del día por cliente, texto del mensaje y enlace de WhatsApp."""

from collections.abc import Callable
from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from docvet.errores import NoEncontrado, PermisoDenegado
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.models.whatsapp import AvisoWhatsapp
from docvet.services import sanidad, whatsapp
from docvet.services.clientes import crear_cliente, dar_de_baja_cliente, editar_cliente
from docvet.services.clinica import registrar_consulta
from docvet.services.esquemas import DatosAntirrabica, DatosConsulta, DatosVacuna
from docvet.services.pacientes import crear_paciente, dar_de_baja_paciente, marcar_fallecido
from docvet.services.whatsapp import (
    AvisoCliente,
    avisos_whatsapp,
    enlace_whatsapp,
    marcar_enviado,
    texto_mensaje,
)
from tests.services.conftest import DATOS_CLIENTE, FIRULAIS

HOY = date.today()
MANANA = HOY + timedelta(days=1)
APLICADA = HOY - timedelta(days=30)


def _vacuna(session: Session, actor: Usuario, paciente: Paciente, proxima: date, **extra):
    datos = DatosVacuna(
        nombre_comercial="Quíntuple",
        fecha_aplicacion=APLICADA,
        fecha_proxima_dosis=proxima,
        **extra,
    )
    return sanidad.registrar_vacuna(session, actor, paciente.id, datos)


def _antirrabica(session: Session, actor: Usuario, paciente: Paciente, proxima: date):
    datos = DatosAntirrabica(
        marca_comercial="Rabisin",
        principio_activo="Virus inactivado",
        fecha_administracion=APLICADA,
        dosis="1 ml",
        fecha_proximo_refuerzo=proxima,
    )
    return sanidad.registrar_antirrabica(session, actor, paciente.id, datos)


def _control(session: Session, actor: Usuario, paciente: Paciente, proxima: date):
    datos = DatosConsulta(
        fecha_consulta=APLICADA,
        veterinario_id=actor.id,
        motivo_consulta="Otitis",
        fecha_control=proxima,
    )
    return registrar_consulta(session, actor, paciente.id, datos)


@pytest.fixture
def luna(db_session: Session, propietario: Usuario, cliente: Cliente) -> Paciente:
    return crear_paciente(
        db_session, propietario, cliente.id, FIRULAIS.model_copy(update={"nombre": "Luna"})
    )


@pytest.fixture
def tom(db_session: Session, propietario: Usuario, cliente: Cliente) -> Paciente:
    return crear_paciente(
        db_session, propietario, cliente.id, FIRULAIS.model_copy(update={"nombre": "Tom"})
    )


# --- Texto y enlace ---


def test_texto_mensaje_hoy() -> None:
    texto = texto_mensaje(
        "Ana",
        "Veterinaria San Roque",
        date(2026, 12, 23),
        date(2026, 12, 23),
        [
            ("Luna", "vacunación"),
            ("Luna", "desparasitación interna"),
            ("Tom", "control veterinario"),
        ],
    )

    assert texto == (
        "Hola Ana, te escribimos de Veterinaria San Roque.\n"
        "Te recordamos que hoy, 23/12/2026, le toca a:\n"
        "- Luna: vacunación\n"
        "- Luna: desparasitación interna\n"
        "- Tom: control veterinario\n"
        "¡Te esperamos!"
    )


def test_texto_mensaje_manana_y_otro_dia() -> None:
    motivos = [("Luna", "vacunación")]
    hoy = date(2026, 12, 23)

    manana = texto_mensaje("Ana", "Vet", date(2026, 12, 24), hoy, motivos)
    otro = texto_mensaje("Ana", "Vet", date(2026, 12, 26), hoy, motivos)

    assert "Te recordamos que mañana, 24/12/2026, le toca a:" in manana
    assert "Te recordamos que el 26/12/2026, le toca a:" in otro


def test_texto_mensaje_sin_veterinaria() -> None:
    hoy = date(2026, 12, 23)

    texto = texto_mensaje("Ana", None, hoy, hoy, [("Luna", "vacunación")])

    assert texto.splitlines()[0] == "Hola Ana."


def test_enlace_codifica_caracteres_especiales() -> None:
    enlace = enlace_whatsapp("5493511234567", "Hola Ñandú & Co? #1")

    assert enlace == "https://wa.me/5493511234567?text=Hola%20%C3%91and%C3%BA%20%26%20Co%3F%20%231"


# --- Avisos del día ---


def test_agrupa_los_avisos_del_dia_por_cliente(
    db_session: Session, propietario: Usuario, cliente: Cliente, luna: Paciente, tom: Paciente
) -> None:
    _control(db_session, propietario, tom, HOY)
    _vacuna(db_session, propietario, luna, HOY)
    _antirrabica(db_session, propietario, luna, MANANA)

    hoy = avisos_whatsapp(db_session, propietario, HOY, HOY)
    manana = avisos_whatsapp(db_session, propietario, MANANA, HOY)

    assert hoy == [
        AvisoCliente(
            cliente_id=cliente.id,
            cliente="Pérez, María",
            telefono="351 555-1234",
            numero="5493515551234",
            motivos=(("Luna", "vacunación"), ("Tom", "control veterinario")),
            enviado=False,
            enlace=hoy[0].enlace,
        )
    ]
    assert hoy[0].enlace is not None
    assert hoy[0].enlace.startswith("https://wa.me/5493515551234?text=Hola%20Mar")
    assert [a.motivos for a in manana] == [(("Luna", "refuerzo de la vacuna antirrábica"),)]


def _anular(session, actor, vacuna):
    sanidad.anular_vacuna(session, actor, vacuna.id, "Error")


def _fallecer(session, actor, vacuna):
    marcar_fallecido(session, actor, vacuna.paciente_id, fecha=HOY)


def _baja_animal(session, actor, vacuna):
    dar_de_baja_paciente(session, actor, vacuna.paciente_id)


@pytest.mark.parametrize("excluir", [_anular, _fallecer, _baja_animal])
def test_excluye_registros_y_animales(
    db_session: Session,
    propietario: Usuario,
    luna: Paciente,
    tom: Paciente,
    excluir: Callable[..., None],
) -> None:
    vacuna_de_tom = _vacuna(db_session, propietario, tom, HOY)
    _vacuna(db_session, propietario, luna, HOY)
    excluir(db_session, propietario, vacuna_de_tom)

    avisos = avisos_whatsapp(db_session, propietario, HOY, HOY)

    assert [a.motivos for a in avisos] == [(("Luna", "vacunación"),)]


def test_excluye_enviar_recordatorio_desmarcado(
    db_session: Session, propietario: Usuario, luna: Paciente, tom: Paciente
) -> None:
    _vacuna(db_session, propietario, tom, HOY, enviar_recordatorio=False)
    _vacuna(db_session, propietario, luna, HOY)

    avisos = avisos_whatsapp(db_session, propietario, HOY, HOY)

    assert [a.motivos for a in avisos] == [(("Luna", "vacunación"),)]


def test_excluye_cliente_de_baja(
    db_session: Session, propietario: Usuario, cliente: Cliente, luna: Paciente
) -> None:
    _vacuna(db_session, propietario, luna, HOY)
    dar_de_baja_cliente(db_session, propietario, cliente.id)

    assert avisos_whatsapp(db_session, propietario, HOY, HOY) == []


def test_excluye_cliente_sin_whatsapp(
    db_session: Session, propietario: Usuario, cliente: Cliente, luna: Paciente
) -> None:
    _vacuna(db_session, propietario, luna, HOY)
    datos = DATOS_CLIENTE.model_copy(update={"recordatorios_por_whatsapp": False})
    editar_cliente(db_session, propietario, cliente.id, datos)

    assert avisos_whatsapp(db_session, propietario, HOY, HOY) == []


def test_ordena_clientes_sin_distinguir_acentos(
    db_session: Session, propietario: Usuario, luna: Paciente
) -> None:
    for apellido in ("Zapata", "Perez Alvarez", "Perez", "Álvarez"):
        otro = crear_cliente(
            db_session, propietario, DATOS_CLIENTE.model_copy(update={"apellido": apellido})
        )
        otra = crear_paciente(db_session, propietario, otro.id, FIRULAIS)
        _vacuna(db_session, propietario, otra, HOY)

    avisos = avisos_whatsapp(db_session, propietario, HOY, HOY)

    assert [a.cliente.split(",")[0] for a in avisos] == [
        "Álvarez",
        "Perez",
        "Perez Alvarez",
        "Zapata",
    ]


def test_telefono_alternativo_y_sin_telefono(
    db_session: Session, propietario: Usuario, cliente: Cliente, luna: Paciente
) -> None:
    _vacuna(db_session, propietario, luna, HOY)

    def con(**cambios) -> AvisoCliente:
        datos = DATOS_CLIENTE.model_copy(update=cambios)
        editar_cliente(db_session, propietario, cliente.id, datos)
        return avisos_whatsapp(db_session, propietario, HOY, HOY)[0]

    alternativo = con(telefono="123", telefono_alternativo="351 666-7788")
    assert (alternativo.telefono, alternativo.numero) == ("351 666-7788", "5493516667788")
    assert alternativo.enlace is not None

    ninguno = con(telefono="123", telefono_alternativo="456")
    assert (ninguno.telefono, ninguno.numero, ninguno.enlace) == ("123", None, None)

    sin_telefonos = con(telefono=None, telefono_alternativo=None)
    assert (sin_telefonos.telefono, sin_telefonos.numero, sin_telefonos.enlace) == (
        None,
        None,
        None,
    )


def test_usuario_inactivo_no_lee(db_session: Session, empleado: Usuario) -> None:
    empleado.activo = False
    db_session.flush()

    with pytest.raises(PermisoDenegado):
        avisos_whatsapp(db_session, empleado, HOY, HOY)


# --- Marca «Enviado» ---


def _filas(session: Session) -> list[AvisoWhatsapp]:
    return list(session.scalars(select(AvisoWhatsapp)))


def test_solo_lectura_puede_marcar(
    db_session: Session, propietario: Usuario, empleado: Usuario, luna: Paciente
) -> None:
    _vacuna(db_session, propietario, luna, HOY)

    marcar_enviado(db_session, empleado, luna.cliente_id, HOY, True)

    assert avisos_whatsapp(db_session, empleado, HOY, HOY)[0].enviado is True


def test_desmarcar_conserva_la_fila(
    db_session: Session, propietario: Usuario, empleado: Usuario, cliente: Cliente
) -> None:
    marcar_enviado(db_session, propietario, cliente.id, HOY, True)
    marcar_enviado(db_session, empleado, cliente.id, HOY, False)

    filas = _filas(db_session)
    assert len(filas) == 1
    assert filas[0].enviado is False
    assert filas[0].created_by == propietario.id
    assert filas[0].updated_by == empleado.id


def test_la_fila_nueva_guarda_creador_y_editor(
    db_session: Session, empleado: Usuario, cliente: Cliente
) -> None:
    marcar_enviado(db_session, empleado, cliente.id, HOY, True)

    (fila,) = _filas(db_session)
    assert fila.created_by == empleado.id
    assert fila.updated_by == empleado.id


def test_cliente_inexistente(db_session: Session, propietario: Usuario) -> None:
    with pytest.raises(NoEncontrado):
        marcar_enviado(db_session, propietario, 999999, HOY, True)


def test_la_marca_es_por_dia(db_session: Session, propietario: Usuario, luna: Paciente) -> None:
    _vacuna(db_session, propietario, luna, HOY)
    _antirrabica(db_session, propietario, luna, MANANA)

    marcar_enviado(db_session, propietario, luna.cliente_id, HOY, True)

    assert avisos_whatsapp(db_session, propietario, HOY, HOY)[0].enviado is True
    assert avisos_whatsapp(db_session, propietario, MANANA, HOY)[0].enviado is False


def test_creacion_simultanea_actualiza_la_fila_existente(
    db_session: Session,
    propietario: Usuario,
    empleado: Usuario,
    cliente: Cliente,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marcar_enviado(db_session, propietario, cliente.id, HOY, False)
    buscar = whatsapp._buscar_aviso
    llamadas = []

    def ciega_la_primera_vez(session, cliente_id, fecha):
        llamadas.append(1)
        return None if len(llamadas) == 1 else buscar(session, cliente_id, fecha)

    monkeypatch.setattr(whatsapp, "_buscar_aviso", ciega_la_primera_vez)

    marcar_enviado(db_session, empleado, cliente.id, HOY, True)

    filas = _filas(db_session)
    assert [(f.enviado, f.updated_by) for f in filas] == [(True, empleado.id)]
