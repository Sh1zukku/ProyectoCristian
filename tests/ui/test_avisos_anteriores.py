"""Al cargar un registro nuevo se pregunta por los avisos anteriores del mismo tipo."""

from collections.abc import Callable
from datetime import date, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot
from sqlalchemy import select

from docvet.models.clinica import Consulta
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.clinica import editar_consulta, obtener_consulta
from docvet.services.recordatorios import AvisoAnterior, Origen, TipoRegistro
from docvet.ui import sesion_usuario
from docvet.ui.avisos_anteriores_dialogo import AvisosAnterioresDialogo
from docvet.ui.contexto import ContextoApp
from docvet.ui.sanidad_dialogo import SanidadDialogo
from docvet.ui.sanidad_tipos import TIPOS_SANITARIOS, VACUNAS, TipoSanitario
from docvet.ui.sesion_usuario import SesionUsuario
from tests.ui.conftest import VentanaDePrueba, datos_consulta
from tests.ui.soporte import AvisosFalsos, base_caida
from tests.ui.test_consulta_pestana import escribir
from tests.ui.test_sanidad_dialogo import completar

PROXIMA = date.today() + timedelta(days=30)


class Preguntas:
    """Reemplaza ``exec``: guarda lo que se preguntó y responde con ``elegir``."""

    def __init__(self) -> None:
        self.hechas: list[list[str]] = []
        self.al_preguntar: Callable[[AvisosAnterioresDialogo], None] = lambda d: d.reject()

    def responder(self, dialogo: AvisosAnterioresDialogo) -> int:
        lista = dialogo.lista
        self.hechas.append([lista.item(i).text() for i in range(lista.count())])
        self.al_preguntar(dialogo)
        return dialogo.result()


@pytest.fixture
def preguntas(monkeypatch: pytest.MonkeyPatch) -> Preguntas:
    preguntas = Preguntas()
    monkeypatch.setattr(
        sesion_usuario.AvisosAnterioresDialogo, "exec", lambda self: preguntas.responder(self)
    )
    return preguntas


def agregar(sesion: SesionUsuario, tipo: TipoSanitario, paciente_id: int) -> int:
    dialogo = SanidadDialogo(sesion, tipo, paciente_id=paciente_id)
    completar(dialogo, tipo)
    dialogo.boton_guardar.click()
    assert dialogo.result() == QDialog.DialogCode.Accepted
    assert dialogo.registro_id is not None
    return dialogo.registro_id


def consultar(sesion: SesionUsuario, paciente_id: int, control: date | None) -> None:
    pestana = sesion.abrir_consulta(paciente_id)
    escribir(pestana, "motivo_consulta", "Control")
    pestana.campos["fecha_control"].fijar(control)
    pestana.boton_guardar.click()


def recuerda(contexto: ContextoApp, tipo: TipoSanitario, actor: Usuario, id_: int) -> bool:
    with contexto.transaccion() as s:
        return tipo.obtener(s, actor, id_).enviar_recordatorio


# --- Cuándo pregunta ---


@pytest.mark.parametrize("tipo", TIPOS_SANITARIOS, ids=lambda tipo: tipo.titulo)
def test_el_alta_pregunta_por_los_anteriores(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    preguntas: Preguntas,
    tipo: TipoSanitario,
):
    sesion = ventana.abrir(propietario)
    agregar(sesion, tipo, paciente.id)
    assert preguntas.hechas == []  # no había ninguno
    agregar(sesion, tipo, paciente.id)
    [[texto]] = preguntas.hechas
    assert texto.endswith(": 10/12/2027")


def test_la_consulta_nueva_pregunta_por_las_anteriores(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    preguntas: Preguntas,
):
    sesion = ventana.abrir(propietario)
    consultar(sesion, paciente.id, PROXIMA)
    preguntas.al_preguntar = _elegir_todos
    consultar(sesion, paciente.id, None)
    assert len(preguntas.hechas) == 1
    with contexto.transaccion() as s:
        consultas = s.scalars(select(Consulta).order_by(Consulta.id)).all()
        assert [c.enviar_recordatorio for c in consultas] == [False, True]


def test_la_edicion_no_pregunta(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    preguntas: Preguntas,
):
    sesion = ventana.abrir(propietario)
    agregar(sesion, VACUNAS, paciente.id)
    segunda = agregar(sesion, VACUNAS, paciente.id)
    preguntas.hechas.clear()
    edicion = SanidadDialogo(sesion, VACUNAS, paciente_id=paciente.id, registro_id=segunda)
    edicion.boton_guardar.click()
    assert edicion.result() == QDialog.DialogCode.Accepted
    assert preguntas.hechas == []


# --- Qué pasa con la respuesta ---


def _elegir_todos(dialogo: AvisosAnterioresDialogo) -> None:
    for i in range(dialogo.lista.count()):
        dialogo.lista.item(i).setCheckState(Qt.CheckState.Checked)
    dialogo.boton_cancelar_avisos.click()


