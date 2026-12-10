# Fase 5 — Historia clínica (diseño)

## Intención
Registrar cada consulta del animal tal como la trabaja el veterinario: por qué vino (anamnesis),
qué se encontró (examen físico y por sistemas), qué se piensa (evaluación) y qué se hace
(plan). Con esto, la historia clínica queda completa, ordenada en el tiempo y trazable. Ningún
registro se borra, y queda constancia de quién atendió y de quién cargó la consulta.

En la práctica, un asistente suele cargar la consulta que atendió el veterinario. Por eso
la consulta guarda al veterinario que atendió, que se elige, separado de quién la cargó
(auditoría).

Esta fase cubre los modelos, los servicios, la migración y los tests. La interfaz (pestaña
"Historia clínica" con el formulario Anamnesis / Examen / Evaluación / Plan) es de la fase 7.

## Objetivos, no objetivos y anti-objetivos
- **Objetivos:**
  - Tablas `consulta` y `consulta_sistema`, con sus validaciones.
  - Servicios para registrar, editar, anular, obtener y listar consultas, con chequeo de permisos.
  - Marca "es veterinario" y matrícula en los usuarios, y un listado de veterinarios para elegir.
  - Sumar la consulta a las reglas de fechas de la fase 4.
  - Tests (TDD) y una migración de Alembic.
- **No objetivos:**
  - Interfaz (fase 7).
  - Estudios vinculados a una consulta (fase 6).
  - Recetas, impresión de la consulta, plantillas de texto y catálogo de diagnósticos.
  - Recordatorios de la fecha de control.
  - Separar los datos por sucursal (ver "Sucursales").
- **Anti-objetivos:**
  - Que la historia diga "normal" sobre un sistema que nadie revisó.
  - Borrar físicamente una consulta.
  - Que un error de carga obligue a tocar la base a mano.

## Decisiones del usuario (2026-12-10)
- **Examen por sistemas con tres estados:** normal, anormal y **no evaluado**. Depende de la
  consulta qué sistemas se revisan.
- **Veterinario de la consulta:** se elige entre los usuarios veterinarios. Por defecto se
  propone el veterinario líder (el propietario). Quien carga la consulta queda en la auditoría.
- **Sucursales:** la app puede usarse en dos sucursales del mismo veterinario líder, que quiere
  ver los datos de ambas. Para la ficha médica comparten una sola base sin separar nada. La
  separación por sucursal se evalúa en la etapa de ventas y stock.
- **Enfoque:** tabla `consulta` + tabla hija `consulta_sistema` (enfoque 1, abajo).
- **Ediciones simultáneas:** si dos personas editan la misma consulta desde distintos puestos,
  la que guarda segunda recibe un aviso en lugar de pisar los cambios de la primera (ver
  "Control de versión").

## Enfoques considerados
1. **`consulta` + `consulta_sistema` con 12 filas por consulta (elegido).** La base garantiza
   que cada sistema aparezca una vez por consulta y que el estado sea válido. Permite buscar
   más adelante por sistema y estado (por ejemplo, hallazgos cardiovasculares anormales). Es
   lo que pedía el plan. Exige algo más de código para crear y editar las filas hijas.
2. **Los sistemas en un JSON dentro de `consulta`:** es más simple de escribir, pero la base no
   valida el contenido y es más difícil buscar en él. Se descartó.
3. **24 columnas en `consulta`** (estado y hallazgos por sistema): es rígido, porque sumar un
   sistema obliga a migrar, y la tabla queda muy ancha. Se descartó.

## Diseño

### Usuarios veterinarios (`models/usuario.py`, `services/usuarios.py`)
- **Columnas nuevas en `usuario`:**
  - `es_veterinario`: bool, NOT NULL, por defecto false.
  - `matricula`: `String(30)`, opcional.
- **Propietario:** `crear_propietario_inicial` crea al propietario con `es_veterinario = True`.
  La migración marca como veterinario al propietario que ya exista.
- **`definir_veterinario(session, actor, usuario_id, *, es_veterinario, matricula)`:**
  - Solo el propietario puede usarla, como el resto de la administración de usuarios.
  - La matrícula se recorta y, si queda vacía, se guarda como `None`.
  - Se le puede quitar la marca a cualquier usuario, también al propietario. Las consultas
    ya cargadas conservan a su veterinario.
