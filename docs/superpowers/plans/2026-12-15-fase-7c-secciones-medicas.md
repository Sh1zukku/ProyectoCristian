# Fase 7c — Interfaz: secciones médicas — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que desde la ficha del animal se puedan consultar, cargar, editar y anular los registros de Sanidad, Historia clínica y Estudios (con sus archivos), respetando los permisos. Con esto se completa la fase 7.

**Architecture:**
- **Secciones:** Sanidad, Historia clínica y Estudios reemplazan a las secciones provisorias de `FichaAnimal.secciones`. Cada una es una `SeccionAnimal[D]`, que hereda de `Ficha[D]`: lee sus propios datos, se recarga sola y muestra los errores de recarga en su `estado`.
- **Consulta:** se escribe en una `ConsultaPestana`, una pestaña más de la sesión, para poder mirar el historial al mismo tiempo. Es un borrador: no se recarga sola y define `tiene_cambios()`.
- **Sanidad:** una sola tabla y un solo diálogo genéricos, configurados con un `TipoSanitario` por cada tipo de registro.
- **Archivos:** elegir, abrir y guardar pasan por un protocolo `Archivos` en `ContextoApp`, como los modales pasan por `Avisos`. Los tests lo reemplazan.

**Tech Stack:** Python 3.12, PySide6 6.12, pytest-qt 4.5, SQLAlchemy 2.0, pydantic v2 y PostgreSQL 16.

**Spec:** `docs/superpowers/specs/2026-12-14-fase-7-interfaz-design.md`. Es la sub-fase 7c de "Entregas": "Ficha del animal" (Sanidad, Historia clínica y Estudios), "Pestaña de consulta" y "Acceso a datos desde la interfaz".

## Global Constraints

- **Rama:** `fase-7c-secciones-medicas`, creada desde `master` después del merge del PR #7.
- **Capas:** la interfaz llama a `services/sanidad.py`, `services/clinica.py`, `services/estudios.py` y `services/adjuntos.py`, **sin modificarlos**, y no arma consultas ORM. Fuera de la sesión no se toca ninguna relación que `leer` no haya cargado (`consulta.veterinario` y `estudio.consulta` son perezosas: hay que leerlas adentro).
- **Acciones:** todas van por `SesionUsuario.intentar` o `Ficha.ejecutar`. Lo que guarda emite `sesion.datos_modificados`.
- **Modales:** pasan por `contexto.avisos`, y los de archivos por `contexto.archivos`. Las recargas automáticas nunca abren un modal. Ningún test abre un modal real: se reemplaza el método `abrir_*` con `monkeypatch` y el diálogo se prueba aparte.
- **Permisos en pantalla:** sin permiso, el botón se **oculta**. Con permiso, pero en un estado que no lo admite, se **deshabilita**. En los tests se comprueba con `boton.isHidden()` y `boton.isEnabled()`.
  - Cargar y editar: `SANIDAD_EDITAR`, `CLINICA_EDITAR` y `ESTUDIOS_EDITAR`. Exige el animal activo.
  - Anular: `REGISTROS_ANULAR`. Se permite con el animal dado de baja.
  - Eliminar un archivo: solo `sesion.actor.es_propietario`.
- **Anulados:** ocultos salvo que se marque la casilla. Se ven tachados y con su motivo. Un registro anulado no se edita ni se vuelve a anular.
- **Animal fallecido:** los campos de fecha del registro arrancan en la fecha de fallecimiento y no pasan de ella.
- **Textos:** castellano rioplatense con voseo, sin trazas. Fechas `dd/mm/aaaa`. Los decimales se muestran con coma y se aceptan con coma o punto. Lo que cargan los usuarios se muestra como texto plano (`etiqueta_valor`), y en títulos y botones con `sin_atajo`.
- **Tests:** con la base levantada (`docker compose up -d`), `export VIRTUAL_ENV= && uv run pytest`. `uv run ruff check` y `uv run ruff format --check` en verde antes de cada commit.

## Review Focus

1. **El veterinario de una consulta vieja ya no es veterinario o fue dado de baja:** al editar, sigue elegido y guardar no lo cambia. No se preselecciona otro en silencio. Test en la tarea 4.
2. **La recarga automática no le saca el lugar al que está leyendo:** al volver el foco a la ventana se conservan la fila elegida y el desplazamiento del detalle. Tests en las tareas 2, 5 y 6.
3. **Pasar con la rueda del mouse por encima de un selector o de una fecha no cambia el valor.** En un formulario largo, cambiaría el dato sin que nadie lo note. Test en la tarea 2.
4. **Un archivo adjunto que es un programa** (`.exe`, `.bat` o `informe.pdf.exe`): "Abrir" no lo ejecuta, solo se puede descargar. Tests en la tarea 7.
5. **Se agregan varios archivos y uno falla** (muy grande, repetido o ilegible): los demás se guardan igual y un único aviso dice cuáles fallaron y por qué. Test en la tarea 7.

## Decisiones de este plan

