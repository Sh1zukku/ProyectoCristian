# Fase 7b — Interfaz: buscador y fichas — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que desde la sesión de cada usuario se pueda buscar clientes y animales, abrir sus fichas en pestañas y dar de alta, editar, dar de baja, reactivar y marcar fallecidos, respetando los permisos.

**Architecture:**
- **Ventana y sesiones (cambio del 2026-12-15, ya implementado en esta rama):** hay una sola `VentanaPrincipal`, con una pestaña por usuario logueado. El contenido de cada usuario es un `SesionUsuario` (`ui/sesion_usuario.py`), que tiene `actor`, `contexto`, `intentar`, `abrir_pestana`, `pestanas`, `panel_izquierdo` y `actor_actualizado`. Las fichas, los diálogos y el buscador reciben la `sesion`, no la ventana.
- **Panel izquierdo:** un `Buscador` reemplaza al `panel_izquierdo` vacío de la 7a. Busca con `buscar_clientes` mientras se escribe (con una demora de 300 ms) y muestra un árbol: cliente → sus animales.
- **Pestañas:** `FichaCliente` y `FichaAnimal` se abren con `SesionUsuario.abrir_pestana`, con las claves `"cliente:{id}"` y `"paciente:{id}"`.
- **Recarga:** cada ficha y el buscador se recargan:
  - al volver a mostrarse;
  - cuando la sesión emite `actor_actualizado` (pasa al activarse la ventana y al cambiar a la pestaña de ese usuario);
  - cuando cualquier pestaña de la misma sesión guarda algo, a través de la señal nueva `datos_modificados`.
- **Recargas automáticas silenciosas:** si una recarga automática falla, el error se muestra en una etiqueta `estado` de la propia ficha, nunca en un modal. Un modal reactivaría la ventana y el error se repetiría sin fin (es el mismo problema que la 7a resolvió en `verificar_usuario`).
- **Diálogos:** los diálogos de cliente, animal y fallecimiento leen de la base al abrirse. Arman el DTO de pydantic antes de abrir la transacción, así los errores de validación se muestran en castellano con la etiqueta de cada campo.

**Tech Stack:** Python 3.12, PySide6 6.12, pytest-qt 4.5, SQLAlchemy 2.0, pydantic v2 y PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-14-fase-7-interfaz-design.md`. Es la sub-fase 7b de "Entregas", con las secciones "Ventana principal", "Ficha del cliente", "Ficha del animal" (solo el encabezado y las acciones del paciente) y "Acceso a datos desde la interfaz".

## Global Constraints

- **Rama:** `fase-7b-buscador-y-fichas`, creada desde `master` después del merge del PR #6. El plan ya está commiteado en ella.
- **Capas:**
  - La interfaz no arma consultas ORM: llama a `services/clientes.py`, `services/pacientes.py` y `services/edad.py`, sin modificarlos.
  - Leer una relación (`cliente.pacientes`) dentro de la sesión está permitido.
  - Fuera de la sesión no se toca ninguna relación: la función de lectura devuelve todo lo que la pantalla muestra.
- **Acciones:** todas van por `SesionUsuario.intentar(accion, mostrar=...)`. Ese método ya traduce los errores y revisa al usuario si llega `PermisoDenegado`.
- **Modales:**
  - Todos pasan por `sesion.contexto.avisos`.
  - Se agrega `pedir_motivo` al protocolo `Avisos` (tarea 1).
  - Ningún test abre un modal real. Para las acciones que abren un diálogo, el test reemplaza el método `abrir_*` de la ficha con `monkeypatch`, y el diálogo se prueba por separado.
- **Permisos en pantalla:**
  - Los botones de edición se **ocultan** (`setVisible(False)`) si falta el permiso: `Permiso.CLIENTES_EDITAR` en la ficha del cliente y `Permiso.PACIENTES_EDITAR` en la del animal y en "+ Nuevo animal".
  - Los botones que el permiso deja ver pero el estado no permite (por ejemplo, "Reactivar" con el cliente activo) se **deshabilitan**.
  - En los tests, la fixture `ventana` es la ventana única y `ventana.abrir(usuario)` devuelve su `SesionUsuario`. La fixture `activar` simula que la ventana recupera el foco.
  - Los tests comprueban la visibilidad con `boton.isHidden()`, porque `isVisible()` da falso si la ventana no se mostró.
  - Se recalculan en cada `recargar()` con `sesion.actor`.
- **Ediciones simultáneas:** en clientes y animales gana el último que guarda. Cada diálogo de edición lee de la base al abrirse.
- **Fechas en pantalla:** `dd/mm/aaaa` (por ejemplo, `12/12/2026`).
- **Textos:** castellano rioplatense con voseo, sin trazas.
- **Tests:**
  - La base de test tiene que estar levantada (`docker compose up -d`).
  - Las pruebas se corren con `export VIRTUAL_ENV= && uv run pytest tests/ui -sesion`, y la suite completa con `uv run pytest`.
  - `uv run ruff check` y `uv run ruff format --check` tienen que pasar en verde.

## Review Focus

1. **Recarga automática con la base caída:** al activar la ventana o al volver a mostrarse una ficha sin base, no aparece ningún modal. El error queda en la etiqueta `estado` y la ventana sigue viva. Los tests están en las tareas 4 y 6.
2. **Lo que guarda una sesión se ve en la otra:** con dos usuarios, lo que guarda la sesión A aparece en el buscador de la sesión B al pasar a la pestaña de B, y cada alta queda con el `created_by` de quien la hizo. El test está en la tarea 6.
3. **Le quitan un permiso con la ficha abierta:** al activarse la ventana o volver a su pestaña, los botones de edición desaparecen. El test está en la tarea 4.
4. **Abrir el mismo cliente o animal por otro camino** (buscador, lista de animales o enlace al cliente): se activa la pestaña ya abierta y no se duplica. Los tests están en las tareas 4 y 5.
5. **Una búsqueda que llega al límite de 50 resultados:** se avisa que hay más y que hay que escribir más para acotar. El test está en la tarea 6.

---

### Task 1: Piezas de presentación, `pedir_motivo` y `construir`

**Files:**
- Modify: `src/docvet/ui/presentacion.py`, `src/docvet/ui/avisos.py`, `src/docvet/ui/formularios.py`, `tests/ui/soporte.py`, `tests/ui/conftest.py`
- Test: `tests/ui/test_presentacion.py` (agregar), `tests/ui/test_formularios.py` (nuevo)

**Interfaces:**
- Produces, en `ui/presentacion.py`:
  - `formatear_fecha(fecha: date) -> str` → `"12/12/2026"`.
  - `nombre_cliente(cliente: Cliente) -> str` → `"Gómez, Laura"`.
  - `describir_edad(edad: Edad | None) -> str`.
  - `describir_sexo(sexo: Sexo, castrado: bool | None) -> str`.
  - `estado_paciente(paciente: Paciente) -> str`: `"FALLECIDO (dd/mm/aaaa)"`, `"DADO DE BAJA"`, las dos unidas por `" · "` o `""`.
- Produces, en `ui/avisos.py`: `Avisos.pedir_motivo(parent: QWidget | None, texto: str) -> str | None`.
  - Devuelve `None` si se cancela, o el texto (puede ser vacío).
  - `AvisosQt` usa `QInputDialog.getMultiLineText(parent, "DocVet", texto)`.
- Produces, en `ui/formularios.py`: `construir[M: BaseModel](modelo: type[M], valores: Mapping[str, object], etiquetas: Mapping[str, str]) -> M | str`. Devuelve el DTO, o los mensajes de `traducir_validacion` unidos por `"\n"`.
- Produces, en `tests/ui/soporte.py`: `AvisosFalsos` suma `motivos: list[str]` (los textos que se pidieron) y `respuesta_motivo: str | None = "Se mudó"`.
- Produces, en `tests/ui/conftest.py`:
  - La fixture `cliente(contexto, propietario) -> Cliente`, creado con `crear_cliente` y `DatosCliente(nombre="Laura", apellido="Gómez", telefono="11-4455-6677", dni_cuit="20123456")`.
  - La fixture `paciente(contexto, propietario, cliente) -> Paciente`, creado con `crear_paciente` y `DatosPaciente(nombre="Toby", especie="Perro", raza="Caniche", sexo=Sexo.MACHO, castrado=True, fecha_nacimiento=date(2019, 9, 1))`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/ui/test_presentacion.py (agregar)
@pytest.mark.parametrize(
    ("edad", "texto"),
    [
        (Edad(7, 3), "7 años 3 meses"),
        (Edad(1, 0), "1 año"),
        (Edad(2, 1), "2 años 1 mes"),
        (Edad(0, 5), "5 meses"),
        (Edad(0, 0), "Menos de 1 mes"),
        (None, "Edad desconocida"),
    ],
)
def test_describir_edad(edad, texto):
    assert describir_edad(edad) == texto


@pytest.mark.parametrize(
    ("sexo", "castrado", "texto"),
    [
        (Sexo.MACHO, True, "Macho castrado"),
        (Sexo.HEMBRA, True, "Hembra castrada"),
        (Sexo.MACHO, False, "Macho entero"),
        (Sexo.HEMBRA, False, "Hembra entera"),
        (Sexo.HEMBRA, None, "Hembra"),
        (Sexo.DESCONOCIDO, None, "Sexo desconocido"),
        (Sexo.DESCONOCIDO, True, "Sexo desconocido, castrado"),
    ],
)
def test_describir_sexo(sexo, castrado, texto):
    assert describir_sexo(sexo, castrado) == texto


def test_formatear_fecha_y_nombre_cliente():
    assert formatear_fecha(date(2026, 12, 2)) == "02/12/2026"
    assert nombre_cliente(Cliente(nombre="Laura", apellido="Gómez")) == "Gómez, Laura"


def test_estado_paciente():
    p = Paciente(activo=True, fallecido=False)
    assert estado_paciente(p) == ""
    p.activo = False
    assert estado_paciente(p) == "DADO DE BAJA"
    p.fallecido, p.fecha_fallecimiento = True, date(2026, 12, 12)
    assert estado_paciente(p) == "FALLECIDO (12/12/2026) · DADO DE BAJA"
```

