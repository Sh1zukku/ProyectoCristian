"""Teléfonos convertidos al formato de wa.me."""

import pytest

from docvet.services.whatsapp import numero_whatsapp


@pytest.mark.parametrize(
    ("texto", "internacional", "esperado"),
    [
        ("011 15-1234-5678", False, "5491112345678"),
        ("(011) 1234-5678", False, "5491112345678"),
        ("+54 9 351 123 4567", False, "5493511234567"),
        ("0351-4123456", False, "5493514123456"),
        ("0054 9 351 4123456", False, "5493514123456"),
        ("2954 15 123456", False, "5492954123456"),
        ("15-1234-5678", False, None),  # sin característica
        ("4123456", False, None),
        ("", False, None),
        (None, False, None),
        ("+598 99 123 456", True, "59899123456"),
        ("+1 (555) 123-4567", True, "15551234567"),
        ("+54 11 1234 5678", True, "5491112345678"),  # argentino marcado como internacional
        ("+54 9 351 123 4567", True, "5493511234567"),
        ("+12345", True, None),  # menos de 8 dígitos
        ("598 99 123 456", True, None),  # sin +
        ("+86 15 1234 5678", False, None),  # + de otro país sin la marca
        ("5491112345678", False, "5491112345678"),
    ],
)
def test_numero_whatsapp(texto, internacional, esperado):
    assert numero_whatsapp(texto, internacional) == esperado