- Un borrador de consulta nueva por animal: "+ Nueva consulta" activa el que ya está abierto.
- Después de guardar una consulta se cierra su pestaña y queda activa la ficha del animal.
- El estado de cada sistema son botones de opción y no una lista desplegable: un solo clic por sistema.
- "Mostrar anulados" de Estudios vale también para los archivos. Los archivos de un estudio anulado se ven todos.
- "Abrir" acepta solo una lista fija de extensiones conocidas. El resto se descarga.
- Fuera de este plan: mostrar el motivo de baja en la ficha del animal y la consulta extra por cliente del buscador (pendientes menores del PR #7).

---

### Task 1: Avisos en castellano, conflictos y marca de cambios

**Files:**
- Modify: `src/docvet/app.py`, `src/docvet/ui/avisos.py`, `src/docvet/ui/errores.py`, `src/docvet/ui/sesion_usuario.py`, `tests/ui/soporte.py`
- Test: `tests/ui/test_app.py`, `tests/ui/test_avisos.py`, `tests/ui/test_errores.py`, `tests/ui/test_sesion_usuario.py`

**Interfaces:**
- Produces:
  - `app.instalar_traduccion(app: QApplication) -> bool`: carga `qtbase` para `QLocale("es_AR")` desde `QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)`, con `app` como padre del `QTranslator`. `main` la llama después de `setStyle`. Hoy los cuadros dicen "Yes", "No" y "OK".
  - `Avisos.confirmar(parent, texto, *, aceptar: str | None = None, rechazar: str | None = None) -> bool`: cambia el texto de los botones Sí y No. El botón por defecto sigue siendo el de rechazar.
  - `SesionUsuario.intentar(accion, *, mostrar=None, al_error: Callable[[Exception], None] | None = None)`: `al_error` corre después de `mostrar` y de la revisión por `PermisoDenegado`.
  - `SesionUsuario.confirmar_recarga(parent: QWidget, error: Exception) -> bool`: pregunta con `f"{error}\n\nSi recargás, se pierden los cambios que hiciste acá."` y los botones "Recargar" y "Seguir editando".
  - `SesionUsuario.cerrada: bool`, propiedad que lee `_cerrada`.
  - `SesionUsuario.titular` antepone `"● "` si la pestaña tiene cambios. `_titulo` lo quita para los avisos.
  - `errores._campo` busca primero las dos primeras partes de `loc` (`"sistemas.ojos"`) en `etiquetas`, y después `loc[0]`. Un `value_error` con una etiqueta de dos partes sale como `"Ojos: Indicá los hallazgos del sistema anormal."`. Los demás `value_error` no cambian.
  - `errores`: `decimal_max_places` → `"{campo}: tiene como máximo {n} decimales."`, y `finite_number` → `"{campo}: tiene que ser un número."`.
  - `AvisosFalsos.botones: list[tuple[str | None, str | None]]`, los pares `(aceptar, rechazar)` de cada confirmación.

- [x] **Step 1: Write the failing tests**

```python
# tests/ui/test_app.py — el test quita el traductor al final
def test_los_botones_de_qt_salen_en_castellano(qapp):
    # tras instalar_traduccion(qapp), un QMessageBox con Yes|No|Cancel:
    # textos sin "&" == {"Sí", "No", "Cancelar"}

# tests/ui/test_avisos.py — capturando el cuadro como en los tests que ya hay
def test_confirmar_con_textos_propios(...):
    # confirmar(None, "x", aceptar="Recargar", rechazar="Seguir editando")
    # → esos textos en los botones, y el botón por defecto es "Seguir editando"

# tests/ui/test_errores.py
def test_error_dentro_de_un_sistema_nombra_al_sistema():
    with pytest.raises(ValidationError) as info:
        DatosConsulta(fecha_consulta=date.today(), veterinario_id=1, motivo_consulta="x",
                      sistemas={SistemaCorporal.OJOS: {"estado": "anormal", "hallazgos": " "}})
    assert traducir_validacion(info.value, {"sistemas.ojos": "Ojos"}) == [
        "Ojos: Indicá los hallazgos del sistema anormal."]

def test_decimales_de_mas_y_valores_no_finitos():
    # peso_kg="12.5555" → "Peso (kg): tiene como máximo 3 decimales."
    # peso_kg="NaN" → "Peso (kg): tiene que ser un número."

# tests/ui/test_sesion_usuario.py
def test_titular_marca_los_cambios_y_los_avisos_no_la_repiten(qtbot, ventana, propietario):
    sesion = ventana.abrir(propietario)
    falsa = PestanaFalsa(cambios=True)
    sesion.abrir_pestana("x", "Toby · Consulta nueva", lambda: falsa)
    sesion.titular(falsa, "Toby · Consulta nueva")
    assert sesion.pestanas.tabText(0) == "● Toby · Consulta nueva"
    assert sesion.titulos_con_cambios() == ["Toby · Consulta nueva"]

def test_intentar_avisa_el_error_a_quien_llama(...):
    # acción que lanza ConsultaModificada("x"), mostrar=textos.append, al_error=errores.append
    # → None, textos == ["x"], isinstance(errores[0], ConsultaModificada)

def test_confirmar_recarga(...):
    # avisos.botones == [("Recargar", "Seguir editando")] y devuelve avisos.respuesta_confirmar
```

- [x] **Step 2: Run** `uv run pytest tests/ui/test_app.py tests/ui/test_avisos.py tests/ui/test_errores.py tests/ui/test_sesion_usuario.py -q`. Expected: fallan solo los tests nuevos.
- [x] **Step 3: Implement** con las firmas de arriba.
- [x] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [x] **Step 5: Commit** `git commit -m "Fase 7c: avisos en castellano, conflictos y marca de cambios"`

---

### Task 2: Widgets compartidos y base de las secciones

**Files:**
- Create: `src/docvet/ui/widgets/fecha.py`, `src/docvet/ui/widgets/detalle.py`, `src/docvet/ui/widgets/tabla.py`, `src/docvet/ui/seccion.py`
- Modify: `src/docvet/ui/paciente_dialogo.py` (usa el `campo_fecha` compartido), `src/docvet/ui/ficha_cliente.py` (usa `crear_tabla`), `src/docvet/ui/presentacion.py`
- Test: `tests/ui/test_widgets_medicos.py`, `tests/ui/test_presentacion.py`

**Interfaces:**
- `ui/widgets/fecha.py`:
  - `campo_fecha(hasta: date | None = None) -> QDateEdit`: el `_campo_fecha` actual, movido, con valor y máximo `hasta` (hoy si es `None`) y `sin_rueda`.
  - `leer_fecha(campo: QDateEdit) -> date` y `fijar_fecha(campo: QDateEdit, fecha: date) -> None`.
  - `sin_rueda(widget: QWidget) -> None`: el foco llega solo con clic o Tab (`StrongFocus`), y un filtro de eventos no deja que el widget use la rueda, tampoco con foco: el evento sigue hacia el contenedor.
  - `class CampoFechaOpcional(QWidget)`: casilla más fecha, sin máximo. `valor() -> date | None`, `fijar(fecha: date | None)` y la señal `cambio`. Sin tildar, la fecha está deshabilitada.
- `ui/widgets/detalle.py`:
  - `type Fila = tuple[str, str | None]`: etiqueta y texto. Con texto `None` es un subtítulo.
  - `class PanelDetalle(QScrollArea)`: `mostrar(filas: Sequence[Fila]) -> None` y `filas: list[Fila]`. Usa `etiqueta_valor`. Si las filas son iguales a las que ya muestra, no rearma nada, y así conserva el desplazamiento y lo seleccionado.
- `ui/widgets/tabla.py`:
  - `crear_tabla(columnas: Sequence[str]) -> QTableWidget`: la configuración de `FichaCliente.tabla_animales` (fila completa, selección única, sin edición, última columna estirada).
  - `type FilaTabla = tuple[int, Sequence[str], bool]`: id, textos y si está anulada.
  - `llenar_tabla(tabla: QTableWidget, filas: Sequence[FilaTabla]) -> None`: guarda el id en `UserRole`, tacha las anuladas y conserva la fila elegida (por id) y el desplazamiento. Bloquea las señales de la tabla mientras la llena.
  - `id_elegido(tabla) -> int | None` y `elegir_id(tabla, registro_id: int) -> bool`.
- `ui/seccion.py`: `class SeccionAnimal[D](Ficha[D])`, con `__init__(sesion, paciente_id: int)`. `titulo()` devuelve `""`. Se recarga también la primera vez que se muestra, porque pudo haberse creado mucho antes.
- `ui/presentacion.py`:
  - `formatear_decimal(valor: Decimal) -> str`.
  - `texto_anulacion(registro: AnuladoMixin) -> str`: `"Anulado el 12/12/2026: motivo"`, con la fecha en hora local, o `""`.
  - `resumir(texto: str, largo: int = 80) -> str`: el primer renglón, cortado con `…`.

- [x] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("valor", "texto"), [("12.500", "12,5"), ("10", "10"), ("100", "100"), ("0.0", "0")])
def test_formatear_decimal(valor, texto):
    assert formatear_decimal(Decimal(valor)) == texto

