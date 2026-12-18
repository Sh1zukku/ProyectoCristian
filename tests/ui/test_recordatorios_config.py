"""Pantalla «Recordatorios»: la configuración, las pruebas y el cambio de cuenta."""

from datetime import date

import pytest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from sqlalchemy import select

from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.models.recordatorios import ConfigRecordatorios, EstadoRecordatorio, Recordatorio
from docvet.models.usuario import Usuario
from docvet.services.clientes import editar_cliente
from docvet.services.config_recordatorios import guardar_config
from docvet.services.esquemas import DatosVacuna
from docvet.services.sanidad import registrar_vacuna
from docvet.services.sincronizacion import sincronizar
from docvet.ui import recordatorios as modulo
from docvet.ui.contexto import ContextoApp
from docvet.ui.recordatorios import RecordatoriosPestana
from docvet.ui.sesion_usuario import SesionUsuario
from tests.google_en_memoria import GoogleEnMemoria
from tests.ui.conftest import DATOS_CLIENTE, VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, EjecutorDiferido, base_caida
from tests.ui.test_sincronizador import CONFIG, PROXIMA

URL = CONFIG.url
OTRA_URL = "https://script.google.com/macros/s/otra/exec"
SIN_CONEXION = "No se pudo conectar con Google."
MENSAJE_DIRECCION = (
    "La dirección tiene que empezar con https://script.google.com/ y terminar en /exec."
)
NO_SE_PUDO_VACIAR = (
    "No se pudo vaciar la cuenta anterior: podrían salir avisos repetidos. Para evitarlo, "
    "entrá a esa cuenta y borrá el script. ¿Seguir igual?"
)


class Cuentas:
    """Una cuenta de Gmail por dirección."""

    def __init__(self) -> None:
        self.vieja, self.nueva = GoogleEnMemoria(), GoogleEnMemoria()
        self.pedidas: list[tuple[str, str]] = []

    def crear(self, url: str, clave_secreta: str) -> GoogleEnMemoria:
        self.pedidas.append((url, clave_secreta))
        return {URL: self.vieja, OTRA_URL: self.nueva}[url]


@pytest.fixture
def cuentas() -> Cuentas:
    return Cuentas()


@pytest.fixture
def sesion(ventana: VentanaDePrueba, propietario: Usuario) -> SesionUsuario:
    return ventana.abrir(propietario)


@pytest.fixture
def configurado(contexto: ContextoApp, propietario: Usuario) -> None:
    with contexto.transaccion() as s:
        guardar_config(s, propietario, CONFIG)


def abrir(sesion: SesionUsuario, cuentas: Cuentas) -> RecordatoriosPestana:
    pestana = sesion.abrir_pestana(
        "recordatorios", "Recordatorios", lambda: RecordatoriosPestana(sesion, cuentas.crear)
    )
    assert isinstance(pestana, RecordatoriosPestana)
    return pestana


def leer_config(contexto: ContextoApp) -> ConfigRecordatorios:
    with contexto.transaccion() as s:
        return s.scalars(select(ConfigRecordatorios)).one()


def completar(p: RecordatoriosPestana, url: str = URL) -> None:
    p.casilla_activo.setChecked(True)
    p.campo_url.setText(url)
    p.campo_nombre.setText("San Roque")
    p.campo_telefono.setText("351 555-1234")


# --- Quién la ve ---


def test_solo_la_ve_el_propietario(
    ventana: VentanaDePrueba, sesion: SesionUsuario, empleado: Usuario
):
    assert ventana.accion_recordatorios.isVisible()
    ventana.accion_recordatorios.trigger()
    assert isinstance(sesion.pestanas.currentWidget(), RecordatoriosPestana)
    ventana.abrir(empleado)
    assert not ventana.accion_recordatorios.isVisible()


def test_un_empleado_no_puede_leer_la_configuracion(
    ventana: VentanaDePrueba, empleado: Usuario, cuentas: Cuentas
):
    p = abrir(ventana.abrir(empleado), cuentas)
    assert "Solo el propietario" in p.mensaje.text()
    assert not p.boton_guardar.isEnabled() and not p.boton_copiar.isEnabled()


# --- Guardar ---


