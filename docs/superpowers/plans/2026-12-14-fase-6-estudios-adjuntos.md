# Fase 6 — Estudios complementarios y adjuntos: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** guardar los estudios complementarios de cada paciente con sus archivos adjuntos. Los estudios se pueden mover a otro animal dejando constancia. Los archivos equivocados se anulan, y el propietario puede eliminarlos de verdad.

**Architecture:**
- **Modelos:** tres modelos en `models/estudios.py`: `Estudio`, `EstudioAdjunto` (con el binario en una columna `deferred`) y `EstudioMovimiento`.
- **Servicios:** las funciones del estudio van en `services/estudios.py` y las de los adjuntos en `services/adjuntos.py`. Las dos reutilizan `services/registros_medicos.py`.
- **Control de versión:** el estudio tiene una `version`, como la consulta.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0, Alembic, PostgreSQL (`bytea`), pydantic v2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-14-fase-6-estudios-adjuntos-design.md`

## Global Constraints

- **Servicios:** siguen las convenciones de la fase 2.
  - Reciben `session` + `actor` y recargan el actor con `actor_vigente`.
  - Terminan con `flush()`, sin `commit()`.
  - Completan `created_by` y `updated_by` con `actor.id`.
  - Validan todo antes de tocar el objeto.
- **Permisos:**

  | Operación | Permiso |
  |---|---|
  | registrar, editar y mover estudios; agregar adjuntos | `Permiso.ESTUDIOS_EDITAR` |
  | anular estudios y adjuntos | `Permiso.REGISTROS_ANULAR` |
  | obtener y listar estudios; leer el contenido de un adjunto | `exigir_lectura` |
  | eliminar un adjunto | propietario activo |

- **Errores:**
  - `NoEncontrado`: paciente, estudio o adjunto inexistente.
  - `OperacionNoPermitida`: paciente dado de baja; estudio anulado; adjunto ya anulado o ya eliminado; eliminar un adjunto sin anular.
  - `DatosInvalidos`: fecha fuera de la vida del animal; consulta de otro paciente o anulada; destino igual al paciente actual; archivo vacío, demasiado grande o repetido; nombre vacío; motivo vacío.
  - `EstudioModificado`: versión desactualizada.
  - `AdjuntoCorrupto`: el hash no coincide.
  - `PermisoDenegado`: falta un permiso, o quien elimina no es el propietario.
- **Mensajes fijos:**
  - `EstudioModificado`: "Otra persona modificó este estudio. Recargalo y volvé a aplicar tus cambios."
  - Para eliminar sin ser propietario: "Solo el propietario puede eliminar archivos."
  - Para eliminar sin anular antes: "Anulá el archivo antes de eliminarlo."
  - Para un archivo repetido: "Ese archivo ya está adjunto a este estudio."
- **Calidad:** `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest` en verde. Si la base de test no responde, ejecutar `docker compose up -d`. El ejecutable de Docker Desktop está en `%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe`.

## Review Focus

1. **Nombre de archivo con carpetas de Windows** (`C:\fotos\rx.jpg`): debe guardarse `rx.jpg`. Para eso se usa `PureWindowsPath(...).name`, que entiende `\` y `/`. Test en la tarea 5.
2. **Archivo justo en el límite:** `max_bytes` exactos se acepta y uno más se rechaza. Test en la tarea 5.
3. **Volver a subir un archivo después de anularlo** en el mismo estudio: tiene que funcionar, porque el índice único es parcial. Test en la tarea 5.
4. **Mover sin consulta de destino un estudio que estaba vinculado a una consulta:** el estudio queda sin consulta y el movimiento guarda la consulta de origen. Test en la tarea 4.
5. **Listar después de eliminar un adjunto:** el listado no falla y el adjunto aparece marcado como eliminado, con su nombre y su hash. Test en la tarea 5.

---

### Task 1: Modelos y migración

**Files:**
- Create: `src/docvet/models/estudios.py`
- Modify: `src/docvet/models/__init__.py` (exportar `Estudio`, `EstudioAdjunto`, `EstudioMovimiento`, `TipoEstudio`)
- Create: `migrations/versions/20261214_<rev>_estudios.py` (autogenerate + revisión a mano)
- Test: `tests/db/test_modelo_estudios.py`

**Interfaces:**
- Produces:
  - **Catálogo:** `TipoEstudio(StrEnum)`, con `LABORATORIO="laboratorio"`, `RADIOGRAFIA="radiografia"`, `ECOGRAFIA="ecografia"`, `CITOLOGIA="citologia"` y `OTRO="otro"`. Tiene la propiedad `etiqueta`: "Laboratorio", "Radiografía", "Ecografía", "Citología" y "Otro".
  - **`Estudio`:**
    - Campos: `id`, `paciente_id`, `consulta_id: int | None`, `tipo`, `fecha: date`, `descripcion: str`, `interpretacion: str | None` y `version: int` (por defecto 1).
    - Relaciones: `paciente`, `consulta`, `adjuntos: list[EstudioAdjunto]` (selectin, orden por id) y `movimientos: list[EstudioMovimiento]` (selectin, orden por id).
    - Mixins: timestamp, auditoría y anulación.
  - **`EstudioAdjunto`:**
    - Campos: `id`, `estudio_id`, `nombre_archivo`, `mime_type`, `tamano_bytes: int`, `sha256: str` y `contenido: bytes | None` (`deferred`).
    - Eliminación: `eliminado: bool`, `motivo_eliminacion`, `eliminado_at` y `eliminado_by`.
    - Relación: `estudio`.
    - Mixins: timestamp, auditoría y anulación.
  - **`EstudioMovimiento`:**
    - Campos: `id`, `estudio_id`, `paciente_origen_id`, `paciente_destino_id`, `consulta_origen_id`, `consulta_destino_id` y `motivo`.
    - Mixins: timestamp y auditoría.
  - **Constantes con el nombre de las restricciones:**
    - `CK_ESTUDIO_ANULACION`
    - `CK_ADJUNTO_TAMANO`, `CK_ADJUNTO_CONTENIDO` (`eliminado = (contenido IS NULL)`), `CK_ADJUNTO_ELIMINACION` (campos de la eliminación completos), `CK_ADJUNTO_ELIMINADO_ANULADO` y `CK_ADJUNTO_ANULACION`
    - `UQ_ADJUNTO_SHA_ACTIVO`: índice único parcial `(estudio_id, sha256) WHERE NOT anulado`
    - `CK_MOVIMIENTO_DISTINTO`

- [ ] **Step 1: Escribir los tests de modelo.** Usan los fixtures locales `paciente` y `usuario`, como `tests/db/test_modelo_clinica.py`. Cada test fuerza la violación con `flush()` dentro de `pytest.raises(IntegrityError)` y comprueba `restriccion_violada(error) == CK_...`:
  - `test_adjunto_tamano_cero_viola_check`
  - `test_adjunto_sin_contenido_y_no_eliminado_viola_check`
  - `test_adjunto_eliminado_sin_anular_viola_check`
  - `test_adjunto_eliminado_sin_motivo_viola_check`
  - `test_mismo_sha_activo_dos_veces_en_un_estudio_viola_indice` y `test_mismo_sha_con_el_primero_anulado_es_valido`
  - `test_movimiento_al_mismo_paciente_viola_check`
  - `test_estudio_anulado_sin_motivo_viola_check`
  - `test_tipo_estudio_etiquetas`: `TipoEstudio.RADIOGRAFIA.etiqueta == "Radiografía"`
- [ ] **Step 2:** `uv run pytest tests/db/test_modelo_estudios.py -q`. Esperado: FAIL (falla la importación).
- [ ] **Step 3: Implementar los modelos.**
  - El enum se guarda como texto, con `_enum_texto` de `models/clinica.py`. Moverlo a un lugar común (`db/tipos.py`) o importarlo queda a criterio de quien implemente.
  - `tamano_bytes` es `BigInteger`, `sha256` es `String(64)` y `contenido` es `deferred(mapped_column(LargeBinary))`.
  - El índice parcial se define con `Index(..., unique=True, postgresql_where=text("NOT anulado"))`.
- [ ] **Step 4: Generar la migración** con `uv run alembic revision --autogenerate -m "estudios"` y revisarla a mano: que estén los CHECK, el índice parcial y las FKs, y que el `downgrade` borre las tablas en orden inverso.
- [ ] **Step 5:** `uv run pytest tests/db -q`. Esperado: todo en verde, incluido `test_las_migraciones_dejan_el_esquema_igual_a_los_modelos`.
- [ ] **Step 6:** commit con "Fase 6: modelos de estudios, adjuntos y movimientos".

### Task 2: Errores y DTO

**Files:**
- Modify: `src/docvet/errores.py`, `src/docvet/services/esquemas.py`
- Test: `tests/unit/test_esquemas_estudios.py`

**Interfaces:**
- Produces:
  - `EstudioModificado(DocVetError)` y `AdjuntoCorrupto(DocVetError)`.
  - `DatosEstudio(BaseModel, frozen)`, con estos campos:
    - `tipo: TipoEstudio`
    - `fecha: date`: no puede ser posterior a hoy.
    - `descripcion: TextoLargoObligatorio`
    - `interpretacion: TextoLargo = None`
    - `consulta_id: int | None = None`

- [ ] **Step 1: Escribir los tests.**
  - `test_datos_estudio_recorta_textos_y_vacia_interpretacion`: `interpretacion="  "` da `None`, y `descripcion="  Hemograma "` da `"Hemograma"`.
  - `test_datos_estudio_descripcion_vacia_falla`: `ValidationError`.
  - `test_datos_estudio_fecha_futura_falla`: `ValidationError` con "posterior a hoy".
  - `test_datos_estudio_texto_de_10001_caracteres_falla`.
- [ ] **Step 2:** `uv run pytest tests/unit/test_esquemas_estudios.py -q`. Esperado: FAIL.
- [ ] **Step 3: Implementar.** El mensaje de la fecha es "La fecha del estudio no puede ser posterior a hoy."
- [ ] **Step 4:** se corre de nuevo. Esperado: PASS.
- [ ] **Step 5:** commit con "Fase 6: DTO de estudio y errores nuevos".

### Task 3: Registrar, editar, anular, obtener y listar estudios

**Files:**
- Create: `src/docvet/services/estudios.py`
- Modify: `src/docvet/services/registros_medicos.py`: agregar `(Estudio, Estudio.fecha)` a `_REGISTROS`, mencionar los estudios en el docstring y sumar `bloquear_paciente`.
- Test: `tests/services/test_estudios.py` y `tests/services/test_pacientes.py` (sección "Coherencia con los estudios")

**Interfaces:**
- Consumes: `paciente_para_cargar`, `validar_fecha_en_vida` y `marcar_anulado`, de `registros_medicos.py`.
- Produces:
  - En `registros_medicos.py`: `bloquear_paciente(session, paciente_id) -> Paciente`. Bloquea al paciente con `with_for_update` y lanza `NoEncontrado` si no existe. No controla que esté activo. `paciente_para_cargar` pasa a usarlo.
  - En `services/estudios.py`:
    - `registrar_estudio(session, actor, paciente_id: int, datos: DatosEstudio) -> Estudio`
    - `editar_estudio(session, actor, estudio_id: int, datos: DatosEstudio, *, version_esperada: int) -> Estudio`
    - `anular_estudio(session, actor, estudio_id: int, motivo: str) -> Estudio`
    - `obtener_estudio(session, actor, estudio_id: int) -> Estudio`
    - `listar_estudios(session, actor, paciente_id: int, *, incluir_anulados: bool = False) -> list[Estudio]`
    - `obtener_estudio_bloqueado(session, estudio_id: int) -> Estudio`: relee el estudio de la base con `with_for_update` y `populate_existing`, y lanza `NoEncontrado` si no existe. No chequea permisos. La usan editar, mover y anular, y la tarea 5.

- [ ] **Step 1: Escribir los tests de servicio.** Siguen el estilo de `test_clinica.py`: fecha fija `FECHA = date(2026, 12, 5)`, helper `_datos(**cambios)` y fixture `estudio`.
  - **Registrar:**
    - `test_registrar_estudio_con_permiso_guarda_datos_auditoria_y_version_1`
    - `..._sin_permiso_lanza_permiso_denegado`
    - `..._paciente_inexistente_lanza_no_encontrado`
    - `..._paciente_dado_de_baja_lanza_operacion_no_permitida`
    - `..._antes_del_nacimiento_lanza_datos_invalidos`: el mensaje contiene "La fecha del estudio".
    - `..._despues_del_fallecimiento_lanza_datos_invalidos`
    - `..._con_consulta_de_otro_paciente_lanza_datos_invalidos`
    - `..._con_consulta_anulada_lanza_datos_invalidos`
    - `..._con_consulta_del_paciente_la_vincula`
  - **Listar y obtener:**
    - `test_listar_estudios_ordena_por_fecha_e_id_descendente_y_oculta_anulados`
    - `test_listar_estudios_paciente_inexistente_lanza_no_encontrado`
    - `test_listar_estudios_funciona_con_paciente_dado_de_baja`
    - `test_obtener_estudio_anulado_lo_devuelve`
    - `test_obtener_estudio_inexistente_lanza_no_encontrado`
  - **Editar:**
    - `test_editar_estudio_reemplaza_datos_e_incrementa_version`
    - `test_editar_estudio_con_version_vieja_lanza_estudio_modificado_sin_cambios`
    - `test_editar_estudio_anulado_lanza_operacion_no_permitida`
    - `test_editar_estudio_conserva_consulta_anulada_si_no_cambia`
    - `test_editar_estudio_cambiar_a_consulta_anulada_lanza_datos_invalidos`
  - **Anular:**
    - `test_anular_estudio_registra_motivo_e_incrementa_version`
    - `test_anular_estudio_ya_anulado_lanza_operacion_no_permitida`
    - `test_anular_estudio_sin_permiso_lanza_permiso_denegado`
  - **Consulta anulada después:** `test_estudio_de_consulta_anulada_conserva_vinculo_y_sigue_listado`
  - **En `test_pacientes.py`:**
    - `test_marcar_fallecido_antes_de_un_estudio_lanza_operacion_no_permitida`
    - `test_marcar_fallecido_antes_de_un_estudio_anulado_esta_permitido`
    - `test_editar_paciente_nacimiento_posterior_a_un_estudio_lanza_...`: copiar el nombre y el error del test equivalente de las consultas.
- [ ] **Step 2:** `uv run pytest tests/services/test_estudios.py tests/services/test_pacientes.py -q`. Esperado: FAIL.
- [ ] **Step 3: Implementar** siguiendo `services/clinica.py`: el mismo orden de bloqueo (primero el paciente, después el estudio) y la misma validación previa a `_aplicar`. La consulta se valida con un helper privado `_validar_consulta(session, paciente_id, consulta_id, *, actual: int | None)`: si `consulta_id == actual`, no exige que la consulta esté sin anular.
- [ ] **Step 4:** se corre de nuevo, y después `uv run pytest -q`. Esperado: PASS, sin regresiones en sanidad ni en clínica.
- [ ] **Step 5:** commit con "Fase 6: registrar, editar, anular y listar estudios".

### Task 4: Mover un estudio a otro animal

**Files:**
- Modify: `src/docvet/services/estudios.py`
- Test: `tests/services/test_estudios_mover.py`

**Interfaces:**
- Consumes: `bloquear_paciente`, `paciente_para_cargar` y `validar_fecha_en_vida`.
- Produces: `mover_estudio(session, actor, estudio_id: int, paciente_destino_id: int, *, consulta_destino_id: int | None = None, motivo: str, version_esperada: int) -> Estudio`

- [ ] **Step 1: Escribir los tests.** Usan un segundo paciente, `otro_paciente`, de otro cliente.
  - **Movimiento correcto:**
    - `test_mover_estudio_a_paciente_de_otro_cliente_cambia_paciente_registra_movimiento_e_incrementa_version`: la fila de movimiento tiene origen, destino, motivo y `created_by`.
    - `test_mover_estudio_vinculado_sin_consulta_destino_queda_sin_consulta_y_guarda_consulta_origen` (Review Focus 4).
    - `test_mover_estudio_con_consulta_del_destino_la_vincula`
    - `test_mover_estudio_dos_veces_guarda_dos_movimientos_en_orden`: lo mueve de A a B y de vuelta a A.
    - `test_mover_estudio_conserva_sus_adjuntos`: crea el adjunto directamente con el modelo, porque la tarea 5 todavía no está.
    - `test_mover_estudio_desde_paciente_dado_de_baja_esta_permitido`
  - **Rechazos por el destino:**
    - `test_mover_estudio_al_mismo_paciente_lanza_datos_invalidos`
    - `test_mover_estudio_a_paciente_inexistente_lanza_no_encontrado`
    - `test_mover_estudio_a_paciente_dado_de_baja_lanza_operacion_no_permitida`
    - `test_mover_estudio_fuera_de_la_vida_del_destino_lanza_datos_invalidos`
  - **Rechazos por la consulta:**
    - `test_mover_estudio_con_consulta_de_otro_paciente_lanza_datos_invalidos`
    - `test_mover_estudio_con_consulta_destino_anulada_lanza_datos_invalidos`
  - **Rechazos por el estudio o el pedido:**
    - `test_mover_estudio_anulado_lanza_operacion_no_permitida`
    - `test_mover_estudio_con_version_vieja_lanza_estudio_modificado_sin_movimiento`
    - `test_mover_estudio_motivo_vacio_lanza_datos_invalidos`
    - `test_mover_estudio_sin_permiso_lanza_permiso_denegado`
  - **Fechas:** `test_marcar_fallecido_del_origen_despues_de_mover_ya_no_lo_considera`. Después de mover el estudio, el origen puede fallecer antes de su fecha.
- [ ] **Step 2:** `uv run pytest tests/services/test_estudios_mover.py -q`. Esperado: FAIL.
- [ ] **Step 3: Implementar.** El orden importa porque evita que dos movimientos cruzados se traben:
  1. Leer el estudio, sin bloquearlo, para conocer el `paciente_id` actual.
  2. Bloquear los dos pacientes en orden de id con `bloquear_paciente`.
  3. Recargar el estudio con el bloqueo.
  4. Validar todo: anulado, versión, destino distinto, destino activo, fecha, consulta y motivo.
  5. Insertar el movimiento y actualizar el estudio.

  Si otra PC movió el estudio entre los pasos 1 y 3, la versión ya no coincide y se lanza `EstudioModificado`.
- [ ] **Step 4:** se corre de nuevo. Esperado: PASS.
- [ ] **Step 5:** commit con "Fase 6: mover un estudio a otro animal".

### Task 5: Adjuntos — agregar, leer, anular y eliminar

**Files:**
- Create: `src/docvet/services/adjuntos.py`
- Test: `tests/services/test_adjuntos.py`

**Interfaces:**
- Consumes: `paciente_para_cargar`, `marcar_anulado` y `obtener_estudio_bloqueado`.
- Produces:
  - `agregar_adjunto(session, actor, estudio_id: int, nombre_archivo: str, contenido: bytes, *, max_bytes: int, mime_type: str | None = None) -> EstudioAdjunto`
  - `leer_contenido_adjunto(session, actor, adjunto_id: int) -> bytes`
  - `anular_adjunto(session, actor, adjunto_id: int, motivo: str) -> EstudioAdjunto`
  - `eliminar_adjunto(session, actor, adjunto_id: int, motivo: str) -> EstudioAdjunto`

- [ ] **Step 1: Escribir los tests.** Usan `PDF = b"%PDF-1.4 prueba"`, `MAX = 1024` y un fixture `estudio`.
  - **Agregar:**
    - `test_agregar_adjunto_guarda_metadatos_sha256_y_contenido`: `sha256 == hashlib.sha256(PDF).hexdigest()`, `tamano_bytes == len(PDF)` y `mime_type == "application/pdf"` para `"informe.pdf"`.
    - `test_agregar_adjunto_extension_desconocida_usa_octet_stream`: `"datos.xyz123"` da `"application/octet-stream"`.
    - `test_agregar_adjunto_respeta_mime_type_indicado`
    - `test_agregar_adjunto_quita_carpetas_windows_y_posix` (Review Focus 1): `r"C:\fotos\rx.jpg"` da `"rx.jpg"`, y `"/tmp/eco.png"` da `"eco.png"`.
    - `test_agregar_adjunto_nombre_vacio_lanza_datos_invalidos`: con `"  "` y con `"C:\\"`.
  - **Tamaño (Review Focus 2):**
    - `test_agregar_adjunto_justo_en_el_limite_se_acepta`: `b"x" * MAX`.
    - `test_agregar_adjunto_un_byte_mas_lanza_datos_invalidos`: el mensaje contiene "supera el máximo".
    - `test_agregar_adjunto_vacio_lanza_datos_invalidos`
  - **Archivo repetido:**
    - `test_agregar_mismo_archivo_dos_veces_lanza_datos_invalidos`: el mensaje es "Ese archivo ya está adjunto a este estudio."
    - `test_agregar_mismo_archivo_despues_de_anularlo_se_acepta` (Review Focus 3).
  - **Rechazos al agregar:**
    - `test_agregar_adjunto_a_estudio_anulado_lanza_operacion_no_permitida`
    - `test_agregar_adjunto_paciente_dado_de_baja_lanza_operacion_no_permitida`
    - `test_agregar_adjunto_paciente_fallecido_se_acepta`
    - `test_agregar_adjunto_no_cambia_version_del_estudio`
    - `test_agregar_adjunto_sin_permiso_lanza_permiso_denegado`
  - **Carga diferida:** `test_listar_estudios_no_carga_contenido_de_adjuntos`. Después de `db_session.expire_all()`, llama a `listar_estudios` y comprueba que `"contenido" in inspect(adjunto).unloaded` para cada adjunto.
  - **Leer:**
    - `test_leer_contenido_adjunto_devuelve_bytes`
    - `test_leer_contenido_adjunto_anulado_esta_permitido`
    - `test_leer_contenido_adjunto_eliminado_lanza_operacion_no_permitida`
    - `test_leer_contenido_adjunto_alterado_lanza_adjunto_corrupto`: hace un `UPDATE estudio_adjunto SET contenido = 'otro'` con `text()`, después `expire_all()`, y espera `AdjuntoCorrupto`.
    - `test_leer_contenido_adjunto_inexistente_lanza_no_encontrado`
  - **Anular:**
    - `test_anular_adjunto_registra_motivo_quien_y_cuando`
    - `test_anular_adjunto_ya_anulado_lanza_operacion_no_permitida`
    - `test_anular_adjunto_de_estudio_anulado_lanza_operacion_no_permitida`
    - `test_anular_adjunto_sin_permiso_lanza_permiso_denegado`
    - `test_anular_adjunto_de_paciente_dado_de_baja_esta_permitido`
  - **Eliminar:**
    - `test_eliminar_adjunto_anulado_vacia_contenido_y_conserva_constancia`: `contenido is None`, `eliminado` es verdadero, `eliminado_by == propietario.id`, y el nombre, el hash y el tamaño se conservan.
    - `test_eliminar_adjunto_sin_anular_lanza_operacion_no_permitida`: el mensaje es "Anulá el archivo antes de eliminarlo."
    - `test_eliminar_adjunto_de_estudio_anulado_lo_anula_y_elimina`
    - `test_anular_estudio_no_anula_sus_adjuntos`: los adjuntos quedan con `anulado` falso.
    - `test_eliminar_adjunto_por_empleado_con_todos_los_permisos_lanza_permiso_denegado`: el mensaje es "Solo el propietario puede eliminar archivos."
    - `test_eliminar_adjunto_ya_eliminado_lanza_operacion_no_permitida`
    - `test_eliminar_adjunto_motivo_vacio_lanza_datos_invalidos`
    - `test_listar_estudios_despues_de_eliminar_muestra_adjunto_marcado` (Review Focus 5).
- [ ] **Step 2:** `uv run pytest tests/services/test_adjuntos.py -q`. Esperado: FAIL.
- [ ] **Step 3: Implementar** con estas reglas:
  - **Agregar:**
    - Validar el contenido y el nombre antes de bloquear.
    - Para el nombre: `PureWindowsPath(nombre).name.strip()`, de hasta 255 caracteres.
    - El MIME se toma de `mimetypes.guess_type(nombre)[0] or "application/octet-stream"`.
    - El mensaje de tamaño es `f"El archivo supera el máximo de {max_bytes / 1048576:g} MB."`.
    - Después: `paciente_para_cargar(estudio.paciente_id)`, `obtener_estudio_bloqueado` y el control del hash repetido con un `select` sobre los adjuntos no anulados.
  - **Anular y eliminar:** recargar el adjunto con `with_for_update` y `populate_existing`.
  - **Eliminar:** si el adjunto no está anulado pero su estudio sí, llama a `marcar_anulado` con el mismo motivo. Lleva un comentario sobre `VACUUM` y las copias de seguridad, tal como dice el diseño.
  - **Leer:** carga solo el contenido (`select(EstudioAdjunto.contenido)` o `undefer`) y verifica el hash con `hashlib.sha256`.
- [ ] **Step 4:** se corre de nuevo, y después `uv run pytest -q`. Esperado: PASS.
- [ ] **Step 5:** commit con "Fase 6: adjuntos de los estudios".

### Task 6: Cierre de la fase

**Files:**
- Modify: `docs/PLAN.md`

- [ ] **Step 1: Actualizar `docs/PLAN.md`.**
  - **Sección 3 del modelo de datos:**
    - `estudio.version`;
    - `estudio_movimiento`;
    - la anulación y la eliminación de los adjuntos;
    - descripción obligatoria e interpretación opcional.
  - **Fase 6:** marcarla ✅ con la fecha. Agregar los punteros al diseño y al plan, los servicios (`services/estudios.py` y `services/adjuntos.py`) y la nota sobre `VACUUM` y las copias de seguridad para el README de la fase 8.
  - **"Para la fase 7":**
    - "Mostrar anulados" en la pestaña Estudios;
    - "Agregar archivo" después de guardar;
    - el diálogo "Mover a otro animal" con motivo;
    - "Eliminar archivo" solo para el propietario;
    - mostrar `AdjuntoCorrupto` y `EstudioModificado`;
    - pasar `Settings.max_adjunto_bytes` a `agregar_adjunto`.
- [ ] **Step 2:** `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest --cov=docvet -q`. Esperado: todo en verde.
- [ ] **Step 3:** commit con "Fase 6: marcar como completada en el plan".
