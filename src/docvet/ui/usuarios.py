"""Administración de usuarios: solo la ve el propietario."""

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import NoEncontrado
from docvet.models.usuario import Usuario
from docvet.services.usuarios import (
    asignar_permisos,
    crear_usuario,
    dar_de_baja,
    definir_veterinario,
    listar_usuarios,
    reactivar,
    resetear_clave,
)
from docvet.ui.formularios import AYUDA_USERNAME, etiqueta_mensaje, leer_nuevo_usuario
from docvet.ui.presentacion import ETIQUETAS_PERMISO
from docvet.ui.widgets.clave_nueva import MENSAJE_NO_COINCIDEN, CamposClaveNueva

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

_COLUMNAS = ("Usuario", "Nombre", "Activo", "Veterinario", "Matrícula", "Permisos")


def _si_no(valor: bool) -> str:
    return "Sí" if valor else "No"


def describir_permisos(usuario: Usuario) -> str:
    if usuario.es_propietario:
        return "Todos"
    asignados = {asignado.permiso for asignado in usuario.permisos}
    return ", ".join(ETIQUETAS_PERMISO[p] for p in Permiso if p in asignados)


def _leer_usuario(session: Session, actor: Usuario, usuario_id: int) -> Usuario:
    for usuario in listar_usuarios(session, actor):
        if usuario.id == usuario_id:
            return usuario
    raise NoEncontrado(f"No existe el usuario {usuario_id}.")


class UsuariosPestana(QWidget):
    def __init__(self, sesion: "SesionUsuario") -> None:
        super().__init__()
        self.sesion = sesion
        self._usuarios: list[Usuario] = []
        # La lista también se recarga sola: si falla, el error va acá y no a un modal.
        self.estado = etiqueta_mensaje()

        self.tabla = QTableWidget(0, len(_COLUMNAS))
        self.tabla.setHorizontalHeaderLabels(_COLUMNAS)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.horizontalHeader().setSectionResizeMode(
            len(_COLUMNAS) - 1, QHeaderView.ResizeMode.Stretch
        )
        self.tabla.itemSelectionChanged.connect(self._actualizar_botones)
        self.tabla.itemDoubleClicked.connect(lambda _: self._editar())

        self.boton_nuevo = QPushButton("Nuevo usuario")
        self.boton_editar = QPushButton("Permisos y veterinario…")
        self.boton_baja = QPushButton("Dar de baja")
        self.boton_reactivar = QPushButton("Reactivar")
        self.boton_resetear = QPushButton("Resetear contraseña…")
        self.boton_nuevo.clicked.connect(self._nuevo)
        self.boton_editar.clicked.connect(self._editar)
        self.boton_baja.clicked.connect(self._dar_de_baja)
        self.boton_reactivar.clicked.connect(self._reactivar)
        self.boton_resetear.clicked.connect(self._resetear)

        botones = QHBoxLayout()
        for boton in (
            self.boton_nuevo,
            self.boton_editar,
            self.boton_resetear,
            self.boton_baja,
            self.boton_reactivar,
        ):
            botones.addWidget(boton)
        botones.addStretch()

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.estado)
        disposicion.addLayout(botones)
        disposicion.addWidget(self.tabla)

        self.recargar()

    # --- Datos ---

    def recargar(self) -> None:
        seleccionado = self.usuario_seleccionado()
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: listar_usuarios(s, actor), mostrar=self._mostrar_estado
        )
        if hecho is None:
            return
        self.estado.clear()
        self._usuarios = hecho.valor
        self.tabla.setRowCount(len(self._usuarios))
        for fila, usuario in enumerate(self._usuarios):
            valores = (
                usuario.username,
                usuario.nombre,
                _si_no(usuario.activo),
                _si_no(usuario.es_veterinario),
                usuario.matricula or "",
                describir_permisos(usuario),
            )
            for columna, valor in enumerate(valores):
                item = QTableWidgetItem(valor)
                item.setData(Qt.ItemDataRole.UserRole, usuario.id)
                self.tabla.setItem(fila, columna, item)
        self.tabla.resizeColumnsToContents()
        if seleccionado is not None:
            self.seleccionar(seleccionado.id)
        self._actualizar_botones()

    def _mostrar_estado(self, mensaje: str) -> None:
        self.estado.setText(f"No se pudo actualizar: {mensaje}")

    def seleccionar(self, usuario_id: int) -> None:
        for fila, usuario in enumerate(self._usuarios):
            if usuario.id == usuario_id:
                self.tabla.selectRow(fila)
                return

    def usuario_seleccionado(self) -> Usuario | None:
        filas = self.tabla.selectionModel().selectedRows() if self.tabla.selectionModel() else []
        if not filas:
            return None
        return self._usuarios[filas[0].row()]

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.recargar()

    def _actualizar_botones(self) -> None:
        usuario = self.usuario_seleccionado()
        hay = usuario is not None
        self.boton_editar.setEnabled(hay)
        self.boton_resetear.setEnabled(hay)
        es_uno_mismo = hay and usuario.id == self.sesion.actor.id
        self.boton_baja.setEnabled(hay and usuario.activo and not es_uno_mismo)
        self.boton_reactivar.setEnabled(hay and not usuario.activo)

    # --- Acciones ---

    def abrir_nuevo(self) -> bool:
        return NuevoUsuarioDialogo(self.sesion).exec() == QDialog.DialogCode.Accepted

    def abrir_edicion(self, usuario_id: int) -> bool:
        dialogo = EditarUsuarioDialogo(self.sesion, usuario_id)
        return dialogo.exec() == QDialog.DialogCode.Accepted

    def abrir_reseteo(self, usuario_id: int) -> bool:
        dialogo = ResetearClaveDialogo(self.sesion, usuario_id)
        return dialogo.exec() == QDialog.DialogCode.Accepted

    def _nuevo(self) -> None:
        if self.abrir_nuevo():
            self.recargar()

    def _editar(self) -> None:
        usuario = self.usuario_seleccionado()
        if usuario is not None and self.abrir_edicion(usuario.id):
            self.recargar()

    def _resetear(self) -> None:
        usuario = self.usuario_seleccionado()
        if usuario is not None:
            self.abrir_reseteo(usuario.id)

    def _dar_de_baja(self) -> None:
        usuario = self.usuario_seleccionado()
        if usuario is None:
            return
        texto = f"¿Dar de baja a {usuario.nombre}? No va a poder entrar hasta que lo reactives."
        if not self.sesion.contexto.avisos.confirmar(self, texto):
            return
        actor = self.sesion.actor
        if self.sesion.intentar(lambda s: dar_de_baja(s, actor, usuario.id)) is not None:
            self.recargar()

    def _reactivar(self) -> None:
        usuario = self.usuario_seleccionado()
        if usuario is None:
            return
        actor = self.sesion.actor
        if self.sesion.intentar(lambda s: reactivar(s, actor, usuario.id)) is not None:
            self.recargar()


