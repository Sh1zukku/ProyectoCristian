# Fase 3 — Clientes y pacientes: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** modelos, servicios con permisos, búsqueda sin acentos y cálculo de edad para clientes y sus animales.

**Architecture:** dos modelos ORM nuevos (`cliente`, `paciente`) con una migración que activa `unaccent`. Hay dos servicios sin Qt (`clientes`, `pacientes`) que siguen las convenciones de la fase 2, más una función pura de edad.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0, Alembic, PostgreSQL (`unaccent`), pydantic v2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-09-fase-3-clientes-pacientes-design.md`

## Global Constraints

- **Convenciones de los servicios:**
  - Reciben `session` y `actor`.
  - Antes de chequear permisos, recargan el actor con `actor_vigente(session, actor)`.
  - Terminan con `flush()` y nunca hacen `commit()`.
  - Completan `created_by` y `updated_by` con `actor.id`.
- **Lectura:** usan `exigir_lectura` (cualquier usuario activo).
- **Permisos de escritura:**
  - Los clientes usan `Permiso.CLIENTES_EDITAR`.
  - Los pacientes usan `Permiso.PACIENTES_EDITAR`.
  - Las bajas y reactivaciones usan el mismo permiso que la edición.
- **Errores:** heredan de `DocVetError`. Las unicidades se detectan con `begin_nested()` y `restriccion_violada`.
- **Esquemas:** los DTOs van en `services/esquemas.py`. Todos los textos opcionales se recortan y, si quedan vacíos, se guardan como `None`.
- **Especie y raza:** son texto libre, sin catálogo.
- **DNI/CUIT:** opcional y único. Se guarda solo con dígitos.
- **Búsqueda:**
  - No distingue mayúsculas ni acentos (`unaccent(lower(...))`).
  - Los teléfonos se comparan solo por dígitos, y solo si el texto tiene 3 dígitos o más.
  - Devuelve como máximo 50 resultados, ordenados por apellido, nombre e id.
- **Calidad:** `uv run ruff check .` y `uv run ruff format --check .` en verde. Toda migración nueva pasa `tests/db/test_migraciones.py`.

## Review Focus

1. **Comodines en la búsqueda:** `%` o `_` en el texto buscado se toman literalmente, no como comodines.
2. **Duplicados en los resultados:** un cliente con dos animales que coinciden con la búsqueda aparece una sola vez.
3. **Edad declarada en fin de mes:** una edad declarada que cae en fin de mes (por ejemplo, 1 año declarado el 29/02/2024) no rompe el cálculo; el día se ajusta al último día del mes.
4. **Textos vacíos:** un DNI o un texto opcional hecho solo de espacios se guarda como `None` y no choca con la unicidad.
5. **DNI repetido al editar:** editar un cliente poniéndole el DNI de otro lanza `ClienteDuplicado`, igual que en el alta.

---

## Estructura de archivos

| Archivo | Responsabilidad |
|---|---|
| `src/docvet/models/cliente.py` | Modelo `Cliente`, constante `UQ_DNI_CUIT` |
| `src/docvet/models/paciente.py` | Modelo `Paciente`, enum `Sexo`, constante `CK_EDAD_UNICA` |
| `src/docvet/models/__init__.py` | Exportar `Cliente`, `Paciente`, `Sexo` |
| `migrations/versions/20261209_<rev>_clientes_y_pacientes.py` | Extensión `unaccent` y las dos tablas |
| `src/docvet/services/edad.py` | `Edad`, `calcular_edad` (pura, sin BD) |
| `src/docvet/services/esquemas.py` | `DatosCliente`, `DatosPaciente` |
| `src/docvet/services/clientes.py` | CRUD, baja, reactivación y búsqueda de clientes |
| `src/docvet/services/pacientes.py` | CRUD, baja, reactivación y fallecimiento de pacientes |
| `src/docvet/errores.py` | `ClienteDuplicado` |
| `tests/db/test_modelo_cliente_paciente.py` | Restricciones de la BD |
| `tests/services/test_edad.py`, `test_clientes.py`, `test_busqueda_clientes.py`, `test_pacientes.py` | Tests |
| `tests/services/conftest.py` | Fixtures `con_permisos`, `cliente`, `DATOS_CLIENTE` |

---

### Task 1: Modelos `Cliente` y `Paciente` y su migración

**Files:**
- Create: `src/docvet/models/cliente.py`, `src/docvet/models/paciente.py`, `tests/db/test_modelo_cliente_paciente.py`, la migración
- Modify: `src/docvet/models/__init__.py`

**Interfaces:**
- **Produce:**
  - `Cliente`:
    - Columnas obligatorias: `id`, `nombre: str` (`String(120)`), `apellido: str` (`String(120)`).
    - Columnas opcionales:
      - `dni_cuit: str | None` (`String(20)`, unique, nombre `UQ_DNI_CUIT = "uq_cliente_dni_cuit"`),
      - `observaciones: str | None` (`Text`),
      - `calle`, `numero`, `localidad`, `provincia`, `cp`, `telefono`, `telefono_alternativo`, `correo` (todas `str | None`, `String(120)`, salvo `cp` (`String(10)`) y `correo` (`String(254)`)).
    - `activo: bool` (`server_default` true), `motivo_baja: str | None` (`Text`).
    - `pacientes: list[Paciente]` (`back_populates="cliente"`, ordenados por `Paciente.nombre`).
    - Mixins: `TimestampMixin`, `AuditoriaMixin`.
  - `Sexo(StrEnum)`: `MACHO="macho"`, `HEMBRA="hembra"`, `DESCONOCIDO="desconocido"`.
  - `Paciente`:
    - Identificación: `id`, `cliente_id` (FK `cliente.id`, index), `nombre: str` (`String(120)`), `especie: str` (`String(60)`), `raza: str | None`, `color: str | None`.
    - Sexo y castración: `sexo: Sexo` (guardado como `String(20)` con CHECK `ck_paciente_sexo_valido`, `server_default` `'desconocido'`), `castrado: bool | None`.
    - Edad: `fecha_nacimiento: date | None`, `edad_declarada_anios: int | None`, `edad_declarada_meses: int | None`, `edad_declarada_fecha: date | None`.
    - Estado: `activo: bool` (`server_default` true), `motivo_baja: str | None`, `fallecido: bool` (`server_default` false).
    - `cliente: Cliente`.
    - Mixins: `TimestampMixin`, `AuditoriaMixin`.
  - CHECKs de `paciente` (los nombres pasan por la `NAMING_CONVENTION`, así que se declaran solo con la parte final):
    - `CK_EDAD_UNICA = "ck_paciente_edad_unica"`: no puede haber `fecha_nacimiento` y edad declarada a la vez.
    - `ck_paciente_meses_validos`: `edad_declarada_meses` es NULL o está entre 0 y 11.

- [ ] **Step 1: Write the failing tests** en `tests/db/test_modelo_cliente_paciente.py`. Cada test inserta con `db_session` y hace `flush()`.
  - `test_un_cliente_con_animales_se_guarda_y_se_lee`: crea un cliente con dos pacientes y verifica que `cliente.pacientes` devuelve los nombres ordenados.
  - `test_el_dni_cuit_no_se_repite`: dos clientes con `dni_cuit="20123456789"` lanzan `IntegrityError`, y `restriccion_violada(e) == UQ_DNI_CUIT`.
  - `test_varios_clientes_sin_dni_conviven`: dos clientes con `dni_cuit=None` se guardan sin error.
  - `test_paciente_no_admite_fecha_de_nacimiento_y_edad_declarada`: lanza `IntegrityError` con `restriccion_violada(e) == CK_EDAD_UNICA`.
  - `test_paciente_rechaza_sexo_invalido`: un `INSERT` con SQL crudo y `sexo='otro'` lanza `IntegrityError`.
  - `test_el_paciente_nuevo_esta_activo_y_no_fallecido`: verifica los valores por defecto.
  - `test_unaccent_esta_disponible`: `SELECT unaccent('Pérez')` devuelve `'Perez'`.
- [ ] **Step 2: Run** `uv run pytest tests/db/test_modelo_cliente_paciente.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3: Implement los modelos** y exportarlos en `models/__init__.py`. Usar `Enum(Sexo, native_enum=False, length=20, validate_strings=True, create_constraint=True, name="sexo_valido", values_callable=lambda e: [m.value for m in e])` o un `String(20)` con `CheckConstraint`; lo importante es que el CHECK quede en la BD.
- [ ] **Step 4: Generate the migration** con `uv run alembic revision --autogenerate -m "clientes y pacientes"`.
  - Renombrar el archivo al formato `20261209_<rev>_clientes_y_pacientes.py`, como los existentes.
  - Agregar a mano `op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")` al principio de `upgrade()` y `op.execute("DROP EXTENSION IF EXISTS unaccent")` al final de `downgrade()`.
