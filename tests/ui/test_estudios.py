"""Sección Estudios de la ficha del animal."""

from collections.abc import Callable
from datetime import date

import pytest
from pytestqt.qtbot import QtBot

from docvet.auth.permisos import Permiso
from docvet.models.cliente import Cliente
from docvet.models.estudios import Estudio, TipoEstudio
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario
from docvet.services.esquemas import DatosEstudio, DatosPaciente
from docvet.services.estudios import mover_estudio, registrar_estudio
from docvet.services.pacientes import crear_paciente, dar_de_baja_paciente
from docvet.services.usuarios import asignar_permisos
from docvet.ui.contexto import ContextoApp
from docvet.ui.estudios import SeccionEstudios
from docvet.ui.presentacion import formatear_fecha
from docvet.ui.widgets.tabla import elegir_id, id_elegido
from tests.ui.conftest import VentanaDePrueba
from tests.ui.soporte import AvisosFalsos


def abrir(ventana: VentanaDePrueba, usuario: Usuario, paciente_id: int) -> SeccionEstudios:
    ficha = ventana.abrir(usuario).abrir_paciente(paciente_id)
    ficha.secciones.setCurrentWidget(ficha.estudios)
    return ficha.estudios


def cargar(contexto: ContextoApp, actor: Usuario, paciente: Paciente, dia: int) -> int:
    with contexto.transaccion() as s:
        datos = DatosEstudio(
            tipo=TipoEstudio.LABORATORIO, fecha=date(2026, 12, dia), descripcion=f"Sangre {dia}"
        )
        return registrar_estudio(s, actor, paciente.id, datos).id


def test_lista_y_detalle(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
):
    ficha = ventana.abrir(propietario).abrir_paciente(paciente.id)
    seccion = ficha.estudios
    assert ficha.secciones.count() == 3 and ficha.secciones.widget(2) is seccion
    assert [seccion.lista.item(0, c).text() for c in range(3)] == [
        "10/12/2026",
        "Radiografía",
        "Tórax",
    ]
    assert id_elegido(seccion.lista) == estudio.id
    assert seccion.detalle.filas == [
        ("Tipo", "Radiografía"),
        ("Fecha", "10/12/2026"),
        ("Descripción", "Tórax"),
        ("Consulta", "10/12/2026 · Vómitos"),
    ]


def test_despues_de_un_alta_queda_elegido(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
    monkeypatch: pytest.MonkeyPatch,
):
    seccion = abrir(ventana, propietario, paciente.id)
    altas: list[int] = []

    def alta(estudio_id: int | None) -> int:
        assert estudio_id is None
        altas.append(cargar(contexto, propietario, paciente, 5))  # no es el más reciente
        seccion.sesion.datos_modificados.emit()
        return altas[0]

    monkeypatch.setattr(seccion, "abrir_dialogo", alta)
    seccion.boton_nuevo.click()
    assert id_elegido(seccion.lista) == altas[0]
    assert ("Descripción", "Sangre 5") in seccion.detalle.filas


def test_editar_abre_el_dialogo_del_elegido(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
    monkeypatch: pytest.MonkeyPatch,
):
    seccion = abrir(ventana, propietario, paciente.id)
    abiertos: list[int | None] = []
    monkeypatch.setattr(seccion, "abrir_dialogo", abiertos.append)
    seccion.boton_editar.click()
    assert abiertos == [estudio.id]


def test_el_detalle_cuenta_los_movimientos(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    cliente: Cliente,
    estudio: Estudio,
):
    with contexto.transaccion() as s:
        datos = DatosPaciente(nombre="Mishi", especie="Gato")
        mishi = crear_paciente(s, propietario, cliente.id, datos)
        mover_estudio(
            s, propietario, estudio.id, mishi.id, motivo="Era de Mishi", version_esperada=1
        )
    seccion = abrir(ventana, propietario, mishi.id)
    fila = (f"Movido el {formatear_fecha(date.today())}", "Era de Mishi")
    assert seccion.detalle.filas[-1] == fila
    assert "Consulta" not in dict(seccion.detalle.filas)


def test_al_volver_el_foco_conserva_el_elegido(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
    activar: Callable[[], None],
):
    cargar(contexto, propietario, paciente, 11)
    seccion = abrir(ventana, propietario, paciente.id)
    elegir_id(seccion.lista, estudio.id)
    cargar(contexto, propietario, paciente, 12)
    activar()
    assert seccion.lista.rowCount() == 3 and id_elegido(seccion.lista) == estudio.id


def test_anular_y_mostrar_anulados(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
    avisos: AvisosFalsos,
):
    seccion = abrir(ventana, propietario, paciente.id)
    avisos.respuesta_motivo = "Repetido"
    seccion.boton_anular.click()
    assert avisos.motivos == ["Motivo para anular el estudio del 10/12/2026:"]
    assert seccion.lista.rowCount() == 0
    assert seccion.casilla_anulados.text() == "Mostrar anulados"
    seccion.casilla_anulados.setChecked(True)
    assert seccion.lista.item(0, 0).font().strikeOut()
    anulacion = f"Anulado el {formatear_fecha(date.today())}: Repetido"
    assert seccion.detalle.filas[0] == ("Anulación", anulacion)
    assert not seccion.boton_editar.isEnabled() and not seccion.boton_anular.isEnabled()


@pytest.mark.parametrize(
    ("permisos", "edita", "anula"),
    [
        ([], False, False),
        ([Permiso.ESTUDIOS_EDITAR], True, False),
        ([Permiso.REGISTROS_ANULAR], False, True),
    ],
)
def test_permisos(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    empleado: Usuario,
    paciente: Paciente,
    estudio: Estudio,
    permisos: list[Permiso],
    edita: bool,
    anula: bool,
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, permisos)
    seccion = abrir(ventana, empleado, paciente.id)
    assert seccion.boton_nuevo.isHidden() is not edita
    assert seccion.boton_editar.isHidden() is not edita
    assert seccion.boton_anular.isHidden() is not anula


def test_animal_dado_de_baja_no_admite_cargas(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
):
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, paciente.id, None)
    seccion = abrir(ventana, propietario, paciente.id)
    assert not seccion.boton_nuevo.isEnabled() and not seccion.boton_editar.isEnabled()
    assert seccion.boton_anular.isEnabled()


def test_boton_mover(
    qtbot: QtBot,
    contexto: ContextoApp,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
    monkeypatch: pytest.MonkeyPatch,
):
    """También desde un animal dado de baja: se está corrigiendo un error."""
    with contexto.transaccion() as s:
        dar_de_baja_paciente(s, propietario, paciente.id, None)
    seccion = abrir(ventana, propietario, paciente.id)
    abiertos: list[int] = []
    monkeypatch.setattr(seccion, "abrir_mover", lambda: abiertos.append(1))
    assert seccion.boton_mover.text() == "Mover a otro animal…"
    assert not seccion.boton_mover.isHidden() and seccion.boton_mover.isEnabled()
    seccion.boton_mover.click()
    assert abiertos == [1]


def test_un_estudio_anulado_no_se_mueve(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    propietario: Usuario,
    paciente: Paciente,
    estudio: Estudio,
):
    seccion = abrir(ventana, propietario, paciente.id)
    seccion.casilla_anulados.setChecked(True)
    seccion.boton_anular.click()
    assert not seccion.boton_mover.isEnabled()


def test_mover_sin_permiso(
    qtbot: QtBot,
    ventana: VentanaDePrueba,
    empleado: Usuario,
    paciente: Paciente,
    estudio: Estudio,
):
    assert abrir(ventana, empleado, paciente.id).boton_mover.isHidden()
