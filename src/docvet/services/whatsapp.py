"""Recordatorios por WhatsApp con links wa.me. Lógica sin Qt."""

from __future__ import annotations

import re


def numero_whatsapp(texto: str | None, internacional: bool) -> str | None:
    """Convierte un teléfono escrito a mano al formato de wa.me (solo dígitos).

    Un argentino válido da ``549`` + 10 dígitos. Un internacional (con ``+``)
    da entre 8 y 15 dígitos. Si hay duda, devuelve ``None``.
    """
    digitos = re.sub(r"\D", "", texto or "")
    if internacional:
        return (
            digitos if (texto or "").strip().startswith("+") and 8 <= len(digitos) <= 15 else None
        )
    # Un + seguido de otro país no es argentino: no se convierte en otro número.
    if (texto or "").strip().startswith("+") and not digitos.startswith("54"):
        return None
    for prefijo in ("0054", "54"):
        if digitos.startswith(prefijo) and len(digitos) > 10:
            digitos = digitos.removeprefix(prefijo)
            break
    if len(digitos) == 11 and digitos.startswith("9"):
        digitos = digitos[1:]
    digitos = digitos.removeprefix("0")
    if len(digitos) == 12:
        # «15» después de una característica de 2, 3 o 4 dígitos, solo si la posición es única
        posiciones = [n for n in (2, 3, 4) if digitos[n : n + 2] == "15"]
        digitos = (
            digitos[: posiciones[0]] + digitos[posiciones[0] + 2 :] if len(posiciones) == 1 else ""
        )
    # Ninguna característica empieza con 15: es un celular sin característica.
    return "549" + digitos if len(digitos) == 10 and not digitos.startswith("15") else None