- **`listar_veterinarios(session, actor)`:**
  - Basta con permiso de lectura, porque el asistente lo necesita para cargar consultas (`listar_usuarios` es solo del propietario).
  - Devuelve los usuarios activos con `es_veterinario`.
  - Ordena primero al propietario y después por nombre. La interfaz preselecciona al primero.

### Catálogos (`models/clinica.py`)
- **`SistemaCorporal`:** un `StrEnum` con 12 valores en este orden, que es el que se muestra:
  `tegumentario`, `ojos`, `oidos`, `boca_dientes`, `linfonodulos`, `cardiovascular`,
  `respiratorio`, `digestivo`, `urinario`, `reproductor`, `musculoesqueletico` y `nervioso`.
  Cada valor tiene una etiqueta para mostrar (por ejemplo "Boca y dientes").
- **`EstadoSistema`:** un `StrEnum` con `normal`, `anormal` y `no_evaluado`.
- Los dos se guardan como texto con CHECK, siguiendo el patrón de `TipoDesparasitacion`.

### Modelos (`models/clinica.py`)
**`consulta`:** usa `TimestampMixin`, `AuditoriaMixin` y `AnuladoMixin` (con `check_anulacion()`).
- **Obligatorios:**
  - `paciente_id`: FK a `paciente`, con índice.
  - `fecha_consulta`: `date`, sin hora. Las consultas del mismo día se ordenan por id.
  - `veterinario_id`: FK a `usuario`.
  - `motivo_consulta`: `Text`.
- **Opcionales (anamnesis):** `historia` y `relato_propietario`, ambos `Text`.
- **Opcionales (examen físico):**
  - `peso_kg`: `Numeric(7, 3)`.
  - `temperatura_c`: `Numeric(4, 1)`.
  - `frecuencia_cardiaca`: entero (lpm).
  - `frecuencia_respiratoria`: entero (rpm).
  - `tllc_seg`: `Numeric(3, 1)`.
  - `mucosas`: `String(120)`, texto libre (por ejemplo "rosadas, húmedas").
- **Opcionales (evaluación):** `diagnosticos_diferenciales`, `diagnostico_provisorio` y
  `diagnostico_final`, los tres `Text`.
- **Opcionales (plan):** `plan_diagnostico`, `plan_terapeutico`, `pronostico` e
  `indicaciones_propietario`, todos `Text`, y `fecha_control` (`date`).
- **CHECK en la base:**
  - `fecha_control` tiene que ser nula o posterior a `fecha_consulta`.
  - Las mediciones, si vienen, tienen que ser positivas (`tllc_seg` admite 0).
  - Los rangos finos se validan en el DTO.
- **Relaciones:**
  - `sistemas`: hacia `ConsultaSistema`, con `cascade="all, delete-orphan"` y `lazy="selectin"`.
  - `veterinario`: hacia `Usuario`.
  - `paciente`: hacia `Paciente`.

**`consulta_sistema`:**
- **Campos:**
  - `consulta_id`: FK a `consulta`.
  - `sistema`: `SistemaCorporal`.
  - `estado`: `EstadoSistema`.
  - `hallazgos`: `Text`, opcional.
- La clave primaria compuesta (`consulta_id`, `sistema`) garantiza una fila por sistema.
- No lleva auditoría ni anulación propias: se crea, edita y anula junto con su consulta.
- **CHECK:** si el estado es `anormal`, los hallazgos no pueden ser nulos. Lo mismo valida el DTO,
  con un mensaje claro.

### DTOs (`services/esquemas.py`)
**`DatosSistema`:**
- `estado`: `EstadoSistema`.
- `hallazgos`: `TextoOpcional`.
- Si el estado es `anormal`, hacen falta hallazgos.
- Se admiten hallazgos con estado `normal` (por ejemplo "sarro leve") y con `no_evaluado`
  (por ejemplo "no se dejó revisar").

**`DatosConsulta`:** es inmutable y sirve para el alta y para la edición, que reemplaza todos
los campos y todos los sistemas.
- **Obligatorios:**
  - `fecha_consulta`: no puede ser posterior a hoy.
  - `veterinario_id`.
  - `motivo_consulta`: texto recortado, no vacío.