- [ ] **Step 5: Run** `uv run pytest tests/db -v`. Expected: todo en verde, incluido `test_las_migraciones_dejan_el_esquema_igual_a_los_modelos`.
- [ ] **Step 6: Commit** `git commit -m "Fase 3: modelos de clientes y pacientes"`.

### Task 2: Cálculo de edad

**Files:**
- Create: `src/docvet/services/edad.py`, `tests/services/test_edad.py`

**Interfaces:**
- **Consume:** `Paciente` (solo los atributos `fecha_nacimiento`, `edad_declarada_*`). Para los tests alcanza con `Paciente(...)` sin persistir.
- **Produce:**
  - `@dataclass(frozen=True) class Edad: anios: int; meses: int`.
  - `calcular_edad(paciente: Paciente, hoy: date) -> Edad | None`.
  - `restar_meses(fecha: date, meses: int) -> date` (helper público, reutilizable): resta meses y ajusta el día al último del mes si no existe.

**Algoritmo:**
1. Determinar la fecha de nacimiento:
   - Si hay `fecha_nacimiento`, se usa esa.
   - Si no, y hay edad declarada, se estima: `nacimiento = restar_meses(edad_declarada_fecha, anios * 12 + (meses or 0))`.
   - Si no hay ninguna de las dos, se devuelve `None`.
