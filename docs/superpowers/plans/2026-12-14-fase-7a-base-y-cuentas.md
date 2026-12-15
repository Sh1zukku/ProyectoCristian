# Fase 7a — Interfaz: base y cuentas — plan de implementación

> **Reemplazado en parte (2026-12-15):** este plan ya ejecutado abría una ventana por usuario. Ahora hay **una sola ventana con una pestaña por usuario**: `RegistroVentanas` ya no existe, y lo que acá es `VentanaPrincipal` por usuario pasó a ser `SesionUsuario`. Vale lo que dice el diseño de la fase 7.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** dejar andando la app de escritorio con todo lo de cuentas:
- `python -m docvet` arranca.
- Primer arranque con la clave de recuperación.
- Login con "Olvidé mi contraseña".
- Una ventana por usuario logueado, con su color y varias sesiones a la vez.
- Pestañas con aviso de cambios sin guardar, y cierre forzado si el usuario es dado de baja.
- "Mi cuenta" y la administración de usuarios.

**Architecture:**
- **Acceso a datos:** un `ContextoApp` reúne la configuración, la fábrica de sesiones y una capa de avisos inyectable. Toda acción pasa por `ContextoApp.transaccion()` (una sesión corta por acción) o por `intentar()`, que además traduce los errores a mensajes en castellano.
- **Ventanas:** un `RegistroVentanas` lleva las ventanas principales abiertas (una por usuario) y decide qué pasa cuando se cierra la última.
- **Tests sin bloqueos:** los diálogos modales del sistema (mensajes y clave de recuperación) se llaman siempre a través de `Avisos`, así los tests los reemplazan por un doble que registra las llamadas.

**Tech Stack:** Python 3.12, PySide6 6.12, pytest-qt 4.5, SQLAlchemy 2.0, pydantic v2, PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-14-fase-7-interfaz-design.md` (esta es la sub-fase 7a de "Entregas").

## Global Constraints

- **Capas:** la interfaz no arma consultas ORM. Llama a los servicios existentes (`services/autenticacion.py`, `services/cuenta.py`, `services/usuarios.py` y `services/actor.py`) y no los modifica.
- **Transacciones:** toda acción usa una sesión corta: abrir, llamar al servicio, `commit` o `rollback`, cerrar. Nunca queda una sesión abierta entre acciones.
- **Lectura de datos:** se lee dentro de la misma sesión todo lo que se va a mostrar. Los objetos sobreviven al cierre porque la fábrica usa `expire_on_commit=False`, y `Usuario.permisos` es `selectin`.
- **Textos:** todos los textos visibles van en castellano rioplatense (voseo). Nunca se muestran trazas ni mensajes de pydantic en inglés.
- **Errores inesperados:** muestran "Ocurrió un error inesperado. Si se repite, avisá al propietario." y se registran con `logging.getLogger("docvet").exception(...)`. La ventana no se cierra.
- **Modales:** ningún test abre un modal real. Los mensajes, las confirmaciones y la clave de recuperación pasan por `Avisos`.
- **Estilo:** la app usa `QApplication.setStyle("Fusion")`.
- **Paleta de usuarios:** son 8 colores fijos, con texto blanco legible encima. El color es `PALETA[usuario_id % 8]`.
- **Roles visibles:** "Propietario" si `es_propietario`; si no, "Veterinario" si `es_veterinario`; si no, "Usuario".
- **Tests:**
  - La base de test tiene que estar levantada (`docker compose up -d`).
  - Las pruebas de interfaz se corren con `uv run pytest tests/ui -v`, y la suite completa con `uv run pytest`.
  - `uv run ruff check` y `uv run ruff format --check` tienen que pasar en verde.

## Review Focus

1. **El mismo usuario entra dos veces** desde "Abrir otra sesión": se trae al frente su ventana existente y no se abre una segunda. El test está en la tarea 6.
2. **Se cierra la última ventana con la X o con "Cerrar sesión":** vuelve a aparecer el login. Con "Salir", en cambio, la app termina sin pedir login. El test está en la tarea 6.
3. **Contraseñas que no coinciden o campos vacíos** en cualquier formulario: se muestra un mensaje en castellano junto al formulario y no se llama al servicio. Los tests están en las tareas 4, 5, 7 y 8.
4. **Error inesperado en medio de una acción** (por ejemplo, se cae la base): se muestra el mensaje genérico, se registra el error, la sesión hace rollback y la ventana sigue viva. El test está en la tarea 2.
5. **La clave de recuperación no se puede cerrar** con Esc ni con la X sin marcar "La anoté en un lugar seguro". El test está en la tarea 3.

---

### Task 1: Traducción de errores a castellano

**Files:**
- Create: `src/docvet/ui/__init__.py` (vacío), `src/docvet/ui/errores.py`
- Test: `tests/ui/__init__.py` (vacío), `tests/ui/test_errores.py`
- Modify: `pyproject.toml` (`[tool.pytest.ini_options]` agrega `qt_api = "pyside6"`)

**Interfaces:**
- Produces:
  - `MENSAJE_INESPERADO: str`: el mensaje exacto de las restricciones globales.
  - `traducir_validacion(error: ValidationError, etiquetas: Mapping[str, str] | None = None) -> list[str]`: un mensaje por error. El campo es `etiquetas.get(loc[0], loc[0])`, y si `loc` está vacío (por ejemplo, con `validar_clave`), es `"La contraseña"`.
  - `mensaje_de_error(error: Exception, etiquetas: Mapping[str, str] | None = None) -> str`:
    - `DocVetError` → `str(error)`.
    - `ValidationError` → los mensajes de `traducir_validacion` unidos por `"\n"`.
    - Cualquier otro → `MENSAJE_INESPERADO`, y lo registra con `logger.exception`.

**Reglas de traducción** (por `error["type"]`):

| tipo | mensaje |
|---|---|
| `value_error` | el `msg` sin el prefijo `"Value error, "` (ya está en castellano) |
| `missing` | `"{campo}: es obligatorio."` |
| `string_too_short` con `min_length == 1` | `"{campo}: es obligatorio."` |
| `string_too_short` con `min_length > 1` | `"{campo}: tiene que tener al menos {min_length} caracteres."` |
| `string_too_long` | `"{campo}: tiene como máximo {max_length} caracteres."` |
| `string_pattern_mismatch` | `"{campo}: no tiene un formato válido."` |
| `greater_than*`, `less_than*` | `"{campo}: está fuera del rango permitido."` |
| `int_parsing`, `decimal_parsing`, `float_parsing` | `"{campo}: tiene que ser un número."` |
| `date_*` | `"{campo}: no es una fecha válida."` |
| cualquier otro | `"{campo}: el valor no es válido."` |

- [ ] **Step 1: Write the failing tests**

```python
def test_nuevo_usuario_vacio_traduce_cada_campo():
    with pytest.raises(ValidationError) as e:
        NuevoUsuario(username="ab", nombre="  ", clave="corta")
    msgs = traducir_validacion(
        e.value, {"username": "Usuario", "nombre": "Nombre", "clave": "Contraseña"}
    )
    assert "Usuario: no tiene un formato válido." in msgs
    assert "Nombre: es obligatorio." in msgs
    assert "Contraseña: tiene que tener al menos 8 caracteres." in msgs


