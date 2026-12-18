"""Comparar lo que debería estar programado con lo que tiene Google, y comunicarlo."""

import threading
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from docvet.errores import ErrorDeCorreo
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.recordatorios import ConfigRecordatorios, EstadoRecordatorio, Recordatorio
from docvet.models.sanidad import Vacuna
from docvet.models.usuario import Usuario
from docvet.services.clientes import dar_de_baja_cliente, editar_cliente
from docvet.services.config_recordatorios import guardar_config
from docvet.services.esquemas import DatosVacuna
from docvet.services.pacientes import (
    dar_de_baja_paciente,
    editar_paciente,
    marcar_fallecido,
    reactivar_paciente,
)
from docvet.services.sanidad import anular_vacuna, editar_vacuna, registrar_vacuna
from docvet.services.sincronizacion import (
    Resumen,
    contar_pendientes,
    hay_que_avisar,
    sincronizar,
    vaciar_cuenta,
)
from tests.google_en_memoria import GoogleEnMemoria
from tests.services.conftest import DATOS_CLIENTE, FIRULAIS
from tests.services.test_config_recordatorios import DATOS as CONFIG
from tests.services.test_config_recordatorios import OTRA_URL

HOY = date(2026, 12, 16)
PROXIMA = date(2027, 1, 12)
CON_CORREO = DATOS_CLIENTE.model_copy(update={"correo": "maria@ejemplo.com"})
VACUNA = DatosVacuna(
    nombre_comercial="Quíntuple",
    fecha_aplicacion=date(2026, 12, 1),
    fecha_proxima_dosis=PROXIMA,
)

Estado = EstadoRecordatorio


@pytest.fixture
def cliente(db_session: Session, propietario: Usuario, cliente: Cliente) -> Cliente:
    return editar_cliente(db_session, propietario, cliente.id, CON_CORREO)


@pytest.fixture
def config(db_session: Session, propietario: Usuario) -> ConfigRecordatorios:
    return guardar_config(db_session, propietario, CONFIG)


@pytest.fixture
def vacuna(
    db_session: Session, propietario: Usuario, paciente: Paciente, config: ConfigRecordatorios
) -> Vacuna:
    return registrar_vacuna(db_session, propietario, paciente.id, VACUNA)


@pytest.fixture
def google() -> GoogleEnMemoria:
    return GoogleEnMemoria()


@pytest.fixture
def comunicar(db_session: Session, google: GoogleEnMemoria) -> Callable[..., Resumen]:
    """Sincroniza con sesiones propias sobre la conexión del test."""
    conexion = db_session.connection()

    def fabrica() -> Session:
        return Session(
            bind=conexion, join_transaction_mode="create_savepoint", expire_on_commit=False
        )

    def _comunicar(hoy: date = HOY) -> Resumen:
        db_session.commit()
        resumen = sincronizar(fabrica, google.crear, hoy)
        db_session.expire_all()
        return resumen

    return _comunicar


def _fila(session: Session) -> Recordatorio:
    return session.scalars(select(Recordatorio)).one()


def _editar(session: Session, actor: Usuario, vacuna: Vacuna, **cambios: object) -> None:
    editar_vacuna(session, actor, vacuna.id, VACUNA.model_copy(update=cambios))


# --- Programar ---


def test_programa_uno_nuevo(
    db_session: Session, vacuna: Vacuna, google: GoogleEnMemoria, comunicar
) -> None:
    resumen = comunicar()

    fila = _fila(db_session)
    [(clave, aviso)] = google.avisos.items()
    assert resumen == Resumen(comunicado=True, ocupado=False, cambios=1, pendientes=0, error=None)
    assert (fila.clave, fila.estado, fila.fecha) == (clave, Estado.PROGRAMADO, PROXIMA)
    assert fila.huella == aviso.huella
    assert fila.vacuna_id == vacuna.id
    envio = google.pedidos[0].envio
    assert (envio.nombre, envio.telefono, envio.hora) == (
        "Veterinaria San Roque",
        "351 555-1234",
        7,
    )


def test_sin_cambios_no_vuelve_a_mandar(vacuna: Vacuna, google: GoogleEnMemoria, comunicar) -> None:
    comunicar()

    resumen = comunicar()

    # Llama igual: así viaja la configuración y se comprueba la conexión.
    assert len(google.pedidos) == 2
    assert google.pedidos[1].vacio
    assert (resumen.comunicado, resumen.cambios) == (True, 0)