2. Calcular los meses completos: `total = (hoy.year - nac.year) * 12 + (hoy.month - nac.month) - (1 if hoy.day < nac.day else 0)`.
3. Armar el resultado: `Edad(total // 12, total % 12)`. Si `total < 0`, el resultado es `Edad(0, 0)`.

- [ ] **Step 1: Write the failing tests**
  - `test_edad_desde_fecha_de_nacimiento`: con nacimiento el 15/03/2020 y hoy el 09/12/2026, da `Edad(6, 8)`.
  - `test_edad_el_dia_del_cumpleanios`: con nacimiento el 09/12/2020 y hoy el 09/12/2026, da `Edad(6, 0)`.
  - `test_edad_declarada_avanza_con_el_tiempo`: con 2 años y 3 meses declarados el 01/06/2025, y hoy el 09/12/2026, da `Edad(3, 9)`.
  - `test_edad_declarada_sin_meses`: con `meses=None`, se toma como 0.
  - `test_edad_declarada_el_29_de_febrero`: con 1 año declarado el 29/02/2024, la fecha estimada es el 28/02/2023, y con hoy el 28/02/2025 da `Edad(2, 0)`.
  - `test_sin_datos_de_edad_devuelve_none`.
  - `test_restar_meses_ajusta_fin_de_mes`: `restar_meses(date(2026, 3, 31), 1) == date(2026, 2, 28)`.
- [ ] **Step 2: Run** `uv run pytest tests/services/test_edad.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `edad.py`. Usar `calendar.monthrange` para el último día del mes, sin dependencias nuevas.
- [ ] **Step 4: Run** el mismo comando. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 3: cálculo de edad del paciente"`.

### Task 3: Servicio de clientes (alta, edición, baja y lectura)

**Files:**
- Create: `src/docvet/services/clientes.py`, `tests/services/test_clientes.py`
- Modify: `src/docvet/services/esquemas.py`, `src/docvet/errores.py`, `tests/services/conftest.py`

