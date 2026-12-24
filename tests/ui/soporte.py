"""Dobles de prueba para la interfaz."""

from collections.abc import Callable
from pathlib import Path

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
        self.motivos: list[str] = []
        # Los textos (aceptar, rechazar) de cada confirmación.
        self.botones: list[tuple[str | None, str | None]] = []
        self.respuesta_confirmar = True
        self.respuesta_motivo: str | None = "Se mudó"

    def error(self, parent: QWidget | None, texto: str) -> None:
        self.errores.append(texto)

    def informar(self, parent: QWidget | None, texto: str) -> None:
        self.informes.append(texto)

    def confirmar(
        self,
        parent: QWidget | None,
        texto: str,
        *,
        aceptar: str | None = None,
        rechazar: str | None = None,
    ) -> bool:
        self.confirmaciones.append(texto)
        self.botones.append((aceptar, rechazar))
        return self.respuesta_confirmar

    def pedir_motivo(self, parent: QWidget | None, texto: str) -> str | None:
        self.motivos.append(texto)
        return self.respuesta_motivo

    def mostrar_clave_recuperacion(self, parent: QWidget | None, clave: str) -> None:
        self.claves.append(clave)


class ArchivosFalsos:
    """Reemplaza los diálogos de archivos y el programa que los abre."""

    def __init__(self) -> None:
        self.para_adjuntar: list[Path] = []
        self.destino: Path | None = None
        self.nombres_sugeridos: list[str] = []
        self.abiertos: list[Path] = []
        self.respuesta_abrir = True
        self.enlaces: list[str] = []

    def elegir_para_adjuntar(self, parent: QWidget | None) -> list[Path]:
        return self.para_adjuntar

    def elegir_destino(self, parent: QWidget | None, nombre: str) -> Path | None:
        self.nombres_sugeridos.append(nombre)
        return self.destino

    def abrir(self, ruta: Path) -> bool:
        self.abiertos.append(ruta)
        return self.respuesta_abrir

    def abrir_enlace(self, url: str) -> bool:
        self.enlaces.append(url)
        return True


class PestanaFalsa(QWidget):
    """Pestaña con o sin cambios sin guardar."""

    def __init__(self, cambios: bool = False) -> None:
        super().__init__()
        self.cambios = cambios

    def tiene_cambios(self) -> bool:
        return self.cambios


def zona(ruta: Path) -> list[str]:
    """Las líneas de la marca con que Windows señala lo que llegó por internet."""
    return Path(f"{ruta}:Zone.Identifier").read_text(encoding="ascii").splitlines()


class EjecutorInmediato:
    """Corre la tarea en el momento: los tests comparten una conexión y no admiten hilos."""

    def ejecutar[T](
        self,
        tarea: Callable[[], T],
        al_terminar: Callable[[T], None],
        al_fallar: Callable[[Exception], None],
    ) -> None:
        try:
            resultado = tarea()
        except Exception as error:
            al_fallar(error)
        else:
            al_terminar(resultado)

    def esperar(self, segundos: float) -> bool:
        return True


class EjecutorDiferido(EjecutorInmediato):
    """Guarda las tareas hasta que el test las corre, como si tardaran."""

    def __init__(self) -> None:
        # (solo la tarea, la tarea con sus avisos)
        self.tareas: list[tuple[Callable[[], object], Callable[[], None]]] = []
        self.esperas: list[float] = []
        self.alcanza_el_tiempo = True

    def ejecutar[T](
        self,
        tarea: Callable[[], T],
        al_terminar: Callable[[T], None],
        al_fallar: Callable[[Exception], None],
    ) -> None:
        correr = super().ejecutar
        self.tareas.append((tarea, lambda: correr(tarea, al_terminar, al_fallar)))

    def correr_una(self) -> None:
        _, completa = self.tareas.pop(0)
        completa()

    def esperar(self, segundos: float) -> bool:
        self.esperas.append(segundos)
        if not self.alcanza_el_tiempo:
            return False
        # Al salir no corre el ciclo de eventos: termina la tarea, pero nadie se entera.
        while self.tareas:
            tarea, _ = self.tareas.pop(0)
            tarea()
        return True