def test_resumir():
    assert resumir("Vómitos\ndesde ayer") == "Vómitos…"
    assert resumir("a" * 81) == "a" * 79 + "…"
    assert resumir("Control") == "Control"

def test_la_rueda_no_cambia_ni_la_fecha_ni_un_combo(qtbot):
    # con y sin foco: un QWheelEvent de 120 a campo_fecha() y a un QComboBox de 3 ítems con
    # sin_rueda → mismo valor, y el evento queda sin aceptar

def test_campo_fecha_hasta_el_fallecimiento(qtbot):
    campo = campo_fecha(date(2026, 12, 1))
    assert leer_fecha(campo) == date(2026, 12, 1)
    assert campo.maximumDate() == QDate(2026, 12, 1)

def test_campo_fecha_opcional(qtbot):
    # arranca en None; fijar(date(2027, 1, 5)) → valor() igual y emite cambio; destildar → None

def test_panel_muestra_texto_plano_y_conserva_el_lugar(qtbot):
    # filas [("Anamnesis", None), ("Motivo", "<b>x</b>"), 60 filas más] → el QLabel del motivo es
    # PlainText; bajar la barra y mostrar() las mismas filas → misma posición; otras filas → 0

def test_tabla_tacha_anuladas_y_conserva_la_elegida(qtbot):
    tabla = crear_tabla(["Fecha", "Nombre"])
    llenar_tabla(tabla, [(7, ("a", "b"), False), (8, ("c", "d"), True)])
    assert tabla.item(1, 0).font().strikeOut() and not tabla.item(0, 0).font().strikeOut()
    elegir_id(tabla, 8)
    llenar_tabla(tabla, [(9, ("n", "n"), False), (7, ("a", "b"), False), (8, ("c", "d"), True)])
    assert id_elegido(tabla) == 8
    llenar_tabla(tabla, [(9, ("n", "n"), False)])
    assert id_elegido(tabla) is None
```

- [x] **Step 2: Run** `uv run pytest tests/ui/test_widgets_medicos.py tests/ui/test_presentacion.py -q`. Expected: FAIL por `ModuleNotFoundError` e `ImportError`.
- [x] **Step 3: Implement** con las firmas de arriba.
- [x] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS (los tests de la 7b no cambian).
- [x] **Step 5: Commit** `git commit -m "Fase 7c: widgets compartidos y base de las secciones"`

---

### Task 3: Sección Sanidad

**Files:**
- Create: `src/docvet/ui/sanidad.py` (sección y tablas), `src/docvet/ui/sanidad_tipos.py` (configuración de los tres tipos), `src/docvet/ui/sanidad_dialogo.py`
- Modify: `src/docvet/ui/ficha_animal.py`, `tests/ui/conftest.py`
- Test: `tests/ui/test_sanidad.py`, `tests/ui/test_sanidad_dialogo.py`

**Interfaces:**
- Consumes: tareas 1 y 2.
- Produces:
  - `sanidad_tipos.TipoSanitario`, una dataclass congelada, con las instancias `VACUNAS`, `ANTIRRABICAS` y `DESPARASITACIONES`. Campos:
    - `titulo` ("Vacunas", "Antirrábica" y "Desparasitaciones") y `nombre` ("la vacuna", "la antirrábica" y "la desparasitación").
    - `modelo`: el DTO.
    - `campos: tuple[Campo, ...]`, con `Campo(nombre, etiqueta, clase)` y `clase` en `"texto" | "fecha" | "fecha_opcional" | "tipo"`.
    - `registrar`, `editar`, `anular`, `obtener` y `listar`: las funciones del servicio.
  - Campos, en el orden del formulario y de las columnas:

    | Tipo | Campos (etiqueta) |
    |---|---|
    | Vacuna | `fecha_aplicacion` (Fecha), `nombre_comercial` (Nombre comercial), `laboratorio` (Laboratorio), `numero_lote` (Lote), `fecha_proxima_dosis` (Próxima dosis) |
    | Antirrábica | `fecha_administracion` (Fecha), `marca_comercial` (Marca comercial), `principio_activo` (Principio activo), `dosis` (Dosis), `fecha_proximo_refuerzo` (Próximo refuerzo) |
    | Desparasitación | `fecha_administracion` (Fecha), `tipo` (Tipo: "Interna" o "Externa"), `marca_comercial` (Marca comercial), `principio_activo` (Principio activo), `dosis` (Dosis), `fecha_proximo_tratamiento` (Próximo tratamiento) |

  - `SanidadDialogo(sesion, tipo: TipoSanitario, *, paciente_id: int, registro_id: int | None = None)`: `campos: dict[str, QWidget]`, `mensaje`, `boton_guardar` y `registro_id` después de guardar. Lee de la base al abrirse: el paciente (por `fecha_fallecimiento`) y, al editar, el registro. Guardar sigue el flujo de `ClienteDialogo`. Títulos: "Agregar: Vacunas" y "Editar: Vacunas".
  - `TablaSanitaria(QGroupBox)`: `tabla` (las columnas de los campos más "Anulación"), `boton_agregar` ("+ Agregar"), `boton_editar` y `boton_anular`.
  - `SeccionSanidad(SeccionAnimal)`: `tablas: dict[str, TablaSanitaria]` por `titulo`, `casilla_anulados` ("Mostrar anulados") y `abrir_dialogo(tipo, registro_id: int | None) -> bool`. La columna "Anulación" se oculta con la casilla sin tildar. Doble clic en una fila equivale a Editar, si está habilitado.
  - `FichaAnimal.sanidad: SeccionSanidad`.
  - Fixture `paciente_fallecido` en `conftest.py`: Toby con `marcar_fallecido` al `2026-12-01`.

- [x] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("tipo", [VACUNAS, ANTIRRABICAS, DESPARASITACIONES], ids=lambda t: t.titulo)
def test_alta_y_edicion(qtbot, contexto, ventana, propietario, paciente, tipo):
    # alta completando todos los campos → aceptado, se relee con tipo.obtener y coincide campo a
    # campo, created_by == propietario.id. Abrir con registro_id → los campos muestran lo guardado;
    # cambiar un texto y borrar la próxima fecha → se guarda, con la próxima en None.

def test_campo_obligatorio_vacio_no_llama_al_servicio(...):
    # vacuna sin nombre → "Nombre comercial: es obligatorio." y registro_id None

def test_proxima_fecha_no_posterior_muestra_el_mensaje(...):
    # "La próxima fecha tiene que ser posterior a la de aplicación."

def test_animal_fallecido_no_pasa_de_su_fecha(..., paciente_fallecido):
    # campos["fecha_aplicacion"]: valor y máximo 01/12/2026

def test_la_seccion_muestra_las_tres_tablas(...):
    # una vacuna cargada por servicio: fila ("12/12/2026", "Quíntuple", "", "", "12/12/2027"), y
    # las otras dos tablas vacías

def test_anular_pide_motivo_y_mostrar_anulados_la_tacha(..., avisos):
    # elegir la fila y anular con respuesta_motivo "Lote equivocado" → 0 filas; con la casilla →
    # 1 fila tachada y "Anulado el …: Lote equivocado"; elegida: editar y anular deshabilitados

def test_anular_cancelado_no_hace_nada(...):           # respuesta_motivo None
def test_anular_sin_motivo_muestra_el_error(...):      # "" → errores == ["Indicá el motivo de la anulación."]
def test_sin_permisos_no_hay_botones(..., empleado):   # los 9 botones isHidden()
def test_solo_anular(..., empleado):                   # con REGISTROS_ANULAR se ve solo "Anular"
def test_animal_dado_de_baja_no_admite_cargas(...):    # agregar y editar deshabilitados, anular habilitado
def test_lo_que_carga_otra_sesion_aparece_al_activar(..., activar):  # alta por servicio → activar() → 1 fila
def test_base_caida_va_al_estado(..., activar):        # sin avisos.errores, y las filas siguen
```