**Interfaces:**
- **Consume:** `Cliente`, `UQ_DNI_CUIT` (Task 1).
- **Produce:**
  - `class ClienteDuplicado(DocVetError)` en `errores.py`.
  - `TextoOpcional` en `esquemas.py`: un `Annotated` con un `BeforeValidator` que recorta y convierte `""` en `None`.
  - `DatosCliente(BaseModel, frozen)` en `esquemas.py`:
    - Obligatorios: `nombre: Nombre`, `apellido: Nombre`.
    - Opcionales (todos `= None`): `dni_cuit`, `observaciones`, `calle`, `numero`, `localidad`, `provincia`, `cp`, `telefono`, `telefono_alternativo`, `correo`.
    - Validaciones:
      - `dni_cuit` se normaliza a solo dígitos; queda en `None` si no tiene dígitos, y si tiene más de 11 lanza `ValidationError`.
      - `correo` debe cumplir `^[^@\s]+@[^@\s]+\.[^@\s]+$`.
  - En `services/clientes.py`:
    - `crear_cliente(session, actor, datos: DatosCliente) -> Cliente`
    - `editar_cliente(session, actor, cliente_id: int, datos: DatosCliente) -> Cliente`: reemplaza todos los campos de datos y no toca `activo` ni `motivo_baja`.
    - `dar_de_baja_cliente(session, actor, cliente_id: int, motivo: str | None = None) -> Cliente`: recorta el motivo y lo guarda como `None` si queda vacío.
    - `reactivar_cliente(session, actor, cliente_id: int) -> Cliente`: deja `motivo_baja` en `None`.
    - `obtener_cliente(session, actor, cliente_id: int) -> Cliente`: lanza `NoEncontrado` si no existe y devuelve también los inactivos.
- **Fixtures** en `tests/services/conftest.py`:
  - `DATOS_CLIENTE = DatosCliente(nombre="María", apellido="Pérez", telefono="351 555-1234")`.
  - `con_permisos(db_session, propietario, empleado) -> Callable[..., Usuario]`: asigna permisos al empleado vía `asignar_permisos` y lo devuelve.
  - `cliente(db_session, propietario) -> Cliente`: lo crea con `DATOS_CLIENTE`.

- [ ] **Step 1: Write the failing tests** en `tests/services/test_clientes.py`.
  - `test_crear_cliente_con_permiso_registra_auditoria`: el empleado con `CLIENTES_EDITAR` lo crea y `created_by == updated_by == empleado.id`.
  - `test_crear_cliente_sin_permiso_lanza_permiso_denegado`: un empleado sin permisos recibe `PermisoDenegado`.
  - `test_el_propietario_crea_clientes_sin_permisos_asignados`.
  - `test_el_dni_se_guarda_solo_con_digitos`: `"20-12345678-9"` se guarda como `"20123456789"`.
  - `test_dni_repetido_lanza_cliente_duplicado_y_la_sesion_sigue_usable`: después del error se puede crear otro cliente.
  - `test_editar_con_el_dni_de_otro_cliente_lanza_cliente_duplicado` (Review Focus 5).
  - `test_textos_vacios_se_guardan_como_none` (Review Focus 4): con `dni_cuit="  "` y `correo=""` quedan en `None`, y dos clientes así no chocan.
  - `test_correo_invalido_lanza_validation_error`: `DatosCliente(..., correo="sin-arroba")`.
  - `test_editar_cliente_reemplaza_los_datos_y_actualiza_updated_by`.
  - `test_dar_de_baja_con_motivo_y_reactivar`: con motivo `"Se mudó"`, queda `activo is False`; al reactivar, `activo is True` y `motivo_baja is None`.
  - `test_dar_de_baja_sin_motivo`: queda `motivo_baja is None`.
  - `test_obtener_cliente_inexistente_lanza_no_encontrado`.
  - `test_un_usuario_dado_de_baja_no_puede_leer_clientes`: `obtener_cliente` con un empleado dado de baja lanza `PermisoDenegado`.
  - `test_el_permiso_quitado_desde_otra_pc_rige_de_inmediato`: se asigna el permiso, se quita con `asignar_permisos(..., [])` y se usa el objeto viejo del empleado; el resultado es `PermisoDenegado`.
- [ ] **Step 2: Run** `uv run pytest tests/services/test_clientes.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `DatosCliente`, `ClienteDuplicado` y `services/clientes.py`.
  - Hay que aplicar el patrón `flush()` + `begin_nested()` de `crear_usuario` tanto en el alta como en la edición.
  - Para `_exigir`, usar `actor_vigente` + `exigir_permiso` / `exigir_lectura`.
- [ ] **Step 4: Run** `uv run pytest tests/services -v`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 3: servicio de clientes"`.