def test_value_error_conserva_el_mensaje_propio_sin_prefijo():
    with pytest.raises(ValidationError) as e:
        DatosPaciente(
            nombre="Toby",
            especie="Perro",
            fecha_nacimiento=date(2020, 1, 1),
            edad_declarada_anios=3,
            edad_declarada_fecha=date(2024, 1, 1),
        )
    assert traducir_validacion(e.value) == [
        "Indicá la fecha de nacimiento o la edad declarada, no ambas."
    ]


def test_validar_clave_suelta_usa_la_contrasena_como_campo():
    with pytest.raises(ValidationError) as e:
        validar_clave("123")
    assert traducir_validacion(e.value) == ["La contraseña: tiene que tener al menos 8 caracteres."]


def test_sin_etiqueta_usa_el_nombre_del_campo():
    with pytest.raises(ValidationError) as e:
        NuevoUsuario.model_validate({"username": "valido", "clave": "12345678"})
    assert traducir_validacion(e.value) == ["nombre: es obligatorio."]


def test_mensaje_de_docvet_error_es_su_texto():
    assert mensaje_de_error(PermisoDenegado("No tenés permiso.")) == "No tenés permiso."


def test_error_inesperado_da_mensaje_generico_y_lo_registra(caplog):
    with caplog.at_level(logging.ERROR, logger="docvet"):
        try:
            raise RuntimeError("detalle interno")
        except RuntimeError as error:
            assert mensaje_de_error(error) == MENSAJE_INESPERADO
    assert "detalle interno" in caplog.text
```
- [ ] **Step 2: Run** `uv run pytest tests/ui/test_errores.py -v`. Expected: FAIL (`ModuleNotFoundError: docvet.ui.errores`).
- [ ] **Step 3: Implement** `src/docvet/ui/errores.py` con las firmas y la tabla de arriba. Agregar `qt_api = "pyside6"` a la configuración de pytest.
- [ ] **Step 4: Run** `uv run pytest tests/ui/test_errores.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7a: traducción de errores a castellano"`

---

### Task 2: Contexto de la app, transacción corta y avisos

**Files:**
- Create: `src/docvet/ui/contexto.py`, `src/docvet/ui/avisos.py`
- Test: `tests/ui/conftest.py`, `tests/ui/soporte.py`, `tests/ui/test_contexto.py`

**Interfaces:**
- Consumes: `mensaje_de_error` (tarea 1).
- Produces:
  - `class Avisos(Protocol)` en `ui/avisos.py`:
    - `error(parent: QWidget | None, texto: str) -> None`
    - `informar(parent: QWidget | None, texto: str) -> None`
    - `confirmar(parent: QWidget | None, texto: str) -> bool`
    - `mostrar_clave_recuperacion(parent: QWidget | None, clave: str) -> None`
  - `class AvisosQt`: la implementación real. Usa `QMessageBox.critical`/`information`/`question` con el título "DocVet". `mostrar_clave_recuperacion` ejecuta `ClaveRecuperacionDialogo(clave, parent).exec()`, con un import local porque el diálogo llega en la tarea 3.
  - `@dataclass(frozen=True) class Hecho[T]: valor: T` en `ui/contexto.py`.
  - `@dataclass class ContextoApp` en `ui/contexto.py`, con los campos `settings: Settings`, `fabrica: Callable[[], Session]` y `avisos: Avisos`:
    - `transaccion() -> ContextManager[Session]`: abre `fabrica()`, hace `commit` al salir bien, `rollback` y vuelve a lanzar si hay excepción, y siempre `close`.
    - `intentar(parent, accion: Callable[[Session], T], *, mostrar: Callable[[str], None] | None = None, al_error: Callable[[Exception], None] | None = None) -> Hecho[T] | None`:
      - Ejecuta `accion` dentro de `transaccion()`. Si sale bien, devuelve `Hecho(valor)`.
      - Ante cualquier `Exception`, arma el mensaje con `mensaje_de_error`. Lo muestra con `mostrar` si se pasó, o si no con `avisos.error(parent, msg)`. Después llama a `al_error(error)` si se pasó, y devuelve `None`.
  - **Soporte de tests:**
    - `tests/ui/soporte.py`: `class AvisosFalsos`, con las listas `errores`, `informes`, `confirmaciones` (textos) y `claves` (las claves mostradas), y `respuesta_confirmar: bool = True`.
    - **Fixtures** en `tests/ui/conftest.py`:
      - `contexto(engine) -> ContextoApp`: abre una conexión y una transacción externa. Su fábrica es `lambda: Session(bind=conexion, join_transaction_mode="create_savepoint", expire_on_commit=False)`, y usa `Settings(database_url="postgresql://test/x_test")` y `AvisosFalsos()`. Al final hace rollback de la transacción externa.
      - `avisos(contexto) -> AvisosFalsos`.
      - `primer_arranque_ui(contexto) -> PropietarioCreado`: lo crea con `crear_propietario_inicial` en una transacción, con username `"dueno"`, nombre `"Dra. Vet"` y clave `"clave-dueno"`.
      - `propietario(primer_arranque_ui) -> Usuario`: el propietario de ese `PropietarioCreado`.
      - `empleado(contexto, propietario) -> Usuario`: lo crea con `crear_usuario`, con username `"empleado"`, nombre `"Juan Gómez"` y clave `"clave-empleado"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_transaccion_confirma_lo_hecho(contexto, propietario):
    with contexto.transaccion() as s:
        crear_usuario(
            s, propietario, NuevoUsuario(username="ana", nombre="Ana", clave="clave-ana1")
        )
    with contexto.transaccion() as s:
        assert autenticar(s, "ana", "clave-ana1").nombre == "Ana"


def test_transaccion_revierte_si_falla(contexto, propietario):
    with pytest.raises(RuntimeError), contexto.transaccion() as s:
        crear_usuario(
            s, propietario, NuevoUsuario(username="ana", nombre="Ana", clave="clave-ana1")
        )
        raise RuntimeError
    with contexto.transaccion() as s, pytest.raises(CredencialesInvalidas):
        autenticar(s, "ana", "clave-ana1")


def test_intentar_devuelve_hecho(contexto):
    assert contexto.intentar(None, lambda s: 42) == Hecho(42)


def test_intentar_muestra_error_de_negocio(contexto, avisos):
    def falla(s):
        raise OperacionNoPermitida("No podés darte de baja a vos mismo.")

    assert contexto.intentar(None, falla) is None
    assert avisos.errores == ["No podés darte de baja a vos mismo."]


def test_intentar_con_mostrar_no_usa_avisos(contexto, avisos):
    vistos = []

    def falla(s):
        raise DatosInvalidos("Motivo vacío.")

    contexto.intentar(None, falla, mostrar=vistos.append)
    assert vistos == ["Motivo vacío."] and avisos.errores == []


def test_intentar_error_inesperado_mensaje_generico_y_al_error(contexto, avisos):
    recibidos = []

    def falla(s):
        raise RuntimeError("se cayó la base")

    assert contexto.intentar(None, falla, al_error=recibidos.append) is None
    assert avisos.errores == [MENSAJE_INESPERADO]
    assert isinstance(recibidos[0], RuntimeError)
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_contexto.py -v`. Expected: FAIL (import).
- [ ] **Step 3: Implement** `ui/avisos.py` y `ui/contexto.py`, más el soporte de tests.
- [ ] **Step 4: Run** `uv run pytest tests/ui -v`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7a: contexto de la app, transacción corta y avisos"`