- [x] **Step 2: Run** `uv run pytest tests/ui/test_sanidad.py tests/ui/test_sanidad_dialogo.py -q`. Expected: FAIL (`ModuleNotFoundError`).
- [x] **Step 3: Implement** `sanidad_tipos.py`, el diálogo y la sección, y ponerla como primera pestaña de `FichaAnimal.secciones` en lugar de la provisoria.
- [x] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [x] **Step 5: Commit** `git commit -m "Fase 7c: sección Sanidad"`

---

### Task 4: Pestaña de consulta

**Files:**
- Create: `src/docvet/ui/consulta_pestana.py`, `src/docvet/ui/widgets/examen_sistemas.py`
- Modify: `src/docvet/ui/sesion_usuario.py`, `tests/ui/conftest.py`
- Test: `tests/ui/test_consulta_pestana.py`, `tests/ui/test_examen_sistemas.py`

**Interfaces:**
- Consumes: tareas 1 y 2, y `paciente_fallecido`.
- Produces:
  - `examen_sistemas.ExamenSistemas(QWidget)`:
    - `opciones: dict[SistemaCorporal, dict[EstadoSistema, QRadioButton]]` ("Normal", "Anormal" y "No evaluado") y `hallazgos: dict[SistemaCorporal, QPlainTextEdit]` (dos renglones; Tab pasa al siguiente).
    - `boton_resto_normal` ("Marcar el resto como normal"): cambia solo los que están en "No evaluado".
    - `valores() -> dict[SistemaCorporal, dict[str, object]]`, `fijar(sistemas: Iterable[ConsultaSistema])`, `faltan_hallazgos() -> list[SistemaCorporal]` y la señal `cambio`.
    - Los 12 sistemas van en el orden de `SistemaCorporal`, todos en "No evaluado" al empezar. Un sistema anormal sin hallazgos se ve con borde `COLOR_ERROR` apenas se marca.
  - `consulta_pestana.ETIQUETAS_CONSULTA: dict[str, str]`. Incluye `f"sistemas.{s.value}"` → `s.etiqueta` para los 12.

    | Sub-pestaña | Campos (etiqueta) |
    |---|---|
    | Cabecera | `fecha_consulta` (Fecha), `veterinario_id` (Veterinario) |
    | Anamnesis | `motivo_consulta` (Motivo), `historia` (Historia), `relato_propietario` (Relato del propietario) |
    | Examen | `peso_kg` (Peso (kg)), `temperatura_c` (Temperatura (°C)), `frecuencia_cardiaca` (FC (lat/min)), `frecuencia_respiratoria` (FR (resp/min)), `tllc_seg` (TLLC (s)), `mucosas` (Mucosas), y los sistemas |
    | Evaluación | `diagnosticos_diferenciales` (Diagnósticos diferenciales), `diagnostico_provisorio` (Diagnóstico provisorio), `diagnostico_final` (Diagnóstico final) |
    | Plan | `plan_diagnostico` (Plan diagnóstico), `plan_terapeutico` (Plan terapéutico), `pronostico` (Pronóstico), `indicaciones_propietario` (Indicaciones al propietario), `fecha_control` (Fecha de control) |

  - `ConsultaPestana(sesion, paciente_id: int, consulta_id: int | None = None)`:
    - `campos: dict[str, QWidget]` (`QPlainTextEdit` para los textos largos, `QLineEdit` para las mediciones y las mucosas, `CampoFechaOpcional` para el control), `campo_fecha`, `combo_veterinario`, `examen`, `subpestanas`, `mensaje` y `boton_guardar`. Estos dos últimos están siempre visibles, fuera de las sub-pestañas.
    - `titulo() -> str`: "Toby · Consulta nueva" o "Toby · Consulta 12/12/2026" (la fecha guardada).
    - `valores() -> dict[str, object]`: las mediciones con la coma pasada a punto, o `None` si están vacías.
    - `tiene_cambios() -> bool`: compara `valores()` con lo que había al abrir. Cada cambio llama a `sesion.titular(self, self.titulo())`.
    - `recargar()`: descarta lo escrito y vuelve a leer la consulta y su `version`.
    - Si no puede leer, o no hay ningún veterinario, deshabilita `boton_guardar`. Sin veterinarios el texto es "No hay veterinarios activos. El propietario los define en Usuarios."
    - Veterinario: preselecciona al primero de `listar_veterinarios`. Al editar, elige el de la consulta y, si ya no figura en la lista, lo agrega como "Nombre (ya no está activo como veterinario)".
    - Guardar: si `construir` devuelve errores, los muestra y va a la sub-pestaña del primero (Anamnesis si falta el motivo, Examen si hay `faltan_hallazgos()`). Si sale bien: olvida los cambios, emite `datos_modificados`, cierra su pestaña sin preguntar y llama a `sesion.abrir_paciente(paciente_id)`.
    - Con `ConsultaModificada`: `sesion.confirmar_recarga`. Si acepta, `recargar()`. Si no, el borrador queda intacto.
  - `SesionUsuario.abrir_consulta(paciente_id: int, consulta_id: int | None = None) -> ConsultaPestana`, con las claves `"consulta-nueva:{paciente_id}"` y `"consulta:{consulta_id}"`.
  - Fixture `consulta(contexto, propietario, paciente) -> Consulta`: fecha `2026-12-10`, motivo "Vómitos", peso `Decimal("7.500")`, ojos anormal con "Conjuntivitis" y oídos normal.