def _elegir_el_primero(dialogo: AvisosAnterioresDialogo) -> None:
    dialogo.lista.item(0).setCheckState(Qt.CheckState.Checked)
    dialogo.boton_cancelar_avisos.click()


def test_cancelar_los_elegidos(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    preguntas: Preguntas,
):
    sesion = ventana.abrir(propietario)
    primera = agregar(sesion, VACUNAS, paciente.id)
    segunda = agregar(sesion, VACUNAS, paciente.id)
    preguntas.al_preguntar = _elegir_el_primero
    # Se cancela antes de avisar que hay datos nuevos: así va todo en una comunicación.
    al_avisar: list[bool] = []
    sesion.datos_modificados.connect(
        lambda: al_avisar.append(recuerda(contexto, VACUNAS, propietario, primera))
    )
    tercera = agregar(sesion, VACUNAS, paciente.id)
    assert al_avisar == [False]
    assert [recuerda(contexto, VACUNAS, propietario, i) for i in (primera, segunda, tercera)] == [
        False,
        True,
        True,
    ]


def test_cerrar_el_dialogo_conserva_todos(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    preguntas: Preguntas,
):
    sesion = ventana.abrir(propietario)
    primera = agregar(sesion, VACUNAS, paciente.id)

    def marcar_y_cerrar(dialogo: AvisosAnterioresDialogo) -> None:
        dialogo.lista.item(0).setCheckState(Qt.CheckState.Checked)
        dialogo.close()

    preguntas.al_preguntar = marcar_y_cerrar
    agregar(sesion, VACUNAS, paciente.id)
    assert recuerda(contexto, VACUNAS, propietario, primera) is True


def test_un_error_al_cancelar_no_deshace_el_alta(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    preguntas: Preguntas,
    avisos: AvisosFalsos,
):
    sesion = ventana.abrir(propietario)
    agregar(sesion, VACUNAS, paciente.id)
    fabrica = contexto.fabrica

    def se_cae_la_base(dialogo: AvisosAnterioresDialogo) -> None:
        contexto.fabrica = base_caida
        _elegir_todos(dialogo)

    preguntas.al_preguntar = se_cae_la_base
    segunda = agregar(sesion, VACUNAS, paciente.id)
    contexto.fabrica = fabrica
    assert len(avisos.errores) == 1
    assert recuerda(contexto, VACUNAS, propietario, segunda) is True


def test_cancelar_desde_otra_consulta_no_pisa_la_que_esta_abierta(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    consulta: Consulta,
    preguntas: Preguntas,
    avisos: AvisosFalsos,
):
    with contexto.transaccion() as s:
        datos = datos_consulta(propietario, fecha_control=PROXIMA)
        editar_consulta(s, propietario, consulta.id, datos, version_esperada=1)
    sesion = ventana.abrir(propietario)
    abierta = sesion.abrir_consulta(consulta.paciente_id, consulta.id)
    escribir(abierta, "historia", "A medio escribir")
    preguntas.al_preguntar = _elegir_todos
    consultar(sesion, consulta.paciente_id, None)

    avisos.respuesta_confirmar = False  # seguir editando
    abierta.boton_guardar.click()

    assert "Otra persona modificó esta consulta" in avisos.confirmaciones[-1]
    with contexto.transaccion() as s:
        guardada = obtener_consulta(s, propietario, consulta.id)
        assert (guardada.enviar_recordatorio, guardada.historia) == (False, None)


# --- El diálogo ---


def test_el_dialogo_no_viene_con_nada_elegido(
    qtbot: QtBot, ventana: VentanaDePrueba, propietario: Usuario
):
    una: Origen = (TipoRegistro.VACUNA, 1)
    otra: Origen = (TipoRegistro.VACUNA, 2)
    dialogo = AvisosAnterioresDialogo(
        ventana.abrir(propietario),
        [
            AvisoAnterior(una, PROXIMA, "Vacuna <b>A</b>: 12/01/2027"),
            AvisoAnterior(otra, PROXIMA, "Vacuna B: 13/01/2027"),
        ],
    )
    assert dialogo.lista.item(0).text() == "Vacuna <b>A</b>: 12/01/2027"
    assert dialogo.elegidos() == [] and not dialogo.boton_cancelar_avisos.isEnabled()
    assert dialogo.boton_conservar.isDefault()
    dialogo.lista.item(1).setCheckState(Qt.CheckState.Checked)
    assert dialogo.elegidos() == [otra] and dialogo.boton_cancelar_avisos.isEnabled()
    dialogo.lista.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert not dialogo.boton_cancelar_avisos.isEnabled()
    dialogo.boton_conservar.click()
    assert dialogo.result() == QDialog.DialogCode.Rejected