---

### Task 3: Piezas compartidas: colores, roles, etiquetas de permisos y diálogo de clave de recuperación

**Files:**
- Create: `src/docvet/ui/presentacion.py`, `src/docvet/ui/widgets/__init__.py` (vacío), `src/docvet/ui/widgets/clave_recuperacion.py`, `src/docvet/ui/widgets/clave_nueva.py`
- Test: `tests/ui/test_presentacion.py`, `tests/ui/test_widgets_clave.py`

**Interfaces:**
- Produces:
  - **En `ui/presentacion.py`:**
    - `PALETA: tuple[str, ...]`: 8 colores hex oscuros, para que el texto blanco se lea.
    - `color_de_usuario(usuario_id: int) -> str`.
    - `rol_de(usuario: Usuario) -> str`.
    - `ETIQUETAS_PERMISO: dict[Permiso, str]`:
      - `CLIENTES_EDITAR`: "Editar clientes"
      - `PACIENTES_EDITAR`: "Editar animales"
      - `SANIDAD_EDITAR`: "Cargar y editar sanidad"
      - `CLINICA_EDITAR`: "Cargar y editar consultas"
      - `ESTUDIOS_EDITAR`: "Cargar y editar estudios"
      - `REGISTROS_ANULAR`: "Anular registros"
  - **`ClaveRecuperacionDialogo(clave: str, parent: QWidget | None = None)`** (QDialog):
    - Atributos: `etiqueta_clave` (QLabel, monoespaciada y grande), `boton_copiar`, `casilla_anotada` (QCheckBox "La anoté en un lugar seguro") y `boton_continuar`.
    - `boton_continuar` está deshabilitado hasta marcar la casilla.
    - `reject()` no hace nada mientras la casilla está desmarcada (cubre Esc y la X).
    - El texto explica que la clave sirve una sola vez para recuperar el acceso del propietario, y que no se vuelve a mostrar.
  - **`CamposClaveNueva(QWidget)`**:
    - Atributos: `campo_clave` y `campo_repetir` (QLineEdit en modo `Password`).
    - Métodos: `clave() -> str`, `coinciden() -> bool` y `limpiar() -> None`.
    - `MENSAJE_NO_COINCIDEN = "Las contraseñas no coinciden."`

- [ ] **Step 1: Write the failing tests**

```python
def test_color_de_usuario_es_estable_y_cicla():
    assert len(PALETA) == 8
    assert color_de_usuario(3) == color_de_usuario(11) == PALETA[3]


@pytest.mark.parametrize(
    "prop,vet,esperado",
    [(True, True, "Propietario"), (False, True, "Veterinario"), (False, False, "Usuario")],
)
def test_rol_de(prop, vet, esperado):
    assert rol_de(Usuario(es_propietario=prop, es_veterinario=vet)) == esperado


def test_hay_etiqueta_para_cada_permiso():
    assert set(ETIQUETAS_PERMISO) == set(Permiso)


def test_clave_recuperacion_continuar_requiere_casilla(qtbot):
    d = ClaveRecuperacionDialogo("ABCD-EFGH-JKLM-NPQR-STUV")
    qtbot.addWidget(d)
    assert d.etiqueta_clave.text() == "ABCD-EFGH-JKLM-NPQR-STUV"
    assert not d.boton_continuar.isEnabled()
    d.casilla_anotada.setChecked(True)
    assert d.boton_continuar.isEnabled()


def test_clave_recuperacion_no_se_cierra_sin_casilla(qtbot):
    d = ClaveRecuperacionDialogo("ABCD-EFGH-JKLM-NPQR-STUV")
    qtbot.addWidget(d)
    d.show()
    d.reject()
    assert d.isVisible()
    d.casilla_anotada.setChecked(True)
    d.reject()
    assert not d.isVisible()


def test_clave_recuperacion_copiar(qtbot):
    d = ClaveRecuperacionDialogo("ABCD-EFGH-JKLM-NPQR-STUV")
    qtbot.addWidget(d)
    d.boton_copiar.click()
    assert QGuiApplication.clipboard().text() == "ABCD-EFGH-JKLM-NPQR-STUV"


def test_campos_clave_nueva(qtbot):
    c = CamposClaveNueva()
    qtbot.addWidget(c)
    c.campo_clave.setText("clave-1234")
    c.campo_repetir.setText("clave-1235")
    assert not c.coinciden()
    c.campo_repetir.setText("clave-1234")
    assert c.coinciden() and c.clave() == "clave-1234"
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_presentacion.py tests/ui/test_widgets_clave.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** los tres módulos.
- [ ] **Step 4: Run** de nuevo. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7a: colores, roles, etiquetas y diálogo de clave de recuperación"`

---

### Task 4: Asistente de primer arranque

**Files:**
- Create: `src/docvet/ui/primer_arranque.py`
- Test: `tests/ui/test_primer_arranque.py`

**Interfaces:**
- Consumes: `ContextoApp.intentar`, `traducir_validacion` y `CamposClaveNueva` (tareas 1 a 3), y `crear_propietario_inicial`.
- Produces: **`PrimerArranqueDialogo(contexto: ContextoApp, parent=None)`** (QDialog).
  - **Atributos:**
    - `campo_usuario`, `campo_nombre`, `claves: CamposClaveNueva`, `boton_crear`.
    - `mensaje` (QLabel con el error en línea, en rojo).
    - `usuario: Usuario | None`, que se completa al terminar bien.
  - **Etiquetas de validación:** `{"username": "Usuario", "nombre": "Nombre", "clave": "Contraseña"}`.
  - **Al crear:**
    1. Si las contraseñas no coinciden → `mensaje` = `MENSAJE_NO_COINCIDEN` y no se llama al servicio.
    2. Si `NuevoUsuario` no valida → `mensaje` = los mensajes traducidos unidos por `"\n"`.
    3. Si no, `intentar(... crear_propietario_inicial ..., mostrar=self.mensaje.setText)`.
    4. Si sale bien → `avisos.mostrar_clave_recuperacion(self, clave)`, guarda `usuario` y llama a `accept()`.
    5. Si el error es `PrimerArranqueYaRealizado` → `avisos.informar(self, "Ya se creó el propietario desde otra PC. Iniciá sesión.")` y `reject()`.
  - Un texto de ayuda bajo el usuario: "Minúsculas, números, punto, guion o guion bajo (3 a 50)."

