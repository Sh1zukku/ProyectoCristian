"""Sección Sanidad de la ficha del animal."""

from collections.abc import Callable
from datetime import date

import pytest
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.paciente import Paciente
from docvet.models.recordatorios import EstadoRecordatorio, Recordatorio
from docvet.models.sanidad import Vacuna
from docvet.models.usuario import Usuario
from docvet.services.clientes import editar_cliente
from docvet.services.config_recordatorios import guardar_config
from docvet.services.esquemas import DatosVacuna
from docvet.services.pacientes import dar_de_baja_paciente
from docvet.services.sanidad import registrar_vacuna
from docvet.services.usuarios import asignar_permisos
from docvet.ui.contexto import ContextoApp
from docvet.ui.presentacion import formatear_fecha
from docvet.ui.sanidad import SeccionSanidad, TablaSanitaria
from docvet.ui.sanidad_tipos import ANTIRRABICAS, DESPARASITACIONES, VACUNAS
from docvet.ui.sincronizador import Sincronizador
from docvet.ui.widgets.tabla import elegir_id, id_elegido
from tests.google_en_memoria import GoogleEnMemoria
from tests.ui.conftest import DATOS_CLIENTE, VentanaDePrueba
from tests.ui.soporte import AvisosFalsos, base_caida
from tests.ui.test_sincronizador import CONFIG

DATOS = DatosVacuna(
    nombre_comercial="Quíntuple",
    fecha_aplicacion=date(2026, 12, 12),
    fecha_proxima_dosis=date(2027, 12, 12),
)


@pytest.fixture
def vacuna(contexto: ContextoApp, propietario: Usuario, paciente: Paciente) -> Vacuna:
    with contexto.transaccion() as s:
        return registrar_vacuna(s, propietario, paciente.id, DATOS)


def abrir(ventana: VentanaDePrueba, usuario: Usuario, paciente: Paciente) -> SeccionSanidad:
    return ventana.abrir(usuario).abrir_paciente(paciente.id).sanidad


def textos(tabla: TablaSanitaria, fila: int = 0) -> list[str]:
    return [tabla.tabla.item(fila, c).text() for c in range(tabla.tabla.columnCount())]


def test_la_seccion_muestra_las_tres_tablas(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
):
    ficha = ventana.abrir(propietario).abrir_paciente(paciente.id)
    seccion = ficha.sanidad
    assert ficha.secciones.widget(0) is seccion and ficha.secciones.tabText(0) == "Sanidad"
    assert list(seccion.tablas) == ["Vacunas", "Antirrábica", "Desparasitaciones"]
    vacunas = seccion.tablas["Vacunas"]
    assert textos(vacunas) == [
        "12/12/2026",
        "Quíntuple",
        "",
        "",
        "12/12/2027",
        "Sin configurar",
        "",
    ]
    encabezados = [vacunas.tabla.horizontalHeaderItem(c).text() for c in range(7)]
    assert encabezados == [
        "Fecha",
        "Nombre comercial",
        "Laboratorio",
        "Lote",
        "Próxima dosis",
        "Recordatorio",
        "Anulación",
    ]
    assert vacunas.tabla.isColumnHidden(6)
    assert seccion.tablas["Antirrábica"].tabla.rowCount() == 0
    assert seccion.tablas["Desparasitaciones"].tabla.rowCount() == 0


def test_agregar_y_editar_abren_el_dialogo_de_su_tipo(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    monkeypatch: pytest.MonkeyPatch,
):
    seccion = abrir(ventana, propietario, paciente)
    abiertos: list[tuple[object, int | None]] = []
    monkeypatch.setattr(
        seccion, "abrir_dialogo", lambda tipo, registro_id: abiertos.append((tipo, registro_id))
    )
    for tabla in seccion.tablas.values():
        tabla.boton_agregar.click()
    vacunas = seccion.tablas["Vacunas"]
    assert not vacunas.boton_editar.isEnabled() and not vacunas.boton_anular.isEnabled()
    elegir_id(vacunas.tabla, vacuna.id)
    vacunas.boton_editar.click()
    vacunas.tabla.itemDoubleClicked.emit(vacunas.tabla.item(0, 1))
    assert abiertos == [
        (VACUNAS, None),
        (ANTIRRABICAS, None),
        (DESPARASITACIONES, None),
        (VACUNAS, vacuna.id),
        (VACUNAS, vacuna.id),
    ]


def test_anular_pide_motivo_y_mostrar_anulados_la_tacha(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    avisos: AvisosFalsos,
):
    seccion = abrir(ventana, propietario, paciente)
    vacunas = seccion.tablas["Vacunas"]
    avisos.respuesta_motivo = "Lote equivocado"
    elegir_id(vacunas.tabla, vacuna.id)
    vacunas.boton_anular.click()
    assert avisos.motivos == ["Motivo para anular la vacuna del 12/12/2026:"]
    assert vacunas.tabla.rowCount() == 0

    seccion.casilla_anulados.setChecked(True)
    assert not vacunas.tabla.isColumnHidden(6)
    assert textos(vacunas)[6] == f"Anulado el {formatear_fecha(date.today())}: Lote equivocado"
    assert vacunas.tabla.item(0, 0).font().strikeOut()
    elegir_id(vacunas.tabla, vacuna.id)
    assert not vacunas.boton_editar.isEnabled() and not vacunas.boton_anular.isEnabled()
    seccion.casilla_anulados.setChecked(False)
    assert vacunas.tabla.rowCount() == 0


