"""Base de las secciones médicas de la ficha del animal."""

from typing import TYPE_CHECKING

from docvet.ui.ficha import Ficha

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario


class SeccionAnimal[D](Ficha[D]):
    """Una pestaña de adentro de la ficha: lee sus propios datos y se recarga sola."""

    def __init__(self, sesion: "SesionUsuario", paciente_id: int) -> None:
        super().__init__(sesion)
        self.paciente_id = paciente_id
        # También la primera vez que se muestra: pudo haberse creado mucho antes.
        self._ya_se_mostro = True
        sesion.recordatorios_actualizados.connect(self.recargar)

    def titulo(self) -> str:
        return ""  # su pestaña tiene un título fijo