```python
# tests/ui/test_formularios.py
def test_construir_devuelve_el_dto():
    datos = construir(DatosCliente, {"nombre": "Laura", "apellido": "Gómez"}, ETIQUETAS)
    assert isinstance(datos, DatosCliente) and datos.apellido == "Gómez"


def test_construir_devuelve_los_errores_con_etiquetas():
    assert construir(DatosCliente, {"nombre": "Laura", "apellido": " "}, ETIQUETAS) == (
        "Apellido: es obligatorio."
    )


# ETIQUETAS = {"nombre": "Nombre", "apellido": "Apellido"} al principio del archivo.
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_presentacion.py tests/ui/test_formularios.py -sesion`. Expected: FAIL (`ImportError` de `describir_edad` y `construir`).
- [ ] **Step 3: Implement** las funciones con las firmas de arriba, `pedir_motivo` en `Avisos`, `AvisosQt` y `AvisosFalsos`, y las fixtures `cliente` y `paciente`.
- [ ] **Step 4: Run** `uv run pytest tests/ui -sesion`. Expected: PASS (todo lo de la 7a sigue en verde).
- [ ] **Step 5: Commit** `git commit -m "Fase 7b: piezas de presentación, pedir motivo y construir DTOs"`

---

### Task 2: Diálogo de cliente (alta y edición)

**Files:**
- Create: `src/docvet/ui/cliente_dialogo.py`
- Test: `tests/ui/test_cliente_dialogo.py`

