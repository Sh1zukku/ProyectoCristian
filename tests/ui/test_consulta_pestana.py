"""Pestaña de consulta: carga, edición, cambios sin guardar y conflictos."""

from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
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
from docvet.services.esquemas import DatosConsulta
from docvet.services.usuarios import asignar_permisos, dar_de_baja, definir_veterinario
from docvet.ui.consulta_pestana import ETIQUETAS_CONSULTA, ConsultaPestana
from docvet.ui.contexto import ContextoApp
from docvet.ui.ficha_animal import FichaAnimal
from docvet.ui.widgets.fecha import fijar_fecha, fijar_tope, leer_fecha
from tests.ui.conftest import VentanaDePrueba, datos_consulta
from tests.ui.soporte import AvisosFalsos, base_caida

NUEVA = "Toby · Consulta nueva"


def escribir(pestana: ConsultaPestana, campo: str, texto: str) -> None:
    widget = pestana.campos[campo]
    if isinstance(widget, QPlainTextEdit):
        widget.setPlainText(texto)
    else:
        assert isinstance(widget, QLineEdit)
        widget.setText(texto)


def leido(pestana: ConsultaPestana, campo: str) -> str:
    widget = pestana.campos[campo]
    return widget.toPlainText() if isinstance(widget, QPlainTextEdit) else widget.text()


def titulo_visible(pestana: ConsultaPestana) -> str:
    pestanas = pestana.sesion.pestanas
    return pestanas.tabText(pestanas.indexOf(pestana))


def subpestana(pestana: ConsultaPestana) -> str:
    return pestana.subpestanas.tabText(pestana.subpestanas.currentIndex())


def editar_por_otro(contexto: ContextoApp, actor: Usuario, consulta: Consulta) -> None:
    with contexto.transaccion() as s:
        datos = datos_consulta(actor, historia="Otra")
        editar_consulta(s, actor, consulta.id, datos, version_esperada=1)


def test_hay_etiqueta_para_cada_dato_del_servicio():
    sistemas = {f"sistemas.{s.value}" for s in SistemaCorporal}
    # La casilla del recordatorio va aparte: no es un campo más del formulario.
    campos = set(DatosConsulta.model_fields) - {"sistemas", "enviar_recordatorio"}
    assert set(ETIQUETAS_CONSULTA) == campos | sistemas


def test_consulta_nueva_completa(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    avisos: AvisosFalsos,
):
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id)
    fijar_fecha(p.campo_fecha, date(2026, 12, 11))
    mediciones = {
        "peso_kg": "12,5",
        "temperatura_c": "38.7",
        "frecuencia_cardiaca": "90",
        "frecuencia_respiratoria": "20",
        "tllc_seg": "1,5",
        "mucosas": "Rosadas",
    }
    textos = {
        campo: f"texto de {campo}"
        for campo, widget in p.campos.items()
        if isinstance(widget, QPlainTextEdit)
    }
    assert len(textos) == 10
    for campo, texto in (mediciones | textos).items():
        escribir(p, campo, texto)
    p.campos["fecha_control"].fijar(date(2026, 12, 20))
    p.examen.boton_resto_normal.click()
    with qtbot.waitSignal(sesion.datos_modificados):
        p.boton_guardar.click()

    assert avisos.confirmaciones == [] and avisos.errores == []
    assert sesion.pestanas.indexOf(p) == -1
    assert isinstance(sesion.pestanas.currentWidget(), FichaAnimal)
    with contexto.transaccion() as s:
        (guardada,) = listar_consultas(s, propietario, paciente.id)
        assert {campo: getattr(guardada, campo) for campo in textos} == textos
        assert (guardada.peso_kg, guardada.temperatura_c) == (Decimal("12.5"), Decimal("38.7"))
        assert (guardada.frecuencia_cardiaca, guardada.frecuencia_respiratoria) == (90, 20)
        assert (guardada.tllc_seg, guardada.mucosas) == (Decimal("1.5"), "Rosadas")
        assert (guardada.fecha_consulta, guardada.fecha_control) == (
            date(2026, 12, 11),
            date(2026, 12, 20),
        )
        assert (guardada.created_by, guardada.veterinario_id) == (propietario.id, propietario.id)
        assert len(guardada.sistemas) == 12
        assert {fila.estado for fila in guardada.sistemas} == {EstadoSistema.NORMAL}


