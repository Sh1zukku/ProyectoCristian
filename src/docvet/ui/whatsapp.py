"""Pestaña «Recordatorios de hoy»: los avisos del día por cliente, con su link de WhatsApp.

La casilla «Enviado» no emite ``datos_modificados`` (esa señal dispara una comunicación
con Google): recarga solo esta pestaña, y cada minuto se vuelve a leer lo que marcaron
desde otra PC.
"""

from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from docvet.services.whatsapp import AvisoCliente, avisos_whatsapp, marcar_enviado
from docvet.ui.widgets.tabla import FilaTabla, crear_tabla, llenar_tabla

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_COLUMNAS = ("Cliente", "Teléfono", "Motivos", "WhatsApp", "Enviado")
_COL_WHATSAPP, _COL_ENVIADO = 3, 4
_CADA_MINUTO = 60_000


class RecordatoriosDelDiaPestana(QWidget):
    def __init__(self, sesion: "SesionUsuario", hoy: Callable[[], date] = date.today) -> None:
        super().__init__()
        self.sesion = sesion
        self._hoy = hoy
        self._ultimo_hoy = hoy()
        self._dia = self._ultimo_hoy
        self._avisos: list[AvisoCliente] = []

        self.titulo_fecha = QLabel()
        fuente = self.titulo_fecha.font()
        fuente.setBold(True)
        fuente.setPointSize(fuente.pointSize() + 2)
        self.titulo_fecha.setFont(fuente)
        self.boton_hoy = QPushButton("Hoy")
        self.boton_manana = QPushButton("Mañana")
        self.boton_hoy.clicked.connect(self.ver_hoy)
        self.boton_manana.clicked.connect(self.ver_manana)
        self.tabla = crear_tabla(_COLUMNAS, estirada="Motivos")
        self.tabla.cellDoubleClicked.connect(self._doble_clic)
        self.estado = QLabel()
        self.estado.setTextFormat(Qt.TextFormat.PlainText)
        self.estado.setWordWrap(True)
        self.vacio = QLabel("No hay recordatorios para este día")
        self.vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)

        arriba = QHBoxLayout()
        arriba.addWidget(self.titulo_fecha, 1)
        arriba.addWidget(self.boton_hoy)
        arriba.addWidget(self.boton_manana)
        disposicion = QVBoxLayout(self)
        disposicion.addLayout(arriba)
        disposicion.addWidget(self.estado)
        disposicion.addWidget(self.vacio)
        disposicion.addWidget(self.tabla, 1)

        sesion.actor_actualizado.connect(self.recargar)
        sesion.datos_modificados.connect(self.recargar)
        self._temporizador = QTimer(self)
        self._temporizador.setInterval(_CADA_MINUTO)
        self._temporizador.timeout.connect(self.revisar_dia)
        self._temporizador.start()
        self.recargar()

    # --- Día ---

    @property
    def dia(self) -> date:
        return self._dia

    def ver_hoy(self) -> None:
        self._dia = self._hoy()
        self.recargar()

    def ver_manana(self) -> None:
        self._dia = self._hoy() + timedelta(days=1)
        self.recargar()

    def revisar_dia(self) -> None:
        """Cada minuto: si cambió el día, vuelve a «Hoy»; si no, relee las marcas."""
        if not self.isVisible():
            return
        self._volver_a_hoy_si_cambio_el_dia()
        self.recargar()

    def _volver_a_hoy_si_cambio_el_dia(self) -> None:
        hoy = self._hoy()
        if hoy != self._ultimo_hoy:
            self._ultimo_hoy = hoy
            self._dia = hoy

    def _titulo(self) -> str:
        hoy = self._hoy()
        fecha = f"{_DIAS[self._dia.weekday()]} {self._dia:%d/%m/%Y}"
        if self._dia == hoy:
            return f"Hoy, {fecha}"
        if self._dia == hoy + timedelta(days=1):
            return f"Mañana, {fecha}"
        return fecha[0].upper() + fecha[1:]

    # --- Datos ---

    def recargar(self) -> None:
        self.titulo_fecha.setText(self._titulo())
        actor = self.sesion.actor
        dia, hoy = self._dia, self._hoy()
        self.estado.clear()
        hecho = self.sesion.intentar(
            lambda s: avisos_whatsapp(s, actor, dia, hoy), mostrar=self.estado.setText
        )
        if hecho is None:
            return
        self._avisos = hecho.valor
        filas: list[FilaTabla] = [
            (
                aviso.cliente_id,
                (
                    aviso.cliente,
                    aviso.telefono or "Sin teléfono",
                    "\n".join(f"{animal}: {motivo}" for animal, motivo in aviso.motivos),
                    "",
                    "",
                ),
                False,
            )
            for aviso in self._avisos
        ]
        llenar_tabla(self.tabla, filas)
        for fila, aviso in enumerate(self._avisos):
            self.tabla.setCellWidget(fila, _COL_WHATSAPP, self._celda_whatsapp(fila, aviso))
            self.tabla.setCellWidget(fila, _COL_ENVIADO, self._celda_enviado(fila, aviso))
        self.tabla.resizeRowsToContents()
        self.vacio.setVisible(not self._avisos)
        self.tabla.setVisible(bool(self._avisos))

    def _celda_whatsapp(self, fila: int, aviso: AvisoCliente) -> QWidget:
        celda = QWidget()
        disposicion = QHBoxLayout(celda)
        disposicion.setContentsMargins(4, 2, 4, 2)
        if aviso.enlace is not None:
            boton = QPushButton("Enviar por WhatsApp")
            boton.setObjectName("enviar")
            boton.clicked.connect(lambda: self._abrir_enlace(fila))
            disposicion.addWidget(boton)
            return celda
        motivo = "Sin teléfono" if aviso.telefono is None else "Teléfono no válido"
        disposicion.addWidget(QLabel(motivo))
        ficha = QPushButton("Abrir ficha")
        ficha.setObjectName("ficha")
        ficha.clicked.connect(lambda: self._abrir_ficha(fila))
        disposicion.addWidget(ficha)
        return celda

    def _celda_enviado(self, fila: int, aviso: AvisoCliente) -> QWidget:
        celda = QWidget()
        disposicion = QHBoxLayout(celda)
        disposicion.setContentsMargins(4, 2, 4, 2)
        casilla = QCheckBox("Enviado")
        casilla.setChecked(aviso.enviado)
        casilla.clicked.connect(lambda marcada: self._marcar(fila, marcada))
        disposicion.addWidget(casilla)
        return celda

    # --- Acciones ---

    def boton_enviar(self, fila: int) -> QPushButton | None:
        return self.tabla.cellWidget(fila, _COL_WHATSAPP).findChild(QPushButton, "enviar")

    def boton_ficha(self, fila: int) -> QPushButton | None:
        return self.tabla.cellWidget(fila, _COL_WHATSAPP).findChild(QPushButton, "ficha")

    def casilla_enviado(self, fila: int) -> QCheckBox:
        casilla = self.tabla.cellWidget(fila, _COL_ENVIADO).findChild(QCheckBox)
        assert casilla is not None
        return casilla

    def _abrir_enlace(self, fila: int) -> None:
        enlace = self._avisos[fila].enlace
        if enlace is not None and not self.sesion.contexto.archivos.abrir_enlace(enlace):
            self.estado.setText("No se pudo abrir WhatsApp en esta PC.")

    def _abrir_ficha(self, fila: int) -> None:
        self.sesion.abrir_cliente(self._avisos[fila].cliente_id)

    def _doble_clic(self, fila: int, _columna: int) -> None:
        if 0 <= fila < len(self._avisos):
            self._abrir_ficha(fila)

    def _marcar(self, fila: int, marcada: bool) -> None:
        actor, dia = self.sesion.actor, self._dia
        cliente_id = self._avisos[fila].cliente_id
        hecho = self.sesion.intentar(
            lambda s: marcar_enviado(s, actor, cliente_id, dia, marcada),
            mostrar=self.estado.setText,
        )
        error = self.estado.text() if hecho is None else ""
        self.recargar()  # también deshace la casilla si no se pudo guardar
        if error:
            self.estado.setText(error)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._volver_a_hoy_si_cambio_el_dia()
        self.recargar()