- [ ] **Step 1: Write the failing tests**

```python
def _llenar(d, usuario="dueno", nombre="Dra. Vet", clave="clave-dueno", repetir=None):
    d.campo_usuario.setText(usuario)
    d.campo_nombre.setText(nombre)
    d.claves.campo_clave.setText(clave)
    d.claves.campo_repetir.setText(repetir or clave)


def test_crea_propietario_y_muestra_clave(qtbot, contexto, avisos):
    d = PrimerArranqueDialogo(contexto)
    qtbot.addWidget(d)
    _llenar(d)
    d.boton_crear.click()
    assert d.result() == QDialog.Accepted and d.usuario.es_propietario
    assert re.fullmatch(r"[A-Z0-9]{4}(-[A-Z0-9]{4}){4}", avisos.claves[0])
    with contexto.transaccion() as s:
        assert hay_usuarios(s)


def test_claves_distintas_no_llama_al_servicio(qtbot, contexto):
    d = PrimerArranqueDialogo(contexto)
    qtbot.addWidget(d)
    _llenar(d, repetir="otra-clave")
    d.boton_crear.click()
    assert d.mensaje.text() == MENSAJE_NO_COINCIDEN
    with contexto.transaccion() as s:
        assert not hay_usuarios(s)


def test_datos_invalidos_muestra_mensajes_en_castellano(qtbot, contexto):
    d = PrimerArranqueDialogo(contexto)
    qtbot.addWidget(d)
    _llenar(d, usuario="A B", nombre="", clave="corta")
    d.boton_crear.click()
    assert "Usuario: no tiene un formato válido." in d.mensaje.text()
    assert "Nombre: es obligatorio." in d.mensaje.text()


def test_ya_realizado_desde_otra_pc(qtbot, contexto, avisos, propietario):
    d = PrimerArranqueDialogo(contexto)
    qtbot.addWidget(d)
    _llenar(d, usuario="otro")
    d.boton_crear.click()
    assert d.result() == QDialog.Rejected
    assert avisos.informes == ["Ya se creó el propietario desde otra PC. Iniciá sesión."]
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_primer_arranque.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `ui/primer_arranque.py`. Para distinguir `PrimerArranqueYaRealizado`, usar `al_error` de `intentar`.
- [ ] **Step 4: Run** de nuevo. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7a: asistente de primer arranque"`

---

### Task 5: Login y "Olvidé mi contraseña"

**Files:**
- Create: `src/docvet/ui/login.py`
- Test: `tests/ui/test_login.py`

**Interfaces:**
- Consumes: `autenticar`, `recuperar_acceso_propietario`, `CamposClaveNueva` y `Avisos.mostrar_clave_recuperacion`.
- Produces:
  - **`LoginDialogo(contexto: ContextoApp, parent=None)`** (QDialog):
    - Atributos: `campo_usuario`, `campo_clave` (Password), `boton_entrar`, `boton_olvide` (botón plano "Olvidé mi contraseña"), `mensaje` y `usuario: Usuario | None`.
    - **Entrar** usa `intentar(... autenticar ..., mostrar=self.mensaje.setText)`. Si sale bien, completa `usuario` y llama a `accept()`. Si falla, el mensaje es el del servicio ("Usuario o contraseña incorrectos.") y se vacía `campo_clave`.
    - **`boton_olvide`** llama a `self.abrir_recuperacion()`, que ejecuta `RecuperarAccesoDialogo(self.contexto, self).exec()`. Es un método aparte para poder reemplazarlo en los tests.
  - **`RecuperarAccesoDialogo(contexto, parent=None)`** (QDialog):
    - Atributos: `campo_recuperacion`, `claves: CamposClaveNueva`, `boton_aceptar` y `mensaje`.
    - Texto fijo: "Solo para el propietario. Si sos otro usuario, pedile al propietario que te resetee la contraseña."
    - Si las contraseñas no coinciden → `MENSAJE_NO_COINCIDEN`.
    - Si no, `intentar(recuperar_acceso_propietario, mostrar=mensaje.setText)`. Si sale bien → `avisos.mostrar_clave_recuperacion(self, nueva)`, después `avisos.informar(self, "Listo: ya podés entrar con tu contraseña nueva.")` y `accept()`.

- [ ] **Step 1: Write the failing tests**

```python
def test_login_correcto(qtbot, contexto, propietario):
    d = LoginDialogo(contexto)
    qtbot.addWidget(d)
    d.campo_usuario.setText("DUENO ")
    d.campo_clave.setText("clave-dueno")
    d.boton_entrar.click()
    assert d.result() == QDialog.Accepted and d.usuario.id == propietario.id


def test_login_incorrecto(qtbot, contexto, propietario):
    d = LoginDialogo(contexto)
    qtbot.addWidget(d)
    d.campo_usuario.setText("dueno")
    d.campo_clave.setText("mala")
    d.boton_entrar.click()
    assert d.usuario is None and d.mensaje.text() == "Usuario o contraseña incorrectos."
    assert d.campo_clave.text() == ""


def test_olvide_abre_recuperacion(qtbot, contexto, monkeypatch):
    d = LoginDialogo(contexto)
    qtbot.addWidget(d)
    llamado = []
    monkeypatch.setattr(d, "abrir_recuperacion", lambda: llamado.append(True))
    d.boton_olvide.click()
    assert llamado == [True]


def test_recuperar_acceso(qtbot, contexto, avisos, primer_arranque_ui):
    d = RecuperarAccesoDialogo(contexto)
    qtbot.addWidget(d)
    d.campo_recuperacion.setText(primer_arranque_ui.clave_recuperacion.lower())
    d.claves.campo_clave.setText("nueva-clave-1")
    d.claves.campo_repetir.setText("nueva-clave-1")
    d.boton_aceptar.click()
    assert d.result() == QDialog.Accepted
    assert avisos.claves and avisos.claves[0] != primer_arranque_ui.clave_recuperacion
    with contexto.transaccion() as s:
        autenticar(s, "dueno", "nueva-clave-1")


def test_recuperar_con_clave_invalida(qtbot, contexto, propietario):
    d = RecuperarAccesoDialogo(contexto)
    qtbot.addWidget(d)
    d.campo_recuperacion.setText("AAAA-AAAA-AAAA-AAAA-AAAA")
    d.claves.campo_clave.setText("nueva-clave-1")
    d.claves.campo_repetir.setText("nueva-clave-1")
    d.boton_aceptar.click()
    assert d.mensaje.text() == "La clave de recuperación no es válida."
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_login.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `ui/login.py`.
- [ ] **Step 4: Run** `uv run pytest tests/ui -v`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7a: login y recuperación de acceso"`