@pytest.mark.parametrize("cambio", ["fecha", "correo", "animal"])
def test_un_cambio_lo_actualiza_con_la_misma_clave(
    db_session: Session,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
    cambio: str,
) -> None:
    comunicar()
    [clave] = google.avisos
    if cambio == "fecha":
        _editar(db_session, propietario, vacuna, fecha_proxima_dosis=date(2027, 2, 1))
    elif cambio == "correo":
        datos = CON_CORREO.model_copy(update={"correo": "nuevo@ejemplo.com"})
        editar_cliente(db_session, propietario, cliente.id, datos)
    else:
        datos_animal = FIRULAIS.model_copy(update={"nombre": "Firu"})
        editar_paciente(db_session, propietario, paciente.id, datos_animal)

    comunicar()

    assert list(google.avisos) == [clave]
    aviso = google.avisos[clave]
    assert (aviso.fecha, aviso.correo, aviso.animal) == (
        date(2027, 2, 1) if cambio == "fecha" else PROXIMA,
        "nuevo@ejemplo.com" if cambio == "correo" else "maria@ejemplo.com",
        "Firu" if cambio == "animal" else "Firulais",
    )
    fila = _fila(db_session)
    assert (fila.estado, fila.fecha, fila.huella) == (
        Estado.PROGRAMADO,
        aviso.fecha,
        aviso.huella,
    )


@pytest.mark.parametrize(
    "cambio", ["casilla", "anulacion", "fallecimiento", "baja_animal", "baja_cliente", "correo"]
)
def test_lo_que_deja_de_corresponder_se_cancela(
    db_session: Session,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
    cambio: str,
) -> None:
    comunicar()
    if cambio == "casilla":
        _editar(db_session, propietario, vacuna, enviar_recordatorio=False)
    elif cambio == "anulacion":
        anular_vacuna(db_session, propietario, vacuna.id, "Error")
    elif cambio == "fallecimiento":
        marcar_fallecido(db_session, propietario, paciente.id, fecha=HOY)
    elif cambio == "baja_animal":
        dar_de_baja_paciente(db_session, propietario, paciente.id)
    elif cambio == "baja_cliente":
        dar_de_baja_cliente(db_session, propietario, cliente.id)
    else:
        editar_cliente(db_session, propietario, cliente.id, DATOS_CLIENTE)

    comunicar()

    assert google.avisos == {}
    assert _fila(db_session).estado is Estado.CANCELADO
    # Ya cancelado, no se vuelve a mandar.
    comunicar()
    assert google.pedidos[-1].vacio


