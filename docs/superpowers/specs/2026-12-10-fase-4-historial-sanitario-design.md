# Fase 4 — Historial sanitario (diseño)

## Intención
Registrar la parte preventiva de la ficha de cada animal: vacunas, antirrábica y
desparasitaciones. Con esos datos, el veterinario sabe qué recibió el animal, cuándo, con qué
producto y cuándo le toca la próxima dosis. Esta fase cubre los modelos, los servicios y la
migración. La interfaz (pestaña "Sanidad" de la ficha del animal) es de la fase 7.

## Objetivos, no objetivos y anti-objetivos
- **Objetivos:**
  - Tablas `vacuna`, `antirrabica` y `desparasitacion`, con sus validaciones.
  - Servicios para crear, editar, anular, obtener y listar cada tipo de registro, con chequeo de permisos.
  - Un `AnuladoMixin` reutilizable para los registros médicos de las fases 5 y 6.
  - Tests (TDD) y una migración de Alembic.
- **No objetivos:**
  - Interfaz (fase 7).
  - Listados de "próximas dosis por vencer" y recordatorios a clientes. Se pueden sumar después sobre estas tablas.
  - Catálogo de productos o laboratorios: llega con el stock, en una etapa futura.
  - Vencimiento del producto: el usuario decidió no guardarlo.
- **Anti-objetivos:**
  - Borrar físicamente un registro médico.
  - Que un error de carga obligue a tocar la base a mano.

## Decisiones del usuario (2026-12-10)
- **Enfoque:** tres tablas, una por tipo de registro, con piezas compartidas (enfoque 1, abajo).
- **Animal fallecido:** se le pueden seguir cargando registros si la fecha de aplicación es
  igual o anterior a la de fallecimiento. En la práctica los registros se cargan en el día,
  pero se admite la carga con atraso.
- **Registros anulados:** no se borran. Al listar no aparecen, salvo que se pidan
  (`incluir_anulados=True`). En la fase 7 eso será una casilla "Mostrar anulados".
- Del plan: la fecha de la próxima dosis, refuerzo o tratamiento tiene que ser posterior a la
  de aplicación, y no se guarda la fecha de vencimiento del producto.

## Enfoques considerados
1. **Tres tablas, una por tipo de registro, con piezas compartidas (elegido).** Cada tabla
   tiene sus propios campos obligatorios, y la base los garantiza. La anulación vive en un
   mixin y las validaciones comunes en un módulo de servicio compartido. Respeta el modelo
   del plan.
2. **Una sola tabla `registro_sanitario` con una columna "tipo":** casi todos los campos
   quedan opcionales y la base ya no protege los datos de cada tipo. Se descartó.
3. **Tres tablas con un servicio genérico parametrizado por tipo:** hay menos código
   repetido, pero se hace más difícil de leer y de testear, y estorba cuando un tipo
   necesita una regla propia. Se descartó.

## Diseño

### Mixin de anulación (`db/mixins.py`)
`AnuladoMixin` agrega estas columnas:
- `anulado`: bool, por defecto false.
- `motivo_anulacion`: texto.
- `anulado_at`: timestamp con zona horaria.
- `anulado_by`: FK a `usuario`.

Lleva un CHECK de consistencia: `anulado` es verdadero si y solo si `motivo_anulacion` y
`anulado_at` tienen valor. Las fases 5 (consulta) y 6 (estudio) lo reutilizan.

Detalle técnico: el CHECK tiene que tener un nombre único en cada tabla. El mixin lo define
con `__table_args__` vía `declared_attr`, o cada modelo lo agrega. La forma queda a criterio
de quien implemente.

### Modelos (`models/sanidad.py`)
Los tres modelos usan `TimestampMixin`, `AuditoriaMixin` y `AnuladoMixin`, y tienen
`paciente_id` (FK a `paciente`, con índice). "Obligatorio" significa NOT NULL.

- **`vacuna`:**
  - Obligatorios: `nombre_comercial` y `fecha_aplicacion`.
  - Opcionales: `laboratorio`, `numero_lote` y `fecha_proxima_dosis`.
- **`antirrabica`:**
  - Obligatorios: `marca_comercial`, `principio_activo`, `fecha_administracion` y `dosis`.
  - Opcional: `fecha_proximo_refuerzo`.
- **`desparasitacion`:**
  - Obligatorios: `tipo`, `marca_comercial`, `principio_activo`, `fecha_administracion` y `dosis`.
  - Opcional: `fecha_proximo_tratamiento`.
  - `tipo` es un `StrEnum` `TipoDesparasitacion` (`interna` o `externa`), guardado como texto con CHECK. Sigue el mismo patrón que `Sexo` en `paciente`.
- Los nombres, marcas, principios activos, laboratorio y lote son `String(120)`. La dosis es
  `String(60)` y es texto libre, por ejemplo "1 comprimido" o "0,5 ml".
- Un CHECK en cada tabla exige que la próxima fecha sea nula o posterior a la de aplicación.

### DTOs (`services/esquemas.py`)
Hay tres: `DatosVacuna`, `DatosAntirrabica` y `DatosDesparasitacion`. Se usan para el alta y
para la edición, que reemplaza todos los campos.
- Los textos obligatorios se recortan y no pueden quedar vacíos.
- Los opcionales usan `_texto_opcional_hasta(120)`.
- Validaciones de los DTOs:
  - La fecha de aplicación no puede ser posterior a hoy.
  - La próxima fecha, si viene, tiene que ser posterior a la de aplicación.