---

### Task 6: Ventana principal y registro de sesiones

**Files:**
- Create: `src/docvet/ui/ventana_principal.py`, `src/docvet/ui/sesiones.py`
- Test: `tests/ui/test_ventana_principal.py`, `tests/ui/test_sesiones.py`

**Interfaces:**
- Consumes: `ContextoApp`, `Avisos`, `color_de_usuario`, `rol_de` y `actor_vigente`.
- Produces:
  - **`RegistroVentanas(contexto, *, pedir_login: Callable[[QWidget | None], Usuario | None], al_quedar_vacio: Callable[[], None])`**:
    - `abrir(usuario: Usuario) -> VentanaPrincipal`: si ya hay una ventana para `usuario.id`, la trae al frente (`show`, `raise_` y `activateWindow`) y la devuelve. Si no, crea una, la muestra y la registra.
    - `abrir_otra_sesion(parent: QWidget | None) -> None`: llama a `pedir_login(parent)` y, si devuelve un usuario, a `abrir(usuario)`.
    - `quitar(ventana) -> None`: lo llama la ventana al cerrarse. Si no quedan ventanas y no se está saliendo, programa `al_quedar_vacio` con `QTimer.singleShot(0, ...)`, para no abrir el login dentro del `closeEvent`.
    - `salir() -> bool`: marca que se está saliendo y cierra todas las ventanas. Si alguna cancela, desmarca la salida y devuelve `False`. Si se cerraron todas, llama a `QApplication.quit()` y devuelve `True`.
    - `ventanas() -> list[VentanaPrincipal]`.
  - **Protocolo de pestañas:** una pestaña puede definir `tiene_cambios() -> bool`. Si no lo define, se toma como `False`.
  - **`VentanaPrincipal(contexto, registro: RegistroVentanas, actor: Usuario)`** (QMainWindow):
    - **Atributos:**
      - `actor: Usuario`.
      - `barra` (QLabel arriba): texto `"● {nombre} · {rol}"`, con fondo `color_de_usuario(actor.id)` y texto blanco.
      - `panel_izquierdo` (QWidget vacío, que llena la 7b).
      - `pestanas` (QTabWidget con `tabsClosable`).
      - Acciones: `accion_otra_sesion`, `accion_cerrar_sesion`, `accion_salir` (menú "Sesión"), `accion_usuarios` (visible solo si `actor.es_propietario`) y `accion_mi_cuenta`.
    - El título de la ventana es `"DocVet — {nombre}"`.
    - **`abrir_pestana(clave: str, titulo: str, crear: Callable[[], QWidget]) -> QWidget`:** si ya existe una pestaña con esa `clave`, la activa y no llama a `crear`. Si no, la crea, la agrega y la activa.
    - **`cerrar_pestana(indice: int) -> bool`:** si `tiene_cambios()` → `avisos.confirmar(self, f"«{titulo}» tiene cambios sin guardar. ¿Cerrarla igual?")`. Está conectado a `tabCloseRequested`.
    - **`intentar(accion, *, mostrar=None) -> Hecho | None`:** delega en `contexto.intentar`, con un `al_error` que ante `PermisoDenegado` llama a `verificar_usuario()`.
    - **`verificar_usuario() -> bool`:** lee `actor_vigente` dentro de una transacción.
      - Si el usuario no existe o está inactivo → `avisos.informar(self, texto)` y `cerrar_forzado()`. El texto es `"Tu usuario fue dado de baja. Se cerró tu sesión."`, al que se suma `" No se guardaron los cambios de: {títulos separados por coma}."` si había pestañas con cambios. Devuelve `False`.
      - Si no, actualiza `actor`, la barra y la visibilidad de `accion_usuarios`, emite `actor_actualizado` y devuelve `True`.
    - **Señal `actor_actualizado = Signal()`**, para que las pestañas de la 7b y la 7c refresquen sus botones.
    - **`verificar_usuario()`** también se llama cuando la ventana se activa (`changeEvent` con `ActivationChange` e `isActiveWindow()`).
    - **`closeEvent`:**
      - Salvo en el cierre forzado, si hay pestañas con cambios hace una sola confirmación: `"Hay cambios sin guardar en: {títulos}. ¿Cerrar la sesión igual?"`. Si la respuesta es no, llama a `event.ignore()`.
      - Al cerrarse, llama a `registro.quitar(self)`.
    - **Acciones del menú:**
      - "Abrir otra sesión…" → `registro.abrir_otra_sesion(self)`.
      - "Cerrar sesión" → `close()`.
      - "Salir" → `registro.salir()`.
      - "Mi cuenta" y "Usuarios" se conectan en las tareas 7 y 8.

- [ ] **Step 1: Write the failing tests**
  - `PestanaFalsa(QWidget)` va en `tests/ui/soporte.py`: recibe `cambios: bool` y define `tiene_cambios()`.
  - El fixture `registro` va en `tests/ui/conftest.py`, porque lo usan también las tareas 7 y 8.