- **Campos de texto largos:** son opcionales, se recortan y, si quedan vacíos, se guardan como
  `None`. Tienen un tope de 10.000 caracteres para evitar errores de pegado.
- **Rangos de las mediciones:**

  | Campo | Rango | Decimales |
  |---|---|---|
  | `peso_kg` | más de 0 y hasta 1500 | hasta 3 |
  | `temperatura_c` | de 25 a 45 | 1 |
  | `frecuencia_cardiaca` | de 1 a 400 | enteros |
  | `frecuencia_respiratoria` | de 1 a 200 | enteros |
  | `tllc_seg` | de 0 a 10 | 1 |

  Los rangos son amplios a propósito: frenan errores de tipeo sin rechazar casos clínicos
  extremos.
- **`fecha_control`:** si viene, tiene que ser posterior a `fecha_consulta`.
- **`sistemas`:** es un `dict[SistemaCorporal, DatosSistema]`, por defecto vacío. Un sistema
  que no figura se guarda como `no_evaluado` sin hallazgos. La interfaz resuelve el botón
  "Marcar el resto como normal" completando el diccionario.

### Servicios (`services/clinica.py`)
Siguen las convenciones de la fase 2: `session` + `actor`, `actor_vigente`, `flush()` sin
`commit()` y completar `created_by` / `updated_by`.

| Función | Permiso |
|---|---|
| `registrar_consulta(session, actor, paciente_id, datos)` | `clinica.editar` |
| `editar_consulta(session, actor, consulta_id, datos, *, version_esperada)` | `clinica.editar` |
| `anular_consulta(session, actor, consulta_id, motivo)` | `registros.anular` |
| `obtener_consulta(session, actor, consulta_id)` | lectura |
| `listar_consultas(session, actor, paciente_id, *, incluir_anulados=False)` | lectura |

**Reglas al registrar y al editar.** Son las mismas de la fase 4, con la fecha de la consulta
como fecha del registro:
1. El paciente tiene que existir y su fila se bloquea (`with_for_update`). Si está dado de
   baja, se lanza `OperacionNoPermitida`. La fecha tiene que caer entre el nacimiento real,
   si está cargado, y el fallecimiento inclusive; si no, `DatosInvalidos`.
2. **Veterinario:**
   - Al registrar, tiene que existir, estar activo y tener `es_veterinario`. Si no, se lanza `DatosInvalidos`.
   - Al editar, si el veterinario no cambia, se acepta aunque ya no esté activo o ya no sea veterinario, porque la consulta es histórica. Si cambia, se valida como al registrar.
3. Al editar, si la consulta está anulada, se lanza `OperacionNoPermitida`.
4. Se valida todo antes de tocar el objeto, así un error no deja cambios pendientes en la sesión.
5. **Sistemas:**
   - Al registrar se crean siempre las 12 filas.
   - Al editar se actualizan las 12 filas existentes, sin borrarlas ni recrearlas.

**Anular:** se comporta igual que en la fase 4.
- El motivo es obligatorio.
- No se deshace.
- Anular una consulta ya anulada lanza `OperacionNoPermitida`.
- Los sistemas no se tocan.

**Obtener y listar:**
- `obtener_consulta` devuelve también las consultas anuladas, con sus sistemas.
- `listar_consultas`:
  - Si el paciente no existe, se lanza `NoEncontrado`.
  - Ordena por `fecha_consulta` descendente y después por id descendente.
  - Por defecto excluye las anuladas.
  - Funciona también para pacientes dados de baja o fallecidos.
- **Orden de los sistemas:** se entregan en el orden del catálogo, por ejemplo con una
  propiedad o un `order_by` sobre la relación. La forma queda a criterio de quien implemente.

### Control de versión (decisión del usuario)
- **Qué se guarda:** `consulta` tiene una columna `version` (entero, NOT NULL, empieza en 1).
  Aumenta en cada edición y en cada anulación. Puede ser la `version_id_col` de SQLAlchemy o
  un manejo explícito; lo decide quien implemente.
- **Cómo se usa:** `editar_consulta` recibe la versión que el usuario tenía abierta, en el
  argumento `version_esperada`. Si la versión actual de la consulta es otra, se lanza el error
  nuevo `ConsultaModificada`, que hereda de `DocVetError`. El mensaje dice: "Otra persona
  modificó esta consulta. Recargala y volvé a aplicar tus cambios." No se toca nada.