def test_guardar_y_releer(contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas):
    pedidas: list[bool] = []
    contexto.sincronizar = lambda: pedidas.append(True)
    p = abrir(sesion, cuentas)
    assert (p.casilla_activo.isChecked(), p.campo_hora.value()) == (False, 7)
    assert not p.tiene_cambios()
    completar(p)
    p.campo_hora.setValue(9)
    assert p.tiene_cambios()
    p.boton_guardar.click()
    assert p.mensaje.text() == "" and not p.tiene_cambios()
    assert p.informe.text() == "Se guardaron los cambios."
    assert pedidas == [True]  # se comunica enseguida
    config = leer_config(contexto)
    assert (config.activo, config.url, config.nombre_veterinaria) == (True, URL, "San Roque")
    assert (config.telefono, config.hora_envio) == ("351 555-1234", 9)
    sesion.cerrar_pestana(sesion.pestanas.indexOf(p))
    p = abrir(sesion, cuentas)
    assert (p.campo_url.text(), p.campo_hora.value()) == (URL, 9)


@pytest.mark.parametrize(
    ("url", "mensaje"),
    [
        ("https://script.google.com/macros/s/x/dev", MENSAJE_DIRECCION),
        ("", "Para activar los recordatorios, pegá la dirección del script."),
    ],
)
def test_direccion_invalida_muestra_el_mensaje(
    contexto: ContextoApp,
    sesion: SesionUsuario,
    cuentas: Cuentas,
    configurado: None,
    url: str,
    mensaje: str,
):
    p = abrir(sesion, cuentas)
    p.campo_url.setText(url)
    p.boton_guardar.click()
    assert p.mensaje.text() == mensaje
    assert leer_config(contexto).url == URL
    assert cuentas.vieja.vaciados == 0  # se valida antes de tocar la cuenta anterior


def test_falta_el_nombre(sesion: SesionUsuario, cuentas: Cuentas):
    p = abrir(sesion, cuentas)
    p.boton_guardar.click()
    assert p.mensaje.text() == "Nombre de la veterinaria: es obligatorio."


# --- El script ---


def test_copiar_deja_el_script_en_el_portapapeles(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas
):
    p = abrir(sesion, cuentas)
    p.boton_copiar.click()
    texto = QApplication.clipboard().text()
    assert f"CLAVE_SECRETA = '{leer_config(contexto).clave_secreta}'" in texto
    assert "copiado" in p.informe.text()


def test_regenerar_la_clave_pregunta_antes(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas, avisos: AvisosFalsos
):
    p = abrir(sesion, cuentas)
    clave = leer_config(contexto).clave_secreta
    avisos.respuesta_confirmar = False
    p.boton_regenerar.click()
    assert len(avisos.confirmaciones) == 1 and leer_config(contexto).clave_secreta == clave
    avisos.respuesta_confirmar = True
    p.boton_regenerar.click()
    assert leer_config(contexto).clave_secreta != clave


def test_avisa_si_el_script_es_viejo(
    contexto: ContextoApp,
    sesion: SesionUsuario,
    cuentas: Cuentas,
    configurado: None,
    monkeypatch: pytest.MonkeyPatch,
):
    aviso = "Hay una versión nueva del script: copialo y volvé a publicarlo."
    assert aviso not in abrir(sesion, cuentas).situacion.text()
    sincronizar(contexto.fabrica, cuentas.crear, date.today())
    p = abrir(sesion, cuentas)
    p.actualizar_situacion()
    assert aviso not in p.situacion.text()
    monkeypatch.setattr(modulo, "version_incluida", lambda: 3)
    p.actualizar_situacion()
    assert aviso in p.situacion.text()


# --- Pruebas ---


def test_probar_conexion(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas, avisos: AvisosFalsos
):
    p = abrir(sesion, cuentas)
    completar(p)  # sin guardar: se prueba lo que está escrito
    p.boton_probar.click()
    assert p.informe.text() == "La conexión funciona."
    assert cuentas.pedidas == [(URL, leer_config(contexto).clave_secreta)]
    assert cuentas.vieja.pedidos[0].vacio
    cuentas.vieja.caido = True
    p.boton_probar.click()
    assert (p.mensaje.text(), p.informe.text()) == (SIN_CONEXION, "")
    assert avisos.errores == []
    p.campo_url.setText("x")
    p.boton_probar.click()
    assert p.mensaje.text() == MENSAJE_DIRECCION


