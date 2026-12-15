"""Colores por usuario, roles, permisos y textos de clientes y animales."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from docvet.auth.permisos import Permiso
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente, Sexo
from docvet.models.sanidad import Vacuna
from docvet.models.usuario import Usuario
from docvet.services.edad import Edad
from docvet.ui.presentacion import (
    ETIQUETAS_PERMISO,
    PALETA,
    color_de_usuario,
    describir_edad,
    describir_sexo,
    estado_paciente,
    formatear_decimal,
    formatear_fecha,
    nombre_cliente,
    resumir,
    rol_de,
    texto_anulacion,
)


def test_color_de_usuario_es_estable_y_cicla():
    assert len(PALETA) == 8
    assert color_de_usuario(3) == color_de_usuario(11) == PALETA[3]


def test_los_colores_de_la_paleta_son_distintos():
    assert len(set(PALETA)) == 8


@pytest.mark.parametrize(
    ("propietario", "veterinario", "esperado"),
    [(True, True, "Propietario"), (False, True, "Veterinario"), (False, False, "Usuario")],
)
def test_rol_de(propietario: bool, veterinario: bool, esperado: str):
    usuario = Usuario(es_propietario=propietario, es_veterinario=veterinario)
    assert rol_de(usuario) == esperado


def test_hay_etiqueta_para_cada_permiso():
    assert set(ETIQUETAS_PERMISO) == set(Permiso)
    assert ETIQUETAS_PERMISO[Permiso.CLIENTES_EDITAR] == "Editar clientes"
    assert ETIQUETAS_PERMISO[Permiso.REGISTROS_ANULAR] == "Anular registros"


@pytest.mark.parametrize(
    ("edad", "texto"),
    [
        (Edad(7, 3), "7 años 3 meses"),
        (Edad(1, 0), "1 año"),
        (Edad(2, 1), "2 años 1 mes"),
        (Edad(0, 5), "5 meses"),
        (Edad(0, 0), "Menos de 1 mes"),
        (None, "Edad desconocida"),
    ],
)
def test_describir_edad(edad: Edad | None, texto: str):
    assert describir_edad(edad) == texto


@pytest.mark.parametrize(
    ("sexo", "castrado", "texto"),
    [
        (Sexo.MACHO, True, "Macho castrado"),
        (Sexo.HEMBRA, True, "Hembra castrada"),
        (Sexo.MACHO, False, "Macho entero"),
        (Sexo.HEMBRA, False, "Hembra entera"),
        (Sexo.HEMBRA, None, "Hembra"),
        (Sexo.DESCONOCIDO, None, "Sexo desconocido"),
        (Sexo.DESCONOCIDO, True, "Sexo desconocido, castrado"),
        (Sexo.DESCONOCIDO, False, "Sexo desconocido, entero"),
    ],
)
def test_describir_sexo(sexo: Sexo, castrado: bool | None, texto: str):
    assert describir_sexo(sexo, castrado) == texto


def test_formatear_fecha():
    assert formatear_fecha(date(2026, 12, 2)) == "02/12/2026"


def test_nombre_cliente():
    assert nombre_cliente(Cliente(nombre="Laura", apellido="Gómez")) == "Gómez, Laura"


def test_estado_paciente():
    paciente = Paciente(activo=True, fallecido=False)
    assert estado_paciente(paciente) == ""
    paciente.activo = False
    assert estado_paciente(paciente) == "DADO DE BAJA"
    paciente.fallecido, paciente.fecha_fallecimiento = True, date(2026, 12, 12)
    assert estado_paciente(paciente) == "FALLECIDO (12/12/2026) · DADO DE BAJA"
    paciente.activo = True
    assert estado_paciente(paciente) == "FALLECIDO (12/12/2026)"


@pytest.mark.parametrize(
    ("valor", "texto"), [("12.500", "12,5"), ("10", "10"), ("100", "100"), ("0.0", "0")]
)
def test_formatear_decimal(valor: str, texto: str):
    assert formatear_decimal(Decimal(valor)) == texto


def test_resumir():
    assert resumir("Vómitos\ndesde ayer") == "Vómitos…"
    assert resumir("a" * 81) == "a" * 79 + "…"
    assert resumir("a" * 80) == "a" * 80
    assert resumir("Control") == "Control"


def test_texto_anulacion():
    momento = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)
    anulada = Vacuna(anulado=True, motivo_anulacion="Lote equivocado", anulado_at=momento)
    assert texto_anulacion(anulada) == "Anulado el 12/12/2026: Lote equivocado"
    assert texto_anulacion(Vacuna(anulado=False)) == ""