### Task 4: Búsqueda de clientes

**Files:**
- Modify: `src/docvet/services/clientes.py`
- Create: `tests/services/test_busqueda_clientes.py`

**Interfaces:**
- **Consume:** `Cliente`, `Paciente`, `crear_cliente` (Task 3). Los pacientes de los tests se crean directamente con el ORM, porque el servicio de pacientes es de la Task 5.
- **Produce:** `buscar_clientes(session, actor, texto: str, *, incluir_inactivos: bool = False, limite: int = 50) -> list[Cliente]`.

**Consulta:**
- **Texto vacío o solo espacios:** sin filtro; aplica `incluir_inactivos`, el orden y el límite.
- **Patrón:** `%` + el texto con `\`, `%` y `_` escapados + `%`. La comparación es `func.unaccent(func.lower(col)).like(func.unaccent(func.lower(patron)), escape="\\")`.
- **Columnas:** `Cliente.apellido`, `Cliente.nombre` y, con un `EXISTS` sobre `Paciente`, `Paciente.nombre`.
- **Teléfonos:** si el texto tiene 3 dígitos o más, también se compara `func.regexp_replace(col, r"\D", "", "g").like(f"%{digitos}%")` para `telefono` y `telefono_alternativo`.
- **Duplicados:** usar `EXISTS` y no `JOIN`, así ningún cliente aparece repetido.
- **Orden y límite:** `apellido`, `nombre`, `id`, y `limit(limite)`.

- [ ] **Step 1: Write the failing tests**
  - `test_busca_por_apellido_sin_distinguir_acentos_ni_mayusculas`: el texto `"perez"` encuentra a "Pérez".
  - `test_busca_por_nombre_parcial`: `"marí"` encuentra a "María".
  - `test_busca_por_nombre_de_mascota`: `"firulais"` encuentra al dueño de "Firulais".
  - `test_un_cliente_con_dos_mascotas_que_coinciden_aparece_una_vez` (Review Focus 2).
  - `test_busca_por_telefono_ignorando_simbolos`: `"5551234"` encuentra a `"351 555-1234"`, y `"555-12"` también.
  - `test_menos_de_tres_digitos_no_busca_por_telefono`: `"35"` no encuentra a un cliente que solo coincide por teléfono.
  - `test_comodines_se_toman_literales` (Review Focus 1): `"%"` no devuelve todos los clientes, y `"a_b"` no encuentra a "axb".
  - `test_los_clientes_dados_de_baja_no_aparecen_salvo_que_se_pida`.
  - `test_texto_vacio_devuelve_los_activos_ordenados_con_limite`: con 3 clientes y `limite=2` devuelve los 2 primeros por apellido.
  - `test_cualquier_usuario_activo_puede_buscar`: un empleado sin permisos puede buscar.
- [ ] **Step 2: Run** `uv run pytest tests/services/test_busqueda_clientes.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `buscar_clientes`.
- [ ] **Step 4: Run** el mismo comando. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Fase 3: búsqueda de clientes sin acentos"`.

### Task 5: Servicio de pacientes

**Files:**
- Create: `src/docvet/services/pacientes.py`, `tests/services/test_pacientes.py`
- Modify: `src/docvet/services/esquemas.py`

