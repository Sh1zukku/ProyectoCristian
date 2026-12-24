"""Sesión de un usuario logueado: el contenido de su pestaña en la ventana principal.

Cada usuario que inicia sesión en esta PC tiene su propia pestaña, con su nombre
y su color en la barra superior para no confundirlas. Lo que se hace en una
sesión queda registrado a nombre de su usuario.
"""

from collections.abc import Callable
from datetime import date
from html import escape

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QLabel, QSplitter, QTabWidget, QVBoxLayout, QWidget
from sqlalchemy.orm import Session

from docvet.errores import PermisoDenegado
from docvet.models.usuario import Usuario
from docvet.services.actor import actor_vigente
from docvet.services.recordatorios import Origen, avisos_anteriores, cancelar_avisos
from docvet.ui.avisos_anteriores_dialogo import AvisosAnterioresDialogo
from docvet.ui.buscador import Buscador
from docvet.ui.consulta_pestana import ConsultaPestana
from docvet.ui.contexto import ContextoApp, Hecho
from docvet.ui.ficha_animal import FichaAnimal
from docvet.ui.ficha_cliente import FichaCliente
from docvet.ui.mi_cuenta import MiCuentaDialogo
from docvet.ui.presentacion import color_de_usuario, rol_de, sin_atajo
from docvet.ui.recordatorios import RecordatoriosPestana
from docvet.ui.usuarios import UsuariosPestana
from docvet.ui.whatsapp import RecordatoriosDelDiaPestana

_ANCHOS_INICIALES = [340, 860]  # buscador y fichas
MARCA_CAMBIOS = "● "
MENSAJE_BAJA = "Tu usuario fue dado de baja. Se cerró tu sesión."