def test_reactivar_lo_programa_de_nuevo(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    comunicar()
    dar_de_baja_paciente(db_session, propietario, paciente.id)
    comunicar()
    reactivar_paciente(db_session, propietario, paciente.id)

    comunicar()

    assert len(google.avisos) == 1
    assert _fila(db_session).estado is Estado.PROGRAMADO


# --- Cuando algo falla ---


def test_sin_conexion_queda_pendiente_y_despues_sale(
    db_session: Session,
    config: ConfigRecordatorios,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    google.caido = True

    resumen = comunicar()

    assert (resumen.comunicado, resumen.pendientes) == (False, 1)
    assert resumen.error == config.ultimo_error == "No se pudo conectar con Google."
    assert config.ultima_comunicacion is None
    assert _fila(db_session).estado is Estado.PENDIENTE

    google.caido = False
    resumen = comunicar()

    assert (resumen.comunicado, resumen.error, resumen.pendientes) == (True, None, 0)
    assert config.ultimo_error is None
    assert config.ultima_comunicacion is not None
    assert config.version_script == google.version
    assert len(google.avisos) == 1


def test_respuesta_perdida_no_duplica(
    db_session: Session, vacuna: Vacuna, google: GoogleEnMemoria, comunicar
) -> None:
    google.perder_respuesta = True
    comunicar()
    google.perder_respuesta = False

    comunicar()

    assert len(google.avisos) == 1
    assert _fila(db_session).estado is Estado.PROGRAMADO


def test_respuesta_perdida_y_despues_cancelado(
    db_session: Session,
    propietario: Usuario,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    google.perder_respuesta = True
    comunicar()
    google.perder_respuesta = False
    _editar(db_session, propietario, vacuna, enviar_recordatorio=False)

    comunicar()

    assert google.avisos == {}


def test_respuesta_perdida_al_mover_uno_enviado_y_despues_cancelado(
    db_session: Session,
    propietario: Usuario,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    # El aviso ya salió; se le pone otra fecha, llega a Google y la respuesta se pierde.
    comunicar()
    google.enviar_los_de(PROXIMA)
    comunicar(PROXIMA)
    _editar(db_session, propietario, vacuna, fecha_proxima_dosis=date(2027, 6, 1))
    google.perder_respuesta = True
    comunicar(PROXIMA)
    google.perder_respuesta = False
    _editar(
        db_session,
        propietario,
        vacuna,
        fecha_proxima_dosis=date(2027, 6, 1),
        enviar_recordatorio=False,
    )

    comunicar(PROXIMA)

    assert google.avisos == {}


# --- Después del envío ---


def test_el_dia_del_envio_se_entera_de_que_salio(
    db_session: Session, vacuna: Vacuna, google: GoogleEnMemoria, comunicar
) -> None:
    comunicar()
    comunicar(PROXIMA)
    assert google.pedidos[-1].consultar == list(google.avisos)
    google.enviar_los_de(PROXIMA)

    resumen = comunicar(PROXIMA)

    fila = _fila(db_session)
    assert resumen.cambios == 1
    assert (fila.estado, fila.enviado_at) == (
        Estado.ENVIADO,
        datetime(2027, 1, 12, 10, 20, tzinfo=UTC),
    )
    comunicar(PROXIMA)
    assert google.pedidos[-1].vacio


def test_enviado_hoy_y_editado_no_se_repite(
    db_session: Session,
    propietario: Usuario,
    cliente: Cliente,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    comunicar()
    google.enviar_los_de(PROXIMA)
    datos = CON_CORREO.model_copy(update={"correo": "nuevo@ejemplo.com"})
    editar_cliente(db_session, propietario, cliente.id, datos)

    comunicar(PROXIMA)  # DocVet todavía no sabía que había salido

    assert google.avisos == {}
    assert _fila(db_session).estado is Estado.ENVIADO
    editar_cliente(db_session, propietario, cliente.id, CON_CORREO)
    comunicar(PROXIMA)
    assert google.pedidos[-1].vacio


def test_enviado_y_con_fecha_nueva_se_programa(
    db_session: Session,
    propietario: Usuario,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    comunicar()
    google.enviar_los_de(PROXIMA)
    comunicar(PROXIMA)
    _editar(db_session, propietario, vacuna, fecha_proxima_dosis=date(2027, 6, 1))

    comunicar(PROXIMA)

    assert [aviso.fecha for aviso in google.avisos.values()] == [date(2027, 6, 1)]


def test_cancelar_uno_movido_que_google_tiene_por_enviado_no_lo_da_por_enviado(
    db_session: Session,
    propietario: Usuario,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    # Salió, se le puso otra fecha sin conexión y se lo desmarcó: Google solo sabe del viejo.
    comunicar()
    google.enviar_los_de(PROXIMA)
    comunicar(PROXIMA)
    google.caido = True
    nueva = {"fecha_proxima_dosis": date(2027, 6, 1)}
    _editar(db_session, propietario, vacuna, **nueva)
    comunicar(PROXIMA)
    google.caido = False
    _editar(db_session, propietario, vacuna, **nueva, enviar_recordatorio=False)
    comunicar(PROXIMA)
    assert _fila(db_session).estado is Estado.CANCELADO

    # Si se vuelve a marcar, se programa.
    _editar(db_session, propietario, vacuna, **nueva)
    comunicar(PROXIMA)

    assert len(google.avisos) == 1


def test_semanas_cerrado(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    for dia in (13, 14):
        datos = VACUNA.model_copy(update={"fecha_proxima_dosis": date(2027, 1, dia)})
        registrar_vacuna(db_session, propietario, paciente.id, datos)
    comunicar()
    google.enviar_los_de(PROXIMA)
    fallido, perdido = list(google.avisos)
    del google.avisos[fallido], google.avisos[perdido]
    google.fallidos[fallido] = "Gmail no pudo enviarlo"

    comunicar(date(2027, 2, 20))

    pedido = google.pedidos[-1]
    assert (pedido.guardar, pedido.cancelar, len(pedido.consultar)) == ([], [], 3)
    filas = db_session.scalars(select(Recordatorio).order_by(Recordatorio.fecha))
    assert [(fila.estado, fila.detalle) for fila in filas] == [
        (Estado.ENVIADO, None),
        (Estado.FALLIDO, "Gmail no pudo enviarlo"),
        (Estado.FALLIDO, "No hay constancia del envío"),
    ]


def test_fallido_solo_se_reintenta_si_cambia(
    db_session: Session,
    propietario: Usuario,
    cliente: Cliente,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    comunicar()
    [clave] = google.avisos
    google.avisos.clear()
    google.fallidos[clave] = "Gmail no pudo enviarlo"
    comunicar(PROXIMA)
    assert _fila(db_session).estado is Estado.FALLIDO
    comunicar(PROXIMA)
    assert google.pedidos[-1].vacio

    datos = CON_CORREO.model_copy(update={"correo": "nuevo@ejemplo.com"})
    editar_cliente(db_session, propietario, cliente.id, datos)
    comunicar(PROXIMA)

    assert google.avisos[clave].correo == "nuevo@ejemplo.com"


# --- Grupos, dos PCs y cambios en el medio ---


def test_mas_de_cien_avisos_van_en_grupos(
    db_session: Session,
    propietario: Usuario,
    paciente: Paciente,
    config: ConfigRecordatorios,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    db_session.add_all(
        Vacuna(
            paciente_id=paciente.id,
            nombre_comercial=f"V{n}",
            fecha_aplicacion=date(2026, 12, 1),
            fecha_proxima_dosis=PROXIMA,
        )
        for n in range(250)
    )
    db_session.flush()

    def caer_en_el_segundo() -> None:
        google.caido = len(google.pedidos) >= 1

    google.al_recibir = caer_en_el_segundo
    resumen = comunicar()

    # El primer grupo quedó guardado aunque después se cortó.
    assert (resumen.comunicado, resumen.cambios, resumen.pendientes) == (False, 100, 150)

    google.al_recibir, google.caido = None, False
    google.pedidos.clear()
    comunicar()
    assert [len(pedido.guardar) for pedido in google.pedidos] == [100, 50]
    assert len(google.avisos) == 250


def test_un_cambio_durante_la_llamada_no_se_pierde(
    db_session: Session,
    propietario: Usuario,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    def editar() -> None:
        google.al_recibir = None
        _editar(db_session, propietario, vacuna, fecha_proxima_dosis=date(2027, 2, 1))
        db_session.commit()

    google.al_recibir = editar
    resumen = comunicar()
    assert resumen.pendientes == 1

    comunicar()

    assert [aviso.fecha for aviso in google.avisos.values()] == [date(2027, 2, 1)]


def test_cambiar_de_cuenta_durante_la_llamada_descarta_la_respuesta(
    db_session: Session,
    propietario: Usuario,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
) -> None:
    def cambiar() -> None:
        guardar_config(db_session, propietario, CONFIG.model_copy(update={"url": OTRA_URL}))
        db_session.commit()

    google.al_recibir = cambiar
    comunicar()

    # La cuenta nueva todavía no tiene el aviso: tiene que seguir pendiente.
    assert _fila(db_session).estado is Estado.PENDIENTE


@pytest.fixture
def base_confirmada(engine: Engine) -> Iterator[None]:
    with Session(engine) as session:
        session.add(
            ConfigRecordatorios(
                activo=True, url=CONFIG.url, clave_secreta="s", nombre_veterinaria="San Roque"
            )
        )
        session.commit()
    yield
    with engine.begin() as conexion:
        conexion.execute(text("TRUNCATE config_recordatorios"))


def test_dos_pcs_a_la_vez(engine: Engine, base_confirmada: None) -> None:
    una, otra = GoogleEnMemoria(), GoogleEnMemoria()
    resumenes = []
    abiertas = []

    def desde_la_otra_pc() -> None:
        with engine.connect() as conexion:
            abiertas.append(
                conexion.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity"
                        " WHERE datname = current_database() AND state = 'idle in transaction'"
                    )
                )
            )
        resumenes.append(sincronizar(lambda: Session(engine), otra.crear, HOY))

    una.al_recibir = desde_la_otra_pc

    assert sincronizar(lambda: Session(engine), una.crear, HOY).comunicado
    assert resumenes == [Resumen(False, True, 0, 0, None)]
    assert otra.pedidos == []
    assert abiertas == [0]  # nada queda en una transacción mientras responde Google
    # Al terminar suelta el turno.
    assert sincronizar(lambda: Session(engine), otra.crear, HOY).comunicado


def test_una_falla_inesperada_tambien_suelta_el_turno(
    engine: Engine, base_confirmada: None
) -> None:
    google = GoogleEnMemoria()

    def explotar() -> None:
        raise RuntimeError("inesperado")

    google.al_recibir = explotar
    with pytest.raises(RuntimeError):
        sincronizar(lambda: Session(engine), google.crear, HOY)

    assert sincronizar(lambda: Session(engine), GoogleEnMemoria().crear, HOY).comunicado


# --- Sin configurar y aviso general ---


@pytest.mark.parametrize("configurado", [True, False])
def test_desactivado_no_llama_a_google(
    db_session: Session,
    propietario: Usuario,
    config: ConfigRecordatorios,
    vacuna: Vacuna,
    google: GoogleEnMemoria,
    comunicar,
    configurado: bool,
) -> None:
    if configurado:
        guardar_config(db_session, propietario, CONFIG.model_copy(update={"activo": False}))
    else:
        db_session.delete(config)

    assert comunicar() == Resumen(False, False, 0, 0, None)
    assert google.pedidos == []


def test_contar_pendientes(
    db_session: Session, propietario: Usuario, vacuna: Vacuna, comunicar
) -> None:
    assert contar_pendientes(db_session, HOY) == 1
    comunicar()
    assert contar_pendientes(db_session, HOY) == 0
    _editar(db_session, propietario, vacuna, enviar_recordatorio=False)
    assert contar_pendientes(db_session, HOY) == 1
    guardar_config(db_session, propietario, CONFIG.model_copy(update={"activo": False}))
    assert contar_pendientes(db_session, HOY) == 0


@pytest.mark.parametrize(
    ("minutos", "pendiente", "error", "activo", "avisa"),
    [
        (59, True, None, True, False),
        (61, True, None, True, True),
        (61, False, "Sin conexión", True, True),
        (61, False, None, True, False),
        (61, True, "Sin conexión", False, False),
        (None, True, None, True, True),  # nunca se comunicó y hace rato que está configurado
    ],
)
def test_hay_que_avisar(
    db_session: Session,
    propietario: Usuario,
    config: ConfigRecordatorios,
    vacuna: Vacuna,
    minutos: int | None,
    pendiente: bool,
    error: str | None,
    activo: bool,
    avisa: bool,
) -> None:
    ahora = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    if not pendiente:
        _editar(db_session, propietario, vacuna, enviar_recordatorio=False)
    config.created_at = ahora - timedelta(days=1)
    config.ultima_comunicacion = None if minutos is None else ahora - timedelta(minutes=minutos)
    config.ultimo_error = error
    config.activo = activo
    db_session.flush()

    assert hay_que_avisar(db_session, HOY, ahora) is avisa


def test_sin_configurar_no_avisa(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    registrar_vacuna(db_session, propietario, paciente.id, VACUNA)

    assert hay_que_avisar(db_session, HOY, datetime.now(UTC)) is False


# --- Vaciar la cuenta ---


def test_vaciar_la_cuenta_la_deja_lista_para_reprogramar(
    db_session: Session, vacuna: Vacuna, google: GoogleEnMemoria, comunicar
) -> None:
    comunicar()
    conexion = db_session.connection()
    db_session.commit()

    vaciar_cuenta(lambda: Session(conexion, expire_on_commit=False), google.crear, HOY)
    db_session.expire_all()

    assert (google.avisos, google.vaciados) == ({}, 1)
    assert _fila(db_session).estado is Estado.PENDIENTE
    comunicar()
    assert len(google.avisos) == 1


def test_vaciar_espera_el_turno(engine: Engine, base_confirmada: None) -> None:
    """Si DocVet justo se está comunicando, espera en vez de fallar."""
    una, otra = GoogleEnMemoria(), GoogleEnMemoria()
    errores: list[str] = []
    hilos: list[threading.Thread] = []

    def intentar_sin_esperar_y_esperando() -> None:
        try:
            vaciar_cuenta(lambda: Session(engine), otra.crear, HOY, espera=0)
        except ErrorDeCorreo as error:
            errores.append(str(error))
        hilo = threading.Thread(
            target=lambda: vaciar_cuenta(lambda: Session(engine), otra.crear, HOY, espera=10)
        )
        hilo.start()
        hilos.append(hilo)

    una.al_recibir = intentar_sin_esperar_y_esperando
    sincronizar(lambda: Session(engine), una.crear, HOY)
    hilos[0].join(10)

    assert errores == ["Otra PC se está comunicando con Google. Probá de nuevo en un minuto."]
    assert otra.vaciados == 1
