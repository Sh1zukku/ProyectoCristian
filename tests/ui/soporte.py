"""Dobles de prueba para la interfaz."""

from PySide6.QtWidgets import QWidget
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session


def base_caida() -> Session:
    """Reemplaza ``contexto.fabrica`` para simular que la base no responde."""
    raise OperationalError("SELECT 1", {}, Exception("se cayó la base"))


class AvisosFalsos:
    """Reemplaza los modales: registra lo que se mostró y responde lo indicado."""

    def __init__(self) -> None:
        self.errores: list[str] = []
        self.informes: list[str] = []
        self.confirmaciones: list[str] = []
        self.claves: list[str] = []
        self.respuesta_confirmar = True

    def error(self, parent: QWidget | None, texto: str) -> None:
        self.errores.append(texto)

    def informar(self, parent: QWidget | None, texto: str) -> None:
        self.informes.append(texto)

    def confirmar(self, parent: QWidget | None, texto: str) -> bool:
        self.confirmaciones.append(texto)
        return self.respuesta_confirmar

    def mostrar_clave_recuperacion(self, parent: QWidget | None, clave: str) -> None:
        self.claves.append(clave)


class PestanaFalsa(QWidget):
    """Pestaña con o sin cambios sin guardar."""

    def __init__(self, cambios: bool = False) -> None:
        super().__init__()
        self.cambios = cambios

    def tiene_cambios(self) -> bool:
        return self.cambios
