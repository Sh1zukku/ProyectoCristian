# Fase 5 — Historia clínica: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** registrar las consultas de cada paciente (anamnesis, examen físico, examen por 12 sistemas con estado normal, anormal o no evaluado, evaluación y plan). Cada consulta tiene un veterinario elegido entre los usuarios veterinarios, se anula en lugar de borrarse y avisa cuando dos personas la editan a la vez.

**Architecture:**
- **Usuarios:** suman `es_veterinario` y `matricula`.
- **Modelos:** `Consulta` y `ConsultaSistema` (12 filas por consulta), en `models/clinica.py`.
- **Servicios:** cinco funciones en `services/clinica.py`.
- **Reglas compartidas:** las reglas de la fase 4 (bloquear y validar el paciente, fecha dentro de la vida del animal, anulación) pasan de `services/sanidad.py` a `services/registros_medicos.py`, y las usan sanidad y clínica.
- **Control de versión:** la consulta lleva una columna `version`, que se incrementa a mano en cada edición o anulación.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0, Alembic, PostgreSQL, pydantic v2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-fase-5-historia-clinica-design.md`

## Global Constraints

- **Servicios:** siguen las mismas convenciones que en la fase 4.
  - Reciben `session` + `actor` y recargan el actor con `actor_vigente`.
  - Terminan con `flush()`, sin `commit()`.
  - Completan `created_by` y `updated_by` con `actor.id`.
  - Validan todo antes de modificar el objeto.
- **Permisos:**

  | Operación | Permiso |
  |---|---|
  | registrar y editar una consulta | `Permiso.CLINICA_EDITAR` |
  | anular una consulta | `Permiso.REGISTROS_ANULAR` |
  | obtener y listar consultas, `listar_veterinarios` | `exigir_lectura` |
  | `definir_veterinario` | propietario |

- **Errores:**
  - `NoEncontrado`: paciente o consulta inexistente.
  - `OperacionNoPermitida`: paciente dado de baja, o consulta anulada al editarla o al anularla.
  - `DatosInvalidos`: fecha fuera de la vida del animal, motivo de anulación vacío, o veterinario inexistente, inactivo o no veterinario.
  - `ConsultaModificada`: versión desactualizada.
  - Los errores de forma de los DTOs son `pydantic.ValidationError`.
- **Fechas de la consulta:**
  - `fecha_consulta` es un `date`, no posterior a hoy.
  - `fecha_control` es nula o posterior a `fecha_consulta`. La valida el DTO y también un CHECK de la base.
- **Rangos de las mediciones** (en el DTO):

  | Campo | Rango | Tipo |
  |---|---|---|
  | `peso_kg` | más de 0 y hasta 1500 | `Decimal`, hasta 3 decimales |
  | `temperatura_c` | de 25 a 45 | `Decimal`, 1 decimal |
  | `frecuencia_cardiaca` | de 1 a 400 | entero |
  | `frecuencia_respiratoria` | de 1 a 200 | entero |
  | `tllc_seg` | de 0 a 10 | `Decimal`, 1 decimal |

  Además, un CHECK de la base exige que las mediciones sean positivas (`tllc_seg` admite 0).
- **Textos largos:** son opcionales, se recortan, y uno vacío queda en `None`. El máximo es 10.000 caracteres. `motivo_consulta` es obligatorio y no puede quedar vacío. `mucosas` admite hasta 120 caracteres.
- **Sistemas:**
  - Si un sistema no viene en el DTO, se guarda como `no_evaluado` sin hallazgos.
  - Un sistema `anormal` exige hallazgos (lo validan el DTO y un CHECK).
  - Siempre hay 12 filas por consulta. Al editar se actualizan, no se recrean.
- **Mensaje de `ConsultaModificada`:** "Otra persona modificó esta consulta. Recargala y volvé a aplicar tus cambios."
- **Calidad:** `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest` en verde. Si la base de test no responde, ejecutar `docker compose up -d`.

## Review Focus

1. **Versión en caché:** otra PC editó la consulta, pero la sesión todavía tiene la versión vieja en memoria. `editar_consulta` tiene que comparar contra la base. Lo pinea un test de la Task 6.
2. **Veterinario que se fue:** al editar una consulta cuyo veterinario ya está inactivo, o ya no es veterinario, y no se cambia, la edición se acepta. Lo pinea un test de la Task 6.
3. **Sistemas omitidos al editar:** quedan en `no_evaluado`, porque la edición reemplaza todo, y siguen siendo 12 filas. Lo pinea un test de la Task 6.
4. **Consulta anulada y fallecimiento:** una consulta anulada con fecha posterior no impide marcar el fallecimiento. Una consulta no anulada, sí. Lo pinea un test de la Task 7.
5. **Empleado sin permisos:** un empleado sin permisos puede listar veterinarios, y el listado excluye a los inactivos y a los no veterinarios. Lo pinea un test de la Task 1.

---

## Estructura de archivos

| Archivo | Responsabilidad |
|---|---|
| `src/docvet/models/usuario.py` | `es_veterinario`, `matricula` |
| `src/docvet/services/autenticacion.py` | Crear al propietario como veterinario |
| `src/docvet/services/usuarios.py` | `definir_veterinario`, `listar_veterinarios` |
| `src/docvet/services/registros_medicos.py` | Reglas compartidas de registros médicos, más `rango_fechas_registros` |
| `src/docvet/services/sanidad.py` | Usar las reglas compartidas |
| `src/docvet/models/clinica.py` | `SistemaCorporal`, `EstadoSistema`, `Consulta`, `ConsultaSistema` |
| `src/docvet/models/__init__.py` | Exportarlos |
| `src/docvet/errores.py` | `ConsultaModificada` |
| `src/docvet/services/esquemas.py` | `DatosSistema`, `DatosConsulta` |
| `src/docvet/services/clinica.py` | Servicio de consultas |
| `migrations/versions/20261210_<rev>_usuarios_veterinarios.py` | Columnas de `usuario` y marcar al propietario |
| `migrations/versions/20261210_<rev>_historia_clinica.py` | `consulta` y `consulta_sistema` |
| `tests/services/test_usuarios_veterinarios.py` | Task 1 |
| `tests/db/test_modelo_clinica.py` | Task 3 |
| `tests/unit/test_esquemas_clinica.py` | Task 4 |
| `tests/services/test_clinica.py` | Tasks 5 y 6 |
| `tests/services/test_pacientes.py` | Task 7 |

---

### Task 1: Usuarios veterinarios

**Files:**
- Modify: `src/docvet/models/usuario.py`, `src/docvet/services/autenticacion.py`, `src/docvet/services/usuarios.py`
- Create: `migrations/versions/20261210_<rev>_usuarios_veterinarios.py`, `tests/services/test_usuarios_veterinarios.py`

**Interfaces:**
- **Produce:**
  - `Usuario.es_veterinario: Mapped[bool]` (`default=False`, `server_default=false()`).
  - `Usuario.matricula: Mapped[str | None]` (`String(30)`).
  - `definir_veterinario(session, actor, usuario_id: int, *, es_veterinario: bool, matricula: str | None = None) -> Usuario`.
  - `listar_veterinarios(session, actor) -> list[Usuario]`.

- [ ] **Step 1: Escribir los tests que fallan**, en `tests/services/test_usuarios_veterinarios.py`. Usan los fixtures `propietario`, `empleado` y `con_permisos`.
  - `test_el_propietario_inicial_es_veterinario`: `propietario.es_veterinario is True`.
  - `test_un_usuario_nuevo_no_es_veterinario`: `empleado.es_veterinario is False` y `empleado.matricula is None`.
  - `test_definir_veterinario_marca_y_guarda_matricula_recortada`:
    - Ejecuta `definir_veterinario(..., empleado.id, es_veterinario=True, matricula="  MP 1234 ")`.
    - Verifica `es_veterinario is True`, `matricula == "MP 1234"` y `updated_by == propietario.id`.
  - `test_definir_veterinario_con_matricula_vacia_guarda_none`: con `matricula="   "`, queda `None`.
  - `test_definir_veterinario_puede_desmarcar_al_propietario`: con `es_veterinario=False` sobre el propietario, queda `False`.
  - `test_definir_veterinario_exige_propietario`: con un empleado con todos los permisos, lanza `PermisoDenegado`.
  - `test_definir_veterinario_de_usuario_inexistente_lanza_no_encontrado`.
  - `test_listar_veterinarios_lo_puede_usar_cualquier_usuario_activo`:
    - Un empleado sin permisos llama a `listar_veterinarios` y obtiene `[propietario]`.
  - `test_listar_veterinarios_ordena_propietario_primero_y_excluye_inactivos_y_no_veterinarios`:
    - Crea a "Zoe" y a "Ana" como veterinarias, más otro veterinario dado de baja con `dar_de_baja`, y deja al empleado sin marcar.
    - Verifica que los nombres listados son `[propietario.nombre, "Ana", "Zoe"]`.

- [ ] **Step 2: Correr** `uv run pytest tests/services/test_usuarios_veterinarios.py -v`. Esperado: FAIL, por `ImportError` o por el atributo inexistente.

- [ ] **Step 3: Implementar.**
  - Agregar las columnas al modelo.
  - `crear_propietario_inicial` pasa `es_veterinario=True`.
  - `definir_veterinario` usa `_exigir_propietario` y `_obtener`, que ya existen en `usuarios.py`.
  - `listar_veterinarios` usa `exigir_lectura(actor_vigente(...))` y una consulta con `order_by(Usuario.es_propietario.desc(), Usuario.nombre, Usuario.id)`.
  - Generar la migración con `uv run alembic revision --autogenerate -m "usuarios veterinarios"` y, al revisarla, agregar en `upgrade()` `op.execute("UPDATE usuario SET es_veterinario = true WHERE es_propietario")`.

- [ ] **Step 4: Correr** `uv run pytest tests/services/test_usuarios_veterinarios.py tests/db/test_migraciones.py -v`. Esperado: PASS.

- [ ] **Step 5: Commit:** "Fase 5: usuarios veterinarios y matrícula".

---

### Task 2: Pasar las reglas de los registros médicos a un módulo compartido

Es una refactorización sin cambios de comportamiento: los tests de sanidad son la red de seguridad.

**Files:**
- Modify: `src/docvet/services/registros_medicos.py`, `src/docvet/services/sanidad.py`

**Interfaces:**
- **Produce, en `registros_medicos.py`:**
  - `paciente_para_cargar(session, paciente_id: int) -> Paciente`: bloquea la fila con `with_for_update`.
    - Si el paciente no existe, lanza `NoEncontrado`.
    - Si está dado de baja, lanza `OperacionNoPermitida`, con el mismo mensaje de hoy.
  - `validar_fecha_en_vida(paciente: Paciente, fecha: date, que: str) -> None`. Mensajes: `f"{que} es anterior al nacimiento del paciente."` y `f"{que} es posterior al fallecimiento del paciente."`. Sanidad pasa `"La fecha de aplicación"`.
  - `marcar_anulado(registro, actor: Usuario, motivo: str) -> None`:
    - Si el motivo viene vacío o con solo espacios, lanza `DatosInvalidos("Indicá el motivo de la anulación.")`.
    - Completa `anulado`, `motivo_anulacion` (recortado), `anulado_at` (`datetime.now(UTC)`), `anulado_by` y `updated_by`.
    - No hace flush ni chequea permisos.

- [ ] **Step 1: Correr la red de seguridad.** `uv run pytest tests/services -q`: tiene que pasar todo antes de tocar nada.
- [ ] **Step 2: Mover las funciones** y hacer que `sanidad.py` las use. Sus helpers privados `_paciente_para_cargar`, `_validar_fecha_en_vida` y la parte de `_anular` que marca el registro se reemplazan por llamadas a las funciones nuevas.
- [ ] **Step 3: Correr** `uv run pytest tests/services -q` y `uv run ruff check .`. Esperado: todo en verde, sin cambios en los tests.
- [ ] **Step 4: Commit:** "Fase 5: reglas de registros médicos compartidas".

---

### Task 3: Modelos de la historia clínica y migración

**Files:**
- Create: `src/docvet/models/clinica.py`, `migrations/versions/20261210_<rev>_historia_clinica.py`, `tests/db/test_modelo_clinica.py`
- Modify: `src/docvet/models/__init__.py`, `src/docvet/errores.py`

**Interfaces:**
- **Produce:**
  - `SistemaCorporal(StrEnum)`, en este orden: `TEGUMENTARIO="tegumentario"`, `OJOS="ojos"`, `OIDOS="oidos"`, `BOCA_DIENTES="boca_dientes"`, `LINFONODULOS="linfonodulos"`, `CARDIOVASCULAR="cardiovascular"`, `RESPIRATORIO="respiratorio"`, `DIGESTIVO="digestivo"`, `URINARIO="urinario"`, `REPRODUCTOR="reproductor"`, `MUSCULOESQUELETICO="musculoesqueletico"`, `NERVIOSO="nervioso"`.
    - Tiene una propiedad `etiqueta -> str`, con estos textos: "Tegumentario", "Ojos", "Oídos", "Boca y dientes", "Linfonódulos", "Cardiovascular", "Respiratorio", "Digestivo", "Urinario", "Reproductor", "Musculoesquelético", "Nervioso".
  - `EstadoSistema(StrEnum)`: `NORMAL="normal"`, `ANORMAL="anormal"`, `NO_EVALUADO="no_evaluado"`.
  - Los dos se guardan como texto con CHECK, siguiendo el patrón de `TipoDesparasitacion`. Los nombres del CHECK son `sistema_corporal_valido` y `estado_sistema_valido`.
  - `Consulta` (tabla `consulta`):
    - Mixins: `TimestampMixin`, `AuditoriaMixin` y `AnuladoMixin`.
    - Columnas: todas las del spec, con los tipos que fija el spec, más `version: Mapped[int]` (`default=1`, `server_default="1"`).
    - Relaciones:
      - `sistemas`: hacia `ConsultaSistema`, con `cascade="all, delete-orphan"` y `lazy="selectin"`.
      - `veterinario`: hacia `Usuario`, con `foreign_keys=[veterinario_id]`.
      - `paciente`: hacia `Paciente`.
    - Propiedad `sistemas_en_orden -> list[ConsultaSistema]`, en el orden del enum.
  - `ConsultaSistema` (tabla `consulta_sistema`): `consulta_id` y `sistema` forman la PK compuesta. Tiene además `estado` y `hallazgos` (Text, opcional).
  - **Constantes de los CHECK:**

    | Constante | Nombre en la base | Expresión |
    |---|---|---|
    | `CK_CONSULTA_CONTROL` | `ck_consulta_control_posterior` | `fecha_control IS NULL OR fecha_control > fecha_consulta` |
    | `CK_CONSULTA_MEDICIONES` | `ck_consulta_mediciones_positivas` | `peso_kg`, `temperatura_c`, `frecuencia_cardiaca` y `frecuencia_respiratoria` nulos o > 0; `tllc_seg` nulo o >= 0 |
    | `CK_CONSULTA_ANULACION` | `ck_consulta_anulacion_consistente` | (la de `check_anulacion()`) |
    | `CK_SISTEMA_HALLAZGOS` | `ck_consulta_sistema_anormal_con_hallazgos` | `estado <> 'anormal' OR hallazgos IS NOT NULL` |

  - `ConsultaModificada(DocVetError)`, en `errores.py`.

- [ ] **Step 1: Escribir los tests que fallan**, en `tests/db/test_modelo_clinica.py`. Siguen el estilo de `test_modelo_sanidad.py`: un `paciente` y un `usuario` creados a mano, y `restriccion_violada` sobre la `IntegrityError` dentro de un `begin_nested()`.
  - `test_consulta_minima_se_guarda_con_version_1_y_no_anulada`.
  - `test_fecha_control_igual_a_la_consulta_viola_ck_consulta_control`.
  - `test_peso_cero_viola_ck_consulta_mediciones`.
  - `test_tllc_cero_es_valido`.
  - `test_consulta_anulada_sin_motivo_viola_ck_consulta_anulacion`.
  - `test_sistema_anormal_sin_hallazgos_viola_ck_sistema_hallazgos`.
  - `test_dos_filas_del_mismo_sistema_en_una_consulta_fallan`: verificar con `pytest.raises(IntegrityError)`.
  - `test_estado_invalido_viola_su_check`: usar un `INSERT` en SQL crudo con `estado='raro'`.
  - `test_sistemas_en_orden_respeta_el_catalogo`: cargar los sistemas en orden inverso y verificar que se devuelven en el orden de `list(SistemaCorporal)`.
  - `test_etiquetas_de_los_sistemas`: `SistemaCorporal.BOCA_DIENTES.etiqueta == "Boca y dientes"` y `len(SistemaCorporal) == 12`.
- [ ] **Step 2: Correr** `uv run pytest tests/db/test_modelo_clinica.py -v`. Esperado: FAIL con `ImportError`.
- [ ] **Step 3: Implementar** los modelos y el error, y exportarlos en `models/__init__.py`. Generar la migración con `uv run alembic revision --autogenerate -m "historia clinica"` y revisarla.
- [ ] **Step 4: Correr** `uv run pytest tests/db -v`. Esperado: PASS, también `test_migraciones.py`.
- [ ] **Step 5: Commit:** "Fase 5: modelos de consulta y examen por sistemas".

---

### Task 4: DTOs de la consulta

**Files:**
- Modify: `src/docvet/services/esquemas.py`
- Create: `tests/unit/test_esquemas_clinica.py`

**Interfaces:**
- **Produce:**
  - `DatosSistema(BaseModel, frozen)`: `estado: EstadoSistema` y `hallazgos: TextoOpcional = None`. Si el estado es anormal y no hay hallazgos, lanza `ValueError("Indicá los hallazgos del sistema anormal.")`.
  - `DatosConsulta(BaseModel, frozen)`:
    - Obligatorios:
      - `fecha_consulta: date`.
      - `veterinario_id: int`.
      - `motivo_consulta: TextoLargoObligatorio`, un tipo nuevo: recortado, de 1 a 10.000 caracteres.
    - Textos opcionales, de tipo `TextoLargo = _texto_opcional_hasta(10_000)`:
      - anamnesis: `historia` y `relato_propietario`;
      - evaluación: `diagnosticos_diferenciales`, `diagnostico_provisorio` y `diagnostico_final`;
      - plan: `plan_diagnostico`, `plan_terapeutico`, `pronostico` e `indicaciones_propietario`.
    - `mucosas: Texto120 = None`.
    - Mediciones (todas `None` por defecto), con los rangos de Global Constraints:
      - `peso_kg: Decimal | None`, con `Field(gt=0, le=1500, decimal_places=3)`.
      - `temperatura_c: Decimal | None`, con `ge=25, le=45, decimal_places=1`.
      - `frecuencia_cardiaca: int | None`, con `ge=1, le=400`.
      - `frecuencia_respiratoria: int | None`, con `ge=1, le=200`.
      - `tllc_seg: Decimal | None`, con `ge=0, le=10, decimal_places=1`.
    - `fecha_control: date | None = None`.
    - `sistemas: dict[SistemaCorporal, DatosSistema] = {}`.
    - Un `model_validator` controla que `fecha_consulta` no sea posterior a `date.today()` y que `fecha_control`, si viene, sea mayor que `fecha_consulta`.
    - Método `sistemas_completos() -> dict[SistemaCorporal, DatosSistema]`: devuelve los 12 sistemas y completa los que faltan con `DatosSistema(estado=NO_EVALUADO)`.

- [ ] **Step 1: Escribir los tests que fallan**, en `tests/unit/test_esquemas_clinica.py`. Usan un `_datos(**cambios)` con mínimos válidos: `fecha_consulta=date(2026, 12, 5)`, `veterinario_id=1` y `motivo_consulta="Vómitos"`.
  - `test_consulta_minima_es_valida_y_completa_los_12_sistemas_como_no_evaluado`.
  - `test_motivo_vacio_o_solo_espacios_es_invalido`.
  - `test_textos_opcionales_vacios_quedan_en_none`.
  - `test_texto_de_mas_de_10000_caracteres_es_invalido`.
  - `test_fecha_consulta_futura_es_invalida`.
  - `test_fecha_control_igual_o_anterior_a_la_consulta_es_invalida`.
  - `test_rangos_de_mediciones`: con `parametrize`.
    - Inválidos: `peso_kg` 0 y 1500.001, `temperatura_c` 24.9 y 45.1, `frecuencia_cardiaca` 0 y 401, `frecuencia_respiratoria` 0 y 201, `tllc_seg` -0.1 y 10.1, `temperatura_c` 38.55 (demasiados decimales).
    - Válidos: `peso_kg` 1500 y 0.001, `temperatura_c` 25 y 45, `tllc_seg` 0.
  - `test_sistema_anormal_sin_hallazgos_es_invalido`.
  - `test_sistema_normal_o_no_evaluado_admite_hallazgos`.
  - `test_sistemas_completos_respeta_los_indicados`: `OIDOS` anormal con "Otitis" queda igual, y los otros 11 quedan en `no_evaluado`.
- [ ] **Step 2: Correr** `uv run pytest tests/unit/test_esquemas_clinica.py -v`. Esperado: FAIL.
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Correr** el mismo comando. Esperado: PASS.
- [ ] **Step 5: Commit:** "Fase 5: DTOs de la consulta".

---

### Task 5: Registrar, obtener y listar consultas

**Files:**
- Create: `src/docvet/services/clinica.py`, `tests/services/test_clinica.py`

**Interfaces:**
- **Consume:**
  - de la Task 2: `paciente_para_cargar`, `validar_fecha_en_vida` y `marcar_anulado`;
  - de la Task 4: `DatosConsulta.sistemas_completos()`;
  - de la Task 3: los modelos.
- **Produce:**
  - `registrar_consulta(session, actor, paciente_id: int, datos: DatosConsulta) -> Consulta`.
  - `obtener_consulta(session, actor, consulta_id: int) -> Consulta`.
  - `listar_consultas(session, actor, paciente_id: int, *, incluir_anulados: bool = False) -> list[Consulta]`.
  - Un helper privado `_validar_veterinario(session, veterinario_id)`:
    - Si el usuario no existe, está inactivo o no es veterinario, lanza `DatosInvalidos("El veterinario elegido no es un veterinario activo.")`.
  - `validar_fecha_en_vida` recibe `que="La fecha de la consulta"`.

- [ ] **Step 1: Escribir los tests que fallan**, en `tests/services/test_clinica.py`. Usan los fixtures de `tests/services/conftest.py` y una constante `CONSULTA` con `fecha_consulta=date(2026, 12, 5)`, `veterinario_id=propietario.id` (se arma en un helper, porque el id depende del fixture), motivo, peso `Decimal("12.5")` y `sistemas={OIDOS: anormal "Otitis externa"}`.
  - `test_registrar_consulta_con_permiso_guarda_datos_auditoria_y_12_sistemas`:
    - Un empleado con `CLINICA_EDITAR` registra la consulta.
    - Verifica `created_by == empleado.id` y `veterinario_id == propietario.id`.
    - Verifica que hay 12 sistemas y que `OIDOS` es anormal con hallazgos, mientras los demás están en `no_evaluado`.
    - Verifica `version == 1`.
  - `test_registrar_consulta_sin_permiso_lanza_permiso_denegado`: el empleado tiene `SANIDAD_EDITAR`.
  - `test_registrar_consulta_paciente_inexistente_lanza_no_encontrado`.
  - `test_registrar_consulta_paciente_dado_de_baja_lanza_operacion_no_permitida`.
  - `test_registrar_consulta_antes_del_nacimiento_lanza_datos_invalidos`: verifica el mensaje "La fecha de la consulta es anterior al nacimiento del paciente.".
  - `test_registrar_consulta_despues_del_fallecimiento_lanza_datos_invalidos`.
  - `test_registrar_consulta_el_dia_del_fallecimiento_es_valido`.
  - `test_registrar_consulta_con_veterinario_que_no_es_veterinario_lanza_datos_invalidos`: el veterinario es el empleado.
  - `test_registrar_consulta_con_veterinario_inactivo_lanza_datos_invalidos`.
  - `test_registrar_consulta_con_veterinario_inexistente_lanza_datos_invalidos`.
  - `test_obtener_consulta_inexistente_lanza_no_encontrado`.
  - `test_obtener_consulta_devuelve_sistemas_en_orden`.
  - `test_listar_consultas_ordena_por_fecha_e_id_descendente_y_oculta_anuladas`:
    - Registra dos consultas del mismo día y una anterior, y anula una con `marcar_anulado` + `flush`.
    - Verifica el orden de los ids, y que con `incluir_anulados=True` aparecen las tres.
  - `test_listar_consultas_paciente_inexistente_lanza_no_encontrado`.
  - `test_listar_consultas_funciona_con_paciente_dado_de_baja`: un empleado sin permisos puede listar.
- [ ] **Step 2: Correr** `uv run pytest tests/services/test_clinica.py -v`. Esperado: FAIL con `ImportError`.
- [ ] **Step 3: Implementar.** El orden de las validaciones al registrar:
  1. permiso;
  2. `paciente_para_cargar`;
  3. `validar_fecha_en_vida`;
  4. `_validar_veterinario`;
  5. crear la `Consulta`, con una `ConsultaSistema` por cada entrada de `sistemas_completos()`.
- [ ] **Step 4: Correr** el mismo comando. Esperado: PASS.
- [ ] **Step 5: Commit:** "Fase 5: registrar, obtener y listar consultas".

---

### Task 6: Editar con control de versión y anular

**Files:**
- Modify: `src/docvet/services/clinica.py`, `tests/services/test_clinica.py`

**Interfaces:**
- **Produce:**
  - `editar_consulta(session, actor, consulta_id: int, datos: DatosConsulta, *, version_esperada: int) -> Consulta`.
  - `anular_consulta(session, actor, consulta_id: int, motivo: str) -> Consulta`.
- **Cómo se lee la consulta.** `version` se maneja a mano (`consulta.version += 1`), no con `version_id_col`, porque una edición que solo cambia sistemas no actualiza la fila de `consulta`, y entonces la versión no subiría. Al editar, los pasos son:
  1. Obtener la consulta (si no existe, `NoEncontrado`).
  2. `paciente_para_cargar(session, consulta.paciente_id)`.
  3. Volver a leer con `session.get(Consulta, id, with_for_update=True, populate_existing=True)`.
  4. Si está anulada, lanzar `OperacionNoPermitida("La consulta está anulada.")`.
  5. Si `consulta.version != version_esperada`, lanzar `ConsultaModificada`.
  6. Validar la fecha en vida.
  7. Validar el veterinario, solo si `datos.veterinario_id != consulta.veterinario_id`.
  8. Aplicar los campos.
  9. Actualizar las 12 filas existentes con `sistemas_completos()`.
  10. `version += 1`, `updated_by`, `flush`.
- **Cómo se anula:**
  1. Leer la consulta con `with_for_update=True, populate_existing=True`.
  2. Si está anulada, lanzar `OperacionNoPermitida`.
  3. `marcar_anulado`.
  4. `version += 1`, `flush`.

- [ ] **Step 1: Escribir los tests que fallan.**
  - `test_editar_consulta_reemplaza_datos_y_sistemas_e_incrementa_version`.
  - `test_editar_consulta_sistemas_omitidos_quedan_no_evaluados_y_siguen_siendo_12`:
    - Antes, `OIDOS` es anormal. Se edita con `sistemas={}`.
    - Verifica que `OIDOS` queda en `no_evaluado` con `hallazgos is None`, y que las filas siguen siendo 12.
  - `test_editar_consulta_con_version_vieja_lanza_consulta_modificada_sin_cambios`: edita dos veces con `version_esperada=1` y verifica que la segunda falla y que el motivo es el de la primera edición.
  - `test_editar_consulta_detecta_cambio_hecho_por_otra_pc`:
    - Ejecuta `db_session.execute(update(Consulta).where(Consulta.id == c.id).values(version=Consulta.version + 1))` sin expirar la sesión.
    - Verifica que editar con `version_esperada=1` lanza `ConsultaModificada`.
  - `test_editar_consulta_conserva_veterinario_inactivo_si_no_cambia`: el veterinario se da de baja después de registrar la consulta, y la edición con el mismo `veterinario_id` se acepta.
  - `test_editar_consulta_cambiar_a_un_no_veterinario_lanza_datos_invalidos`.
  - `test_editar_consulta_anulada_lanza_operacion_no_permitida`.
  - `test_editar_consulta_rechazada_no_deja_cambios`: una fecha posterior al fallecimiento lanza `DatosInvalidos`, y después el motivo y la versión siguen iguales.
  - `test_editar_consulta_sin_permiso_lanza_permiso_denegado`.
  - `test_anular_consulta_registra_motivo_quien_y_cuando_e_incrementa_version`: el empleado tiene `REGISTROS_ANULAR`.
  - `test_anular_consulta_motivo_vacio_lanza_datos_invalidos`.
  - `test_anular_consulta_ya_anulada_lanza_operacion_no_permitida`.
  - `test_anular_consulta_sin_permiso_lanza_permiso_denegado`: el empleado tiene `CLINICA_EDITAR`.
  - `test_anular_consulta_de_paciente_dado_de_baja_esta_permitido`.
  - `test_obtener_consulta_anulada_la_devuelve`.
- [ ] **Step 2: Correr** `uv run pytest tests/services/test_clinica.py -v`. Esperado: FAIL con `ImportError`.
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Correr** el mismo comando. Esperado: PASS.
- [ ] **Step 5: Commit:** "Fase 5: editar consultas con control de versión y anularlas".

---

### Task 7: Las consultas cuentan en las fechas del paciente

**Files:**
- Modify: `src/docvet/services/registros_medicos.py`, `tests/services/test_pacientes.py`

**Interfaces:**
- **Consume:** `Consulta.fecha_consulta`.
- **Produce:** sin cambios de firma.

- [ ] **Step 1: Escribir los tests que fallan**, en `test_pacientes.py`.
  - `test_marcar_fallecido_antes_de_una_consulta_lanza_operacion_no_permitida`.
  - `test_marcar_fallecido_antes_de_una_consulta_anulada_esta_permitido`.
  - `test_editar_paciente_nacimiento_posterior_a_una_consulta_lanza_datos_invalidos`.
- [ ] **Step 2: Correr** esos tests. Esperado: FAIL (el primero y el tercero no lanzan el error).
- [ ] **Step 3: Implementar.** Agregar `(Consulta, Consulta.fecha_consulta)` a `_REGISTROS` y actualizar el docstring.
- [ ] **Step 4: Correr** `uv run pytest -q`, `uv run ruff check .` y `uv run ruff format --check .`. Esperado: todo en verde.
- [ ] **Step 5: Commit:** "Fase 5: las consultas cuentan en las fechas del paciente".

---

### Task 8: Cerrar la fase

**Files:**
- Modify: `docs/PLAN.md`

- [ ] **Step 1: Actualizar `docs/PLAN.md`.**
  - En el modelo de datos:
    - `usuario` suma `es_veterinario` y `matricula`.
    - Los sistemas tienen tres estados y arrancan en "no evaluado". Así se reemplaza el texto viejo, que decía "precargados como normal".
    - La consulta tiene `version`.
    - Va la nota sobre sucursales (comparten la base; la separación se evalúa en ventas y stock).
  - Marcar la fase 5 como completada, con:
    - punteros al diseño y al plan;
    - un resumen de los servicios;
    - las notas para la fase 6 (`estudio.consulta_id`, y que los estudios de una consulta anulada conservan el vínculo);
    - las notas para la fase 7: el selector de veterinario preselecciona al primero de `listar_veterinarios`; hay un botón "Marcar el resto como normal"; hay que mostrar `ConsultaModificada`; y la casilla "Mostrar anuladas".
- [ ] **Step 2: Correr** `uv run pytest -q` y `uv run alembic upgrade head` sobre la base de desarrollo. Esperado: en verde.
- [ ] **Step 3: Commit:** "Fase 5: marcar como completada en el plan".