- [x] **Step 1: Write the failing tests**

```python
# tests/ui/test_examen_sistemas.py
def test_marcar_el_resto_como_normal_respeta_lo_ya_evaluado(qtbot):
    # ojos anormal con hallazgos y oídos normal → tras el clic, ojos sigue anormal con su texto y
    # los otros 11 quedan en normal

def test_anormal_sin_hallazgos_se_marca_antes_de_guardar(qtbot):
    # marcar ojos anormal → faltan_hallazgos() == [OJOS] y su styleSheet contiene COLOR_ERROR;
    # escribir → [] y sin borde

def test_arranca_todo_en_no_evaluado_y_en_orden(qtbot):
    # list(valores()) == list(SistemaCorporal), todos NO_EVALUADO

# tests/ui/test_consulta_pestana.py
def test_consulta_nueva_completa(qtbot, contexto, ventana, propietario, paciente):
    # completa todos los campos (peso "12,5", temperatura "38.7", control) → guarda y relee:
    # Decimal("12.5"), Decimal("38.7"), created_by, veterinario_id y 12 sistemas.
    # La pestaña se cerró sin confirmaciones y la activa es la ficha del animal.

def test_titulo_y_marca_de_cambios(...):
    # "Toby · Consulta nueva" → escribir el motivo → "● Toby · Consulta nueva" → borrarlo → sin ●

def test_cerrar_con_cambios_pregunta(..., avisos)      # respuesta_confirmar False → sigue abierta
def test_nueva_dos_veces_activa_el_mismo_borrador(...)
def test_preselecciona_al_primer_veterinario(...)

def test_editar_conserva_al_veterinario_que_ya_no_esta(..., consulta, empleado):
    # la consulta es de empleado (veterinario) y después lo dan de baja → el combo lo tiene elegido
    # y currentText() termina en "(ya no está activo como veterinario)"; cambiar la historia y
    # guardar → veterinario_id sigue siendo el de empleado

def test_editar_sin_tocar_nada_no_tiene_cambios(..., consulta)   # el peso se ve "7,5"
def test_sin_motivo_lleva_a_anamnesis(...)             # "Motivo: es obligatorio."
def test_anormal_sin_hallazgos_lleva_al_examen(...)    # "Ojos: Indicá los hallazgos del sistema anormal."
def test_fuera_de_rango(...)                           # temperatura "50" → "Temperatura (°C): está fuera del rango permitido."

def test_conflicto_recargar(..., consulta, avisos):
    # abierta, otro la edita por servicio con historia "Otra" → guardar → avisos.botones ==
    # [("Recargar", "Seguir editando")], historia == "Otra", sin cambios, y ahora sí guarda

def test_conflicto_seguir_editando(..., consulta, avisos):
    # respuesta_confirmar False → el texto propio sigue y la pestaña sigue abierta con cambios

def test_consulta_anulada_mientras_se_edita(...)       # "La consulta está anulada."; el borrador sigue
def test_le_sacan_el_permiso_mientras_escribe(...)     # muestra el error y el borrador sigue
def test_animal_fallecido_arranca_en_su_fecha(..., paciente_fallecido)
def test_sin_veterinarios_no_se_puede_guardar(...)     # definir_veterinario(propietario, False)
def test_la_recarga_de_la_ventana_no_toca_el_borrador(..., activar)
def test_base_caida_al_abrir(...)                      # el error va a mensaje, y guardar deshabilitado
```

- [x] **Step 2: Run** `uv run pytest tests/ui/test_examen_sistemas.py tests/ui/test_consulta_pestana.py -q`. Expected: FAIL (`ModuleNotFoundError`).
- [x] **Step 3: Implement.** El examen va dentro de un `QScrollArea`, y el combo de veterinario y las fechas llevan `sin_rueda`.
- [x] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [x] **Step 5: Commit** `git commit -m "Fase 7c: pestaña de consulta"`

---

### Task 5: Sección Historia clínica

**Files:**
- Create: `src/docvet/ui/historia_clinica.py`
- Modify: `src/docvet/ui/ficha_animal.py`
- Test: `tests/ui/test_historia_clinica.py`