**Interfaces:**
- Consumes: `construir`, `etiqueta_mensaje` y `SesionUsuario.intentar`.
- Produces:
  - `ETIQUETAS_CLIENTE: dict[str, str]`, en el orden de los campos de `DatosCliente`:
    - `nombre` → "Nombre", `apellido` → "Apellido", `dni_cuit` → "DNI/CUIT" y `observaciones` → "Observaciones".
    - `calle` → "Calle", `numero` → "Número", `localidad` → "Localidad", `provincia` → "Provincia" y `cp` → "Código postal".
    - `telefono` → "Teléfono", `telefono_alternativo` → "Teléfono alternativo" y `correo` → "Correo".
  - `class ClienteDialogo(QDialog)`, con el constructor `__init__(sesion: SesionUsuario, cliente_id: int | None = None)`:
    - Título: "Nuevo cliente" o "Editar cliente".
    - Atributos:
      - `campos: dict[str, QLineEdit]`, con todos los campos menos `observaciones`.
      - `campo_observaciones: QPlainTextEdit`.
      - `mensaje` (la etiqueta de `etiqueta_mensaje()`).
      - `boton_guardar`.
      - `cliente_id: int | None`, que después de guardar tiene el id (también en un alta).
    - Al editar, lee con `obtener_cliente`. Si falla, muestra el error en `mensaje` y deshabilita `boton_guardar`.
    - Guardar:
      1. `construir(DatosCliente, …)`. Si devuelve un texto, lo muestra en `mensaje` y no llama al servicio.
      2. `crear_cliente` o `editar_cliente` por `sesion.intentar(…, mostrar=self.mensaje.setText)`.
      3. Si salió bien, `sesion.datos_modificados.emit()` y `accept()`.
    - `datos_modificados` es una `Signal()` nueva de `SesionUsuario`: agregala en esta tarea, sin más lógica.

- [ ] **Step 1: Write the failing tests** (cada uno abre la sesión con `ventana.abrir(propietario)`)

```python
def test_nuevo_cliente_guarda_y_queda_su_id(qtbot, contexto, ventana, propietario):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.campos["nombre"].setText("Ana")
    d.campos["apellido"].setText("Pérez")
    d.campos["telefono"].setText("351 555-1234")
    d.boton_guardar.click()
    assert d.result() == QDialog.DialogCode.Accepted
    with contexto.transaccion() as s:
        c = obtener_cliente(s, propietario, d.cliente_id)
        assert (c.apellido, c.telefono, c.created_by) == ("Pérez", "351 555-1234", propietario.id)


def test_cliente_sin_apellido_no_llama_al_servicio(qtbot, ventana, propietario):
    d = ClienteDialogo(ventana.abrir(propietario))
    d.campos["nombre"].setText("Ana")
    d.boton_guardar.click()
    assert d.mensaje.text() == "Apellido: es obligatorio."
    assert d.cliente_id is None


def test_correo_invalido_muestra_el_mensaje_propio(qtbot, ventana, propietario):
    # correo "ana@" → "El correo no tiene un formato válido."


def test_dni_repetido_muestra_el_error_del_servicio(qtbot, ventana, propietario, cliente):
    # mismo dni_cuit "20.123.456" → mensaje "Ya existe un cliente con DNI/CUIT 20123456."
    # y el diálogo no se acepta


def test_editar_muestra_lo_que_hay_en_la_base(qtbot, contexto, ventana, propietario, cliente):
    with contexto.transaccion() as s:  # otro puesto lo cambió después de abrir la ficha
        editar_cliente(s, propietario, cliente.id,
                       DatosCliente(nombre="Laura", apellido="Gómez", telefono="999"))
    d = ClienteDialogo(ventana.abrir(propietario), cliente.id)
    assert d.campos["telefono"].text() == "999"
    assert d.windowTitle() == "Editar cliente"


def test_editar_guarda_y_avisa_a_la_ventana(qtbot, contexto, ventana, propietario, cliente):
    sesion = ventana.abrir(propietario)
    avisos_de_cambio = []
    sesion.datos_modificados.connect(lambda: avisos_de_cambio.append(True))
    d = ClienteDialogo(sesion, cliente.id)
    d.campo_observaciones.setPlainText("Paga con transferencia")
    d.boton_guardar.click()
    assert avisos_de_cambio == [True]
    with contexto.transaccion() as s:
        assert obtener_cliente(s, propietario, cliente.id).observaciones == "Paga con transferencia"
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_cliente_dialogo.py -sesion`. Expected: FAIL (`ModuleNotFoundError: docvet.ui.cliente_dialogo`).
- [ ] **Step 3: Implement** `ClienteDialogo` en un `QFormLayout`, con las etiquetas de `ETIQUETAS_CLIENTE`. Agregar `datos_modificados = Signal()` a `SesionUsuario`.
- [ ] **Step 4: Run** `uv run pytest tests/ui/test_cliente_dialogo.py -sesion`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7b: diálogo de cliente"`

---

### Task 3: Diálogos de animal y de fallecimiento

**Files:**
- Create: `src/docvet/ui/paciente_dialogo.py`
- Test: `tests/ui/test_paciente_dialogo.py`

**Interfaces:**
- Consumes: `construir`, `etiqueta_mensaje`, `SesionUsuario.intentar` y `datos_modificados`.
- Produces:
  - `ETIQUETAS_PACIENTE: dict[str, str]`:
    - `nombre` → "Nombre", `especie` → "Especie", `raza` → "Raza", `color` → "Color", `sexo` → "Sexo" y `castrado` → "Castrado".
    - `fecha_nacimiento` → "Fecha de nacimiento", `edad_declarada_anios` → "Años", `edad_declarada_meses` → "Meses" y `edad_declarada_fecha` → "Fecha en que se declaró la edad".
  - `class PacienteDialogo(QDialog)`, con el constructor `__init__(sesion, *, cliente_id: int | None = None, paciente_id: int | None = None)`. Se pasa exactamente uno de los dos: `cliente_id` para un alta y `paciente_id` para una edición.
    - Título: "Nuevo animal" o "Editar animal".
    - Atributos:
      - `campo_nombre`, `campo_especie`, `campo_raza` y `campo_color`, de tipo `QLineEdit`.
      - `combo_sexo`: `QComboBox` con los textos "Macho", "Hembra" y "No se sabe", y `itemData` `Sexo.MACHO`, `Sexo.HEMBRA` y `Sexo.DESCONOCIDO`.
      - `combo_castrado`: los textos "No se sabe", "Sí" y "No", con `itemData` `None`, `True` y `False`.
      - Tres `QRadioButton` exclusivos para la edad: `opcion_sin_edad` ("No se sabe"), `opcion_nacimiento` ("Fecha de nacimiento") y `opcion_edad_declarada` ("Edad aproximada").
      - `campo_nacimiento`: un `QDateEdit` con calendario, formato `dd/MM/yyyy` y máximo hoy.
      - `campo_anios` (`QSpinBox` de 0 a 40) y `campo_meses` (`QSpinBox` de 0 a 11).
      - `mensaje`, `boton_guardar`, y `paciente_id: int | None` después de guardar.
    - Solo se habilitan los campos de la opción de edad elegida.
    - **Regla de `edad_declarada_fecha`** (decisión del plan: la edad aproximada "envejece" sola desde que se declaró):
      - Es hoy, en un alta o si cambiaron los años o los meses.
      - Si se edita sin tocar los años ni los meses, conserva la fecha original.
    - Guardar sigue el mismo flujo que `ClienteDialogo`, con `crear_paciente` o `editar_paciente`.
  - `class FallecimientoDialogo(QDialog)`, con el constructor `__init__(sesion, paciente_id: int)`:
    - Atributos: `campo_fecha` (un `QDateEdit` con valor y máximo hoy), `mensaje` y `boton_guardar` ("Marcar fallecido").
    - Guardar llama a `marcar_fallecido(s, actor, paciente_id, True, fecha)` y después emite `datos_modificados` y llama a `accept()`.

