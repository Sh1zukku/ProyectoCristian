"""Examen por sistemas de una consulta: un renglón por sistema del catálogo."""

from collections.abc import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from docvet.models.clinica import ConsultaSistema, EstadoSistema, SistemaCorporal
from docvet.ui.formularios import COLOR_ERROR

_ETIQUETAS_ESTADO = {
    EstadoSistema.NORMAL: "Normal",
    EstadoSistema.ANORMAL: "Anormal",
    EstadoSistema.NO_EVALUADO: "No evaluado",
}
_RENGLONES = 2


class ExamenSistemas(QWidget):
    """El estado son botones de opción: un solo clic por sistema."""

    cambio = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.opciones: dict[SistemaCorporal, dict[EstadoSistema, QRadioButton]] = {}
        self.hallazgos: dict[SistemaCorporal, QPlainTextEdit] = {}
        self.boton_resto_normal = QPushButton("Marcar el resto como normal")
        self.boton_resto_normal.setToolTip("Solo cambia los que están en «No evaluado»")
        self.boton_resto_normal.clicked.connect(self._marcar_resto_normal)

        grilla = QGridLayout()
        grilla.setColumnStretch(len(_ETIQUETAS_ESTADO) + 1, 1)
        for fila, sistema in enumerate(SistemaCorporal):
            grilla.addWidget(QLabel(sistema.etiqueta), fila, 0)
            grupo = QButtonGroup(self)
            self.opciones[sistema] = {}
            for columna, (estado, etiqueta) in enumerate(_ETIQUETAS_ESTADO.items(), start=1):
                opcion = QRadioButton(etiqueta)
                opcion.setAccessibleName(f"{sistema.etiqueta}: {etiqueta}")
                grupo.addButton(opcion)
                self.opciones[sistema][estado] = opcion
                grilla.addWidget(opcion, fila, columna)
            self.opciones[sistema][EstadoSistema.NO_EVALUADO].setChecked(True)
            hallazgos = _campo_hallazgos()
            hallazgos.setAccessibleName(f"{sistema.etiqueta}: hallazgos")
            self.hallazgos[sistema] = hallazgos
            grilla.addWidget(hallazgos, fila, len(_ETIQUETAS_ESTADO) + 1)
            grupo.buttonToggled.connect(lambda _, marcada, s=sistema: self._cambio(s, marcada))
            hallazgos.textChanged.connect(lambda s=sistema: self._cambio(s))

        disposicion = QVBoxLayout(self)
        disposicion.setContentsMargins(0, 0, 0, 0)
        disposicion.addWidget(self.boton_resto_normal, 0, Qt.AlignmentFlag.AlignLeft)
        disposicion.addLayout(grilla)

    # --- Datos ---

    def valores(self) -> dict[SistemaCorporal, dict[str, object]]:
        return {
            sistema: {
                "estado": self._estado(sistema),
                "hallazgos": self.hallazgos[sistema].toPlainText(),
            }
            for sistema in SistemaCorporal
        }

    def fijar(self, sistemas: Iterable[ConsultaSistema]) -> None:
        """Reemplaza todo. Los sistemas que no vienen quedan como no evaluados."""
        filas = {fila.sistema: fila for fila in sistemas}
        for sistema in SistemaCorporal:
            fila = filas.get(sistema)
            estado = EstadoSistema.NO_EVALUADO if fila is None else fila.estado
            self.opciones[sistema][estado].setChecked(True)
            self.hallazgos[sistema].setPlainText((fila.hallazgos or "") if fila else "")

    def faltan_hallazgos(self) -> list[SistemaCorporal]:
        return [sistema for sistema in SistemaCorporal if self._falta(sistema)]

    def _estado(self, sistema: SistemaCorporal) -> EstadoSistema:
        return next(e for e, opcion in self.opciones[sistema].items() if opcion.isChecked())

    def _falta(self, sistema: SistemaCorporal) -> bool:
        anormal = self.opciones[sistema][EstadoSistema.ANORMAL].isChecked()
        return anormal and not self.hallazgos[sistema].toPlainText().strip()

    # --- Cambios ---

    def _marcar_resto_normal(self) -> None:
        for sistema in SistemaCorporal:
            if self._estado(sistema) is EstadoSistema.NO_EVALUADO:
                self.opciones[sistema][EstadoSistema.NORMAL].setChecked(True)

    def _cambio(self, sistema: SistemaCorporal, marcada: bool = True) -> None:
        if not marcada:  # la opción que se destilda: enseguida llega la que se tilda
            return
        borde = f"QPlainTextEdit {{ border: 1px solid {COLOR_ERROR}; }}"
        self.hallazgos[sistema].setStyleSheet(borde if self._falta(sistema) else "")
        self.cambio.emit()


def _campo_hallazgos() -> QPlainTextEdit:
    campo = QPlainTextEdit()
    campo.setTabChangesFocus(True)
    campo.setPlaceholderText("Hallazgos")
    alto_texto = campo.fontMetrics().lineSpacing() * _RENGLONES
    margen = int(campo.document().documentMargin()) + campo.frameWidth()
    campo.setFixedHeight(alto_texto + 2 * margen)
    return campo
