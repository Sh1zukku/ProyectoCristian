"""Configuración de los recordatorios por correo: solo la ve el propietario.

Los botones que hablan con Google trabajan en segundo plano y prueban lo que está
escrito, aunque no se haya guardado.
"""

from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

from pydantic import ValidationError
from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid
from sqlalchemy.orm import Session

from docvet.correo.cliente import (
    ClienteScript,
    DatosEnvio,
    ScriptRemoto,
    texto_del_script,
    version_incluida,
)
from docvet.errores import DatosInvalidos, ErrorDeCorreo
from docvet.models.recordatorios import ConfigRecordatorios
from docvet.services.config_recordatorios import (
    direccion_valida,
    guardar_config,
    obtener_config,
    regenerar_clave_secreta,
)
from docvet.services.esquemas import DatosRecordatorios, validar_correo
from docvet.services.sincronizacion import contar_pendientes, vaciar_cuenta
from docvet.ui.errores import mensaje_de_error
from docvet.ui.formularios import construir, etiqueta_mensaje, etiqueta_valor
from docvet.ui.respaldo import SeccionRespaldo
from docvet.ui.widgets.fecha import sin_rueda

if TYPE_CHECKING:
    from docvet.ui.sesion_usuario import SesionUsuario

_ETIQUETAS = {
    "activo": "Activos",
    "url": "Dirección del script",
    "nombre_veterinaria": "Nombre de la veterinaria",
    "telefono": "Teléfono",
    "hora_envio": "Hora de envío",
}
_NO_SE_PUDO_VACIAR = (
    "No se pudo vaciar la cuenta anterior: podrían salir avisos repetidos. Para evitarlo, "
    "entrá a esa cuenta y borrá el script. ¿Seguir igual?"
)
_CONFIRMAR_CLAVE = (
    "Con una clave nueva, el script instalado deja de reconocer a DocVet hasta que lo copies "
    "y lo publiques de nuevo. ¿Generar otra clave?"
)
_SCRIPT_VIEJO = "Hay una versión nueva del script: copialo y volvé a publicarlo."

# La guía completa está en docs/recordatorios.md.
_GUIA = """
<p>Se hace una sola vez, con un Gmail creado para la veterinaria. Conviene abrir una ventana
de incógnito y entrar solo con esa cuenta.</p>
<ol>
<li>Entrá a <b>sheets.new</b> y poné de nombre a la hoja «Recordatorios DocVet».</li>
<li>Abrí <b>Extensiones → Apps Script</b> y borrá lo que aparece.</li>
<li>Tocá acá <b>Copiar script</b>, pegalo allá y guardá con Ctrl+S.</li>
<li>Con <b>instalar</b> elegido en la barra de arriba, tocá <b>Ejecutar</b> y aceptá los
permisos. Si Google avisa que no verificó la aplicación, es normal, porque el script es tuyo:
<b>Configuración avanzada → Ir a … (no seguro)</b>.</li>
<li>Tocá <b>Implementar → Nueva implementación</b> y, en el engranaje, <b>Aplicación web</b>.
Ejecutar como: <b>Yo</b>. Quién tiene acceso: <b>Cualquier usuario</b>.</li>
<li>Copiá la dirección que termina en <b>/exec</b>, pegala acá, tocá <b>Probar conexión</b>
y guardá.</li>
</ol>
<p><b>Para actualizar el script</b> sin que cambie la dirección: pegá el nuevo, guardá y tocá
<b>Implementar → Administrar implementaciones</b>, el lápiz, Versión: <b>Nueva versión</b> e
<b>Implementar</b>.</p>
"""


