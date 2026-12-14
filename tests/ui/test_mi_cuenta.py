"""Mi cuenta: cambiar la contraseña y, el propietario, la clave de recuperación."""

import pytest
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from docvet.errores import CredencialesInvalidas
from docvet.models.usuario import Usuario
from docvet.services.autenticacion import PropietarioCreado, autenticar
from docvet.ui.contexto import ContextoApp
from docvet.ui.mi_cuenta import MiCuentaDialogo
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN, CamposClaveNueva
from tests.ui.conftest import RegistroDePrueba
from tests.ui.soporte import AvisosFalsos


def _puede_entrar(contexto: ContextoApp, username: str, clave: str) -> bool:
    try:
        with contexto.transaccion() as s:
            autenticar(s, username, clave)
    except CredencialesInvalidas:
        return False
    return True


def _poner(claves: CamposClaveNueva, clave: str, repetir: str | None = None) -> None:
    claves.campo_clave.setText(clave)
    claves.campo_repetir.setText(clave if repetir is None else repetir)


def _mensaje(grupo) -> str:
    return grupo.findChild(QLabel, "mensaje").text()


def test_empleado_solo_ve_cambiar_clave(
    qtbot: QtBot, registro: RegistroDePrueba, empleado: Usuario
):
    d = MiCuentaDialogo(registro.abrir(empleado))
    assert not d.grupo_clave.isHidden()
    assert d.grupo_regenerar.isHidden()
    assert d.grupo_recuperacion.isHidden()


def test_propietario_ve_los_tres_grupos(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario
):
    d = MiCuentaDialogo(registro.abrir(propietario))
    assert not d.grupo_regenerar.isHidden() and not d.grupo_recuperacion.isHidden()


def test_cambiar_clave_propia(
    qtbot: QtBot,
    contexto: ContextoApp,
    registro: RegistroDePrueba,
    empleado: Usuario,
    avisos: AvisosFalsos,
):
    d = MiCuentaDialogo(registro.abrir(empleado))
    d.campo_actual.setText("clave-empleado")
    _poner(d.claves_nuevas, "nueva-clave-1")
    d.boton_cambiar.click()
    assert avisos.informes == ["Tu contraseña se cambió."]
    assert d.campo_actual.text() == "" and d.claves_nuevas.clave() == ""
    assert _puede_entrar(contexto, "empleado", "nueva-clave-1")


def test_clave_actual_incorrecta(qtbot: QtBot, registro: RegistroDePrueba, empleado: Usuario):
    d = MiCuentaDialogo(registro.abrir(empleado))
    d.campo_actual.setText("mala")
    _poner(d.claves_nuevas, "nueva-clave-1")
    d.boton_cambiar.click()
    assert _mensaje(d.grupo_clave) == "La contraseña actual es incorrecta."


def test_claves_nuevas_distintas(
    qtbot: QtBot, contexto: ContextoApp, registro: RegistroDePrueba, empleado: Usuario
):
    d = MiCuentaDialogo(registro.abrir(empleado))
    d.campo_actual.setText("clave-empleado")
    _poner(d.claves_nuevas, "nueva-clave-1", "nueva-clave-2")
    d.boton_cambiar.click()
    assert _mensaje(d.grupo_clave) == MENSAJE_NO_COINCIDEN
    assert _puede_entrar(contexto, "empleado", "clave-empleado")


def test_propietario_regenera_clave(
    qtbot: QtBot,
    registro: RegistroDePrueba,
    propietario: Usuario,
    avisos: AvisosFalsos,
    primer_arranque_ui: PropietarioCreado,
):
    d = MiCuentaDialogo(registro.abrir(propietario))
    d.campo_actual_regenerar.setText("clave-dueno")
    d.boton_regenerar.click()
    assert len(avisos.claves) == 1
    assert avisos.claves[0] != primer_arranque_ui.clave_recuperacion


def test_regenerar_con_clave_incorrecta(
    qtbot: QtBot, registro: RegistroDePrueba, propietario: Usuario, avisos: AvisosFalsos
):
    d = MiCuentaDialogo(registro.abrir(propietario))
    d.campo_actual_regenerar.setText("mala")
    d.boton_regenerar.click()
    assert avisos.claves == []
    assert _mensaje(d.grupo_regenerar) == "La contraseña actual es incorrecta."


@pytest.mark.parametrize("repetir", [None, "distinta-1"])
def test_propietario_cambia_con_recuperacion(
    qtbot: QtBot,
    contexto: ContextoApp,
    registro: RegistroDePrueba,
    propietario: Usuario,
    avisos: AvisosFalsos,
    primer_arranque_ui: PropietarioCreado,
    repetir: str | None,
):
    d = MiCuentaDialogo(registro.abrir(propietario))
    d.campo_recuperacion.setText(primer_arranque_ui.clave_recuperacion)
    _poner(d.claves_recuperacion, "otra-clave-9", repetir)
    d.boton_cambiar_recuperacion.click()
    if repetir is None:
        assert len(avisos.claves) == 1
        assert avisos.informes == ["Tu contraseña se cambió."]
        assert _puede_entrar(contexto, "dueno", "otra-clave-9")
    else:
        assert _mensaje(d.grupo_recuperacion) == MENSAJE_NO_COINCIDEN
        assert avisos.claves == []


def test_menu_mi_cuenta_abre_el_dialogo(
    qtbot: QtBot,
    registro: RegistroDePrueba,
    empleado: Usuario,
    monkeypatch: pytest.MonkeyPatch,
):
    v = registro.abrir(empleado)
    llamado: list[bool] = []
    monkeypatch.setattr(v, "abrir_mi_cuenta", lambda: llamado.append(True))
    v.accion_mi_cuenta.trigger()
    assert llamado == [True]