**Interfaces:**
- Consumes: `SesionUsuario.abrir_consulta`, `ETIQUETAS_CONSULTA` y la fixture `consulta`.
- Produces:
  - `filas_consulta(consulta: Consulta) -> list[Fila]`: solo los campos con dato, en el orden y con los subtítulos de la pestaña de consulta. Los sistemas se resumen así:
    - Los anormales, y los normales con hallazgos, en su propia fila: `("Ojos (anormal)", "Conjuntivitis")`.
    - Los demás, en `("Normales", "Oídos")` y `("No evaluados", "Tegumentario, Boca y dientes, …")`. Si no se evaluó ninguno, `("No evaluados", "Todos")`.
    - Una anulada empieza con `("Anulación", texto_anulacion(consulta))`.
  - `SeccionClinica(SeccionAnimal)`: `lista` (tabla con "Fecha", "Motivo" y "Veterinario"), `detalle: PanelDetalle`, `casilla_anulados` ("Mostrar anuladas"), `boton_nueva` ("+ Nueva consulta"), `boton_editar` y `boton_anular`. La lista y el detalle van en un `QSplitter`. Al abrirse, elige la más reciente.
  - `FichaAnimal.clinica: SeccionClinica`.

- [x] **Step 1: Write the failing tests**

```python
def test_filas_de_una_consulta(consulta):
    # exactamente: Fecha, Veterinario, Anamnesis/None, Motivo, Examen/None, Peso (kg) "7,5",
    # ("Ojos (anormal)", "Conjuntivitis"), ("Normales", "Oídos") y "No evaluados" con los otros 10

def test_lista_y_detalle(...)                   # ("10/12/2026", "Vómitos", "Dra. Vet"), elegida, y su detalle
def test_elegir_otra_cambia_el_detalle(...)

def test_al_volver_el_foco_conserva_la_elegida_y_el_lugar(..., activar):
    # dos consultas, elegida la segunda con historia larga y el detalle desplazado; otro carga una
    # tercera por servicio → activar() → 3 filas, la misma elegida y el mismo desplazamiento

def test_nueva_y_editar_abren_la_pestana(...)   # con las claves consulta-nueva:{id} y consulta:{id}
def test_anular_y_mostrar_anuladas(..., avisos) # tachada, detalle con el motivo, editar y anular deshabilitados
def test_permisos_y_animal_dado_de_baja(...)    # igual que en Sanidad, con CLINICA_EDITAR
def test_sin_consultas(...)                     # detalle vacío, y editar y anular deshabilitados
```

- [x] **Step 2: Run** `uv run pytest tests/ui/test_historia_clinica.py -q`. Expected: FAIL.
- [x] **Step 3: Implement** y ponerla como segunda pestaña de `secciones`.
- [x] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [x] **Step 5: Commit** `git commit -m "Fase 7c: sección Historia clínica"`

---

### Task 6: Sección Estudios (sin archivos)

**Files:**
- Create: `src/docvet/ui/estudios.py`, `src/docvet/ui/estudio_dialogo.py`
- Modify: `src/docvet/ui/ficha_animal.py`, `src/docvet/ui/presentacion.py`, `tests/ui/conftest.py`
- Test: `tests/ui/test_estudios.py`, `tests/ui/test_estudio_dialogo.py`

**Interfaces:**
- Consumes: tareas 1 y 2, y las fixtures `consulta` y `paciente_fallecido`.
- Produces:
  - `presentacion.texto_consulta(consulta: Consulta) -> str`: `"10/12/2026 · Vómitos"` (con `resumir`), más `" (anulada)"` si corresponde.
  - `ETIQUETAS_ESTUDIO`: `tipo` (Tipo), `fecha` (Fecha), `descripcion` (Descripción), `interpretacion` (Interpretación) y `consulta_id` (Consulta).
  - `EstudioDialogo(sesion, *, paciente_id: int, estudio_id: int | None = None)`: `combo_tipo`, `campo_fecha`, `campo_descripcion`, `campo_interpretacion`, `combo_consulta`, `mensaje`, `boton_guardar` y `estudio_id` después de guardar.
    - `combo_consulta`: "Sin consulta" y las no anuladas. Si la que ya tenía está anulada, se agrega y sigue elegida. Al editar usa el paciente del estudio leído, que pudo haberse movido.
    - Con `EstudioModificado`: `confirmar_recarga`, igual que en la consulta.
  - `filas_estudio(estudio: Estudio) -> list[Fila]`: los datos, la consulta vinculada, la anulación y, por cada movimiento, `("Movido el 14/12/2026", motivo)`.
  - `SeccionEstudios(SeccionAnimal)`: `lista` (columnas "Fecha", "Tipo" y "Descripción"), `detalle`, `casilla_anulados` ("Mostrar anulados"), `boton_nuevo` ("+ Nuevo estudio"), `boton_editar`, `boton_anular` y `abrir_dialogo(estudio_id: int | None) -> int | None`. Después de un alta, queda elegido el estudio nuevo, listo para sumarle archivos.
  - `FichaAnimal.estudios: SeccionEstudios`. Ya no quedan secciones provisorias: se borran `_SECCIONES` y `_SECCION_PENDIENTE`.
  - Fixture `estudio`: radiografía del `2026-12-10`, descripción "Tórax", vinculada a `consulta`.

- [x] **Step 1: Write the failing tests**

```python
# tests/ui/test_estudio_dialogo.py
def test_alta_con_consulta_vinculada(...)             # se relee: tipo, fecha, descripción y consulta_id
def test_sin_descripcion(...)                         # "Descripción: es obligatorio."
def test_editar_conserva_la_consulta_anulada(...)     # combo en "10/12/2026 · Vómitos (anulada)"; al guardar sigue
def test_no_ofrece_consultas_anuladas_en_un_alta(...)
def test_conflicto_recargar_y_seguir_editando(...)    # parametrizado con respuesta_confirmar
def test_animal_fallecido_arranca_en_su_fecha(...)

# tests/ui/test_estudios.py
def test_lista_y_detalle(..., estudio)                # ("10/12/2026", "Radiografía", "Tórax") y la consulta vinculada
def test_despues_de_un_alta_queda_elegido(...)        # abrir_dialogo con monkeypatch, que devuelve el id
def test_el_detalle_cuenta_los_movimientos(...)       # mover_estudio por servicio → fila con el motivo
def test_al_volver_el_foco_conserva_el_elegido(..., activar)
def test_anular_y_mostrar_anulados(..., avisos)
def test_permisos_y_animal_dado_de_baja(...)          # con ESTUDIOS_EDITAR
```

- [x] **Step 2: Run** `uv run pytest tests/ui/test_estudios.py tests/ui/test_estudio_dialogo.py -q`. Expected: FAIL.
- [x] **Step 3: Implement** con las firmas de arriba.
- [x] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [x] **Step 5: Commit** `git commit -m "Fase 7c: sección Estudios"`