### Servicios (`services/sanidad.py`)
Siguen las convenciones de la fase 2: `session` + `actor`, `actor_vigente`, `flush()` sin
`commit()` y completar `created_by` / `updated_by`. Por cada tipo hay cinco funciones:

| Función | Permiso |
|---|---|
| `registrar_vacuna(session, actor, paciente_id, datos)` | `sanidad.editar` |
| `editar_vacuna(session, actor, vacuna_id, datos)` | `sanidad.editar` |
| `anular_vacuna(session, actor, vacuna_id, motivo)` | `registros.anular` |
| `obtener_vacuna(session, actor, vacuna_id)` | lectura |
| `listar_vacunas(session, actor, paciente_id, *, incluir_anulados=False)` | lectura |

Lo mismo vale para `antirrabica` (`registrar_antirrabica`, etc.) y para `desparasitacion`
(`registrar_desparasitacion`, etc.). Las validaciones comunes van en funciones privadas
compartidas.

**Reglas al registrar y al editar:**
1. El paciente tiene que existir: si no, `NoEncontrado`. Al editar, el registro tiene que existir.
2. Si el paciente está dado de baja (`activo = False`), se lanza `OperacionNoPermitida`: primero hay que reactivarlo.
3. Si el paciente está fallecido y la fecha de aplicación es posterior a la de fallecimiento, se lanza `DatosInvalidos`.
4. Al editar, si el registro está anulado, se lanza `OperacionNoPermitida`.
5. Las validaciones se hacen antes de tocar el objeto, así un error no deja cambios pendientes en la sesión (igual que en `editar_paciente`).

**Anular:**
- El motivo es obligatorio: si viene vacío o con solo espacios, se lanza `DatosInvalidos`.
- Completa `anulado`, `motivo_anulacion`, `anulado_at` (hora actual) y `anulado_by`, y también `updated_by`.
- Anular un registro ya anulado lanza `OperacionNoPermitida`.

**Listar:**
- Si el paciente no existe, se lanza `NoEncontrado`.
- Ordena por fecha de aplicación descendente (lo más reciente primero) y después por id descendente.
- Por defecto excluye los anulados.
- Funciona también para pacientes dados de baja o fallecidos, porque leer su historia siempre está permitido.

### Coherencia con las fechas del paciente
- **Al registrar y al editar:** la fecha de aplicación no puede ser anterior a la fecha de
  nacimiento real del paciente (`DatosInvalidos`). Si el paciente solo tiene edad declarada,
  esta regla no se controla, porque esa fecha es aproximada. Es la misma regla que ya usa la
  fecha de fallecimiento.
- **Marcar el fallecimiento (decisión del usuario, 2026-12-10):** `marcar_fallecido` rechaza
  con `OperacionNoPermitida` una fecha anterior a la de algún registro sanitario **no anulado**
  del paciente. El mensaje explica que hay que corregir la fecha o anular esos registros. Las
  fases 5 y 6 sumarán sus registros a este mismo chequeo.
- **Cambiar la fecha de nacimiento (decisión mía, por simetría):** `editar_paciente` rechaza
  con `DatosInvalidos` una fecha de nacimiento posterior a algún registro no anulado.
- **Cómo armarlo:** las dos validaciones del paciente consultan las fechas de los registros
  médicos mediante una función compartida, por ejemplo en `services/registros_medicos.py`,
  que devuelve la primera y la última fecha de los registros no anulados de un paciente. Así
  `pacientes.py` no depende del detalle de cada tabla y las fases 5 y 6 solo agregan su
  tabla. Hay que sumar tests nuevos a los de la fase 3.

### Migración
Hay una revisión nueva, generada con `uv run alembic revision --autogenerate` y revisada a
mano. Crea las tres tablas con sus CHECK e índices. Los modelos se importan en
`models/__init__.py` para que Alembic los vea. El test de migraciones existente valida
`upgrade` y `downgrade`.

## Decisiones mías (corregibles)
- **La próxima dosis de la vacuna es opcional**, igual que en los otros dos tipos. El caso
  típico es la última dosis de un esquema. En el plan no figuraba como opcional.
- **Laboratorio y número de lote de la vacuna son opcionales.** Sirven para cargar una vacuna
  aplicada en otra veterinaria, de la que no se tienen esos datos.
- **Un animal fallecido puede recibir registros del mismo día de su fallecimiento**, no solo
  de días anteriores.
- **La anulación no se puede deshacer.** Si se anuló por error, se vuelve a cargar el registro.
- **Anular un registro de un paciente dado de baja o fallecido está permitido**, porque es
  una corrección.
- **Que el cliente esté dado de baja no bloquea la carga.** Solo cuenta el estado del paciente,
  porque dar de baja a un cliente no da de baja a sus animales.
- **La fecha de aplicación no puede ser anterior a la fecha de nacimiento real**, y por
  simetría no se puede mover la fecha de nacimiento a un día posterior a un registro cargado.
- **`obtener_*` también devuelve registros anulados:** se pidió uno en particular, no un listado.
- **No se guarda quién aplicó el producto:** `created_by` ya registra quién cargó el registro.

## Para quien implemente
Los nombres internos de las funciones privadas, cómo repartir los tests entre archivos y
la forma exacta de declarar los CHECK del mixin.
