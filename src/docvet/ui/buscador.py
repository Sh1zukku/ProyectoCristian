"""Buscador de clientes y animales: el panel izquierdo de cada sesión."""

from dataclasses import dataclass
from html import escape
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso, tiene_permiso
from docvet.models.cliente import Cliente
from docvet.models.paciente import Paciente
from docvet.services.actor import actor_vigente
from docvet.services.clientes import buscar_clientes
from docvet.ui.cliente_dialogo import ClienteDialogo
from docvet.ui.presentacion import nombre_cliente

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

DEMORA_BUSQUEDA_MS = 300
LIMITE_RESULTADOS = 50
AVISO_LIMITE = f"Se muestran los primeros {LIMITE_RESULTADOS}. Escribí más para acotar la búsqueda."

_ROL = Qt.ItemDataRole.UserRole


@dataclass(frozen=True)
class Resultado:
    cliente: Cliente
    pacientes: list[Paciente]


class Buscador(QWidget):
    """Busca mientras se escribe. Los errores van a ``estado``, nunca a un modal:
    también busca solo, al activarse la ventana y cuando se guarda algo."""

    def __init__(self, sesion: "SesionUsuario") -> None:
        super().__init__()
        self.sesion = sesion
        self._criterio: tuple[str, bool] | None = None

        self.campo_busqueda = QLineEdit()
        self.campo_busqueda.setPlaceholderText("Buscar: apellido, nombre, teléfono, DNI o mascota")
        self.campo_busqueda.setClearButtonEnabled(True)
        self.resultados = QTreeWidget()
        self.resultados.setHeaderHidden(True)
        self.resultados.setExpandsOnDoubleClick(False)  # el doble clic abre la ficha
        self.casilla_inactivos = QCheckBox("Incluir dados de baja")
        self.boton_nuevo_cliente = QPushButton("+ Nuevo cliente")
        self.boton_nuevo_cliente.hide()  # hasta saber si tiene permiso
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        self.estado.setTextFormat(Qt.TextFormat.PlainText)

        self.temporizador = QTimer(self)
        self.temporizador.setSingleShot(True)
        self.temporizador.setInterval(DEMORA_BUSQUEDA_MS)
        self.temporizador.timeout.connect(self.buscar_ahora)
        self.campo_busqueda.textChanged.connect(lambda _: self.temporizador.start())
        self.campo_busqueda.returnPressed.connect(self.buscar_ahora)
        self.casilla_inactivos.toggled.connect(lambda _: self.buscar_ahora())
        self.resultados.itemDoubleClicked.connect(lambda item, _: self.abrir_item(item))
        self.resultados.itemActivated.connect(lambda item, _: self.abrir_item(item))
        self.boton_nuevo_cliente.clicked.connect(self._nuevo_cliente)
        sesion.datos_modificados.connect(self.buscar_ahora)
        sesion.actor_actualizado.connect(self.buscar_ahora)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.campo_busqueda)
        disposicion.addWidget(self.resultados, 1)
        disposicion.addWidget(self.estado)
        disposicion.addWidget(self.casilla_inactivos)
        disposicion.addWidget(self.boton_nuevo_cliente)

        self.buscar_ahora()

    # --- Búsqueda ---

    def buscar_ahora(self) -> None:
        self.temporizador.stop()
        actor = self.sesion.actor
        texto = self.campo_busqueda.text()
        incluir_inactivos = self.casilla_inactivos.isChecked()

        def buscar(session: Session) -> tuple[list[Resultado], bool]:
            # Los permisos se leen acá: el usuario recién logueado no los trae cargados.
            vigente = actor_vigente(session, actor)
            clientes = buscar_clientes(
                session,
                actor,
                texto,
                incluir_inactivos=incluir_inactivos,
                limite=LIMITE_RESULTADOS,
            )
            resultados = [Resultado(cliente, list(cliente.pacientes)) for cliente in clientes]
            return resultados, tiene_permiso(vigente, Permiso.CLIENTES_EDITAR)

        hecho = self.sesion.intentar(buscar, mostrar=self._mostrar_error)
        if hecho is None:
            return
        resultados, puede_crear = hecho.valor
        self.boton_nuevo_cliente.setVisible(puede_crear)
        self.estado.setText(AVISO_LIMITE if len(resultados) >= LIMITE_RESULTADOS else "")
        criterio = (texto, incluir_inactivos)
        self._mostrar(resultados, conservar_lugar=criterio == self._criterio)
        self._criterio = criterio

    def _mostrar_error(self, mensaje: str) -> None:
        self.estado.setText(f"No se pudo buscar: {mensaje}")

    def _mostrar(self, resultados: list[Resultado], *, conservar_lugar: bool) -> None:
        barra = self.resultados.verticalScrollBar()
        actual = self.resultados.currentItem()
        elegido = actual.data(0, _ROL) if actual is not None else None
        desplazamiento = barra.value()

        self.resultados.clear()
        self.resultados.addTopLevelItems([_item_cliente(r) for r in resultados])
        self.resultados.expandAll()
        if not conservar_lugar:
            self.resultados.scrollToTop()
            return
        iterador = QTreeWidgetItemIterator(self.resultados)
        while elegido is not None and (item := iterador.value()) is not None:
            if item.data(0, _ROL) == elegido:
                self.resultados.setCurrentItem(item)
                break
            iterador += 1
        self.resultados.doItemsLayout()  # para que la barra conozca su nuevo rango
        barra.setValue(desplazamiento)

    # --- Acciones ---

    def abrir_item(self, item: QTreeWidgetItem | None) -> None:
        # Un doble clic también llega como «activado»: abrir de nuevo solo activa la pestaña.
        if item is None:
            return
        tipo, registro_id = item.data(0, _ROL)
        if tipo == "cliente":
            self.sesion.abrir_cliente(registro_id)
        else:
            self.sesion.abrir_paciente(registro_id)

    def abrir_nuevo_cliente(self) -> int | None:
        dialogo = ClienteDialogo(self.sesion)
        return dialogo.cliente_id if dialogo.exec() == QDialog.DialogCode.Accepted else None

    def _nuevo_cliente(self) -> None:
        cliente_id = self.abrir_nuevo_cliente()
        if cliente_id is not None:
            self.sesion.abrir_cliente(cliente_id)


def _item_cliente(resultado: Resultado) -> QTreeWidgetItem:
    cliente = resultado.cliente
    texto = nombre_cliente(cliente)
    if cliente.telefono:
        texto += f" · {cliente.telefono}"
    if not cliente.activo:
        texto += " (dado de baja)"
    item = QTreeWidgetItem([texto])
    item.setData(0, _ROL, ("cliente", cliente.id))
    item.setToolTip(0, f"<span>{escape(texto)}</span>")  # la ayuda siempre admite HTML
    if not cliente.activo:
        item.setForeground(0, Qt.GlobalColor.gray)
    for paciente in resultado.pacientes:
        marcas = " (fallecido)" if paciente.fallecido else ""
        marcas += "" if paciente.activo else " (dado de baja)"
        hijo = QTreeWidgetItem([f"{paciente.nombre}{marcas}"])
        hijo.setData(0, _ROL, ("paciente", paciente.id))
        item.addChild(hijo)
    return item