def test_correo_de_prueba(sesion: SesionUsuario, cuentas: Cuentas):
    p = abrir(sesion, cuentas)
    completar(p)
    p.boton_prueba.click()
    assert p.mensaje.text() == "Indicá a qué correo enviar la prueba."
    p.campo_prueba.setText("dueno@")
    p.boton_prueba.click()
    assert p.mensaje.text() == "El correo no tiene un formato válido."
    assert cuentas.vieja.pruebas == []
    p.campo_prueba.setText(" dueno@ejemplo.com ")
    p.boton_prueba.click()
    [(correo, envio)] = cuentas.vieja.pruebas
    assert (correo, envio.nombre, envio.telefono) == (
        "dueno@ejemplo.com",
        "San Roque",
        "351 555-1234",
    )
    assert p.informe.text() == "Se envió la prueba a dueno@ejemplo.com. Puede tardar un minuto."


def test_mientras_espera_a_google_no_se_puede_apretar_nada(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas
):
    ejecutor = contexto.ejecutor = EjecutorDiferido()
    p = abrir(sesion, cuentas)
    completar(p)
    p.boton_probar.click()
    botones = (p.boton_probar, p.boton_prueba, p.boton_guardar, p.boton_regenerar)
    assert not any(boton.isEnabled() for boton in botones)
    ejecutor.correr_una()
    assert all(boton.isEnabled() for boton in botones)


def test_cerrar_la_pestana_con_una_prueba_en_curso(
    qtbot: QtBot, contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas
):
    ejecutor = contexto.ejecutor = EjecutorDiferido()
    p = abrir(sesion, cuentas)
    completar(p)
    p.boton_probar.click()
    with qtbot.waitSignal(p.destroyed):
        sesion.cerrar_pestana(sesion.pestanas.indexOf(p))
    ejecutor.correr_una()  # no falla al llegar la respuesta


# --- Cambiar de cuenta ---


@pytest.fixture
def programado(
    contexto: ContextoApp,
    propietario: Usuario,
    cliente: Cliente,
    paciente: Paciente,
    configurado: None,
    cuentas: Cuentas,
) -> None:
    """Un aviso ya programado en la cuenta vieja."""
    with contexto.transaccion() as s:
        datos = DATOS_CLIENTE.model_copy(update={"correo": "laura@ejemplo.com"})
        editar_cliente(s, propietario, cliente.id, datos)
        vacuna = DatosVacuna(
            nombre_comercial="Quíntuple",
            fecha_aplicacion=date.today(),
            fecha_proxima_dosis=PROXIMA,
        )
        registrar_vacuna(s, propietario, paciente.id, vacuna)
    sincronizar(contexto.fabrica, cuentas.crear, date.today())
    assert len(cuentas.vieja.avisos) == 1


def estado(contexto: ContextoApp) -> EstadoRecordatorio:
    with contexto.transaccion() as s:
        return s.scalars(select(Recordatorio.estado)).one()


def test_cambiar_de_cuenta_vacia_la_anterior(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas, programado: None
):
    p = abrir(sesion, cuentas)
    p.campo_url.setText(OTRA_URL)
    p.boton_guardar.click()
    assert (cuentas.vieja.vaciados, cuentas.vieja.avisos) == (1, {})
    assert leer_config(contexto).url == OTRA_URL
    sincronizar(contexto.fabrica, cuentas.crear, date.today())
    assert len(cuentas.nueva.avisos) == 1


def test_lo_que_ya_salio_de_la_cuenta_anterior_no_se_repite_en_la_nueva(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas, programado: None
):
    # Salió, y DocVet todavía no lo sabe.
    with contexto.transaccion() as s:
        s.scalars(select(Recordatorio)).one().fecha = date.today()
        vacuna = s.scalars(select(Recordatorio)).one().vacuna_id
        s.connection().exec_driver_sql(
            "UPDATE vacuna SET fecha_aplicacion = CURRENT_DATE - 30,"
            f" fecha_proxima_dosis = CURRENT_DATE WHERE id = {vacuna}"
        )
    cuentas.vieja.enviar_los_de(PROXIMA)
    cuentas.vieja.enviados = dict.fromkeys(cuentas.vieja.enviados, date.today())
    p = abrir(sesion, cuentas)
    p.campo_url.setText(OTRA_URL)
    p.boton_guardar.click()
    assert estado(contexto) is EstadoRecordatorio.ENVIADO
    sincronizar(contexto.fabrica, cuentas.crear, date.today())
    assert cuentas.nueva.avisos == {}


