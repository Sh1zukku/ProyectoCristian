"""Traducción de errores a mensajes en castellano para la interfaz."""

import logging
from datetime import date

import pytest
from pydantic import ValidationError

from docvet.errores import PermisoDenegado
from docvet.services.esquemas import DatosPaciente, NuevoUsuario, validar_clave
from docvet.ui.errores import MENSAJE_INESPERADO, mensaje_de_error, traducir_validacion

ETIQUETAS_USUARIO = {"username": "Usuario", "nombre": "Nombre", "clave": "Contraseña"}


def test_nuevo_usuario_invalido_traduce_cada_campo():
    with pytest.raises(ValidationError) as e:
        NuevoUsuario(username="ab", nombre="  ", clave="corta")
    mensajes = traducir_validacion(e.value, ETIQUETAS_USUARIO)
    assert "Usuario: no tiene un formato válido." in mensajes
    assert "Nombre: es obligatorio." in mensajes
    assert "Contraseña: tiene que tener al menos 8 caracteres." in mensajes


def test_value_error_conserva_el_mensaje_propio_sin_prefijo():
    with pytest.raises(ValidationError) as e:
        DatosPaciente(
            nombre="Toby",
            especie="Perro",
            fecha_nacimiento=date(2020, 1, 1),
            edad_declarada_anios=3,
            edad_declarada_fecha=date(2024, 1, 1),
        )
    assert traducir_validacion(e.value) == [
        "Indicá la fecha de nacimiento o la edad declarada, no ambas."
    ]


def test_validar_clave_suelta_usa_la_contrasena_como_campo():
    with pytest.raises(ValidationError) as e:
        validar_clave("123")
    assert traducir_validacion(e.value) == ["La contraseña: tiene que tener al menos 8 caracteres."]


def test_sin_etiqueta_usa_el_nombre_del_campo():
    with pytest.raises(ValidationError) as e:
        NuevoUsuario.model_validate({"username": "valido", "clave": "12345678"})
    assert traducir_validacion(e.value) == ["nombre: es obligatorio."]


def test_largo_maximo():
    with pytest.raises(ValidationError) as e:
        NuevoUsuario(username="valido", nombre="x" * 121, clave="12345678")
    assert traducir_validacion(e.value, ETIQUETAS_USUARIO) == [
        "Nombre: tiene como máximo 120 caracteres."
    ]


def test_mensaje_de_docvet_error_es_su_texto():
    assert mensaje_de_error(PermisoDenegado("No tenés permiso.")) == "No tenés permiso."


def test_mensaje_de_validation_error_une_los_mensajes():
    with pytest.raises(ValidationError) as e:
        NuevoUsuario(username="ab", nombre="", clave="12345678")
    assert mensaje_de_error(e.value, ETIQUETAS_USUARIO) == (
        "Usuario: no tiene un formato válido.\nNombre: es obligatorio."
    )


def test_error_inesperado_da_mensaje_generico_y_lo_registra(caplog):
    with caplog.at_level(logging.ERROR, logger="docvet"):
        try:
            raise RuntimeError("detalle interno")
        except RuntimeError as error:
            assert mensaje_de_error(error) == MENSAJE_INESPERADO
    assert "detalle interno" in caplog.text
