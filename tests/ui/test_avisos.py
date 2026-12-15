"""El cuadro real que pide un motivo, sin abrir el modal."""

import pytest
from PySide6.QtWidgets import QInputDialog

from docvet.ui.avisos import AvisosQt


@pytest.mark.parametrize(
    ("respuesta", "esperado"),
    [
        (("Se mudó", True), "Se mudó"),
        (("", True), ""),  # aceptó sin escribir un motivo
        (("Se mudó", False), None),  # canceló
    ],
)
def test_pedir_motivo(
    monkeypatch: pytest.MonkeyPatch, respuesta: tuple[str, bool], esperado: str | None
):
    pedidos: list[tuple[object, ...]] = []

    def responder(*args: object) -> tuple[str, bool]:
        pedidos.append(args)
        return respuesta

    monkeypatch.setattr(QInputDialog, "getMultiLineText", responder)

    assert AvisosQt().pedir_motivo(None, "Motivo de la baja:") == esperado
    assert pedidos == [(None, "DocVet", "Motivo de la baja:")]