```python
@pytest.fixture
def registro(contexto):
    logins = []
    vacio = []
    r = RegistroVentanas(
        contexto,
        pedir_login=lambda p: logins.pop(0) if logins else None,
        al_quedar_vacio=lambda: vacio.append(True),
    )
    r.logins, r.vacio = logins, vacio  # para manipular desde los tests
    yield r
    for v in r.ventanas():
        v.cerrar_forzado()


def test_ventana_muestra_identidad(qtbot, registro, propietario):
    v = registro.abrir(propietario)
    assert v.windowTitle() == "DocVet — Dra. Vet"
    assert v.barra.text() == "● Dra. Vet · Propietario"
    assert color_de_usuario(propietario.id) in v.barra.styleSheet()
    assert v.accion_usuarios.isVisible()


def test_empleado_no_ve_usuarios(qtbot, registro, empleado):
    assert not registro.abrir(empleado).accion_usuarios.isVisible()


def test_dos_usuarios_dos_ventanas_mismo_usuario_reusa(qtbot, registro, propietario, empleado):
    v1 = registro.abrir(propietario)
    registro.logins.append(empleado)
    registro.abrir_otra_sesion(v1)
    registro.logins.append(propietario)
    registro.abrir_otra_sesion(v1)
    assert len(registro.ventanas()) == 2


def test_cerrar_ultima_ventana_vuelve_al_login(qtbot, registro, propietario):
    registro.abrir(propietario).close()
    qtbot.waitUntil(lambda: registro.vacio == [True])


def test_salir_no_vuelve_al_login(qtbot, registro, propietario, monkeypatch):
    monkeypatch.setattr(QApplication, "quit", lambda: None)
    registro.abrir(propietario)
    assert registro.salir() is True
    qtbot.wait(10)
    assert registro.vacio == [] and registro.ventanas() == []


def test_abrir_pestana_no_duplica(qtbot, registro, propietario):
    v = registro.abrir(propietario)
    creadas = []
    crear = lambda: creadas.append(1) or QWidget()
    v.abrir_pestana("x", "X", crear)
    v.abrir_pestana("x", "X", crear)
    assert v.pestanas.count() == 1 and creadas == [1]


def test_cerrar_pestana_con_cambios_pregunta(qtbot, registro, propietario, avisos):
    v = registro.abrir(propietario)
    v.abrir_pestana("x", "Toby · Consulta nueva", lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    assert v.cerrar_pestana(0) is False and v.pestanas.count() == 1
    assert avisos.confirmaciones == [
        "«Toby · Consulta nueva» tiene cambios sin guardar. ¿Cerrarla igual?"
    ]


def test_cerrar_sesion_con_cambios_cancelada(qtbot, registro, propietario, avisos):
    v = registro.abrir(propietario)
    v.abrir_pestana("x", "Toby · Consulta nueva", lambda: PestanaFalsa(cambios=True))
    avisos.respuesta_confirmar = False
    v.close()
    assert v.isVisible() and registro.ventanas() == [v]


def test_usuario_dado_de_baja_cierra_su_ventana(
    qtbot, contexto, registro, propietario, empleado, avisos
):
    v = registro.abrir(empleado)
    v.abrir_pestana("x", "Toby · Consulta nueva", lambda: PestanaFalsa(cambios=True))
    with contexto.transaccion() as s:
        dar_de_baja(s, propietario, empleado.id)
    assert v.verificar_usuario() is False
    assert avisos.informes == [
        "Tu usuario fue dado de baja. Se cerró tu sesión. "
        "No se guardaron los cambios de: Toby · Consulta nueva."
    ]
    assert registro.ventanas() == []


def test_permiso_denegado_refresca_el_actor(qtbot, contexto, registro, propietario, empleado):
    v = registro.abrir(empleado)
    senales = []
    v.actor_actualizado.connect(lambda: senales.append(1))
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])

    def falla(s):
        raise PermisoDenegado("x")

    v.intentar(falla)
    assert senales == [1] and tiene_permiso(v.actor, Permiso.CLIENTES_EDITAR)
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_ventana_principal.py tests/ui/test_sesiones.py -v`. Expected: FAIL. Los tests se pueden repartir entre los dos archivos según lo que prueben.
- [ ] **Step 3: Implement** `ui/sesiones.py` y `ui/ventana_principal.py`.
  - `cerrar_forzado()` es un método público de la ventana: marca el cierre como forzado y llama a `close()`.
  - Si la ventana ya se cerró de forma forzada, `verificar_usuario()` devuelve `False` sin volver a avisar. Así la activación de la ventana y una llamada explícita no duplican el aviso.
- [ ] **Step 4: Run** `uv run pytest tests/ui -v`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7a: ventana principal por usuario y registro de sesiones"`

---

### Task 7: Mi cuenta

**Files:**
- Create: `src/docvet/ui/mi_cuenta.py`
- Modify: `src/docvet/ui/ventana_principal.py` (`accion_mi_cuenta` abre `MiCuentaDialogo(ventana)`, con un método `abrir_mi_cuenta()` reemplazable en los tests)
- Test: `tests/ui/test_mi_cuenta.py`

**Interfaces:**
- Los tests usan el fixture `registro` de la tarea 6.
- Consumes: `VentanaPrincipal.intentar` y `actor`, `cambiar_clave_propia`, `regenerar_clave_recuperacion`, `cambiar_clave_con_recuperacion`, `CamposClaveNueva` y `Avisos`.
- Produces: **`MiCuentaDialogo(ventana: VentanaPrincipal)`** (QDialog, con parent `ventana`). Tiene tres grupos (QGroupBox), cada uno con su botón y su `mensaje` en línea:
  - **`grupo_clave`, "Cambiar mi contraseña"** (todos los usuarios):
    - Atributos: `campo_actual`, `claves_nuevas: CamposClaveNueva` y `boton_cambiar`.
    - Si sale bien → `avisos.informar(self, "Tu contraseña se cambió.")` y se vacían los campos.
  - **`grupo_regenerar`, "Regenerar clave de recuperación"** (visible solo para el propietario):
    - Atributos: `campo_actual_regenerar` y `boton_regenerar`.
    - Si sale bien → `avisos.mostrar_clave_recuperacion(self, nueva)`.
  - **`grupo_recuperacion`, "Cambiar contraseña con la clave de recuperación"** (visible solo para el propietario):
    - Atributos: `campo_recuperacion`, `claves_recuperacion: CamposClaveNueva` y `boton_cambiar_recuperacion`.
    - Si sale bien → `avisos.mostrar_clave_recuperacion(self, nueva)` y `avisos.informar(self, "Tu contraseña se cambió.")`.
  - En los tres, si las contraseñas no coinciden → `MENSAJE_NO_COINCIDEN` en el `mensaje` del grupo, sin llamar al servicio.

- [ ] **Step 1: Write the failing tests**