def test_anular_cancelado_no_hace_nada(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    avisos: AvisosFalsos,
):
    vacunas = abrir(ventana, propietario, paciente).tablas["Vacunas"]
    avisos.respuesta_motivo = None
    elegir_id(vacunas.tabla, vacuna.id)
    vacunas.boton_anular.click()
    assert vacunas.tabla.rowCount() == 1 and avisos.errores == []


def test_anular_sin_motivo_muestra_el_error(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    avisos: AvisosFalsos,
):
    vacunas = abrir(ventana, propietario, paciente).tablas["Vacunas"]
    avisos.respuesta_motivo = ""
    elegir_id(vacunas.tabla, vacuna.id)
    vacunas.boton_anular.click()
    assert avisos.errores == ["Indicá el motivo de la anulación."]
    assert vacunas.tabla.rowCount() == 1


def test_sin_permisos_no_hay_botones(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    empleado: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    monkeypatch: pytest.MonkeyPatch,
):
    seccion = abrir(ventana, empleado, paciente)
    for tabla in seccion.tablas.values():
        for boton in (tabla.boton_agregar, tabla.boton_editar, tabla.boton_anular):
            assert boton.isHidden()
    abiertos: list[object] = []
    monkeypatch.setattr(seccion, "abrir_dialogo", lambda *args: abiertos.append(args))
    vacunas = seccion.tablas["Vacunas"]
    elegir_id(vacunas.tabla, vacuna.id)
    vacunas.tabla.itemDoubleClicked.emit(vacunas.tabla.item(0, 0))
    assert abiertos == []


def test_solo_anular(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.REGISTROS_ANULAR])
    for tabla in abrir(ventana, empleado, paciente).tablas.values():
        assert tabla.boton_agregar.isHidden() and tabla.boton_editar.isHidden()
        assert not tabla.boton_anular.isHidden()


def test_animal_dado_de_baja_no_admite_cargas(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
):
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, paciente.id, None)
    vacunas = abrir(ventana, propietario, paciente).tablas["Vacunas"]
    elegir_id(vacunas.tabla, vacuna.id)
    assert not vacunas.boton_agregar.isEnabled() and not vacunas.boton_editar.isEnabled()
    assert vacunas.boton_anular.isEnabled()


def test_lo_que_carga_otra_sesion_aparece_al_activar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    activar: Callable[[], None],
):
    vacunas = abrir(ventana, propietario, paciente).tablas["Vacunas"]
    assert vacunas.tabla.rowCount() == 0
    with contexto.transaccion() as s:
        registrar_vacuna(s, propietario, paciente.id, DATOS)
    activar()
    assert vacunas.tabla.rowCount() == 1


def test_base_caida_va_al_estado(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    avisos: AvisosFalsos,
    activar: Callable[[], None],
):
    seccion = abrir(ventana, propietario, paciente)
    contexto.fabrica = base_caida
    activar()
    seccion.recargar()
    assert seccion.estado.text().startswith("No se pudo actualizar: ")
    assert seccion.tablas["Vacunas"].tabla.rowCount() == 1 and avisos.errores == []


# --- Recordatorios ---


@pytest.fixture
def recordatorios(
    contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
) -> Sincronizador:
    """Los recordatorios configurados, con un Google en memoria."""
    with contexto.transaccion() as s:
        guardar_config(s, propietario, CONFIG)
        datos = DATOS_CLIENTE.model_copy(update={"correo": "laura@ejemplo.com"})
        editar_cliente(s, propietario, paciente.cliente_id, datos)
    sincronizador = Sincronizador(contexto, GoogleEnMemoria().crear)
    ventana.conectar(sincronizador)
    return sincronizador


def test_columna_recordatorio(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
    recordatorios: Sincronizador,
):
    vacunas = abrir(ventana, propietario, paciente).tablas["Vacunas"]
    elegir_id(vacunas.tabla, vacuna.id)
    assert textos(vacunas)[5] == "Pendiente"
    recordatorios.pedir()
    assert textos(vacunas)[5] == "Programado"
    assert id_elegido(vacunas.tabla) == vacuna.id  # sigue elegida la misma fila


def test_error_de_envio_se_lee_completo(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    vacuna: Vacuna,
):
    with contexto.transaccion() as s:
        s.add(
            Recordatorio(
                vacuna_id=vacuna.id,
                fecha=DATOS.fecha_proxima_dosis,
                estado=EstadoRecordatorio.FALLIDO,
                detalle="Se alcanzó el tope diario de Gmail",
            )
        )
    tabla = abrir(ventana, propietario, paciente).tablas["Vacunas"]
    texto = "No se envió: Se alcanzó el tope diario de Gmail"
    assert textos(tabla)[5] == texto
    assert texto in tabla.tabla.item(0, 5).toolTip()