- [ ] **Step 1: Write the failing tests**

```python
def test_nuevo_animal_con_fecha_de_nacimiento(qtbot, contexto, ventana, propietario, cliente):
    d = PacienteDialogo(ventana.abrir(propietario), cliente_id=cliente.id)
    d.campo_nombre.setText("Mishi")
    d.campo_especie.setText("Gato")
    d.combo_sexo.setCurrentIndex(d.combo_sexo.findData(Sexo.HEMBRA))
    d.opcion_nacimiento.setChecked(True)
    d.campo_nacimiento.setDate(QDate(2022, 3, 10))
    d.boton_guardar.click()
    with contexto.transaccion() as s:
        p = obtener_paciente(s, propietario, d.paciente_id)
        assert (p.cliente_id, p.sexo, p.fecha_nacimiento) == (cliente.id, Sexo.HEMBRA, date(2022, 3, 10))
        assert p.edad_declarada_anios is None


def test_edad_aproximada_se_declara_hoy(qtbot, contexto, ventana, propietario, cliente):
    # opcion_edad_declarada, 3 años 2 meses → anios 3, meses 2, edad_declarada_fecha == date.today()
    # y fecha_nacimiento None


def test_editar_sin_tocar_la_edad_conserva_la_fecha_declarada(
    qtbot, contexto, ventana, propietario, cliente
):
    # crear con el servicio: edad_declarada_anios=5, edad_declarada_fecha=date(2024, 1, 1)
    # abrir PacienteDialogo(paciente_id=...), cambiar solo el color y guardar
    # → edad_declarada_fecha sigue en date(2024, 1, 1)
    # y si se cambia campo_anios a 6 → pasa a date.today()


def test_editar_muestra_lo_que_hay_en_la_base(qtbot, ventana, propietario, paciente):
    d = PacienteDialogo(ventana.abrir(propietario), paciente_id=paciente.id)
    assert d.campo_nombre.text() == "Toby"
    assert d.opcion_nacimiento.isChecked()
    assert d.campo_nacimiento.date() == QDate(2019, 9, 1)
    assert d.combo_castrado.currentData() is True


def test_sin_especie_no_llama_al_servicio(qtbot, ventana, propietario, cliente):
    # solo nombre → mensaje "Especie: es obligatorio." y paciente_id None


def test_cliente_dado_de_baja_muestra_el_error_del_servicio(
    qtbot, contexto, ventana, propietario, cliente
):
    # dar_de_baja_cliente antes de abrir; al guardar:
    # mensaje == "No se pueden agregar animales a un cliente dado de baja."


def test_marcar_fallecido_con_la_fecha_elegida(qtbot, contexto, ventana, propietario, paciente):
    d = FallecimientoDialogo(ventana.abrir(propietario), paciente.id)
    d.campo_fecha.setDate(QDate(2026, 12, 1))
    d.boton_guardar.click()
    with contexto.transaccion() as s:
        p = obtener_paciente(s, propietario, paciente.id)
        assert (p.fallecido, p.fecha_fallecimiento) == (True, date(2026, 12, 1))


def test_fallecimiento_antes_del_nacimiento_muestra_el_error(qtbot, ventana, propietario, paciente):
    # fecha 2019-01-01 → mensaje "La fecha de fallecimiento es anterior al nacimiento."
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_paciente_dialogo.py -sesion`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement** los dos diálogos. `QDate` se convierte con `campo.date().toPython()`.
- [ ] **Step 4: Run** `uv run pytest tests/ui/test_paciente_dialogo.py -sesion`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7b: diálogos de animal y de fallecimiento"`

---

### Task 4: Ficha del cliente y apertura de fichas en la sesión

**Files:**
- Create: `src/docvet/ui/ficha_cliente.py`
- Modify: `src/docvet/ui/sesion_usuario.py`
- Test: `tests/ui/test_ficha_cliente.py`

