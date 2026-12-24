"""Alta y edición de clientes."""

from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from docvet.models.cliente import Cliente
from docvet.models.usuario import Usuario
from docvet.services.clientes import editar_cliente, obtener_cliente
from docvet.services.esquemas import DatosCliente
from docvet.ui.cliente_dialogo import ETIQUETAS_CLIENTE, ClienteDialogo
from docvet.ui.contexto import ContextoApp
from tests.ui.conftest import VentanaDePrueba

# Los canales y las marcas internacionales no son campos de texto: tienen casillas propias.
CAMPOS_CON_CASILLA = {
    "recordatorios_por_correo",
    "recordatorios_por_whatsapp",
    "telefono_internacional",
    "telefono_alternativo_internacional",
}


def test_hay_etiqueta_para_cada_campo_en_el_mismo_orden():
    campos = [c for c in DatosCliente.model_fields if c not in CAMPOS_CON_CASILLA]
    assert list(ETIQUETAS_CLIENTE) == campos


def test_nuevo_cliente_guarda_y_queda_su_id(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    d = ClienteDialogo(ventana.abrir(propietario))
    assert d.windowTitle() == "Nuevo cliente"
    d.campos["nombre"].setText("Ana")
    d.campos["apellido"].setText("Pérez")
    d.campos["telefono"].setText("351 555-1234")
    d.boton_guardar.click()
    assert d.result() == QDialog.DialogCode.Accepted
    assert d.cliente_id is not None
    with contexto.transaccion() as s:
        c = obtener_cliente(s, propietario, d.cliente_id)
        assert (c.apellido, c.telefono, c.created_by) == ("Pérez", "351 555-1234", propietario.id)


def test_cliente_sin_apellido_no_llama_al_servicio(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.campos["nombre"].setText("Ana")
    d.boton_guardar.click()
    assert d.mensaje.text() == "Apellido: es obligatorio."
    assert d.cliente_id is None


def test_correo_invalido_muestra_el_mensaje_propio(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.campos["nombre"].setText("Ana")
    d.campos["apellido"].setText("Pérez")
    d.campos["correo"].setText("ana@")
    d.boton_guardar.click()
    assert d.mensaje.text() == "El correo no tiene un formato válido."


def test_dni_repetido_muestra_el_error_del_servicio(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario, cliente: Cliente
):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.campos["nombre"].setText("Ana")
    d.campos["apellido"].setText("Pérez")
    d.campos["dni_cuit"].setText("20.123.456")
    d.boton_guardar.click()
    assert d.mensaje.text() == "Ya existe un cliente con DNI/CUIT 20123456."
    assert d.result() != QDialog.DialogCode.Accepted
    assert d.cliente_id is None


def test_editar_muestra_lo_que_hay_en_la_base(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    with contexto.transaccion() as s:  # otro puesto lo cambió después de abrir la ficha
        editar_cliente(
            s,
            propietario,
            cliente.id,
            DatosCliente(nombre="Laura", apellido="Gómez", telefono="999"),
        )
    d = ClienteDialogo(ventana.abrir(propietario), cliente.id)
    assert d.campos["telefono"].text() == "999"
    assert d.windowTitle() == "Editar cliente"


def test_editar_guarda_y_avisa_a_la_sesion(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    sesion = ventana.abrir(propietario)
    avisos_de_cambio: list[bool] = []
    sesion.datos_modificados.connect(lambda: avisos_de_cambio.append(True))
    d = ClienteDialogo(sesion, cliente.id)
    d.campo_observaciones.setPlainText("Paga con transferencia")
    d.boton_guardar.click()
    assert avisos_de_cambio == [True]
    with contexto.transaccion() as s:
        c = obtener_cliente(s, propietario, cliente.id)
        assert (c.observaciones, c.telefono) == ("Paga con transferencia", "11-4455-6677")


def test_editar_un_cliente_que_no_se_puede_leer_no_deja_guardar(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = ClienteDialogo(ventana.abrir(propietario), 999_999)
    assert d.mensaje.text() == "No existe el cliente 999999."
    assert not d.boton_guardar.isEnabled()


def test_alta_viene_sin_recordatorios(qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario):
    d = ClienteDialogo(ventana.abrir(propietario))
    assert not d.casilla_recordatorios.isChecked()
    assert not d.casilla_correo.isChecked()
    assert not d.casilla_whatsapp.isChecked()
    assert not d.casilla_correo.isEnabled()
    assert not d.casilla_whatsapp.isEnabled()


def test_marcar_recordatorios_marca_los_dos_canales(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.casilla_recordatorios.setChecked(True)
    assert d.casilla_correo.isEnabled() and d.casilla_whatsapp.isEnabled()
    assert d.casilla_correo.isChecked() and d.casilla_whatsapp.isChecked()


def test_desmarcar_los_dos_canales_desmarca_la_principal(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.casilla_recordatorios.setChecked(True)
    d.casilla_correo.setChecked(False)
    assert d.casilla_recordatorios.isChecked()  # queda WhatsApp
    d.casilla_whatsapp.setChecked(False)
    assert not d.casilla_recordatorios.isChecked()
    assert not d.casilla_correo.isEnabled()
    assert not d.casilla_whatsapp.isEnabled()


def test_guarda_canales_e_internacional(
    qtbot: QtBot, contexto: ContextoApp, ventana: VentanaDePrueba, propietario: Usuario
):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.campos["nombre"].setText("Ana")
    d.campos["apellido"].setText("Pérez")
    d.campos["telefono"].setText("+598 99 123 456")
    d.internacional["telefono"].setChecked(True)
    d.casilla_recordatorios.setChecked(True)
    d.casilla_correo.setChecked(False)
    d.boton_guardar.click()
    assert d.cliente_id is not None
    with contexto.transaccion() as s:
        c = obtener_cliente(s, propietario, d.cliente_id)
        assert (c.recordatorios_por_correo, c.recordatorios_por_whatsapp) == (False, True)
        assert (c.telefono_internacional, c.telefono_alternativo_internacional) == (True, False)


def test_internacional_sin_mas_muestra_error(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.campos["nombre"].setText("Ana")
    d.campos["apellido"].setText("Pérez")
    d.campos["telefono"].setText("351 555-1234")
    d.internacional["telefono"].setChecked(True)
    d.boton_guardar.click()
    assert "Un número internacional se escribe con +" in d.mensaje.text()
    assert d.cliente_id is None


def test_editar_carga_los_valores(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
):
    with contexto.transaccion() as s:
        datos = DatosCliente(
            nombre="Laura",
            apellido="Gómez",
            telefono="+598 99 123 456",
            telefono_internacional=True,
            recordatorios_por_whatsapp=True,
        )
        editar_cliente(s, propietario, cliente.id, datos)
    d = ClienteDialogo(ventana.abrir(propietario), cliente.id)
    assert d.casilla_recordatorios.isChecked()
    assert d.casilla_whatsapp.isChecked() and not d.casilla_correo.isChecked()
    assert d.casilla_correo.isEnabled() and d.casilla_whatsapp.isEnabled()
    assert d.internacional["telefono"].isChecked()
    assert not d.internacional["telefono_alternativo"].isChecked()