**Interfaces:**
- **Consume:** `Paciente`, `Sexo` (Task 1); `calcular_edad` (Task 2); `obtener_cliente`, la fixture `cliente` y `con_permisos` (Task 3).
- **Produce:**
  - `DatosPaciente(BaseModel, frozen)` en `esquemas.py`:
    - Campos: `nombre: Nombre`, `especie: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]`, `raza: TextoOpcional = None`, `color: TextoOpcional = None`, `sexo: Sexo = Sexo.DESCONOCIDO`, `castrado: bool | None = None`, `fecha_nacimiento: date | None = None`, `edad_declarada_anios: int | None = Field(None, ge=0, le=40)`, `edad_declarada_meses: int | None = Field(None, ge=0, le=11)`, `edad_declarada_fecha: date | None = None`.
    - Validador de modelo, que rechaza tres casos:
      - que haya `fecha_nacimiento` y edad declarada a la vez;
      - una edad declarada sin `edad_declarada_anios` o sin `edad_declarada_fecha`;
      - un `fecha_nacimiento` o `edad_declarada_fecha` posterior a `date.today()`.
  - En `services/pacientes.py`:
    - `crear_paciente(session, actor, cliente_id: int, datos: DatosPaciente) -> Paciente`: lanza `OperacionNoPermitida` si el cliente está dado de baja, y `NoEncontrado` si no existe.
    - `editar_paciente(session, actor, paciente_id: int, datos: DatosPaciente) -> Paciente`
    - `dar_de_baja_paciente(session, actor, paciente_id: int, motivo: str | None = None) -> Paciente`
    - `reactivar_paciente(session, actor, paciente_id: int) -> Paciente`
    - `marcar_fallecido(session, actor, paciente_id: int, fallecido: bool = True) -> Paciente`: con `False` corrige una marca hecha por error.
    - `obtener_paciente(session, actor, paciente_id: int) -> Paciente`
    - `listar_pacientes(session, actor, cliente_id: int, *, incluir_inactivos: bool = True) -> list[Paciente]`: ordena por nombre e id. Por defecto incluye los inactivos, porque la ficha del cliente los muestra marcados.

- [ ] **Step 1: Write the failing tests** en `tests/services/test_pacientes.py`.
  - `test_crear_paciente_con_permiso_registra_auditoria`: con `PACIENTES_EDITAR`, especie `"Canino"` y raza `"Caniche"`.
  - `test_crear_paciente_sin_permiso_lanza_permiso_denegado`: el empleado tiene solo `CLIENTES_EDITAR`, no `PACIENTES_EDITAR`.
  - `test_especie_y_raza_son_texto_libre`: con especie `"Hurón"`, se guarda tal cual.
  - `test_especie_vacia_lanza_validation_error`.
  - `test_no_se_agregan_animales_a_un_cliente_dado_de_baja`: lanza `OperacionNoPermitida`.
  - `test_crear_paciente_para_cliente_inexistente_lanza_no_encontrado`.
  - `test_fecha_de_nacimiento_y_edad_declarada_juntas_lanzan_validation_error`.
  - `test_edad_declarada_sin_fecha_lanza_validation_error`.
  - `test_fecha_de_nacimiento_futura_lanza_validation_error`.
  - `test_editar_paciente_reemplaza_datos`: incluye pasar de edad declarada a fecha de nacimiento.
  - `test_dar_de_baja_con_motivo_y_reactivar_paciente`.
  - `test_marcar_fallecido_y_desmarcar`: el paciente sigue `activo` y aparece en `listar_pacientes`.
  - `test_listar_pacientes_puede_excluir_inactivos`.
  - `test_la_edad_de_un_paciente_guardado_se_calcula`: `calcular_edad(paciente, hoy)` sobre un paciente creado por el servicio.
- [ ] **Step 2: Run** `uv run pytest tests/services/test_pacientes.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `DatosPaciente` y `services/pacientes.py`.
- [ ] **Step 4: Run** `uv run pytest -v`. Expected: toda la suite en verde.
- [ ] **Step 5: Commit** `git commit -m "Fase 3: servicio de pacientes"`.

### Task 6: Cierre de la fase

**Files:**
- Modify: `docs/PLAN.md`

- [ ] **Step 1: Run** `uv run ruff check . && uv run ruff format --check . && uv run pytest --cov=docvet`. Expected: sin errores de ruff y todos los tests en verde.
- [ ] **Step 2: Marcar la fase 3** como `✅ ... (completado <fecha>)` en `docs/PLAN.md`, con notas breves para las fases siguientes:
  - `calcular_edad` vive en `services/edad.py`;
  - `TextoOpcional` vive en `esquemas.py`;
  - la búsqueda usa `unaccent`;
  - las fases 4 a 6 deben exigir que el paciente exista, con `obtener_paciente`.
- [ ] **Step 3: Commit** `git commit -m "Fase 3: marcar como completada en el plan"`.