---

### Task 7: Archivos de los estudios

**Files:**
- Create: `src/docvet/ui/archivos.py`, `src/docvet/ui/panel_archivos.py`
- Modify: `src/docvet/ui/contexto.py`, `src/docvet/app.py`, `src/docvet/ui/estudios.py`, `tests/ui/soporte.py`, `tests/ui/conftest.py`
- Test: `tests/ui/test_archivos.py`, `tests/ui/test_panel_archivos.py`

**Interfaces:**
- `ui/archivos.py`:
  - `class Archivos(Protocol)`: `elegir_para_adjuntar(parent) -> list[Path]`, `elegir_destino(parent, nombre: str) -> Path | None` y `abrir(ruta: Path) -> bool`.
  - `ArchivosQt`: `QFileDialog.getOpenFileNames`, `QFileDialog.getSaveFileName` y `QDesktopServices.openUrl(QUrl.fromLocalFile(...))`.
  - `leer_hasta(ruta: Path, max_bytes: int) -> bytes`: lee como mucho `max_bytes + 1` bytes. Alcanza para que el servicio rechace el archivo por tamaño, sin cargar varios GB en memoria.
  - `EXTENSIONES_ABRIBLES: frozenset[str]`: `.pdf .jpg .jpeg .png .gif .bmp .tif .tiff .webp .heic .dcm .txt .csv .rtf .doc .docx .odt .xls .xlsx .ods .mp4 .avi .mov .mkv .wmv .webm .mp3 .wav`. `se_puede_abrir(nombre: str) -> bool` mira la última extensión, sin distinguir mayúsculas.
  - `class Temporales`: `guardar(adjunto_id: int, nombre: str, contenido: bytes) -> Path` y `limpiar()`.
    - Usa `tempfile.TemporaryDirectory(prefix="docvet-", ignore_cleanup_errors=True)`, creado en el primer uso, y una subcarpeta nueva por vez, así no choca con un archivo que sigue abierto.
    - El nombre es `f"{adjunto_id}-{stem[:80]}{extensión}"`: evita los nombres reservados de Windows (`CON.pdf`) y las rutas demasiado largas.
    - `main` llama a `limpiar()` al salir.
  - `formatear_tamano(cantidad: int) -> str`: "512 B", "1,5 KB" y "3,2 MB".
- `ContextoApp` suma `archivos: Archivos` (obligatorio) y `temporales: Temporales = field(default_factory=Temporales)`. `preparar_contexto(settings, avisos, archivos)`.
- `ArchivosFalsos` en `soporte.py`, con la fixture `archivos`: `para_adjuntar: list[Path]`, `destino: Path | None`, `abiertos: list[Path]` y `respuesta_abrir = True`.
- `PanelArchivos(QWidget)`, debajo del detalle del estudio, en `SeccionEstudios.archivos`: `mostrar(estudio: Estudio | None, *, paciente_activo: bool, con_anulados: bool)`, `tabla` ("Archivo", "Tamaño", "Agregado" y "Estado"), `boton_agregar` ("Agregar archivo(s)…"), `boton_abrir`, `boton_descargar` ("Descargar…"), `boton_anular` y `boton_eliminar`. Doble clic equivale a Abrir.
  - **Estado:** `""`, `texto_anulacion(...)` o `"Eliminado el 14/12/2026: motivo"`.
  - **Agregar:** cada archivo en su propia transacción, con `contexto.settings.max_adjunto_bytes`. Al final, un solo aviso: `"No se agregaron estos archivos:\n\nradio.jpg: El archivo supera el máximo de 25 MB."`. Un `OSError` se muestra como "no se pudo leer.". Si en el medio se cierra la sesión (`sesion.cerrada`), corta sin avisar. Emite `datos_modificados` una sola vez, si se agregó alguno.
  - **Abrir:** si `se_puede_abrir` da falso, informa "Por seguridad, DocVet no abre este tipo de archivo. Descargalo si confiás en su origen." y no lo lee. Si `abrir` devuelve falso: "No hay ningún programa para abrir este archivo. Descargalo y abrilo desde la carpeta."
  - **Descargar:** pide el destino, lee y escribe. Un `OSError` muestra "No se pudo guardar el archivo en esa carpeta."
  - **Eliminar:** confirma con `"¿Eliminar «x»? Su contenido no se puede recuperar."` y el botón "Eliminar", y después pide el motivo. Se habilita si el archivo, o su estudio, está anulado y todavía no se eliminó.
  - Abrir y Descargar no requieren permiso. Se deshabilitan solo con un archivo eliminado o sin ninguno elegido.

- [x] **Step 1: Write the failing tests**

```python
# tests/ui/test_archivos.py
@pytest.mark.parametrize(("nombre", "se_abre"), [
    ("placa.JPG", True), ("informe.pdf", True), ("informe.pdf.exe", False),
    ("x.bat", False), ("x.html", False), ("sin_extension", False), ("informe.exe.", False)])
def test_se_puede_abrir(nombre, se_abre):
    assert se_puede_abrir(nombre) is se_abre

def test_leer_hasta_no_lee_de_mas(tmp_path)            # 100 bytes, máximo 10 → 11 bytes
def test_temporales_nombres_dificiles()                # "CON.pdf" y "a"*250+".pdf": existen y conservan ".pdf"
def test_temporales_dos_veces_el_mismo_no_chocan()     # dos rutas distintas
def test_limpiar_borra_la_carpeta()
def test_formatear_tamano()                            # 512, 1536 y 3_355_443

# tests/ui/test_panel_archivos.py
def test_agregar_varios_y_uno_falla(..., archivos, avisos, tmp_path):
    # con max_adjunto_bytes=10: a.txt, grande.txt (11 bytes) y una ruta que no existe → queda
    # 1 archivo, y 1 solo aviso que nombra a los otros dos con su motivo

def test_agregar_cancelado_no_hace_nada(...)
def test_agregar_repetido(...)                         # "a.txt: Ese archivo ya está adjunto a este estudio."
def test_abrir_extrae_el_contenido(...)                # archivos.abiertos[0].read_bytes() == contenido
def test_un_programa_no_se_abre(...)                   # "x.exe" → abiertos == [] y 1 informe

def test_archivo_corrupto_no_se_abre_ni_se_descarga(...):
    # UPDATE directo de estudio_adjunto.sha256 → error "El archivo está dañado: …", abiertos == []
    # y el destino no existe

def test_descargar(..., tmp_path)                      # y con un destino imposible → avisos.errores
def test_anular_y_mostrar_anulados(...)                # desaparece; con la casilla, tachado y con el motivo
def test_eliminar_solo_el_propietario(...)             # empleado con todos los permisos: isHidden()
def test_eliminar_exige_anularlo_antes(...)            # deshabilitado → anular → eliminar → "Eliminado el …", sin abrir ni descargar
def test_estudio_anulado_muestra_sus_archivos_sin_agregar(...)
def test_sin_permisos_se_puede_abrir_y_descargar(..., empleado)
def test_animal_dado_de_baja_no_admite_archivos(...)
def test_sin_estudio_elegido_no_hay_acciones(...)
```

