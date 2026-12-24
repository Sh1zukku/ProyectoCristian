"""Qué avisos corresponden, cómo se muestran y cómo se cancelan los anteriores."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import PermisoDenegado
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.recordatorios import ConfigRecordatorios, EstadoRecordatorio, Recordatorio
from docvet.models.sanidad import TipoDesparasitacion
from docvet.models.usuario import Usuario
from docvet.services import sanidad
from docvet.services.clientes import dar_de_baja_cliente, editar_cliente
from docvet.services.clinica import anular_consulta, registrar_consulta
from docvet.services.esquemas import (
    DatosAntirrabica,
    DatosConsulta,
    DatosDesparasitacion,
    DatosVacuna,
)
from docvet.services.pacientes import dar_de_baja_paciente, marcar_fallecido
from docvet.services.recordatorios import (
    AvisoAnterior,
    AvisoDeseado,
    TipoRegistro,
    avisos_anteriores,
    avisos_deseados,
    cancelar_avisos,
    recordatorios_activos,
    textos_de_estado,
)
from tests.services.conftest import DATOS_CLIENTE

ConPermisos = Callable[..., Usuario]

APLICADA = date(2026, 12, 1)
HOY = date(2026, 12, 16)
PROXIMA = date(2027, 1, 12)
CORREO = "maria@ejemplo.com"


class Cargador:
    """Registra cada tipo de registro en Firulais con lo mínimo."""

    def __init__(self, session: Session, actor: Usuario, paciente: Paciente) -> None:
        self.session, self.actor, self.paciente = session, actor, paciente

    def vacuna(self, proxima: date | None = PROXIMA, nombre: str = "Quíntuple", **extra: Any):
        datos = DatosVacuna(
            nombre_comercial=nombre,
            fecha_aplicacion=APLICADA,
            fecha_proxima_dosis=proxima,
            **extra,
        )
        return sanidad.registrar_vacuna(self.session, self.actor, self.paciente.id, datos)

    def antirrabica(self, proxima: date | None = PROXIMA):
        datos = DatosAntirrabica(
            marca_comercial="Rabisin",
            principio_activo="Virus inactivado",
            fecha_administracion=APLICADA,
            dosis="1 ml",
            fecha_proximo_refuerzo=proxima,
        )
        return sanidad.registrar_antirrabica(self.session, self.actor, self.paciente.id, datos)

    def desparasitacion(self, tipo: TipoDesparasitacion, proxima: date | None = PROXIMA):
        datos = DatosDesparasitacion(
            tipo=tipo,
            marca_comercial="Total Full",
            principio_activo="Praziquantel",
            fecha_administracion=APLICADA,
            dosis="1 comprimido",
            fecha_proximo_tratamiento=proxima,
        )
        return sanidad.registrar_desparasitacion(self.session, self.actor, self.paciente.id, datos)

    def interna(self, proxima: date | None = PROXIMA):
        return self.desparasitacion(TipoDesparasitacion.INTERNA, proxima)

    def externa(self, proxima: date | None = PROXIMA):
        return self.desparasitacion(TipoDesparasitacion.EXTERNA, proxima)

    def consulta(self, proxima: date | None = PROXIMA):
        datos = DatosConsulta(
            fecha_consulta=APLICADA,
            veterinario_id=self.actor.id,
            motivo_consulta="Otitis",
            fecha_control=proxima,
        )
        return registrar_consulta(self.session, self.actor, self.paciente.id, datos)


@pytest.fixture
def cliente(db_session: Session, propietario: Usuario, cliente: Cliente) -> Cliente:
    datos = DATOS_CLIENTE.model_copy(update={"correo": CORREO})
    return editar_cliente(db_session, propietario, cliente.id, datos)


@pytest.fixture
def cargar(db_session: Session, propietario: Usuario, paciente: Paciente) -> Cargador:
    return Cargador(db_session, propietario, paciente)


# --- Qué corresponde ---


@pytest.mark.parametrize(
    ("cual", "tipo", "motivo"),
    [
        ("vacuna", TipoRegistro.VACUNA, "vacunación"),
        ("antirrabica", TipoRegistro.ANTIRRABICA, "refuerzo de la vacuna antirrábica"),
        ("interna", TipoRegistro.DESPARASITACION, "desparasitación interna"),
        ("externa", TipoRegistro.DESPARASITACION, "tratamiento contra pulgas y garrapatas"),
        ("consulta", TipoRegistro.CONSULTA, "control veterinario"),
    ],
)
def test_aviso_deseado(
    db_session: Session, cargar: Cargador, cual: str, tipo: TipoRegistro, motivo: str
) -> None:
    registro = getattr(cargar, cual)()

    assert avisos_deseados(db_session, HOY) == [
        AvisoDeseado(
            origen=(tipo, registro.id),
            fecha=PROXIMA,
            correo=CORREO,
            cliente="María",
            animal="Firulais",
            motivo=motivo,
        )
    ]


@pytest.mark.parametrize(
    "cambio",
    [
        "sin_casilla",
        "sin_fecha",
        "fecha_de_ayer",
        "anulado",
        "animal_de_baja",
        "animal_fallecido",
        "cliente_de_baja",
        "cliente_sin_correo",
    ],
)
def test_no_corresponde_aviso(
    db_session: Session, propietario: Usuario, cliente: Cliente, cargar: Cargador, cambio: str
) -> None:
    hoy = HOY
    if cambio == "sin_casilla":
        cargar.vacuna(enviar_recordatorio=False)
    elif cambio == "sin_fecha":
        cargar.vacuna(proxima=None)
    else:
        vacuna = cargar.vacuna()
    if cambio == "fecha_de_ayer":
        hoy = PROXIMA + timedelta(days=1)
    elif cambio == "anulado":
        sanidad.anular_vacuna(db_session, propietario, vacuna.id, "Error")
    elif cambio == "animal_de_baja":
        dar_de_baja_paciente(db_session, propietario, cargar.paciente.id)
    elif cambio == "animal_fallecido":
        marcar_fallecido(db_session, propietario, cargar.paciente.id, fecha=HOY)
    elif cambio == "cliente_de_baja":
        dar_de_baja_cliente(db_session, propietario, cliente.id)
    elif cambio == "cliente_sin_correo":
        editar_cliente(db_session, propietario, cliente.id, DATOS_CLIENTE)

    assert avisos_deseados(db_session, hoy) == []


def test_la_fecha_de_hoy_corresponde(db_session: Session, cargar: Cargador) -> None:
    cargar.vacuna()

    assert len(avisos_deseados(db_session, PROXIMA)) == 1


def test_la_huella_cambia_con_cada_dato() -> None:
    aviso = AvisoDeseado(
        (TipoRegistro.VACUNA, 1), PROXIMA, CORREO, "María", "Firulais", "vacunación"
    )
    cambios = [
        {"fecha": PROXIMA + timedelta(days=1)},
        {"correo": "otro@ejemplo.com"},
        {"cliente": "Ana"},
        {"animal": "Luna"},
        {"motivo": "control veterinario"},
    ]
    huellas = {replace(aviso, **cambio).huella for cambio in cambios}

    assert len(huellas | {aviso.huella}) == 6
    assert len(aviso.huella) == 64
    assert replace(aviso).huella == aviso.huella


# --- Avisos anteriores ---


def _origenes(avisos: list[AvisoAnterior]) -> list[tuple[TipoRegistro, int]]:
    return [aviso.origen for aviso in avisos]


@pytest.mark.parametrize(
    ("cual", "tipo", "descripcion"),
    [
        ("vacuna", TipoRegistro.VACUNA, "Vacuna Quíntuple: 12/01/2027"),
        ("antirrabica", TipoRegistro.ANTIRRABICA, "Antirrábica Rabisin: 12/01/2027"),
        (
            "interna",
            TipoRegistro.DESPARASITACION,
            "Desparasitación interna Total Full: 12/01/2027",
        ),
        (
            "externa",
            TipoRegistro.DESPARASITACION,
            "Desparasitación externa Total Full: 12/01/2027",
        ),
        (
            "consulta",
            TipoRegistro.CONSULTA,
            "Control de la consulta del 01/12/2026: 12/01/2027",
        ),
    ],
)
def test_avisos_anteriores_del_mismo_tipo(
    db_session: Session,
    propietario: Usuario,
    cargar: Cargador,
    cual: str,
    tipo: TipoRegistro,
    descripcion: str,
) -> None:
    # Hay uno de cada tipo: solo se ofrece el del mismo.
    anteriores = {
        nombre: getattr(cargar, nombre)()
        for nombre in ("vacuna", "antirrabica", "interna", "externa", "consulta")
    }
    nuevo = getattr(cargar, cual)()

    avisos = avisos_anteriores(db_session, propietario, (tipo, nuevo.id), HOY)

    assert avisos == [AvisoAnterior((tipo, anteriores[cual].id), PROXIMA, descripcion)]


def test_vacunas_con_otro_nombre_son_del_mismo_tipo(
    db_session: Session, propietario: Usuario, cargar: Cargador
) -> None:
    anterior = cargar.vacuna(nombre="Quíntuple")
    nuevo = cargar.vacuna(nombre="Tos de las perreras")

    avisos = avisos_anteriores(db_session, propietario, (TipoRegistro.VACUNA, nuevo.id), HOY)

    assert _origenes(avisos) == [(TipoRegistro.VACUNA, anterior.id)]


def test_avisos_anteriores_no_mira_la_fecha_del_nuevo(
    db_session: Session, propietario: Usuario, cargar: Cargador
) -> None:
    anterior = cargar.vacuna()
    nuevo = cargar.vacuna(proxima=None)

    avisos = avisos_anteriores(db_session, propietario, (TipoRegistro.VACUNA, nuevo.id), HOY)

    assert _origenes(avisos) == [(TipoRegistro.VACUNA, anterior.id)]


def test_avisos_anteriores_solo_ofrece_los_vigentes(
    db_session: Session, propietario: Usuario, cliente: Cliente, cargar: Cargador
) -> None:
    cargar.vacuna(proxima=None)
    cargar.vacuna(proxima=HOY - timedelta(days=1))
    cargar.vacuna(enviar_recordatorio=False)
    anulada = cargar.vacuna()
    sanidad.anular_vacuna(db_session, propietario, anulada.id, "Error")
    de_hoy = cargar.vacuna(proxima=HOY)
    nuevo = cargar.vacuna()
    # Sin correo no sale, pero podría cargarse después.
    editar_cliente(db_session, propietario, cliente.id, DATOS_CLIENTE)

    avisos = avisos_anteriores(db_session, propietario, (TipoRegistro.VACUNA, nuevo.id), HOY)

    assert _origenes(avisos) == [(TipoRegistro.VACUNA, de_hoy.id)]


# --- Cancelar ---


def test_cancelar_avisos(db_session: Session, cargar: Cargador, con_permisos: ConPermisos) -> None:
    vacuna, otra, consulta = cargar.vacuna(), cargar.vacuna(), cargar.consulta()
    empleado = con_permisos(Permiso.SANIDAD_EDITAR, Permiso.CLINICA_EDITAR)

    cancelar_avisos(
        db_session,
        empleado,
        [(TipoRegistro.VACUNA, vacuna.id), (TipoRegistro.CONSULTA, consulta.id)],
    )
    for registro in (vacuna, otra, consulta):
        db_session.refresh(registro)

    assert (vacuna.enviar_recordatorio, vacuna.updated_by) == (False, empleado.id)
    assert (consulta.enviar_recordatorio, consulta.updated_by) == (False, empleado.id)
    assert consulta.version == 2
    assert otra.enviar_recordatorio is True


def test_cancelar_avisos_exige_permiso(
    db_session: Session, cargar: Cargador, con_permisos: ConPermisos
) -> None:
    vacuna, consulta = cargar.vacuna(), cargar.consulta()
    empleado = con_permisos(Permiso.SANIDAD_EDITAR)

    with pytest.raises(PermisoDenegado):
        cancelar_avisos(
            db_session,
            empleado,
            [(TipoRegistro.VACUNA, vacuna.id), (TipoRegistro.CONSULTA, consulta.id)],
        )
    for registro in (vacuna, consulta):
        db_session.refresh(registro)

    assert vacuna.enviar_recordatorio is True
    assert consulta.enviar_recordatorio is True


def test_cancelar_no_toca_un_registro_que_ya_se_anulo(
    db_session: Session, propietario: Usuario, cargar: Cargador
) -> None:
    consulta = cargar.consulta()
    anular_consulta(db_session, propietario, consulta.id, "Error")
    version = consulta.version

    cancelar_avisos(db_session, propietario, [(TipoRegistro.CONSULTA, consulta.id)])
    db_session.refresh(consulta)

    assert consulta.version == version


# --- Estado en la ficha ---


@pytest.fixture
def config(db_session: Session) -> ConfigRecordatorios:
    config = ConfigRecordatorios(
        activo=True, url="https://x", clave_secreta="s", nombre_veterinaria="San Roque"
    )
    db_session.add(config)
    db_session.flush()
    return config


def _recordatorio(
    session: Session, vacuna_id: int, estado: EstadoRecordatorio, **datos: Any
) -> Recordatorio:
    fila = Recordatorio(**{"vacuna_id": vacuna_id, "fecha": PROXIMA, "estado": estado, **datos})
    session.add(fila)
    session.flush()
    return fila


SITUACIONES = {
    "sin_fecha": "",
    "enviado": "Enviado",
    "enviado_y_sin_casilla": "Enviado",
    "enviado_para_otra_fecha": "Pendiente",
    "fallido": "No se envió: Gmail no pudo enviarlo",
    "fallido_para_otra_fecha": "Pendiente",
    "sin_casilla": "No",
    "anulado": "No",
    "fecha_pasada": "No se envió: la fecha ya pasó",
    "sin_config": "Sin configurar",
    "config_inactiva": "Sin configurar",
    "sin_correo": "Sin correo",
    "animal_de_baja": "No",
    "animal_fallecido": "No",
    "cliente_de_baja": "No",
    "programado": "Programado",
    "programado_con_otros_datos": "Pendiente",
    "recien_cargado": "Pendiente",
    "pendiente": "Pendiente",
}


@pytest.mark.parametrize("situacion", SITUACIONES)
def test_textos_de_estado(
    db_session: Session,
    propietario: Usuario,
    cliente: Cliente,
    cargar: Cargador,
    config: ConfigRecordatorios,
    situacion: str,
) -> None:
    hoy = HOY
    paciente_id = cargar.paciente.id
    otra_fecha = PROXIMA - timedelta(days=5)
    vacuna = cargar.vacuna(
        proxima=None if situacion == "sin_fecha" else PROXIMA,
        enviar_recordatorio=not situacion.endswith("sin_casilla"),
    )
    if situacion.startswith("enviado"):
        fecha = otra_fecha if "otra_fecha" in situacion else PROXIMA
        _recordatorio(db_session, vacuna.id, EstadoRecordatorio.ENVIADO, fecha=fecha)
    elif situacion.startswith("fallido"):
        _recordatorio(
            db_session,
            vacuna.id,
            EstadoRecordatorio.FALLIDO,
            fecha=otra_fecha if "otra_fecha" in situacion else PROXIMA,
            detalle="Gmail no pudo enviarlo",
        )
    elif situacion.startswith("programado"):
        [aviso] = avisos_deseados(db_session, HOY)
        _recordatorio(db_session, vacuna.id, EstadoRecordatorio.PROGRAMADO, huella=aviso.huella)
        if situacion == "programado_con_otros_datos":
            datos = DATOS_CLIENTE.model_copy(update={"correo": "nuevo@ejemplo.com"})
            editar_cliente(db_session, propietario, cliente.id, datos)
    elif situacion == "pendiente":
        _recordatorio(db_session, vacuna.id, EstadoRecordatorio.PENDIENTE)
    elif situacion == "anulado":
        sanidad.anular_vacuna(db_session, propietario, vacuna.id, "Error")
    elif situacion == "fecha_pasada":
        hoy = PROXIMA + timedelta(days=1)
    elif situacion == "sin_config":
        db_session.delete(config)
    elif situacion == "config_inactiva":
        config.activo = False
    elif situacion == "sin_correo":
        editar_cliente(db_session, propietario, cliente.id, DATOS_CLIENTE)
    elif situacion == "animal_de_baja":
        dar_de_baja_paciente(db_session, propietario, paciente_id)
    elif situacion == "animal_fallecido":
        marcar_fallecido(db_session, propietario, paciente_id, fecha=HOY)
    elif situacion == "cliente_de_baja":
        dar_de_baja_cliente(db_session, propietario, cliente.id)
    db_session.flush()

    textos = textos_de_estado(db_session, propietario, paciente_id, hoy)

    assert textos == {(TipoRegistro.VACUNA, vacuna.id): SITUACIONES[situacion]}


def test_textos_de_estado_trae_los_cuatro_tipos(
    db_session: Session, propietario: Usuario, cargar: Cargador, config: ConfigRecordatorios
) -> None:
    esperados = {
        (TipoRegistro.VACUNA, cargar.vacuna().id),
        (TipoRegistro.ANTIRRABICA, cargar.antirrabica().id),
        (TipoRegistro.DESPARASITACION, cargar.interna().id),
        (TipoRegistro.CONSULTA, cargar.consulta().id),
    }

    assert set(textos_de_estado(db_session, propietario, cargar.paciente.id, HOY)) == esperados


def test_leer_el_estado_exige_un_usuario_activo(
    db_session: Session, empleado: Usuario, cargar: Cargador
) -> None:
    vacuna = cargar.vacuna()
    empleado.activo = False
    db_session.flush()

    with pytest.raises(PermisoDenegado):
        textos_de_estado(db_session, empleado, cargar.paciente.id, HOY)
    with pytest.raises(PermisoDenegado):
        avisos_anteriores(db_session, empleado, (TipoRegistro.VACUNA, vacuna.id), HOY)


def test_recordatorios_activos_lo_ve_cualquier_usuario_activo(
    db_session: Session, empleado: Usuario, config: ConfigRecordatorios
) -> None:
    assert recordatorios_activos(db_session, empleado) is True
    config.activo = False
    db_session.flush()
    assert recordatorios_activos(db_session, empleado) is False
    empleado.activo = False
    db_session.flush()
    with pytest.raises(PermisoDenegado):
        recordatorios_activos(db_session, empleado)


# --- Consentimiento ---


def _canales(*, correo: bool, whatsapp: bool) -> Any:
    return DATOS_CLIENTE.model_copy(
        update={
            "correo": CORREO,
            "recordatorios_por_correo": correo,
            "recordatorios_por_whatsapp": whatsapp,
        }
    )


def test_cliente_sin_correo_como_canal_no_tiene_avisos(
    db_session: Session, propietario: Usuario, cliente: Cliente, cargar: Cargador
) -> None:
    cargar.vacuna()
    editar_cliente(db_session, propietario, cliente.id, _canales(correo=False, whatsapp=True))

    assert avisos_deseados(db_session, HOY) == []


def test_estado_sin_consentimiento(
    db_session: Session,
    propietario: Usuario,
    cliente: Cliente,
    cargar: Cargador,
    config: ConfigRecordatorios,
) -> None:
    vacuna = cargar.vacuna()
    editar_cliente(db_session, propietario, cliente.id, _canales(correo=False, whatsapp=False))

    textos = textos_de_estado(db_session, propietario, cargar.paciente.id, HOY)

    assert textos == {(TipoRegistro.VACUNA, vacuna.id): "El cliente no quiere recordatorios"}


def test_estado_solo_whatsapp(
    db_session: Session,
    propietario: Usuario,
    cliente: Cliente,
    cargar: Cargador,
    config: ConfigRecordatorios,
) -> None:
    vacuna = cargar.vacuna()
    editar_cliente(db_session, propietario, cliente.id, _canales(correo=False, whatsapp=True))

    textos = textos_de_estado(db_session, propietario, cargar.paciente.id, HOY)

    assert textos == {(TipoRegistro.VACUNA, vacuna.id): "Sin correo"}