```python
def test_empleado_solo_ve_cambiar_clave(qtbot, registro, empleado):
    d = MiCuentaDialogo(registro.abrir(empleado))
    assert (
        not d.grupo_clave.isHidden()
        and d.grupo_regenerar.isHidden()
        and d.grupo_recuperacion.isHidden()
    )


def test_cambiar_clave_propia(qtbot, contexto, registro, empleado, avisos):
    d = MiCuentaDialogo(registro.abrir(empleado))
    d.campo_actual.setText("clave-empleado")
    d.claves_nuevas.campo_clave.setText("nueva-clave-1")
    d.claves_nuevas.campo_repetir.setText("nueva-clave-1")
    d.boton_cambiar.click()
    assert avisos.informes == ["Tu contraseña se cambió."]
    with contexto.transaccion() as s:
        autenticar(s, "empleado", "nueva-clave-1")


def test_clave_actual_incorrecta(qtbot, registro, empleado):
    d = MiCuentaDialogo(registro.abrir(empleado))
    d.campo_actual.setText("mala")
    d.claves_nuevas.campo_clave.setText("nueva-clave-1")
    d.claves_nuevas.campo_repetir.setText("nueva-clave-1")
    d.boton_cambiar.click()
    assert (
        d.grupo_clave.findChild(QLabel, "mensaje").text() == "La contraseña actual es incorrecta."
    )


def test_propietario_regenera_clave(qtbot, registro, propietario, avisos, primer_arranque_ui):
    d = MiCuentaDialogo(registro.abrir(propietario))
    d.campo_actual_regenerar.setText("clave-dueno")
    d.boton_regenerar.click()
    assert len(avisos.claves) == 1 and avisos.claves[0] != primer_arranque_ui.clave_recuperacion


def test_propietario_cambia_con_recuperacion(
    qtbot, contexto, registro, propietario, avisos, primer_arranque_ui
):
    d = MiCuentaDialogo(registro.abrir(propietario))
    d.campo_recuperacion.setText(primer_arranque_ui.clave_recuperacion)
    d.claves_recuperacion.campo_clave.setText("otra-clave-9")
    d.claves_recuperacion.campo_repetir.setText("otra-clave-9")
    d.boton_cambiar_recuperacion.click()
    assert len(avisos.claves) == 1
    with contexto.transaccion() as s:
        autenticar(s, "dueno", "otra-clave-9")
```
- Cada grupo tiene su propio QLabel con `objectName` `"mensaje"`.

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_mi_cuenta.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `ui/mi_cuenta.py` y conectar el menú.
- [ ] **Step 4: Run** `uv run pytest tests/ui -v`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7a: Mi cuenta"`

---

### Task 8: Administración de usuarios

**Files:**
- Create: `src/docvet/ui/usuarios.py`
- Modify: `src/docvet/ui/ventana_principal.py` (`accion_usuarios` → `abrir_pestana("usuarios", "Usuarios", lambda: UsuariosPestana(self))`)
- Test: `tests/ui/test_usuarios.py`

**Interfaces:**
- Consumes: `VentanaPrincipal.intentar`, `actor` y `actor_actualizado`, `listar_usuarios`, `crear_usuario`, `asignar_permisos`, `definir_veterinario`, `dar_de_baja`, `reactivar`, `resetear_clave`, `ETIQUETAS_PERMISO`, `CamposClaveNueva` y `traducir_validacion`.
- Produces:
  - **`UsuariosPestana(ventana: VentanaPrincipal)`** (QWidget):
    - **Atributos:**
      - `tabla` (QTableWidget con selección por fila). Columnas: Usuario, Nombre, Activo ("Sí"/"No"), Veterinario ("Sí"/"No"), Matrícula y Permisos. Los permisos van en una columna con las etiquetas separadas por ", "; para el propietario dice "Todos".
      - Botones: `boton_nuevo`, `boton_editar`, `boton_baja`, `boton_reactivar` y `boton_resetear`.
    - **Métodos:**
      - `recargar()`: vuelve a leer con `listar_usuarios` y conserva la selección por id.
      - `usuario_seleccionado() -> Usuario | None`.
    - **Estado de los botones:** se actualiza al cambiar la selección. `boton_baja` se habilita solo si el usuario está activo y no es el propio actor, y `boton_reactivar` solo si está inactivo.
    - **Acciones:**
      - **Dar de baja:** pregunta `"¿Dar de baja a {nombre}? No va a poder entrar hasta que lo reactives."` y llama a `dar_de_baja`.
      - **Reactivar:** llama a `reactivar` sin preguntar.
      - Después de cada acción que sale bien, llama a `recargar()`.
    - Se recarga en `showEvent`.
  - **Diálogos** (los abre la pestaña con métodos reemplazables: `abrir_nuevo()`, `abrir_edicion(usuario_id)` y `abrir_reseteo(usuario_id)`):
    - **`NuevoUsuarioDialogo(ventana)`:**
      - Atributos: `campo_usuario`, `campo_nombre`, `claves: CamposClaveNueva`, `boton_crear`, `mensaje` y `usuario_creado: Usuario | None`.
      - Usa las mismas validaciones y etiquetas que el primer arranque.
      - Un `UsuarioDuplicado` se muestra en `mensaje`.
    - **`EditarUsuarioDialogo(ventana, usuario_id: int)`:**
      - **Al abrirse, lee el usuario de la base** (con `listar_usuarios` filtrado por id), nunca de la tabla.
      - Atributos: `casillas: dict[Permiso, QCheckBox]` (las de un propietario están todas marcadas y deshabilitadas, con el texto "El propietario tiene todos los permisos"), `casilla_veterinario`, `campo_matricula`, `boton_guardar` y `mensaje`.
      - **Guardar**, en una sola `intentar`:
        1. `asignar_permisos`, salvo que sea el propietario.
        2. `definir_veterinario(es_veterinario=..., matricula=campo_matricula.text())`. Un texto vacío borra la matrícula.
    - **`ResetearClaveDialogo(ventana, usuario_id: int)`:**
      - Atributos: `claves: CamposClaveNueva`, `boton_resetear` y `mensaje`.
      - Si sale bien → `avisos.informar(self, "Contraseña reseteada. Pasale la nueva a {nombre}.")`.

- [ ] **Step 1: Write the failing tests**