class NuevoUsuarioDialogo(QDialog):
    def __init__(self, sesion: "SesionUsuario") -> None:
        super().__init__(sesion)
        self.sesion = sesion
        self.usuario_creado: Usuario | None = None
        self.setWindowTitle("Nuevo usuario")

        aviso = QLabel("El usuario nuevo solo puede ver los datos hasta que le asignes permisos.")
        aviso.setWordWrap(True)
        self.campo_usuario = QLineEdit()
        ayuda = QLabel(AYUDA_USERNAME)
        ayuda.setStyleSheet("color: gray;")
        self.campo_nombre = QLineEdit()
        self.claves = CamposClaveNueva()
        self.mensaje = etiqueta_mensaje()
        self.boton_crear = QPushButton("Crear usuario")
        self.boton_crear.setDefault(True)
        self.boton_crear.clicked.connect(self._crear)

        formulario = QFormLayout()
        formulario.addRow("Usuario:", self.campo_usuario)
        formulario.addRow("", ayuda)
        formulario.addRow("Nombre:", self.campo_nombre)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(aviso)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.claves)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_crear)

    def _crear(self) -> None:
        datos = leer_nuevo_usuario(self.campo_usuario.text(), self.campo_nombre.text(), self.claves)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            return
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: crear_usuario(s, actor, datos), mostrar=self.mensaje.setText
        )
        if hecho is None:
            return
        self.usuario_creado = hecho.valor
        self.accept()