def test_si_la_anterior_no_responde_pide_confirmacion(
    contexto: ContextoApp,
    sesion: SesionUsuario,
    cuentas: Cuentas,
    avisos: AvisosFalsos,
    programado: None,
):
    cuentas.vieja.caido = True
    p = abrir(sesion, cuentas)
    p.campo_url.setText(OTRA_URL)
    avisos.respuesta_confirmar = False
    p.boton_guardar.click()
    assert avisos.confirmaciones == [NO_SE_PUDO_VACIAR]
    assert leer_config(contexto).url == URL
    assert p.campo_url.text() == OTRA_URL and p.tiene_cambios()  # no se pierde lo escrito
    avisos.respuesta_confirmar = True
    p.boton_guardar.click()
    assert leer_config(contexto).url == OTRA_URL


def test_si_se_vacio_pero_no_se_guardo_se_vuelve_a_programar(
    contexto: ContextoApp,
    sesion: SesionUsuario,
    cuentas: Cuentas,
    avisos: AvisosFalsos,
    programado: None,
    monkeypatch: pytest.MonkeyPatch,
):
    # Google vació la cuenta, pero la respuesta se perdió y el propietario decide no seguir.
    vaciar = cuentas.vieja.vaciar

    def vaciar_sin_respuesta() -> int:
        vaciar()
        cuentas.vieja.caido = True
        return cuentas.vieja.vaciar()

    monkeypatch.setattr(cuentas.vieja, "vaciar", vaciar_sin_respuesta)
    avisos.respuesta_confirmar = False
    p = abrir(sesion, cuentas)
    p.campo_url.setText(OTRA_URL)
    p.boton_guardar.click()
    assert cuentas.vieja.avisos == {}
    cuentas.vieja.caido = False
    sincronizar(contexto.fabrica, cuentas.crear, date.today())
    assert len(cuentas.vieja.avisos) == 1


def test_desactivar_vacia_la_cuenta(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas, programado: None
):
    p = abrir(sesion, cuentas)
    p.casilla_activo.setChecked(False)
    p.boton_guardar.click()
    assert cuentas.vieja.avisos == {}
    config = leer_config(contexto)
    assert (config.activo, config.url) == (False, URL)
    p.boton_guardar.click()  # ya desactivado, no hay nada que vaciar
    assert cuentas.vieja.vaciados == 1


def test_cambiar_el_telefono_no_vacia_nada(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas, programado: None
):
    p = abrir(sesion, cuentas)
    p.campo_telefono.setText("351 999")
    p.boton_guardar.click()
    assert cuentas.vieja.vaciados == 0 and leer_config(contexto).telefono == "351 999"


# --- La situación ---


def test_muestra_la_situacion_y_no_toca_lo_escrito(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas, programado: None
):
    p = abrir(sesion, cuentas)
    assert "Última comunicación: " in p.situacion.text()
    assert "Avisos sin comunicar: 0" in p.situacion.text()
    p.campo_nombre.setText("A medio escribir")
    cuentas.vieja.caido = True
    sincronizar(contexto.fabrica, cuentas.crear, date.today())
    sesion.comunicado.emit()
    assert f"Último error: {SIN_CONEXION}" in p.situacion.text()
    assert p.campo_nombre.text() == "A medio escribir"


def test_si_no_se_puede_leer_no_deja_guardar(sesion: SesionUsuario, cuentas: Cuentas):
    sesion.contexto.fabrica = base_caida
    p = abrir(sesion, cuentas)
    assert p.mensaje.text() and not p.boton_guardar.isEnabled()


def test_lo_escrito_mientras_se_vacia_la_cuenta_queda_sin_guardar(
    contexto: ContextoApp, sesion: SesionUsuario, cuentas: Cuentas, programado: None
):
    ejecutor = contexto.ejecutor = EjecutorDiferido()
    p = abrir(sesion, cuentas)
    p.campo_url.setText(OTRA_URL)
    p.boton_guardar.click()
    p.campo_nombre.setText("Otro nombre")
    ejecutor.correr_una()
    config = leer_config(contexto)
    assert (config.url, config.nombre_veterinaria) == (OTRA_URL, "San Roque")
    assert p.tiene_cambios()