- **Leer la versión actualizada:** la comparación tiene que usar la versión real de la base, no
  una copia en caché de la sesión. Hay que recargar la fila de la consulta, por ejemplo con
  `with_for_update` o `populate_existing`, después de bloquear al paciente.
- **Anular:** no pide versión, porque no pisa texto. Si la consulta se anuló mientras otra
  persona la editaba, esa edición ya se rechaza porque está anulada.
- **Tests:**
  - editar con una versión vieja falla y no deja cambios;
  - editar con la versión correcta la incrementa.

### Reglas compartidas con la fase 4
- **Mover a un módulo común:** las piezas de `services/sanidad.py` que la consulta reutiliza
  (bloquear y validar el paciente, la fecha dentro de la vida del animal y la anulación) se
  pasan a `services/registros_medicos.py`, o a un módulo hermano. Así no se duplican.
- **Mensajes de error:** hoy hablan de "fecha de aplicación". Se parametrizan para que la
  consulta diga "fecha de la consulta".
- **Tests:** los de sanidad tienen que seguir pasando sin cambios de comportamiento.
- **Fechas de los registros:** `Consulta` se agrega a `_REGISTROS` con `fecha_consulta`.
  Así, `marcar_fallecido` y `editar_paciente` respetan también las consultas no anuladas.
  Hay que sumar tests en pacientes para esos dos casos.

### Migración
- Se genera una revisión nueva con `uv run alembic revision --autogenerate` y se revisa a mano.
- La revisión hace lo siguiente:
  - Agrega `es_veterinario` (con `server_default false`) y `matricula` a `usuario`.
  - Marca como veterinario al propietario existente: `UPDATE usuario SET es_veterinario = true WHERE es_propietario`.
  - Crea `consulta` y `consulta_sistema` con sus CHECK, índices y FKs.
- El modelo se importa en `models/__init__.py`.
- El test de migraciones existente valida `upgrade` y `downgrade`.

## Decisiones mías (corregibles)
- **Todos los sistemas arrancan en "no evaluado"**, y la interfaz tiene un botón "Marcar el
  resto como normal". Así la historia no afirma nada que no se revisó.
- **La fecha de la consulta no lleva hora.** Las consultas del mismo día se ordenan por orden
  de carga, y `created_at` ya guarda la hora exacta.
- **Solo son obligatorios la fecha, el veterinario y el motivo.** Así se puede guardar una
  consulta breve (un control) o completarla después editándola.
- **Una consulta se puede editar sin límite de tiempo hasta que se anula**, igual que en la
  fase 4. La auditoría (`updated_by` / `updated_at`) muestra quién la tocó por última vez.
- **No se guarda un historial de versiones de cada edición.** Si hace falta más adelante,
  se puede sumar una tabla de cambios.
- **Mucosas es texto libre** y no una lista cerrada: combina color, humedad y otros datos.
- **La matrícula es del usuario, no de la consulta.** Si cambia, las consultas viejas
  muestran la nueva. Si eso importara, se podría copiar a la consulta.
- **`definir_veterinario` va aparte de `crear_usuario`:** el alta queda como está y el
  propietario marca al veterinario en un segundo paso (en la interfaz puede ser la misma pantalla).

## Al cerrar la fase
Hay que actualizar el texto de la fase 5 y el modelo de datos en `docs/PLAN.md`:
- los tres estados de los sistemas, que arrancan en "no evaluado";
- los usuarios veterinarios;
- el control de versión;
- la nota sobre sucursales.

## Para la fase 6
- `estudio.consulta_id` apunta a `consulta`.
- Falta decidir qué pasa con los estudios de una consulta anulada.
- La sugerencia es que conserven su vínculo y sigan visibles, porque el estudio existe aunque
  la consulta se haya anulado.

## Para quien implemente
Queda a criterio de quien implemente:
- los nombres de las funciones privadas;
- cómo exponer el orden y las etiquetas de los sistemas;
- cómo repartir los tests entre archivos;
- si las piezas compartidas van en `registros_medicos.py` o en un módulo nuevo.