class EditarUsuarioDialogo(QDialog):
    """Permisos, veterinario y matrícula. Lee el usuario de la base al abrirse."""

    def __init__(self, sesion: "SesionUsuario", usuario_id: int) -> None:
        super().__init__(sesion)
        self.sesion = sesion
        self.usuario_id = usuario_id
        self.setWindowTitle("Permisos y veterinario")

        self.casillas: dict[Permiso, QCheckBox] = {
            permiso: QCheckBox(etiqueta) for permiso, etiqueta in ETIQUETAS_PERMISO.items()
        }
        self.aviso_propietario = QLabel("El propietario tiene todos los permisos.")
        self.casilla_veterinario = QCheckBox("Es veterinario (se puede elegir en las consultas)")
        self.campo_matricula = QLineEdit()
        self.mensaje = etiqueta_mensaje()
        self.boton_guardar = QPushButton("Guardar")
        self.boton_guardar.setDefault(True)
        self.boton_guardar.clicked.connect(self._guardar)

        grupo_permisos = QGroupBox("Permisos de edición")
        caja = QVBoxLayout(grupo_permisos)
        caja.addWidget(self.aviso_propietario)
        for casilla in self.casillas.values():
            caja.addWidget(casilla)

        formulario = QFormLayout()
        formulario.addRow(self.casilla_veterinario)
        formulario.addRow("Matrícula:", self.campo_matricula)

        self.titulo = QLabel()
        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.titulo)
        disposicion.addWidget(grupo_permisos)
        disposicion.addLayout(formulario)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_guardar)

        self._es_propietario = False
        self._cargar()

    def _cargar(self) -> None:
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: _leer_usuario(s, actor, self.usuario_id), mostrar=self.mensaje.setText
        )
        if hecho is None:
            self.boton_guardar.setEnabled(False)
            return
        usuario = hecho.valor
        self._es_propietario = bool(usuario.es_propietario)
        self.titulo.setText(f"<b>{usuario.nombre}</b> ({usuario.username})")
        asignados = {asignado.permiso for asignado in usuario.permisos}
        for permiso, casilla in self.casillas.items():
            casilla.setChecked(self._es_propietario or permiso in asignados)
            casilla.setEnabled(not self._es_propietario)
        self.aviso_propietario.setVisible(self._es_propietario)
        self.casilla_veterinario.setChecked(bool(usuario.es_veterinario))
        self.campo_matricula.setText(usuario.matricula or "")

    def _guardar(self) -> None:
        actor = self.sesion.actor
        permisos = [p for p, casilla in self.casillas.items() if casilla.isChecked()]
        es_veterinario = self.casilla_veterinario.isChecked()
        matricula = self.campo_matricula.text()
        es_propietario = self._es_propietario
        usuario_id = self.usuario_id

        def guardar(session: Session) -> None:
            if not es_propietario:
                asignar_permisos(session, actor, usuario_id, permisos)
            definir_veterinario(
                session, actor, usuario_id, es_veterinario=es_veterinario, matricula=matricula
            )

        if self.sesion.intentar(guardar, mostrar=self.mensaje.setText) is not None:
            self.accept()


class ResetearClaveDialogo(QDialog):
    def __init__(self, sesion: "SesionUsuario", usuario_id: int) -> None:
        super().__init__(sesion)
        self.sesion = sesion
        self.usuario_id = usuario_id
        self.setWindowTitle("Resetear contraseña")

        self.claves = CamposClaveNueva()
        self.mensaje = etiqueta_mensaje()
        self.boton_resetear = QPushButton("Resetear")
        self.boton_resetear.setDefault(True)
        self.boton_resetear.clicked.connect(self._resetear)

        disposicion = QVBoxLayout(self)
        disposicion.addWidget(self.claves)
        disposicion.addWidget(self.mensaje)
        disposicion.addWidget(self.boton_resetear)

    def _resetear(self) -> None:
        if not self.claves.coinciden():
            self.mensaje.setText(MENSAJE_NO_COINCIDEN)
            return
        actor = self.sesion.actor
        nueva = self.claves.clave()
        hecho = self.sesion.intentar(
            lambda s: resetear_clave(s, actor, self.usuario_id, nueva),
            mostrar=self.mensaje.setText,
        )
        if hecho is None:
            return
        self.sesion.contexto.avisos.informar(
            self, f"Contraseña reseteada. Pasale la nueva a {hecho.valor.nombre}."
        )
        self.accept()