**Interfaces:**
- Consumes: `ClienteDialogo`, `PacienteDialogo` y las piezas de presentación de la tarea 1.
- Produces, en `ui/ficha_cliente.py`:
  - `@dataclass(frozen=True) class DatosFichaCliente`, con `cliente: Cliente` y `pacientes: list[Paciente]`. Se lee con `obtener_cliente` y `listar_pacientes` en la misma sesión.
  - `class FichaCliente(QWidget)`, con el constructor `__init__(sesion, cliente_id: int)`:
    - Atributos:
      - `valores: dict[str, QLabel]`: un valor de solo lectura por cada clave de `ETIQUETAS_CLIENTE`. Un campo vacío se muestra como "—".
      - `marca_baja: QLabel`: "DADO DE BAJA", más " — {motivo}" si hay motivo. En rojo y negrita, y oculta si el cliente está activo.
      - `tabla_animales: QTableWidget`, con las columnas `("Nombre", "Especie", "Raza", "Sexo", "Edad", "Estado")`:
        - Sexo: `describir_sexo`.
        - Edad: `describir_edad(calcular_edad(p, date.today()))`.
        - Estado: `estado_paciente`.
        - El id va en `Qt.ItemDataRole.UserRole`.
      - Los botones `boton_editar`, `boton_baja` ("Dar de baja"), `boton_reactivar` y `boton_nuevo_animal` ("+ Nuevo animal").
      - `estado: QLabel`, para el error de una recarga automática.
    - `recargar() -> bool`:
      - Lee con `sesion.intentar(…, mostrar=self._mostrar_estado)`.
      - Si falla, muestra "No se pudo actualizar: {mensaje}" en `estado`, conserva lo que había y devuelve `False`.
      - Si sale bien, limpia `estado`, actualiza los valores, la tabla, los botones y el título de su pestaña (`titulo()`), y devuelve `True`.
    - `titulo() -> str`: `nombre_cliente(cliente)`.
    - Visibilidad de los botones:
      - `boton_editar`, `boton_baja` y `boton_reactivar` se ven solo con `CLIENTES_EDITAR`. Con el permiso, `boton_baja` está habilitado si el cliente está activo y `boton_reactivar` si no lo está.
      - `boton_nuevo_animal` se ve solo con `PACIENTES_EDITAR`, y está habilitado si el cliente está activo.
    - `abrir_edicion() -> bool` y `abrir_nuevo_animal() -> bool`: ejecutan `ClienteDialogo(sesion, id).exec()` y `PacienteDialogo(sesion, cliente_id=id).exec()`, y devuelven si se aceptó. Los botones llaman a estos métodos (así los tests los reemplazan), y si devuelven `True` la ficha recarga.
    - Doble clic en una fila → `sesion.abrir_paciente(id)`.
    - Dar de baja:
      1. `avisos.pedir_motivo(self, f"Motivo de la baja de {titulo} (opcional):")`. Si devuelve `None`, no hace nada.
      2. `dar_de_baja_cliente`, `datos_modificados.emit()` y recargar.
    - Reactivar: `reactivar_cliente`, después `emit` y recargar.
    - Recarga cuando:
      - la sesión emite `datos_modificados` o `actor_actualizado`;
      - se vuelve a mostrar (`showEvent`), salvo la primera vez, porque el constructor ya cargó.
- Produces, en `SesionUsuario`:
  - `abrir_cliente(cliente_id: int) -> FichaCliente`: hace `abrir_pestana(f"cliente:{id}", …)` con un título provisorio, y la ficha lo corrige al cargar.
  - `abrir_paciente(paciente_id: int) -> QWidget`: queda como esqueleto que la tarea 5 completa. En esta tarea solo hace falta que exista y que se pueda reemplazar con `monkeypatch`.

- [ ] **Step 1: Write the failing tests**

```python
def test_muestra_datos_y_animales(qtbot, ventana, propietario, cliente, paciente):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente.id)
    assert sesion.pestanas.tabText(sesion.pestanas.indexOf(f)) == "Gómez, Laura"
    assert f.valores["telefono"].text() == "11-4455-6677"
    assert f.valores["correo"].text() == "—"
    assert f.tabla_animales.rowCount() == 1
    assert f.tabla_animales.item(0, 0).text() == "Toby"
    assert f.tabla_animales.item(0, 3).text() == "Macho castrado"
    assert f.marca_baja.isHidden()


def test_abrir_dos_veces_activa_la_misma_pestana(qtbot, ventana, propietario, cliente):
    sesion = ventana.abrir(propietario)
    assert sesion.abrir_cliente(cliente.id) is sesion.abrir_cliente(cliente.id)
    assert sesion.pestanas.count() == 1


def test_animal_dado_de_baja_y_fallecido_aparecen_marcados(
    qtbot, contexto, ventana, propietario, cliente, paciente
):
    # dar_de_baja_paciente + marcar_fallecido(fecha=date(2026, 12, 1)) con el servicio
    # → columna Estado "FALLECIDO (01/12/2026) · DADO DE BAJA"


def test_sin_permiso_no_ve_botones_de_edicion(qtbot, ventana, empleado, cliente):
    f = ventana.abrir(empleado).abrir_cliente(cliente.id)
    assert f.boton_editar.isHidden() and f.boton_baja.isHidden()
    assert f.boton_reactivar.isHidden() and f.boton_nuevo_animal.isHidden()


def test_le_quitan_el_permiso_y_al_activarse_desaparecen_los_botones(
    qtbot, contexto, ventana, propietario, empleado, cliente, activar
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])
    sesion = ventana.abrir(empleado)
    f = sesion.abrir_cliente(cliente.id)
    assert not f.boton_editar.isHidden()
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [])
    activar()
    assert f.boton_editar.isHidden()


def test_dar_de_baja_pide_motivo_y_reactivar(qtbot, contexto, ventana, propietario, cliente, avisos):
    f = ventana.abrir(propietario).abrir_cliente(cliente.id)
    f.boton_baja.click()
    assert avisos.motivos == ["Motivo de la baja de Gómez, Laura (opcional):"]
    assert f.marca_baja.text() == "DADO DE BAJA — Se mudó"
    assert not f.boton_baja.isEnabled() and f.boton_reactivar.isEnabled()
    assert not f.boton_nuevo_animal.isEnabled()
    f.boton_reactivar.click()
    assert f.marca_baja.isHidden()


def test_cancelar_el_motivo_no_da_de_baja(
    qtbot, contexto, ventana, propietario, cliente, avisos
):
    # avisos.respuesta_motivo = None → el cliente sigue activo en la base


def test_editar_actualiza_ficha_y_titulo(qtbot, contexto, ventana, propietario, cliente, monkeypatch):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente.id)

    def editar_en_la_base() -> bool:
        with contexto.transaccion() as s:
            editar_cliente(s, propietario, cliente.id, DatosCliente(nombre="Laura", apellido="Gómez Paz"))
        sesion.datos_modificados.emit()
        return True

    monkeypatch.setattr(f, "abrir_edicion", editar_en_la_base)
    f.boton_editar.click()
    assert sesion.pestanas.tabText(sesion.pestanas.indexOf(f)) == "Gómez Paz, Laura"


def test_doble_clic_en_un_animal_abre_su_ficha(qtbot, ventana, propietario, cliente, paciente, monkeypatch):
    # monkeypatch sesion.abrir_paciente para registrar el id; doble clic en la fila 0 → [paciente.id]
    # (usar f.tabla_animales.itemDoubleClicked.emit(item))


def test_recarga_automatica_con_la_base_caida_no_abre_modales(
    qtbot, contexto, ventana, propietario, cliente, avisos, monkeypatch
):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_cliente(cliente.id)
    monkeypatch.setattr(contexto, "fabrica", base_caida)  # de tests/ui/soporte.py
    sesion.datos_modificados.emit()
    sesion.actor_actualizado.emit()
    assert avisos.errores == []
    assert f.estado.text().startswith("No se pudo actualizar:")
    assert f.valores["telefono"].text() == "11-4455-6677"
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_ficha_cliente.py -sesion`. Expected: FAIL (`ModuleNotFoundError: docvet.ui.ficha_cliente`).
- [ ] **Step 3: Implement** `FichaCliente`, `abrir_cliente` y el esqueleto de `abrir_paciente`. La función `base_caida` ya está en `tests/ui/soporte.py`.
- [ ] **Step 4: Run** `uv run pytest tests/ui -sesion`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7b: ficha del cliente"`

