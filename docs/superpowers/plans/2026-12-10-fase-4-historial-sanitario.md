# Fase 4 — Historial sanitario: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** vacunas, antirrábica y desparasitaciones por paciente, con validaciones, anulación lógica y permisos.

**Architecture:** tres modelos ORM en `models/sanidad.py`, que comparten un `AnuladoMixin`, más una migración. Hay un servicio `services/sanidad.py` con cinco funciones por tipo, que comparten helpers privados. Un módulo `services/registros_medicos.py` da las fechas extremas de los registros no anulados de un paciente. `pacientes.py` lo usa para rechazar fallecimientos y fechas de nacimiento incoherentes.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0, Alembic, PostgreSQL, pydantic v2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-fase-4-historial-sanitario-design.md`

## Global Constraints

- **Servicios:**
  - Reciben `session` y `actor` y recargan el actor con `actor_vigente(session, actor)`.
  - Terminan con `flush()` y nunca hacen `commit()`.
  - Completan `created_by` y `updated_by` con `actor.id`.
- **Permisos:**
  - Registrar y editar: `Permiso.SANIDAD_EDITAR`.
  - Anular: `Permiso.REGISTROS_ANULAR`.
  - Obtener y listar: `exigir_lectura`.
- **Errores:**
  - `NoEncontrado`: paciente o registro inexistente.
  - `OperacionNoPermitida`: paciente dado de baja, registro anulado al editar o anular, o fallecimiento anterior a un registro.
  - `DatosInvalidos`: fecha fuera del rango del paciente o motivo de anulación vacío.
  - Los errores de forma o rango de los DTOs son `pydantic.ValidationError`.
- **Fechas:**
  - La fecha de aplicación no puede ser posterior a hoy. La valida el DTO.
  - La próxima fecha tiene que ser estrictamente posterior a la de aplicación. La validan el DTO y un CHECK de la base.
  - La fecha de aplicación tiene que ser mayor o igual a `fecha_nacimiento`, solo si el paciente la tiene cargada (no se calcula con la edad declarada).
  - La fecha de aplicación tiene que ser menor o igual a `fecha_fallecimiento`: el mismo día se permite.
- **Anulados:**
  - Nunca se borran.
  - `listar_*` los excluye salvo `incluir_anulados=True`.
  - `obtener_*` los devuelve.
  - No se editan, y la anulación no se deshace.
- **Validar antes de modificar:** un error no deja cambios pendientes en el objeto.
- **Calidad:** `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest` en verde. `tests/db/test_migraciones.py` valida la migración nueva.
- **Base de test:** si Docker está apagado, ejecutar `docker compose up -d`.

## Review Focus

1. **Anulados y fallecimiento:** un registro anulado con fecha posterior no impide marcar el fallecimiento. Lo pinea un test de la Task 5.
2. **Paciente con edad declarada:** no se valida contra el nacimiento, porque la fecha estimada es aproximada. Lo pinea un test de la Task 3.
3. **Desmarcar el fallecimiento** (`fallecido=False`): nunca se rechaza por los registros. Lo pinea un test de la Task 5.
4. **Edición rechazada:** cuando falla la validación contra el paciente, el registro conserva sus valores. Lo pinea un test de la Task 3.
5. **Paciente dado de baja:** se pueden listar y anular sus registros, aunque no cargar nuevos. Lo pinea un test de la Task 3.

---

## Estructura de archivos

| Archivo | Responsabilidad |
|---|---|
| `src/docvet/db/mixins.py` | `AnuladoMixin`, `check_anulacion()` |
| `src/docvet/models/sanidad.py` | `Vacuna`, `Antirrabica`, `Desparasitacion`, `TipoDesparasitacion` |
| `src/docvet/models/__init__.py` | Exportarlos |
| `migrations/versions/20261210_<rev>_historial_sanitario.py` | Las tres tablas |
| `src/docvet/services/esquemas.py` | `DatosVacuna`, `DatosAntirrabica`, `DatosDesparasitacion` |
| `src/docvet/services/sanidad.py` | 15 funciones públicas + helpers |
| `src/docvet/services/registros_medicos.py` | `rango_fechas_registros` |
| `src/docvet/services/pacientes.py` | Chequeos nuevos en `marcar_fallecido` y `editar_paciente` |
| `tests/services/conftest.py` | Mover ahí `FIRULAIS` y el fixture `paciente` desde `test_pacientes.py` |
| `tests/db/test_modelo_sanidad.py` | Restricciones de la BD |
| `tests/unit/test_esquemas_sanidad.py` | DTOs |
| `tests/services/test_sanidad_vacunas.py` | Reglas comunes, ejercitadas con vacunas |
| `tests/services/test_sanidad_antirrabica_desparasitacion.py` | Los otros dos tipos |
| `tests/services/test_pacientes.py` | Tests nuevos de coherencia de fechas |

---

### Task 1: Mixin de anulación, modelos y migración

**Files:**
- Modify: `src/docvet/db/mixins.py`, `src/docvet/models/__init__.py`
- Create: `src/docvet/models/sanidad.py`, `migrations/versions/20261210_<rev>_historial_sanitario.py`, `tests/db/test_modelo_sanidad.py`

**Interfaces:**
- **Produce:**
  - `AnuladoMixin` con `anulado: bool` (default y server_default false), `motivo_anulacion: str | None` (Text), `anulado_at: datetime | None` (timestamptz) y `anulado_by: int | None` (FK `usuario.id`, con `declared_attr` como `AuditoriaMixin`).
  - `check_anulacion() -> CheckConstraint`, con `name="anulacion_consistente"`. Por la naming convention queda `ck_<tabla>_anulacion_consistente`. Expresión: `anulado = (motivo_anulacion IS NOT NULL AND anulado_at IS NOT NULL)`. Cada modelo lo incluye en su `__table_args__`. No se usa `declared_attr` para `__table_args__`, porque chocaría con los CHECK propios de cada modelo.
- **Produce en `models/sanidad.py`:**
  - `TipoDesparasitacion(StrEnum)`: `INTERNA="interna"` y `EXTERNA="externa"`. Se guarda como en `Sexo` (`native_enum=False`, `create_constraint=True`, `name="tipo_desparasitacion_valido"`, `values_callable`).
  - `Vacuna` (tabla `vacuna`):
    - Obligatorios: `nombre_comercial` (String 120) y `fecha_aplicacion` (date).
    - Opcionales: `laboratorio` y `numero_lote` (String 120), y `fecha_proxima_dosis` (date).
  - `Antirrabica` (`antirrabica`):
    - Obligatorios: `marca_comercial` y `principio_activo` (String 120), `fecha_administracion` (date) y `dosis` (String 60).
    - Opcional: `fecha_proximo_refuerzo`.
  - `Desparasitacion` (`desparasitacion`):
    - Obligatorios: `tipo`, más los mismos obligatorios que `Antirrabica`.
    - Opcional: `fecha_proximo_tratamiento`.
  - Los tres tienen:
    - `id` y `paciente_id` (FK `paciente.id`, `index=True`).
    - Los mixins `TimestampMixin`, `AuditoriaMixin` y `AnuladoMixin`.
    - El CHECK `name="proxima_fecha_posterior"`, con la expresión `<proxima> IS NULL OR <proxima> > <aplicacion>`.
    - La relación `paciente: Mapped[Paciente]`, sin back_populates en `Paciente`.
  - Constantes con los nombres completos de las restricciones, para los tests: `CK_VACUNA_PROXIMA = "ck_vacuna_proxima_fecha_posterior"`, `CK_VACUNA_ANULACION = "ck_vacuna_anulacion_consistente"` y las análogas para `antirrabica` y `desparasitacion`.

- [ ] **Step 1: Escribir los tests de modelo** en `tests/db/test_modelo_sanidad.py`. Crean un `Cliente` y un `Paciente` a mano, como en `test_modelo_cliente_paciente.py`.
  - `test_una_vacuna_se_guarda_con_los_opcionales_vacios`: se guarda con `anulado is False`.
  - `test_proxima_fecha_igual_a_la_aplicacion_viola_el_check`: parametrizado con los tres modelos. Con la misma fecha en los dos campos, `restriccion_violada(error.value) == CK_<TABLA>_PROXIMA`.
  - `test_anulado_sin_motivo_viola_el_check`: parametrizado con los tres modelos. Con `anulado=True` y sin motivo ni fecha, viola `CK_<TABLA>_ANULACION`.
  - `test_motivo_sin_marcar_anulado_viola_el_check`: con el motivo y `anulado_at` cargados pero `anulado=False`, viola `CK_VACUNA_ANULACION`.
  - `test_tipo_de_desparasitacion_invalido_viola_el_check`: un INSERT con `text()` y `tipo='otro'` lanza `IntegrityError`.
- [ ] **Step 2:** correr `uv run pytest tests/db/test_modelo_sanidad.py -v`. Tiene que fallar con un `ImportError`.
- [ ] **Step 3:** implementar el mixin y los modelos, exportar `Vacuna`, `Antirrabica`, `Desparasitacion` y `TipoDesparasitacion` en `models/__init__.py`, y generar la migración con `uv run alembic revision --autogenerate -m "historial sanitario"`. Para que la base de desarrollo esté en head, ejecutar `uv run alembic upgrade head`. Renombrar la migración con el formato `20261210_<rev>_historial_sanitario.py` y revisarla: tiene que tener las tablas, los CHECK con su nombre, los índices y un `downgrade` que borre las tres tablas.
- [ ] **Step 4:** correr `uv run pytest tests/db -v`, incluido `test_migraciones.py`. Tiene que pasar todo.
- [ ] **Step 5:** commit con el mensaje "Fase 4: modelos del historial sanitario y anulación lógica".

### Task 2: DTOs de sanidad

**Files:**
- Modify: `src/docvet/services/esquemas.py`
- Create: `tests/unit/test_esquemas_sanidad.py`

**Interfaces:**
- **Produce:** `DatosVacuna`, `DatosAntirrabica` y `DatosDesparasitacion` (`frozen=True`), con los mismos campos que los modelos salvo `id`, `paciente_id`, la auditoría y la anulación.
  - Los textos obligatorios usan `Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=N)]`, con N = 120, o 60 en `dosis`.
  - Los opcionales usan `_texto_opcional_hasta(120)`.
  - `tipo: TipoDesparasitacion` no tiene default.
  - Las fechas próximas tienen `= None`.
  - Un helper privado `_validar_fechas_sanitarias(aplicacion: date, proxima: date | None) -> None` lanza `ValueError` con estos mensajes:
    - "La fecha de aplicación no puede ser posterior a hoy."
    - "La próxima fecha tiene que ser posterior a la de aplicación."
  - Cada DTO lo llama desde su `model_validator(mode="after")`.

- [ ] **Step 1: Escribir los tests:**
  - `test_vacuna_minima_es_valida`: solo con el nombre y la fecha de hoy; los opcionales quedan en `None`.
  - `test_textos_se_recortan_y_vacios_opcionales_son_none`: `"  Nobivac  "` queda `"Nobivac"`, y `laboratorio="   "` queda `None`.
  - `test_texto_obligatorio_vacio_es_invalido`: parametrizado con `nombre_comercial`, `marca_comercial`, `principio_activo` y `dosis`; el valor `"  "` lanza `ValidationError`.
  - `test_fecha_de_aplicacion_futura_es_invalida`: parametrizado con los tres DTOs; con `date.today() + timedelta(days=1)` lanza `ValidationError`.
  - `test_proxima_fecha_no_posterior_es_invalida`: parametrizado con los tres DTOs y las dos variantes, igual y anterior; lanza `ValidationError`.
  - `test_proxima_fecha_puede_ser_futura`: con una aplicación de hoy y una próxima dentro de un año, es válido.
  - `test_tipo_de_desparasitacion_invalido`: `tipo="otro"` lanza `ValidationError`.
- [ ] **Step 2:** correr `uv run pytest tests/unit/test_esquemas_sanidad.py -v`. Tiene que fallar con un `ImportError`.
- [ ] **Step 3:** implementar los DTOs.
- [ ] **Step 4:** correr el mismo comando. Tiene que pasar.
- [ ] **Step 5:** commit con el mensaje "Fase 4: DTOs del historial sanitario".

### Task 3: Servicio de vacunas y reglas comunes

**Files:**
- Create: `src/docvet/services/sanidad.py`, `tests/services/test_sanidad_vacunas.py`
- Modify: `tests/services/conftest.py` (mover ahí `FIRULAIS` y el fixture `paciente` desde `test_pacientes.py`, e importarlos desde allí)

**Interfaces:**
- **Consume:** los modelos de la Task 1 y los DTOs de la Task 2.
- **Produce:**
  - `registrar_vacuna(session, actor, paciente_id: int, datos: DatosVacuna) -> Vacuna`
  - `editar_vacuna(session, actor, vacuna_id: int, datos: DatosVacuna) -> Vacuna`
  - `anular_vacuna(session, actor, vacuna_id: int, motivo: str) -> Vacuna`
  - `obtener_vacuna(session, actor, vacuna_id: int) -> Vacuna`
  - `listar_vacunas(session, actor, paciente_id: int, *, incluir_anulados: bool = False) -> list[Vacuna]`
- **Helpers privados** (los reutiliza la Task 4):
  - `_paciente_para_cargar(session, paciente_id) -> Paciente`: lanza `NoEncontrado` u `OperacionNoPermitida` si el paciente está dado de baja.
  - `_validar_fecha_en_vida(paciente, fecha) -> None`: lanza `DatosInvalidos`.
  - `_registro_editable(session, modelo, registro_id)`: lanza `NoEncontrado`, u `OperacionNoPermitida` si el registro está anulado.
  - `_anular(session, modelo, registro_id, actor, motivo)`: `anulado_at` usa `datetime.now(UTC)`.
  - `_listar(session, modelo, paciente_id, campo_fecha, incluir_anulados)`: ordena por fecha descendente y después por id descendente.
  - Al editar: el paciente es el del registro, y se aplican las reglas de `_paciente_para_cargar` y `_validar_fecha_en_vida` antes de `setattr`.

- [ ] **Step 1: Escribir los tests.** Usan las fechas fijas de `FIRULAIS` (nacimiento: 15/03/2020).
  - **Alta:**
    - `test_registrar_vacuna_con_permiso_registra_auditoria`: con un empleado con `SANIDAD_EDITAR`, quedan `created_by == updated_by == empleado.id` y `anulado is False`.
    - `test_registrar_vacuna_sin_permiso_lanza_permiso_denegado`
    - `test_registrar_vacuna_a_paciente_inexistente_lanza_no_encontrado`
    - `test_registrar_vacuna_a_paciente_dado_de_baja_lanza_operacion_no_permitida`
    - `test_vacuna_anterior_al_nacimiento_lanza_datos_invalidos`: con fecha 14/03/2020; la del 15/03/2020 sí se acepta.
    - `test_paciente_con_edad_declarada_no_valida_contra_nacimiento`: un paciente con edad declarada (5 años, declarados hoy) acepta una vacuna del 01/01/2000.
    - `test_paciente_fallecido_acepta_hasta_el_dia_del_fallecimiento`: con fallecimiento el 01/12/2026, se acepta el 01/12 y el 02/12 lanza `DatosInvalidos`.
  - **Edición:**
    - `test_editar_vacuna_reemplaza_datos_y_actualiza_auditoria`
    - `test_editar_vacuna_sin_permiso_lanza_permiso_denegado`
    - `test_editar_vacuna_anulada_lanza_operacion_no_permitida`
    - `test_una_edicion_rechazada_no_deja_cambios_pendientes`: con una fecha anterior al nacimiento, lanza `DatosInvalidos`, y después `vacuna.nombre_comercial` conserva su valor original y `vacuna not in db_session.dirty`.
  - **Anulación:**
    - `test_anular_vacuna_registra_motivo_fecha_y_usuario`: con un empleado con `REGISTROS_ANULAR`; queda `anulado_by == empleado.id`.
    - `test_anular_sin_permiso_registros_anular_lanza_permiso_denegado`: el empleado tiene solo `SANIDAD_EDITAR`.
    - `test_anular_con_motivo_vacio_lanza_datos_invalidos`: parametrizado con `""` y `"   "`.
    - `test_anular_dos_veces_lanza_operacion_no_permitida`
    - `test_paciente_dado_de_baja_permite_listar_y_anular`
  - **Lectura:**
    - `test_listar_vacunas_mas_recientes_primero_y_sin_anuladas`
    - `test_listar_vacunas_incluyendo_anuladas`
    - `test_obtener_vacuna_anulada_la_devuelve`
    - `test_listar_vacunas_de_paciente_inexistente_lanza_no_encontrado`
    - `test_cualquier_usuario_activo_puede_leer_vacunas`: con un empleado sin permisos.
- [ ] **Step 2:** correr `uv run pytest tests/services/test_sanidad_vacunas.py -v`. Tiene que fallar con un `ImportError`.
- [ ] **Step 3:** implementar `services/sanidad.py`: las funciones de vacuna y los helpers.
- [ ] **Step 4:** correr `uv run pytest tests/services -v`. Tiene que pasar, también `test_pacientes.py` después de mover el fixture.
- [ ] **Step 5:** commit con el mensaje "Fase 4: servicio de vacunas".

### Task 4: Antirrábica y desparasitaciones

**Files:**
- Modify: `src/docvet/services/sanidad.py`
- Create: `tests/services/test_sanidad_antirrabica_desparasitacion.py`

**Interfaces:**
- **Consume:** los helpers privados de la Task 3.
- **Produce:**
  - `registrar_antirrabica`, `editar_antirrabica`, `anular_antirrabica`, `obtener_antirrabica` y `listar_antirrabicas`.
  - `registrar_desparasitacion`, `editar_desparasitacion`, `anular_desparasitacion`, `obtener_desparasitacion` y `listar_desparasitaciones`.
  - Las firmas son las de la Task 3, con el DTO y el id que corresponden. El campo de fecha es `fecha_administracion`.

- [ ] **Step 1: Escribir los tests.** Las reglas ya están probadas con vacunas: acá se prueba que cada tipo use los helpers, sin repetir toda la batería.
  - `test_registrar_antirrabica_guarda_los_datos_y_la_auditoria`
  - `test_registrar_desparasitacion_interna_y_externa`: las dos se listan.
  - Parametrizados sobre los dos tipos (pares de funciones registrar/listar/anular/editar):
    - `test_requiere_sanidad_editar`
    - `test_rechaza_paciente_dado_de_baja`
    - `test_rechaza_fecha_posterior_al_fallecimiento`
    - `test_anular_requiere_registros_anular_y_oculta_del_listado`
    - `test_editar_reemplaza_datos`
    - `test_editar_anulado_lanza_operacion_no_permitida`
- [ ] **Step 2:** correr `uv run pytest tests/services/test_sanidad_antirrabica_desparasitacion.py -v`. Tiene que fallar con un `ImportError`.
- [ ] **Step 3:** implementar las 10 funciones.
- [ ] **Step 4:** correr el mismo comando. Tiene que pasar.
- [ ] **Step 5:** commit con el mensaje "Fase 4: antirrábica y desparasitaciones".

### Task 5: Coherencia de fechas del paciente con sus registros

**Files:**
- Create: `src/docvet/services/registros_medicos.py`
- Modify: `src/docvet/services/pacientes.py`, `tests/services/test_pacientes.py`

**Interfaces:**
- **Produce:**
  - `rango_fechas_registros(session, paciente_id: int) -> tuple[date, date] | None`: devuelve la primera y la última fecha de aplicación entre los registros no anulados de las tres tablas, o `None` si no hay registros.
  - Lo resuelve con una lista de pares `(modelo, columna_fecha)`, `_REGISTROS`, que las fases 5 y 6 amplían.
  - No chequea permisos: es un helper interno.
- **Modifica:**
  - `marcar_fallecido`: con `fallecido=True`, si `fecha < ultima`, lanza `OperacionNoPermitida`. El mensaje es: "Hay registros médicos posteriores a la fecha de fallecimiento: corregí la fecha o anulá esos registros."
  - `editar_paciente`: si `datos.fecha_nacimiento` no es `None` y es mayor que `primera`, lanza `DatosInvalidos`. El mensaje es: "Hay registros médicos anteriores a la fecha de nacimiento." Se valida antes de `_aplicar`.

- [ ] **Step 1: Escribir los tests** en `test_pacientes.py`:
  - `test_marcar_fallecido_antes_de_un_registro_lanza_operacion_no_permitida`: con una vacuna del 05/12/2026 y fallecimiento el 01/12/2026. El paciente queda sin marcar.
  - `test_marcar_fallecido_el_mismo_dia_del_ultimo_registro_se_permite`
  - `test_un_registro_anulado_no_impide_marcar_fallecido`
  - `test_desmarcar_fallecido_nunca_se_rechaza_por_registros`
  - `test_cada_tipo_de_registro_cuenta_para_el_fallecimiento`: parametrizado con antirrábica y desparasitación.
  - `test_nacimiento_posterior_a_un_registro_lanza_datos_invalidos`: los datos del paciente no cambian.
  - `test_nacimiento_el_mismo_dia_del_primer_registro_se_permite`
- [ ] **Step 2:** correr `uv run pytest tests/services/test_pacientes.py -v`. Tienen que fallar los tests nuevos.
- [ ] **Step 3:** implementar `registros_medicos.py` y los dos chequeos.
- [ ] **Step 4:** correr `uv run pytest`, la suite completa. Tiene que pasar.
- [ ] **Step 5:** commit con el mensaje "Fase 4: coherencia entre fallecimiento, nacimiento y registros".

### Task 6: Cierre de la fase

**Files:**
- Modify: `docs/PLAN.md`

- [ ] **Step 1:** verificar la calidad con `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest --cov=docvet`. Tienen que pasar todos en verde.
- [ ] **Step 2:** en `docs/PLAN.md`, marcar la fase 4 como `✅ ... (completado 2026-12-10)`, con notas para las fases siguientes:
  - Enlaces al diseño y al plan.
  - `AnuladoMixin` y `check_anulacion()` para la consulta y el estudio.
  - Las fases 5 y 6 agregan su tabla a `_REGISTROS` en `registros_medicos.py`.
  - Las reglas de fallecimiento y nacimiento aplican a todos los registros médicos.
  - Para la fase 7, la casilla "Mostrar anulados".
- [ ] **Step 3:** commit con el mensaje "Fase 4: marcar como completada en el plan".