def test_titulo_y_marca_de_cambios(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id)
    assert titulo_visible(p) == NUEVA and not p.tiene_cambios()
    escribir(p, "motivo_consulta", "Tos")
    assert titulo_visible(p) == f"● {NUEVA}" and p.tiene_cambios()
    escribir(p, "motivo_consulta", "")
    assert titulo_visible(p) == NUEVA
    p.examen.opciones[SistemaCorporal.OJOS][EstadoSistema.NORMAL].click()
    assert titulo_visible(p) == f"● {NUEVA}"


def test_cerrar_con_cambios_pregunta(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    avisos: AvisosFalsos,
):
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id)
    escribir(p, "motivo_consulta", "Tos")
    avisos.respuesta_confirmar = False
    assert sesion.cerrar_pestana(sesion.pestanas.indexOf(p)) is False
    assert avisos.confirmaciones == [f"«{NUEVA}» tiene cambios sin guardar. ¿Cerrarla igual?"]
    assert sesion.pestanas.indexOf(p) >= 0


def test_nueva_dos_veces_activa_el_mismo_borrador(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id)
    escribir(p, "motivo_consulta", "Tos")
    assert sesion.abrir_consulta(paciente.id) is p
    assert leido(p, "motivo_consulta") == "Tos" and titulo_visible(p) == f"● {NUEVA}"


def test_preselecciona_al_primer_veterinario(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        definir_veterinario(s, propietario, empleado.id, es_veterinario=True)
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLINICA_EDITAR])
    p = ventana.abrir(empleado).abrir_consulta(paciente.id)
    nombres = [p.combo_veterinario.itemText(i) for i in range(p.combo_veterinario.count())]
    assert nombres == ["Dra. Vet", "Juan Gómez"]
    assert p.combo_veterinario.currentData() == propietario.id


def test_editar_conserva_al_veterinario_que_ya_no_esta(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        definir_veterinario(s, propietario, empleado.id, es_veterinario=True)
        datos = datos_consulta(empleado)
        consulta_id = registrar_consulta(s, propietario, paciente.id, datos).id
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    p = ventana.abrir(propietario).abrir_consulta(paciente.id, consulta_id)
    assert p.combo_veterinario.currentText() == "Juan Gómez (ya no está activo como veterinario)"
    assert p.combo_veterinario.currentData() == empleado.id
    escribir(p, "historia", "Desde ayer")
    p.boton_guardar.click()
    with contexto.transaccion() as s:
        guardada = obtener_consulta(s, propietario, consulta_id)
        assert (guardada.veterinario_id, guardada.historia) == (empleado.id, "Desde ayer")


def test_editar_sin_tocar_nada_no_tiene_cambios(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id, consulta.id)
    assert titulo_visible(p) == "Toby · Consulta 10/12/2026"
    assert leido(p, "motivo_consulta") == "Vómitos" and leido(p, "peso_kg") == "7,5"
    assert p.examen.hallazgos[SistemaCorporal.OJOS].toPlainText() == "Conjuntivitis"
    assert not p.tiene_cambios() and p.boton_guardar.isEnabled()


def test_sin_motivo_lleva_a_anamnesis(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id)
    p.subpestanas.setCurrentIndex(3)
    p.boton_guardar.click()
    assert p.mensaje.text() == "Motivo: es obligatorio."
    assert subpestana(p) == "Anamnesis"


def test_anormal_sin_hallazgos_lleva_al_examen(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id)
    escribir(p, "motivo_consulta", "Control")
    p.examen.opciones[SistemaCorporal.OJOS][EstadoSistema.ANORMAL].click()
    p.boton_guardar.click()
    assert p.mensaje.text() == "Ojos: Indicá los hallazgos del sistema anormal."
    assert subpestana(p) == "Examen"


def test_fuera_de_rango(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id)
    escribir(p, "motivo_consulta", "Control")
    escribir(p, "temperatura_c", "50")
    p.boton_guardar.click()
    assert p.mensaje.text() == "Temperatura (°C): está fuera del rango permitido."
    assert subpestana(p) == "Examen" and p.tiene_cambios()


def test_control_anterior_a_la_consulta_lleva_al_plan(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id)
    escribir(p, "motivo_consulta", "Control")
    p.campos["fecha_control"].fijar(date(2026, 1, 1))
    p.boton_guardar.click()
    assert p.mensaje.text().startswith("La fecha de control")
    assert subpestana(p) == "Plan"


def test_conflicto_recargar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
    avisos: AvisosFalsos,
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id, consulta.id)
    escribir(p, "historia", "Mía")
    editar_por_otro(contexto, propietario, consulta)
    p.boton_guardar.click()
    assert avisos.botones == [("Recargar", "Seguir editando")]
    assert leido(p, "historia") == "Otra"
    assert not p.tiene_cambios() and p.mensaje.text() == ""
    escribir(p, "historia", "Otra, y la mía")
    p.boton_guardar.click()
    with contexto.transaccion() as s:
        assert obtener_consulta(s, propietario, consulta.id).historia == "Otra, y la mía"