- [x] **Step 2: Run** `uv run pytest tests/ui/test_archivos.py tests/ui/test_panel_archivos.py -q`. Expected: FAIL.
- [x] **Step 3: Implement** con las firmas de arriba.
- [x] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [x] **Step 5: Commit** `git commit -m "Fase 7c: archivos de los estudios"`

---

### Task 8: Mover un estudio a otro animal

**Files:**
- Create: `src/docvet/ui/mover_estudio_dialogo.py`
- Modify: `src/docvet/ui/buscador.py`, `src/docvet/ui/estudios.py`
- Test: `tests/ui/test_mover_estudio_dialogo.py`, `tests/ui/test_estudios.py`

**Interfaces:**
- `buscador.BusquedaClientes(QWidget)`, extraída de `Buscador`: `campo_busqueda`, `casilla_inactivos`, `resultados`, `estado`, `temporizador`, `buscar_ahora()` y `elegido() -> tuple[str, int] | None`. `Buscador` hereda de ella y conserva su interfaz y su comportamiento: "+ Nuevo cliente", abrir fichas y recargarse con las señales de la sesión.
- `MoverEstudioDialogo(sesion, estudio_id: int)`:
  - `etiqueta_estudio` ("Radiografía del 10/12/2026: Tórax", texto plano), `busqueda: BusquedaClientes`, `combo_consulta`, `campo_motivo: QPlainTextEdit`, `mensaje` y `boton_mover` ("Mover").
  - `boton_mover` se habilita solo con un animal elegido. Elegir un cliente no alcanza.
  - Al elegir un animal, `combo_consulta` se rearma con "Sin consulta" y las no anuladas de ese animal, con `texto_consulta`.
  - Guardar llama a `mover_estudio(..., version_esperada=)` con la versión leída al abrir. Con `EstudioModificado`: `confirmar_recarga`, que relee el estudio y conserva el destino y el motivo.
- `SeccionEstudios.boton_mover` ("Mover a otro animal…"): requiere `ESTUDIOS_EDITAR` y un estudio elegido sin anular. Está habilitado aunque el animal de origen esté dado de baja: se está corrigiendo un error. `abrir_mover() -> bool`.

- [x] **Step 1: Write the failing tests**

```python
def test_mover_con_consulta_del_destino(...):
    # otro animal (Mishi, de otro cliente) con una consulta: buscar, elegir, consulta y motivo →
    # el estudio es de Mishi, con esa consulta y un movimiento con el motivo. Aparece en la ficha
    # abierta de Mishi y desaparece de la de Toby.

def test_sin_animal_elegido_no_se_puede_mover(...)     # y con un cliente elegido tampoco
def test_cambiar_de_animal_rearma_las_consultas(...)   # no queda la del anterior
def test_sin_motivo(...)                               # "Indicá el motivo del cambio de paciente."
def test_al_mismo_animal(...)                          # "El estudio ya es de ese paciente."
def test_destino_dado_de_baja(...)                     # el mensaje del servicio
def test_conflicto_recargar_conserva_el_destino(...)
def test_mover_desde_un_animal_dado_de_baja(...)       # boton_mover habilitado
def test_mover_sin_permiso(..., empleado)              # isHidden()
```

- [x] **Step 2: Run** `uv run pytest tests/ui/test_mover_estudio_dialogo.py tests/ui/test_estudios.py -q`. Expected: fallan solo los nuevos.
- [x] **Step 3: Implement.** Primero extraer `BusquedaClientes`, con `tests/ui/test_buscador.py` en verde y sin tocarlo. Después, el diálogo.
- [x] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [x] **Step 5: Commit** `git commit -m "Fase 7c: mover un estudio a otro animal"`

---

### Task 9: Recorrido completo, capturas y documentación

**Files:**
- Create: `tests/ui/test_recorrido.py`
- Modify: `docs/PLAN.md`, `docs/superpowers/specs/2026-12-14-fase-7-interfaz-design.md`, este plan

- [x] **Step 1: Write the test** `test_recorrido_de_la_verificacion_manual`: el recorrido de "Verificación" de `docs/PLAN.md`, desde la interfaz y con los diálogos reales, completados sin `exec()`.
  - Un cliente con 2 animales, una vacuna, una antirrábica, una desparasitación, una consulta completa y un estudio con un PDF y una imagen, que se abren con el contenido correcto.
  - Todo lo carga el empleado con sus permisos. La sesión del propietario lo ve al activar su pestaña, y cada registro tiene el `created_by` del empleado.
- [x] **Step 2: Run** `uv run pytest tests/ui/test_recorrido.py -q`. Expected: PASS. Si falla, hay un defecto en una tarea anterior: corregirlo ahí, con su propio test.
- [x] **Step 3: Capturas** offscreen de las tres secciones, la pestaña de consulta (las cuatro sub-pestañas) y los diálogos, con tema claro y oscuro, a 1200×760. Revisar textos cortados, contraste y alineación. Lo que se corrija lleva test si es comportamiento.
- [x] **Step 4: Run** `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check` y un arranque de `python -m docvet`. Expected: todo en verde y sin errores en el log.
- [x] **Step 5: Update** la documentación:
  - `docs/PLAN.md`: "7c completada", la fase 7 con ✅ y lo que la fase 8 necesita saber (la traducción de Qt y la carpeta de temporales tienen que funcionar en el ejecutable).
  - El spec: tildar la lista de control y anotar las decisiones de este plan.
- [x] **Step 6: Commit** `git commit -m "Fase 7c: recorrido completo y documentación"`. Después, revisión final de la rama y PR a `master`.