class SesionUsuario(QWidget):
    # Cambió el usuario (por ejemplo, sus permisos): las pestañas refrescan sus botones.
    actor_actualizado = Signal()
    # Se guardó algo desde esta sesión: las fichas y el buscador se recargan.
    datos_modificados = Signal()
    # Google contestó algo nuevo: las secciones muestran el estado de los recordatorios.
    # No es un cambio de datos: no vuelve a comunicarse.
    recordatorios_actualizados = Signal()
    # Terminó una comunicación con Google, haya traído algo nuevo o no.
    comunicado = Signal()
    # Terminó un intento de copia de seguridad en Drive: la sección muestra cómo salió.
    respaldo_actualizado = Signal()
    # La sesión se cerró: la ventana principal saca su pestaña.
    terminada = Signal()

    def __init__(self, contexto: ContextoApp, actor: Usuario) -> None:
        super().__init__()
        self.contexto = contexto
        self.actor = actor
        self._cerrada = False
        # Mientras se construye no se verifica al usuario: todavía nadie escucha
        # ``terminada``. La ventana lo verifica apenas activa la pestaña.
        self._verificando = True
        self._claves: dict[str, QWidget] = {}

        self.barra = QLabel()
        self.pestanas = QTabWidget()
        self.pestanas.setTabsClosable(True)
        self.pestanas.setDocumentMode(True)
        self.pestanas.tabCloseRequested.connect(self.cerrar_pestana)

        self.buscador = Buscador(self)
        self.panel_izquierdo = self.buscador

        divisor = QSplitter()
        divisor.addWidget(self.panel_izquierdo)
        divisor.addWidget(self.pestanas)
        divisor.setStretchFactor(0, 0)
        divisor.setStretchFactor(1, 1)
        divisor.setSizes(_ANCHOS_INICIALES)

        disposicion = QVBoxLayout(self)
        disposicion.setContentsMargins(0, 0, 0, 0)
        disposicion.addWidget(self.barra)
        disposicion.addWidget(divisor, 1)

        self.datos_modificados.connect(lambda: self.contexto.sincronizar())
        self._mostrar_actor()
        self._verificando = False

    # --- Identidad y menú ---

    def _mostrar_actor(self) -> None:
        self.barra.setText(f"● {self.actor.nombre} · {rol_de(self.actor)}")
        self.barra.setStyleSheet(
            f"background-color: {color_de_usuario(self.actor.id)}; color: white; "
            "padding: 6px 10px; font-weight: bold; font-size: 14px;"
        )

    def abrir_usuarios(self) -> None:
        self.abrir_pestana("usuarios", "Usuarios", lambda: UsuariosPestana(self))

    def abrir_recordatorios(self) -> None:
        self.abrir_pestana("recordatorios", "Recordatorios", lambda: RecordatoriosPestana(self))

    def abrir_recordatorios_del_dia(self) -> RecordatoriosDelDiaPestana:
        pestana = self.abrir_pestana(
            "recordatorios_dia", "Recordatorios de hoy", lambda: RecordatoriosDelDiaPestana(self)
        )
        assert isinstance(pestana, RecordatoriosDelDiaPestana)
        return pestana

    def abrir_mi_cuenta(self) -> None:
        MiCuentaDialogo(self).exec()

    # --- Pestañas ---

    def abrir_pestana(self, clave: str, titulo: str, crear: Callable[[], QWidget]) -> QWidget:
        """Activa la pestaña ``clave`` si ya está abierta; si no, la crea."""
        widget = self._claves.get(clave)
        if widget is None or self.pestanas.indexOf(widget) < 0:
            widget = crear()
            self._claves[clave] = widget
            self.pestanas.addTab(widget, sin_atajo(titulo))
        self.pestanas.setCurrentWidget(widget)
        return widget

    def titular(self, widget: QWidget, titulo: str) -> None:
        """Cambia el título de una pestaña; no hace nada si no está abierta.

        Si tiene cambios sin guardar, el título va precedido por ●.
        """
        indice = self.pestanas.indexOf(widget)
        if indice >= 0:
            marca = MARCA_CAMBIOS if _tiene_cambios(widget) else ""
            self.pestanas.setTabText(indice, marca + sin_atajo(titulo))

    def _titulo(self, indice: int) -> str:
        """El título como se ve y sin la marca de cambios, para usarlo en los avisos."""
        return self.pestanas.tabText(indice).removeprefix(MARCA_CAMBIOS).replace("&&", "&")

    def abrir_cliente(self, cliente_id: int) -> FichaCliente:
        clave = f"cliente:{cliente_id}"
        ficha = self.abrir_pestana(clave, "Cliente", lambda: FichaCliente(self, cliente_id))
        assert isinstance(ficha, FichaCliente)
        self.titular(ficha, ficha.titulo())  # al crearse todavía no tenía pestaña
        return ficha

    def abrir_paciente(self, paciente_id: int) -> FichaAnimal:
        clave = f"paciente:{paciente_id}"
        ficha = self.abrir_pestana(clave, "Animal", lambda: FichaAnimal(self, paciente_id))
        assert isinstance(ficha, FichaAnimal)
        self.titular(ficha, ficha.titulo())
        return ficha

    def abrir_consulta(self, paciente_id: int, consulta_id: int | None = None) -> ConsultaPestana:
        """Sin ``consulta_id``, una nueva: hay un solo borrador por animal.

        Si ya estaba abierta y sin cambios, se vuelve a leer: pudo quedar vieja.
        """
        nueva = consulta_id is None
        clave = f"consulta-nueva:{paciente_id}" if nueva else f"consulta:{consulta_id}"
        abierta = self._claves.get(clave)
        pestana = self.abrir_pestana(
            clave, "Consulta", lambda: ConsultaPestana(self, paciente_id, consulta_id)
        )
        assert isinstance(pestana, ConsultaPestana)
        if pestana is abierta and not pestana.tiene_cambios():
            pestana.recargar()
        # El título lleva solo el nombre del animal. La ayuda siempre admite HTML.
        ayuda = f"<span>{escape(pestana.etiqueta_paciente.text())}</span>"
        self.pestanas.setTabToolTip(self.pestanas.indexOf(pestana), ayuda)
        self.titular(pestana, pestana.titulo())
        return pestana

    def cerrar_pestana(self, indice: int) -> bool:
        widget = self.pestanas.widget(indice)
        if widget is None:
            return False
        titulo = self._titulo(indice)
        if _tiene_cambios(widget) and not self.contexto.avisos.confirmar(
            self, f"«{titulo}» tiene cambios sin guardar. ¿Cerrarla igual?"
        ):
            return False
        self.pestanas.removeTab(indice)
        self._claves = {c: w for c, w in self._claves.items() if w is not widget}
        widget.deleteLater()
        return True

    def titulos_con_cambios(self) -> list[str]:
        return [
            self._titulo(i)
            for i in range(self.pestanas.count())
            if _tiene_cambios(self.pestanas.widget(i))
        ]

    # --- Acciones y usuario vigente ---

    def intentar[T](
        self,
        accion: Callable[[Session], T],
        *,
        mostrar: Callable[[str], None] | None = None,
        al_error: Callable[[Exception], None] | None = None,
    ) -> Hecho[T] | None:
        """Como ``ContextoApp.intentar``; si falta un permiso, revisa el usuario.

        ``al_error`` corre al final, con el error ya mostrado.
        """

        def revisar(error: Exception) -> None:
            if isinstance(error, PermisoDenegado):
                self.verificar_usuario()
            if al_error is not None:
                al_error(error)

        return self.contexto.intentar(self, accion, mostrar=mostrar, al_error=revisar)

    def confirmar_recarga(self, parent: QWidget, error: Exception) -> bool:
        """Otra persona guardó antes: ¿recargar, perdiendo lo propio, o seguir editando?"""
        return self.contexto.avisos.confirmar(
            parent,
            f"{error}\n\nSi recargás, se pierden los cambios que hiciste acá.",
            aceptar="Recargar",
            rechazar="Seguir editando",
        )

    def preguntar_avisos_anteriores(self, nuevo: Origen, parent: QWidget | None = None) -> None:
        """Después de un alta: ofrece cancelar los otros avisos del mismo tipo.

        El registro ya está guardado: cerrar el cuadro, o un error acá, no lo deshace.
        """
        actor = self.actor
        hecho = self.intentar(lambda s: avisos_anteriores(s, actor, nuevo, date.today()))
        if hecho is None or not hecho.valor:
            return
        dialogo = AvisosAnterioresDialogo(self, hecho.valor, parent)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            elegidos = dialogo.elegidos()
            self.intentar(lambda s: cancelar_avisos(s, actor, elegidos))
        dialogo.deleteLater()

    def verificar_usuario(self, *, silencioso: bool = False) -> bool:
        """Relee el usuario. Si lo dieron de baja, avisa y cierra la sesión.

        ``silencioso``: si no se puede leer (por ejemplo, la base está caída), no
        muestra el error; solo queda en el log. Lo usa la verificación al activarse
        la ventana: un modal la reactivaría al cerrarse y el error se repetiría.
        """
        if self._cerrada or self._verificando:
            return not self._cerrada
        self._verificando = True
        try:
            return self._verificar_usuario(silencioso)
        finally:
            self._verificando = False

    def _verificar_usuario(self, silencioso: bool) -> bool:
        def leer(session: Session) -> Usuario | None:
            try:
                return actor_vigente(session, self.actor)
            except PermisoDenegado:  # el usuario ya no existe
                return None

        mostrar = (lambda _mensaje: None) if silencioso else None
        hecho = self.contexto.intentar(self, leer, mostrar=mostrar)
        if hecho is None:  # no se pudo leer; el error ya se mostró o se registró
            return True
        vigente = hecho.valor
        if vigente is None or not vigente.activo:
            texto = MENSAJE_BAJA
            pendientes = self.titulos_con_cambios()
            if pendientes:
                texto += f" No se guardaron los cambios de: {', '.join(pendientes)}."
            self.contexto.avisos.informar(self, texto)
            self.cerrar_forzado()
            return False
        self.actor = vigente
        self._mostrar_actor()
        self.actor_actualizado.emit()
        return True

    # --- Cierre ---

    @property
    def cerrada(self) -> bool:
        return self._cerrada

    def cerrar(self) -> bool:
        """Cierra la sesión. Si hay cambios sin guardar, pregunta antes."""
        pendientes = self.titulos_con_cambios()
        if pendientes and not self.contexto.avisos.confirmar(
            self,
            f"Hay cambios sin guardar en: {', '.join(pendientes)}. "
            f"¿Cerrar la sesión de {self.actor.nombre} igual?",
        ):
            return False
        self.cerrar_forzado()
        return True

    def cerrar_forzado(self) -> None:
        """Cierra sin preguntar por los cambios sin guardar."""
        if not self._cerrada:
            self._cerrada = True
            self.terminada.emit()


def _tiene_cambios(widget: QWidget | None) -> bool:
    tiene_cambios = getattr(widget, "tiene_cambios", None)
    return bool(tiene_cambios()) if callable(tiene_cambios) else False