---

### Task 5: Ficha del animal

**Files:**
- Create: `src/docvet/ui/ficha_animal.py`
- Modify: `src/docvet/ui/sesion_usuario.py` (completa `abrir_paciente`)
- Test: `tests/ui/test_ficha_animal.py`

**Interfaces:**
- Consumes: `PacienteDialogo`, `FallecimientoDialogo`, las piezas de presentación y `abrir_cliente`.
- Produces:
  - `@dataclass(frozen=True) class DatosFichaAnimal`, con `paciente: Paciente` y `cliente: Cliente`. Se lee con `obtener_paciente` y después `obtener_cliente(paciente.cliente_id)`, sin tocar `paciente.cliente`.
  - `class FichaAnimal(QWidget)`, con el constructor `__init__(sesion, paciente_id: int)`. Sigue las mismas reglas de recarga, de `estado` y de `showEvent` que `FichaCliente`.
    - Atributos:
      - `encabezado: QLabel`, con el texto `"{nombre} · {especie}[, {raza}] · {describir_sexo} · {describir_edad}"`. Por ejemplo, `"Toby · Perro, Caniche · Macho castrado · 7 años 3 meses"`.
      - `enlace_cliente: QPushButton` plano, con el texto `"Cliente: Gómez, Laura"`, que llama a `sesion.abrir_cliente(cliente_id)`.
      - `marca_estado: QLabel`, con el texto de `estado_paciente`, en rojo y negrita, y oculta si está vacía.
      - Los botones `boton_editar` ("Editar datos"), `boton_baja`, `boton_reactivar`, `boton_fallecido` ("Marcar fallecido") y `boton_quitar_fallecido` ("Quitar marca de fallecido").
      - `secciones: QTabWidget`, con las pestañas "Sanidad", "Historia clínica" y "Estudios". Por ahora cada una tiene solo un `QLabel("Esta sección llega en la próxima versión.")`; la 7c las reemplaza.
      - `estado`.
    - `titulo() -> str`: `"{nombre} ({apellido del cliente})"`, por ejemplo `"Toby (Gómez)"`.
    - Visibilidad de los botones:
      - Sin `PACIENTES_EDITAR` se ocultan todos.
      - Con el permiso:
        - `boton_baja` está habilitado si el animal está activo, y `boton_reactivar` si no lo está.
        - `boton_fallecido` se ve solo si no falleció, y `boton_quitar_fallecido` solo si falleció.
    - `abrir_edicion() -> bool` y `abrir_fallecimiento() -> bool`: ejecutan sus diálogos.
    - Dar de baja: `pedir_motivo(self, f"Motivo de la baja de {nombre} (opcional):")`, después `dar_de_baja_paciente`, `emit` y recargar.
    - Reactivar: `reactivar_paciente`, después `emit` y recargar.
    - Quitar la marca de fallecido:
      1. `avisos.confirmar(self, f"¿Quitar la marca de fallecido de {nombre}?")`.
      2. Si confirma, `marcar_fallecido(s, actor, id, False)`, después `emit` y recargar.
  - `SesionUsuario.abrir_paciente(paciente_id: int) -> FichaAnimal`, con la clave `"paciente:{id}"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_encabezado_y_titulo(qtbot, ventana, propietario, paciente):
    sesion = ventana.abrir(propietario)
    f = sesion.abrir_paciente(paciente.id)
    edad = describir_edad(calcular_edad(paciente, date.today()))
    assert f.encabezado.text() == f"Toby · Perro, Caniche · Macho castrado · {edad}"
    assert f.enlace_cliente.text() == "Cliente: Gómez, Laura"
    assert sesion.pestanas.tabText(sesion.pestanas.indexOf(f)) == "Toby (Gómez)"
    assert [f.secciones.tabText(i) for i in range(3)] == ["Sanidad", "Historia clínica", "Estudios"]


def test_enlace_abre_la_ficha_del_cliente_sin_duplicarla(qtbot, ventana, propietario, cliente, paciente):
    sesion = ventana.abrir(propietario)
    ficha_cliente = sesion.abrir_cliente(cliente.id)
    sesion.abrir_paciente(paciente.id).enlace_cliente.click()
    assert sesion.pestanas.currentWidget() is ficha_cliente
    assert sesion.pestanas.count() == 2


def test_marcar_y_quitar_fallecido(qtbot, contexto, ventana, propietario, paciente, avisos, monkeypatch):
    f = ventana.abrir(propietario).abrir_paciente(paciente.id)

    def marcar() -> bool:
        with contexto.transaccion() as s:
            marcar_fallecido(s, propietario, paciente.id, True, date(2026, 12, 1))
        f.sesion.datos_modificados.emit()
        return True

    monkeypatch.setattr(f, "abrir_fallecimiento", marcar)
    f.boton_fallecido.click()
    assert f.marca_estado.text() == "FALLECIDO (01/12/2026)"
    assert f.boton_fallecido.isHidden() and not f.boton_quitar_fallecido.isHidden()
    f.boton_quitar_fallecido.click()
    assert avisos.confirmaciones == ["¿Quitar la marca de fallecido de Toby?"]
    assert f.marca_estado.isHidden()


def test_dar_de_baja_y_reactivar_el_animal(
    qtbot, ventana, propietario, paciente, avisos
):
    # boton_baja → avisos.motivos == ["Motivo de la baja de Toby (opcional):"],
    # marca_estado "DADO DE BAJA"; boton_reactivar → marca oculta


def test_la_ficha_del_cliente_abierta_se_entera_del_cambio(
    qtbot, ventana, propietario, cliente, paciente
):
    sesion = ventana.abrir(propietario)
    fc = sesion.abrir_cliente(cliente.id)
    sesion.abrir_paciente(paciente.id).boton_baja.click()
    assert fc.tabla_animales.item(0, 5).text() == "DADO DE BAJA"


def test_sin_permiso_no_ve_acciones(qtbot, ventana, empleado, paciente):
    f = ventana.abrir(empleado).abrir_paciente(paciente.id)
    for b in (f.boton_editar, f.boton_baja, f.boton_reactivar, f.boton_fallecido, f.boton_quitar_fallecido):
        assert b.isHidden()


def test_error_del_servicio_se_muestra_sin_cerrar_la_ficha(
    qtbot, contexto, ventana, propietario, empleado, paciente, avisos
):
    # el empleado tenía PACIENTES_EDITAR al abrir; se le quita en la base y aprieta boton_baja
    # → avisos.errores tiene el mensaje de PermisoDenegado; la ficha sigue en la pestaña
    # y, por el refresco del usuario, boton_baja queda oculto
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_ficha_animal.py -sesion`. Expected: FAIL (`ModuleNotFoundError: docvet.ui.ficha_animal`).
- [ ] **Step 3: Implement** `FichaAnimal` y `abrir_paciente`.
- [ ] **Step 4: Run** `uv run pytest tests/ui -sesion`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7b: ficha del animal"`