```python
def _pestana(qtbot, registro, propietario):
    v = registro.abrir(propietario)
    v.accion_usuarios.trigger()
    return v.pestanas.currentWidget()


def test_lista_usuarios(qtbot, registro, propietario, empleado):
    p = _pestana(qtbot, registro, propietario)
    assert p.tabla.rowCount() == 2
    filas = {p.tabla.item(i, 0).text(): i for i in range(2)}
    assert p.tabla.item(filas["dueno"], 5).text() == "Todos"


def test_no_puede_darse_de_baja_a_si_mismo(qtbot, registro, propietario, empleado):
    p = _pestana(qtbot, registro, propietario)
    p.seleccionar(propietario.id)
    assert not p.boton_baja.isEnabled()


def test_dar_de_baja_y_reactivar(qtbot, registro, propietario, empleado, avisos):
    p = _pestana(qtbot, registro, propietario)
    p.seleccionar(empleado.id)
    p.boton_baja.click()
    assert avisos.confirmaciones == [
        "¿Dar de baja a Juan Gómez? No va a poder entrar hasta que lo reactives."
    ]
    assert p.usuario_seleccionado().activo is False and p.boton_reactivar.isEnabled()
    p.boton_reactivar.click()
    assert p.usuario_seleccionado().activo is True


def test_nuevo_usuario_duplicado(qtbot, registro, propietario, empleado):
    d = NuevoUsuarioDialogo(registro.abrir(propietario))
    d.campo_usuario.setText("empleado")
    d.campo_nombre.setText("Otro")
    d.claves.campo_clave.setText("clave-otro1")
    d.claves.campo_repetir.setText("clave-otro1")
    d.boton_crear.click()
    assert d.mensaje.text() == "Ya existe un usuario 'empleado'."


def test_editar_permisos_y_veterinario(qtbot, contexto, registro, propietario, empleado):
    d = EditarUsuarioDialogo(registro.abrir(propietario), empleado.id)
    d.casillas[Permiso.CLINICA_EDITAR].setChecked(True)
    d.casilla_veterinario.setChecked(True)
    d.campo_matricula.setText("MP 1234")
    d.boton_guardar.click()
    with contexto.transaccion() as s:
        u = actor_vigente(s, empleado)
        assert (
            tiene_permiso(u, Permiso.CLINICA_EDITAR)
            and u.es_veterinario
            and u.matricula == "MP 1234"
        )


def test_propietario_permisos_deshabilitados(qtbot, registro, propietario):
    d = EditarUsuarioDialogo(registro.abrir(propietario), propietario.id)
    assert all(c.isChecked() and not c.isEnabled() for c in d.casillas.values())


def test_resetear_clave(qtbot, contexto, registro, propietario, empleado, avisos):
    d = ResetearClaveDialogo(registro.abrir(propietario), empleado.id)
    d.claves.campo_clave.setText("reseteada-1")
    d.claves.campo_repetir.setText("reseteada-1")
    d.boton_resetear.click()
    assert avisos.informes == ["Contraseña reseteada. Pasale la nueva a Juan Gómez."]
    with contexto.transaccion() as s:
        autenticar(s, "empleado", "reseteada-1")
```
- `UsuariosPestana.seleccionar(usuario_id: int) -> None` es parte de la interfaz: selecciona la fila del usuario y se usa también para conservar la selección al recargar.

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_usuarios.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `ui/usuarios.py` y conectar `accion_usuarios`. Los botones `boton_nuevo`, `boton_editar` y `boton_resetear` llaman a `abrir_*`, que ejecutan el diálogo y recargan si fue aceptado.
- [ ] **Step 4: Run** `uv run pytest tests/ui -v`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7a: administración de usuarios"`

---

### Task 9: Arranque de la app (`python -m docvet`)

**Files:**
- Create: `src/docvet/app.py`, `src/docvet/__main__.py`
- Test: `tests/ui/test_app.py`
- Modify: `docs/PLAN.md` (en la fase 7, una línea "7a completada (2026-12-…): base, cuentas y usuarios; plan en `docs/superpowers/plans/2026-12-14-fase-7a-base-y-cuentas.md`")

**Interfaces:**
- Consumes: `load_settings`, `ConfigError`, `crear_engine`, `crear_fabrica_de_sesiones`, `hay_usuarios`, `ContextoApp`, `AvisosQt`, `RegistroVentanas`, `PrimerArranqueDialogo` y `LoginDialogo`.
- Produces (en `app.py`):
  - **`class ErrorDeArranque(Exception)`**, con un mensaje listo para mostrar.
  - **`verificar_base(conectable: Engine | Connection) -> None`:**
    - Si falla la conexión (`OperationalError`) → `ErrorDeArranque("No se pudo conectar a la base de datos. Revisá [database] url en config.toml o la variable DOCVET_DATABASE_URL.")`.
    - Si falta la tabla `usuario` (`sqlalchemy.inspect(engine).has_table("usuario")`) → `ErrorDeArranque("La base de datos no tiene las tablas de DocVet. Ejecutá: uv run alembic upgrade head")`.
  - **`preparar_contexto(settings: Settings, avisos: Avisos) -> ContextoApp`:** crea el engine, llama a `verificar_base` y arma la fábrica.
  - **`hay_que_hacer_primer_arranque(contexto: ContextoApp) -> bool`.**
  - **`main(argv: list[str] | None = None) -> int`:**
    1. Crea la `QApplication`, con el estilo Fusion y `setQuitOnLastWindowClosed(False)`.
    2. Configura el log en `QStandardPaths.AppLocalDataLocation/docvet.log`.
    3. Si `load_settings` lanza `ConfigError` o hay un `ErrorDeArranque` → `QMessageBox.critical` y devuelve `1`.
    4. Arma el `RegistroVentanas`. `pedir_login` ejecuta `LoginDialogo`. `al_quedar_vacio` pide un login nuevo: si se cancela, `app.quit()`.
    5. **Inicio:**
       - Si hay que hacer el primer arranque → `PrimerArranqueDialogo`. Si se acepta, abre la ventana del propietario. Si se rechaza porque otra PC ya lo creó, sigue con el login.
       - Si se cancela el inicio sin usuario → devuelve `0`.
    6. Devuelve `app.exec()`.
  - **`__main__.py`:** `raise SystemExit(main())`.

- [ ] **Step 1: Write the failing tests**

```python
def test_verificar_base_ok(engine):
    verificar_base(engine)


def test_verificar_base_sin_conexion(test_database_url):
    url = make_url(test_database_url).set(database="docvet_no_existe_test")
    with pytest.raises(ErrorDeArranque, match="No se pudo conectar"):
        verificar_base(crear_engine(url.render_as_string(hide_password=False)))


def test_verificar_base_sin_tablas(engine):
    with engine.connect() as c:
        t = c.begin()
        c.execute(text("ALTER TABLE usuario RENAME TO usuario_x"))
        try:
            with pytest.raises(ErrorDeArranque, match="alembic upgrade head"):
                verificar_base(c)
        finally:
            t.rollback()


def test_primer_arranque_segun_haya_usuarios(contexto, propietario):
    assert hay_que_hacer_primer_arranque(contexto) is False


def test_primer_arranque_sin_usuarios(contexto):
    assert hay_que_hacer_primer_arranque(contexto) is True
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_app.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `app.py` y `__main__.py`.
- [ ] **Step 4: Run** `uv run pytest`, `uv run ruff check` y `uv run ruff format --check`. Expected: todo en verde.
- [ ] **Step 5: Prueba manual** contra la base de desarrollo (`docvet`), con `uv run python -m docvet`. Verificar:
  1. En una base sin usuarios: el asistente, la clave y la ventana del propietario.
  2. "Usuarios": crear un empleado con "Cargar y editar consultas" y marcar al propietario con matrícula.
  3. "Abrir otra sesión": el empleado tiene otra ventana con otro color y sin el menú "Usuarios".
  4. Dar de baja al empleado desde la ventana del propietario. Al hacer clic en la ventana del empleado aparece el aviso y la ventana se cierra.
  5. Cerrar la última ventana: aparece el login.
  6. "Olvidé mi contraseña" con la clave anotada.

  Si la base de desarrollo ya tiene usuarios y se quiere probar el primer arranque, hay que usar una base aparte. No se borran datos sin consultar.
- [ ] **Step 6: Actualizar** `docs/PLAN.md` con la línea de la 7a.
- [ ] **Step 7: Commit** `git commit -m "Fase 7a: arranque de la app"`