class RecordatoriosPestana(QWidget):
    def __init__(
        self,
        sesion: "SesionUsuario",
        crear_script: Callable[[str, str], ScriptRemoto] = ClienteScript,
    ) -> None:
        super().__init__()
        self.sesion = sesion
        self._crear_script = crear_script
        self._esperando = False
        # Lo que había al abrir o al guardar; ``None`` hasta que se pudo leer.
        self._al_abrir: dict[str, object] | None = None

        self.casilla_activo = QCheckBox("Enviar recordatorios por correo a los clientes")
        self.campo_url = QLineEdit()
        self.campo_url.setPlaceholderText("https://script.google.com/macros/s/…/exec")
        self.campo_nombre = QLineEdit()
        self.campo_telefono = QLineEdit()
        self.campo_hora = QSpinBox()
        self.campo_hora.setRange(0, 19)
        self.campo_hora.setSuffix(" h")
        self.campo_hora.setToolTip("Salen durante la hora siguiente: a las 7, entre las 7 y las 8")
        sin_rueda(self.campo_hora)
        self.campo_prueba = QLineEdit()
        self.campo_prueba.setPlaceholderText("Tu correo")

        self.boton_copiar = QPushButton("Copiar script")
        self.boton_regenerar = QPushButton("Generar otra clave…")
        self.boton_probar = QPushButton("Probar conexión")
        self.boton_prueba = QPushButton("Enviarme un correo de prueba")
        self.boton_guardar = QPushButton("Guardar")
        self.boton_copiar.clicked.connect(self._copiar)
        self.boton_regenerar.clicked.connect(self._regenerar)
        self.boton_probar.clicked.connect(self._probar)
        self.boton_prueba.clicked.connect(self._enviar_prueba)
        self.boton_guardar.clicked.connect(self._guardar)

        self.situacion = etiqueta_valor()
        self.mensaje = etiqueta_mensaje()
        self.informe = QLabel()
        self.informe.setTextFormat(Qt.TextFormat.PlainText)
        self.informe.setWordWrap(True)
        self.seccion_respaldo = SeccionRespaldo(sesion)
        self._armar()

        for campo in (self.campo_url, self.campo_nombre, self.campo_telefono):
            campo.textChanged.connect(lambda _: self._cambio())
        self.casilla_activo.toggled.connect(lambda _: self._cambio())
        self.campo_hora.valueChanged.connect(lambda _: self._cambio())
        sesion.comunicado.connect(self.actualizar_situacion)
        self._cargar()

    def _armar(self) -> None:
        formulario = QFormLayout()
        formulario.addRow(self.casilla_activo)
        formulario.addRow(f"{_ETIQUETAS['nombre_veterinaria']}:", self.campo_nombre)
        formulario.addRow(f"{_ETIQUETAS['telefono']}:", self.campo_telefono)
        formulario.addRow(f"{_ETIQUETAS['hora_envio']}:", self.campo_hora)
        formulario.addRow(f"{_ETIQUETAS['url']}:", self.campo_url)

        del_script = _fila(self.boton_copiar, self.boton_probar, self.boton_regenerar)
        de_prueba = QHBoxLayout()
        de_prueba.addWidget(self.campo_prueba, 1)
        de_prueba.addWidget(self.boton_prueba)

        guia = QLabel(_GUIA)
        guia.setWordWrap(True)
        caja_guia = QGroupBox("Cómo instalarlo")
        QVBoxLayout(caja_guia).addWidget(guia)

        pagina = QWidget()
        contenido = QVBoxLayout(pagina)
        contenido.addLayout(formulario)
        contenido.addLayout(del_script)
        contenido.addLayout(de_prueba)
        contenido.addWidget(self.situacion)
        contenido.addWidget(caja_guia)
        contenido.addWidget(self.seccion_respaldo)
        contenido.addStretch()
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setFrameShape(QScrollArea.Shape.NoFrame)
        desplazable.setWidget(pagina)
        # Sin fondo propio: se ve el de la pestaña.
        desplazable.viewport().setAutoFillBackground(False)
        pagina.setAutoFillBackground(False)

        # Los mensajes y Guardar quedan siempre a la vista.
        pie = QHBoxLayout()
        textos = QVBoxLayout()
        textos.addWidget(self.mensaje)
        textos.addWidget(self.informe)
        pie.addLayout(textos, 1)
        pie.addWidget(self.boton_guardar)
        disposicion = QVBoxLayout(self)
        disposicion.addWidget(desplazable, 1)
        disposicion.addLayout(pie)

    # --- Datos ---

    def _cargar(self) -> None:
        config = self._leer_config()
        if config is not None:
            self.casilla_activo.setChecked(config.activo)
            self.campo_url.setText(config.url or "")
            self.campo_nombre.setText(config.nombre_veterinaria)
            self.campo_telefono.setText(config.telefono or "")
            self.campo_hora.setValue(config.hora_envio)
            self._al_abrir = self.valores()
            self.actualizar_situacion()
        self._actualizar_botones()

    def _leer_config(self) -> ConfigRecordatorios | None:
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: obtener_config(s, actor), mostrar=self.mensaje.setText
        )
        return None if hecho is None else hecho.valor

    def valores(self) -> dict[str, object]:
        return {
            "activo": self.casilla_activo.isChecked(),
            "url": self.campo_url.text(),
            "nombre_veterinaria": self.campo_nombre.text(),
            "telefono": self.campo_telefono.text(),
            "hora_envio": self.campo_hora.value(),
        }

    def tiene_cambios(self) -> bool:
        return self._al_abrir is not None and self.valores() != self._al_abrir

    def _cambio(self) -> None:
        self.sesion.titular(self, "Recordatorios")

    def actualizar_situacion(self) -> None:
        """Cómo viene la comunicación con Google. No toca lo que se está escribiendo."""
        actor = self.sesion.actor

        def leer(session: Session) -> tuple[ConfigRecordatorios, int]:
            return obtener_config(session, actor), contar_pendientes(session, date.today())

        # Se actualiza sola: un error no interrumpe, y queda lo que había.
        hecho = self.sesion.intentar(leer, mostrar=lambda _mensaje: None)
        if hecho is None:
            return
        config, pendientes = hecho.valor
        ultima = config.ultima_comunicacion
        cuando = f"{ultima.astimezone():%d/%m/%Y %H:%M}" if ultima is not None else "nunca"
        renglones = [f"Última comunicación: {cuando}", f"Avisos sin comunicar: {pendientes}"]
        if config.ultimo_error is not None:
            renglones.append(f"Último error: {config.ultimo_error}")
        if config.version_script is not None and config.version_script < version_incluida():
            renglones.append(_SCRIPT_VIEJO)
        self.situacion.setText("\n".join(renglones))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.actualizar_situacion()

    # --- Guardar ---

    def _guardar(self) -> None:
        self._limpiar()
        valores = self.valores()  # mientras se vacía la cuenta se puede seguir escribiendo
        datos = self._leer_formulario()
        config = self._leer_config() if datos is not None else None
        if datos is None or config is None:
            return
        deja_la_cuenta = datos.url != config.url or not datos.activo
        if not (config.activo and deja_la_cuenta):
            self._guardar_datos(datos, valores)
            return
        contexto = self.sesion.contexto

        def al_fallar(error: Exception) -> None:
            if not isinstance(error, ErrorDeCorreo):
                self.mensaje.setText(mensaje_de_error(error))
            elif contexto.avisos.confirmar(self, _NO_SE_PUDO_VACIAR):
                self._guardar_datos(datos, valores)
            else:
                contexto.sincronizar()  # por si se vació y se perdió la respuesta

        self._en_segundo_plano(
            lambda: vaciar_cuenta(contexto.fabrica, self._crear_script, date.today()),
            lambda _: self._guardar_datos(datos, valores),
            al_fallar,
        )

    def _guardar_datos(self, datos: DatosRecordatorios, valores: dict[str, object]) -> None:
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: guardar_config(s, actor, datos), mostrar=self.mensaje.setText
        )
        if hecho is None:
            return
        self._al_abrir = valores
        self._cambio()
        self.informe.setText("Se guardaron los cambios.")
        # Las fichas muestran el estado de los avisos, y lo pendiente sale enseguida.
        self.sesion.datos_modificados.emit()
        self.actualizar_situacion()

    def _leer_formulario(self) -> DatosRecordatorios | None:
        """Lo escrito, ya validado; si algo está mal, lo muestra."""
        datos = construir(DatosRecordatorios, self.valores(), _ETIQUETAS)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            return None
        try:
            direccion_valida(datos)
        except DatosInvalidos as error:
            self.mensaje.setText(str(error))
            return None
        return datos

    # --- Script y pruebas ---

    def _copiar(self) -> None:
        self._limpiar()
        config = self._leer_config()
        if config is not None:
            QApplication.clipboard().setText(texto_del_script(config.clave_secreta))
            self.informe.setText("Script copiado. Pegalo en Apps Script.")

    def _regenerar(self) -> None:
        self._limpiar()
        if not self.sesion.contexto.avisos.confirmar(self, _CONFIRMAR_CLAVE):
            return
        actor = self.sesion.actor
        hecho = self.sesion.intentar(
            lambda s: regenerar_clave_secreta(s, actor), mostrar=self.mensaje.setText
        )
        if hecho is not None:
            self.informe.setText("Clave nueva lista. Copiá el script y volvé a publicarlo.")

    def _probar(self) -> None:
        self._limpiar()
        preparado = self._preparar_prueba()
        if preparado is None:
            return
        script, envio = preparado
        self._en_segundo_plano(
            lambda: script.sincronizar(envio, [], [], []),
            lambda _: self.informe.setText("La conexión funciona."),
        )

    def _enviar_prueba(self) -> None:
        self._limpiar()
        try:
            correo = validar_correo(self.campo_prueba.text())
        except ValidationError as error:
            self.mensaje.setText(mensaje_de_error(error))
            return
        if correo is None:
            self.mensaje.setText("Indicá a qué correo enviar la prueba.")
            return
        preparado = self._preparar_prueba()
        if preparado is None:
            return
        script, envio = preparado
        self._en_segundo_plano(
            lambda: script.probar(envio, correo),
            lambda _: self.informe.setText(
                f"Se envió la prueba a {correo}. Puede tardar un minuto."
            ),
        )

    def _preparar_prueba(self) -> tuple[ScriptRemoto, DatosEnvio] | None:
        # Para probar hace falta la dirección, aunque todavía no estén activos.
        datos = construir(DatosRecordatorios, self.valores() | {"activo": True}, _ETIQUETAS)
        if isinstance(datos, str):
            self.mensaje.setText(datos)
            return None
        try:
            url = direccion_valida(datos)
        except DatosInvalidos as error:
            self.mensaje.setText(str(error))
            return None
        config = self._leer_config()
        if config is None or url is None:
            return None
        envio = DatosEnvio(datos.nombre_veterinaria, datos.telefono, datos.hora_envio)
        return self._crear_script(url, config.clave_secreta), envio

    # --- Espera ---

    def _en_segundo_plano[T](
        self,
        tarea: Callable[[], T],
        al_terminar: Callable[[T], None],
        al_fallar: Callable[[Exception], None] | None = None,
    ) -> None:
        """Con los botones deshabilitados. Si la pestaña ya se cerró, no hace nada más."""

        def terminar(seguir: Callable[[], None]) -> None:
            if isValid(self):
                self._esperando = False
                self.informe.clear()
                self._actualizar_botones()
                seguir()

        def mostrar(error: Exception) -> None:
            self.mensaje.setText(mensaje_de_error(error))

        self._esperando = True
        self.informe.setText("Comunicándose con Google…")
        self._actualizar_botones()
        self.sesion.contexto.ejecutor.ejecutar(
            tarea,
            lambda resultado: terminar(lambda: al_terminar(resultado)),
            lambda error: terminar(lambda: (al_fallar or mostrar)(error)),
        )

    def _actualizar_botones(self) -> None:
        listo = self._al_abrir is not None and not self._esperando
        for boton in (
            self.boton_copiar,
            self.boton_regenerar,
            self.boton_probar,
            self.boton_prueba,
            self.boton_guardar,
        ):
            boton.setEnabled(listo)

    def _limpiar(self) -> None:
        self.mensaje.clear()
        self.informe.clear()


def _fila(*botones: QPushButton) -> QHBoxLayout:
    fila = QHBoxLayout()
    for boton in botones:
        fila.addWidget(boton)
    fila.addStretch()
    return fila