---

### Task 6: Buscador en el panel izquierdo

**Files:**
- Create: `src/docvet/ui/buscador.py`
- Modify: `src/docvet/ui/sesion_usuario.py` (el panel izquierdo pasa a ser el buscador)
- Test: `tests/ui/test_buscador.py`

**Interfaces:**
- Consumes: `buscar_clientes`, `abrir_cliente`, `abrir_paciente`, `ClienteDialogo` y `datos_modificados`.
- Produces:
  - `DEMORA_BUSQUEDA_MS = 300` y `LIMITE_RESULTADOS = 50`. Este último se pasa como `limite=` a `buscar_clientes`.
  - `AVISO_LIMITE = "Se muestran los primeros 50. Escribí más para acotar la búsqueda."`
  - `@dataclass(frozen=True) class Resultado`, con `cliente: Cliente` y `pacientes: list[Paciente]`. Se arma dentro de la sesión con `list(cliente.pacientes)`.
  - `class Buscador(QWidget)`, con el constructor `__init__(sesion)`:
    - Atributos:
      - `campo_busqueda: QLineEdit`, con el texto de ayuda "Buscar: apellido, nombre, teléfono, DNI o mascota".
      - `resultados: QTreeWidget`, sin encabezado y con todo expandido.
      - `casilla_inactivos: QCheckBox("Incluir dados de baja")`.
      - `boton_nuevo_cliente: QPushButton("+ Nuevo cliente")`, que se ve solo con `CLIENTES_EDITAR`.
      - `estado: QLabel`: muestra `AVISO_LIMITE` si llegaron 50 resultados, o "No se pudo buscar: {mensaje}" si falló la búsqueda.
      - `temporizador: QTimer` de un solo disparo, con `DEMORA_BUSQUEDA_MS`. `textChanged` lo reinicia.
    - Cada ítem guarda `("cliente", id)` o `("paciente", id)` en `Qt.ItemDataRole.UserRole`.
    - **Ítem de cliente:**
      - Texto: `"Gómez, Laura · 11-4455-6677"`, o solo el nombre si no tiene teléfono.
      - Si está inactivo, se le agrega `" (dado de baja)"` y se pinta en gris.
    - **Ítems hijos:** uno por animal, con su nombre más `" (fallecido)"` y/o `" (dado de baja)"` según corresponda.
    - `buscar_ahora() -> None`:
      - Busca con el texto y la casilla actuales, de forma silenciosa (los errores van a `estado`).
      - Recalcula `boton_nuevo_cliente`.
    - La casilla dispara `buscar_ahora` sin demora. También se busca al construir el panel (texto vacío: los primeros 50 en orden alfabético) y con `datos_modificados` y `actor_actualizado`.
    - `abrir_item(item: QTreeWidgetItem) -> None`: abre el cliente o el animal en una pestaña. Se conecta a `itemDoubleClicked` y también a `itemActivated` (Enter).
    - `abrir_nuevo_cliente() -> int | None`: ejecuta `ClienteDialogo(sesion)` y devuelve su `cliente_id` si se aceptó. El botón, si recibe un id, abre esa ficha.
  - `SesionUsuario.buscador: Buscador`, que ocupa el lugar de `panel_izquierdo`. Se conserva `panel_izquierdo` como alias del mismo widget. El buscador se construye después de asignar `self.actor`, porque busca en el constructor.

- [ ] **Step 1: Write the failing tests**

