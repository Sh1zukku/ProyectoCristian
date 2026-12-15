"""Campos de fecha y protección contra los cambios accidentales con la rueda."""

from datetime import date

from PySide6.QtCore import QDate, QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QDateEdit, QHBoxLayout, QWidget


def campo_fecha(hasta: date | None = None) -> QDateEdit:
    """Fecha con calendario; arranca en ``hasta`` (hoy si no se indica) y no la pasa."""
    campo = _campo(QDate.currentDate())
    fijar_tope(campo, hasta)
    return campo


def fijar_tope(campo: QDateEdit, hasta: date | None) -> None:
    """Pone la fecha en ``hasta`` (hoy si es ``None``) y no deja pasarla."""
    campo.setMaximumDate(_tope(hasta))
    campo.setDate(_tope(hasta))


def actualizar_tope(campo: QDateEdit, hasta: date | None) -> bool:
    """Como ``fijar_tope``, sin cambiar la fecha elegida. Devuelve si el tope cambió."""
    if campo.maximumDate() == _tope(hasta):
        return False
    campo.setMaximumDate(_tope(hasta))
    return True


def _tope(hasta: date | None) -> QDate:
    return _a_qdate(hasta) if hasta is not None else QDate.currentDate()


def _campo(fecha: QDate) -> QDateEdit:
    campo = QDateEdit(fecha)
    campo.setCalendarPopup(True)
    campo.setDisplayFormat("dd/MM/yyyy")
    sin_rueda(campo)
    return campo


def _a_qdate(fecha: date) -> QDate:
    return QDate(fecha.year, fecha.month, fecha.day)


def leer_fecha(campo: QDateEdit) -> date:
    fecha = campo.date().toPython()
    assert isinstance(fecha, date)
    return fecha


def fijar_fecha(campo: QDateEdit, fecha: date) -> None:
    campo.setDate(_a_qdate(fecha))


class _IgnorarRueda(QObject):
    def eventFilter(self, observado: QObject, evento: QEvent) -> bool:
        if evento.type() == QEvent.Type.Wheel:
            evento.ignore()  # sin aceptar, sigue hacia el contenedor y lo desplaza
            return True
        return False


def sin_rueda(widget: QWidget) -> None:
    """La rueda del mouse no cambia el valor: en un formulario largo, pasar por encima
    al desplazarse modificaría el dato sin que nadie lo note."""
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.installEventFilter(_IgnorarRueda(widget))


class CampoFechaOpcional(QWidget):
    """Una casilla y una fecha, sin tope. Sin tildar, no hay fecha."""

    cambio = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.casilla = QCheckBox()
        self.casilla.setToolTip("Tildala para indicar una fecha")
        self.campo = _campo(QDate.currentDate())
        self.campo.setEnabled(False)
        self.casilla.toggled.connect(self.campo.setEnabled)
        self.casilla.toggled.connect(lambda _: self.cambio.emit())
        self.campo.dateChanged.connect(lambda _: self.cambio.emit())
        self.setFocusProxy(self.casilla)

        disposicion = QHBoxLayout(self)
        disposicion.setContentsMargins(0, 0, 0, 0)
        disposicion.addWidget(self.casilla)
        disposicion.addWidget(self.campo, 1)

    def valor(self) -> date | None:
        return leer_fecha(self.campo) if self.casilla.isChecked() else None

    def fijar(self, fecha: date | None) -> None:
        if fecha is not None:
            fijar_fecha(self.campo, fecha)
        self.casilla.setChecked(fecha is not None)