def test_conflicto_seguir_editando(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
    avisos: AvisosFalsos,
):
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id, consulta.id)
    escribir(p, "historia", "Mía")
    editar_por_otro(contexto, propietario, consulta)
    avisos.respuesta_confirmar = False
    p.boton_guardar.click()
    assert leido(p, "historia") == "Mía" and p.tiene_cambios()
    assert sesion.pestanas.indexOf(p) >= 0


def test_si_la_recarga_del_conflicto_falla_no_se_pierde_el_borrador(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id, consulta.id)
    escribir(p, "historia", "Mía")
    contexto.fabrica = base_caida
    p.recargar()
    assert leido(p, "historia") == "Mía" and p.tiene_cambios()
    assert p.mensaje.text() and p.boton_guardar.isEnabled()


def test_consulta_anulada_mientras_se_edita(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id, consulta.id)
    escribir(p, "historia", "Mía")
    with contexto.transaccion() as s:
        anular_consulta(s, propietario, consulta.id, "Animal equivocado")
    p.boton_guardar.click()
    assert p.mensaje.text() == "La consulta está anulada."
    assert leido(p, "historia") == "Mía" and p.tiene_cambios()


def test_le_sacan_el_permiso_mientras_escribe(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLINICA_EDITAR])
    sesion = ventana.abrir(empleado)
    p = sesion.abrir_consulta(paciente.id)
    escribir(p, "motivo_consulta", "Tos")
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [])
    p.boton_guardar.click()
    assert "No tenés el permiso" in p.mensaje.text()
    assert leido(p, "motivo_consulta") == "Tos" and sesion.pestanas.indexOf(p) >= 0


def test_animal_fallecido_arranca_en_su_fecha(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente_fallecido: Paciente
):
    p = ventana.abrir(propietario).abrir_consulta(paciente_fallecido.id)
    assert leer_fecha(p.campo_fecha) == date(2026, 12, 1)
    assert p.campo_fecha.maximumDate() == QDate(2026, 12, 1)
    assert not p.tiene_cambios()


def test_sin_veterinarios_no_se_puede_guardar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        definir_veterinario(s, propietario, propietario.id, es_veterinario=False)
    p = ventana.abrir(propietario).abrir_consulta(paciente.id)
    assert p.mensaje.text() == (
        "No hay veterinarios activos. El propietario los define en Usuarios."
    )
    assert not p.boton_guardar.isEnabled()