```python
def _textos(b):  # [(texto_cliente, [textos_hijos]), ...]
    raiz = b.resultados.invisibleRootItem()
    return [
        (raiz.child(i).text(0), [raiz.child(i).child(j).text(0) for j in range(raiz.child(i).childCount())])
        for i in range(raiz.childCount())
    ]


def test_al_abrir_lista_clientes_con_sus_animales(qtbot, ventana, propietario, cliente, paciente):
    b = ventana.abrir(propietario).buscador
    assert _textos(b) == [("Gómez, Laura · 11-4455-6677", ["Toby"])]


def test_busca_al_dejar_de_escribir(qtbot, contexto, ventana, propietario, cliente):
    # crear también a "Pérez, Ana"; escribir "toby"... usar "pere":
    b = ventana.abrir(propietario).buscador
    qtbot.keyClicks(b.campo_busqueda, "pere")
    qtbot.waitUntil(lambda: [t for t, _ in _textos(b)] == ["Pérez, Ana"], timeout=2000)


def test_dados_de_baja_solo_con_la_casilla(
    qtbot, contexto, ventana, propietario, cliente
):
    # dar_de_baja_cliente → _textos(b) == [] tras buscar_ahora();
    # casilla_inactivos.setChecked(True) → [("Gómez, Laura · 11-4455-6677 (dado de baja)", [])]


def test_animal_fallecido_marcado(
    qtbot, contexto, ventana, propietario, paciente
):
    # marcar_fallecido → hijo "Toby (fallecido)"


def test_doble_clic_abre_cliente_y_animal(qtbot, ventana, propietario, cliente, paciente):
    sesion = ventana.abrir(propietario)
    item_cliente = sesion.buscador.resultados.topLevelItem(0)
    sesion.buscador.resultados.itemDoubleClicked.emit(item_cliente, 0)
    sesion.buscador.resultados.itemDoubleClicked.emit(item_cliente.child(0), 0)
    assert [sesion.pestanas.tabText(i) for i in range(sesion.pestanas.count())] == ["Gómez, Laura", "Toby (Gómez)"]


def test_limite_de_resultados_avisa(qtbot, contexto, ventana, propietario):
    # crear 50 clientes con el servicio → b.buscar_ahora() → b.estado.text() == AVISO_LIMITE
    # con 49 → estado vacío


def test_nuevo_cliente_abre_su_ficha_y_aparece_en_la_lista(
    qtbot, contexto, ventana, propietario, monkeypatch
):
    sesion = ventana.abrir(propietario)

    def crear() -> int:
        with contexto.transaccion() as s:
            c = crear_cliente(s, propietario, DatosCliente(nombre="Ana", apellido="Pérez"))
        sesion.datos_modificados.emit()
        return c.id

    monkeypatch.setattr(sesion.buscador, "abrir_nuevo_cliente", crear)
    sesion.buscador.boton_nuevo_cliente.click()
    assert sesion.pestanas.tabText(sesion.pestanas.currentIndex()) == "Pérez, Ana"
    assert "Pérez, Ana" in [t for t, _ in _textos(sesion.buscador)]


def test_sin_permiso_no_ve_nuevo_cliente(qtbot, ventana, empleado):
    assert ventana.abrir(empleado).buscador.boton_nuevo_cliente.isHidden()


def test_lo_que_guarda_otra_sesion_aparece_al_volver_a_su_pestana(
    qtbot, contexto, ventana, propietario, empleado
):
    with contexto.transaccion() as s:
        asignar_permisos(s, propietario, empleado.id, [Permiso.CLIENTES_EDITAR])
    sesion_dueno, sesion_emp = ventana.abrir(propietario), ventana.abrir(empleado)
    for sesion, apellido in ((sesion_dueno, "Pérez"), (sesion_emp, "Ríos")):
        d = ClienteDialogo(sesion)
        d.campos["nombre"].setText("Ana")
        d.campos["apellido"].setText(apellido)
        d.boton_guardar.click()
    ventana.pestanas_usuarios.setCurrentWidget(sesion_dueno)
    assert [t for t, _ in _textos(sesion_dueno.buscador)] == ["Pérez, Ana", "Ríos, Ana"]
    with contexto.transaccion() as s:
        creados = {c.apellido: c.created_by for c in buscar_clientes(s, propietario, "ana")}
    assert creados == {"Pérez": propietario.id, "Ríos": empleado.id}


def test_busqueda_con_la_base_caida_no_abre_modales(
    qtbot, contexto, ventana, propietario, avisos, monkeypatch
):
    # monkeypatch contexto.fabrica = base_caida; b.buscar_ahora()
    # → avisos.errores == [], b.estado.text().startswith("No se pudo buscar:")
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_buscador.py -sesion`. Expected: FAIL (`ModuleNotFoundError: docvet.ui.buscador`).
- [ ] **Step 3: Implement** el `Buscador` y conectalo en `SesionUsuario`.
- [ ] **Step 4: Run** `uv run pytest tests/ui -sesion`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 7b: buscador de clientes y animales"`

---

### Task 7: Errores no capturados, avance en el plan y verificación final

Es el pendiente menor de la 7a: hoy, una excepción dentro de un slot de Qt va a stderr. En la app empaquetada nadie la vería y no quedaría en el log.

**Files:**
- Modify: `src/docvet/app.py`, `docs/PLAN.md`
- Test: `tests/ui/test_app.py` (agregar)

**Interfaces:**
- Produces: `crear_excepthook(avisos: Avisos) -> Callable[[type[BaseException], BaseException, TracebackType | None], None]`:
  - Para `KeyboardInterrupt`, delega en `sys.__excepthook__`.
  - Para cualquier otra excepción, la registra con `logging.getLogger("docvet").error("Error no capturado", exc_info=(tipo, valor, traza))` y muestra `avisos.error(None, MENSAJE_INESPERADO)`.
  - `main()` lo instala con `sys.excepthook = crear_excepthook(avisos)` después de crear los `AvisosQt`.

- [ ] **Step 1: Write the failing test**

```python
def test_excepthook_registra_y_muestra_el_mensaje_generico(caplog):
    avisos = AvisosFalsos()
    gancho = crear_excepthook(avisos)
    try:
        raise RuntimeError("detalle interno")
    except RuntimeError as e:
        with caplog.at_level(logging.ERROR, logger="docvet"):
            gancho(type(e), e, e.__traceback__)
    assert avisos.errores == [MENSAJE_INESPERADO]
    assert "detalle interno" in caplog.text
```

- [ ] **Step 2: Run** `uv run pytest tests/ui/test_app.py -sesion`. Expected: FAIL (`ImportError: crear_excepthook`).
- [ ] **Step 3: Implement** `crear_excepthook` e instalarlo en `main()`.
- [ ] **Step 4: Run** `uv run pytest tests/ui/test_app.py -sesion`. Expected: PASS.
- [ ] **Step 5: Update** `docs/PLAN.md`. Bajo la línea "7a completada", agregar:
  - "**7b completada (fecha):** buscador, fichas del cliente y del animal en pestañas, alta, edición, baja, reactivación y fallecimiento. Plan en `docs/superpowers/plans/2026-12-14-fase-7b-buscador-y-fichas.md`."
  - Una nota para la 7c: las secciones de `FichaAnimal.secciones` se reemplazan por las reales. Las recargas automáticas usan la etiqueta `estado` y no modales, y las acciones emiten `sesion.datos_modificados`.
- [ ] **Step 6: Verify** con `uv run pytest` (toda la suite), `uv run ruff check` y `uv run ruff format --check`. Expected: todo en verde.
- [ ] **Step 7: Smoke test:** con la base de desarrollo, `uv run python -m docvet` arranca sin errores en la consola. Hacer clics no es parte de esta tarea: la prueba manual le toca al usuario.
- [ ] **Step 8: Commit** `git commit -m "Fase 7b: errores no capturados y avance en el plan"`