def test_la_recarga_de_la_ventana_no_toca_el_borrador(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
    activar: Callable[[], None],
):
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id, consulta.id)
    escribir(p, "historia", "Mía")
    editar_por_otro(contexto, propietario, consulta)
    activar()
    sesion.datos_modificados.emit()
    assert leido(p, "historia") == "Mía" and p.tiene_cambios()


def test_base_caida_al_abrir(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    avisos: AvisosFalsos,
):
    sesion = ventana.abrir(propietario)
    contexto.fabrica = base_caida
    p = sesion.abrir_consulta(paciente.id)
    assert p.mensaje.text() and not p.boton_guardar.isEnabled()
    assert not p.tiene_cambios() and avisos.errores == []


def test_reabrir_sin_cambios_vuelve_a_leer(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
    avisos: AvisosFalsos,
):
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id, consulta.id)
    editar_por_otro(contexto, propietario, consulta)
    assert sesion.abrir_consulta(paciente.id, consulta.id) is p
    assert leido(p, "historia") == "Otra" and not p.tiene_cambios()
    escribir(p, "historia", "Otra, y la mía")
    p.boton_guardar.click()
    assert avisos.confirmaciones == [] and sesion.pestanas.indexOf(p) == -1


def test_reabrir_con_cambios_conserva_el_borrador(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    consulta: Consulta,
):
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id, consulta.id)
    escribir(p, "historia", "Mía")
    editar_por_otro(contexto, propietario, consulta)
    sesion.abrir_consulta(paciente.id, consulta.id)
    assert leido(p, "historia") == "Mía" and p.tiene_cambios()


def test_reabrir_cuando_ya_hay_veterinarios_deja_guardar(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
):
    with contexto.transaccion() as s:
        definir_veterinario(s, propietario, propietario.id, es_veterinario=False)
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id)
    with contexto.transaccion() as s:
        definir_veterinario(s, propietario, propietario.id, es_veterinario=True)
    sesion.abrir_consulta(paciente.id)
    assert p.boton_guardar.isEnabled() and p.mensaje.text() == ""


def _abierta_ayer(p: ConsultaPestana) -> date:
    """Deja la pestaña como si se hubiera abierto ayer."""
    ayer = date.today() - timedelta(days=1)
    fijar_tope(p.campo_fecha, ayer)
    p._al_abrir = p.valores()
    return ayer


def test_al_dia_siguiente_una_nueva_sin_cambios_pasa_a_hoy(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    activar: Callable[[], None],
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id)
    _abierta_ayer(p)
    activar()
    assert leer_fecha(p.campo_fecha) == date.today()
    assert p.campo_fecha.maximumDate() == QDate.currentDate() and not p.tiene_cambios()


def test_al_dia_siguiente_un_borrador_conserva_su_fecha_y_se_puede_elegir_hoy(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    activar: Callable[[], None],
):
    p = ventana.abrir(propietario).abrir_consulta(paciente.id)
    ayer = _abierta_ayer(p)
    escribir(p, "motivo_consulta", "Tos")
    activar()
    assert leer_fecha(p.campo_fecha) == ayer and leido(p, "motivo_consulta") == "Tos"
    assert p.campo_fecha.maximumDate() == QDate.currentDate()


def test_dice_de_quien_es_el_animal(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, paciente: Paciente
):
    """Dos animales pueden llamarse igual, y las pestañas llevan solo el nombre."""
    sesion = ventana.abrir(propietario)
    p = sesion.abrir_consulta(paciente.id)
    assert p.etiqueta_paciente.text() == "Toby · Perro, Caniche · Cliente: Gómez, Laura"
    assert p.etiqueta_paciente.textFormat() == Qt.TextFormat.PlainText
    ayuda = sesion.pestanas.tabToolTip(sesion.pestanas.indexOf(p))
    assert ayuda == "<span>Toby · Perro, Caniche · Cliente: Gómez, Laura</span>"
