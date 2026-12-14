# Fase 6 — Estudios complementarios y adjuntos (diseño)

## Intención
Guardar en la ficha del animal los estudios complementarios: laboratorio, radiografía,
ecografía, citología u otros. Cada estudio guarda qué se pidió, qué se interpretó y los
archivos que lo respaldan, como PDFs o imágenes. Así el veterinario tiene en un solo lugar
la historia clínica y los estudios que la sostienen.

Con los estudios se cometen errores que no se dan en los otros registros. Un estudio
puede cargarse en el animal equivocado, y un archivo puede ser de otro paciente. Ese
archivo puede tener datos de otro cliente. Por eso esta fase, además de cargar, permite
corregir sin perder la trazabilidad:
- mover un estudio al animal correcto;
- anular un archivo equivocado;
- en casos excepcionales, que el propietario lo elimine de verdad.

Esta fase cubre los modelos, los servicios, la migración y los tests. La pestaña "Estudios",
la apertura de los archivos con la aplicación del sistema y la descarga corresponden a la
fase 7.

## Objetivos, no objetivos y anti-objetivos
- **Objetivos:**
  - Tablas `estudio`, `estudio_adjunto` y `estudio_movimiento`, con sus validaciones.
  - Servicios para registrar, editar, anular, mover, obtener y listar estudios.
  - Servicios para agregar adjuntos, leerlos, anularlos y eliminarlos.
  - Límite de tamaño configurable, hash SHA-256 y carga diferida del contenido.
  - Sumar el estudio a las reglas de fechas de los registros médicos (`_REGISTROS`).
  - Tests (TDD) y una migración de Alembic.
- **No objetivos:**
  - La interfaz: pestaña, abrir con la aplicación del sistema, descargar y extraer a un temporal (fase 7).
  - Vista previa o miniaturas de imágenes.
  - Mover vacunas o consultas a otro animal. Queda como idea para más adelante.
  - Mover un adjunto suelto de un estudio a otro.
  - Restringir los tipos de archivo.
  - Separar los datos por sucursal.
- **Anti-objetivos:**
  - Que listar estudios traiga los binarios.
  - Que un estudio cambie de animal o un archivo desaparezca sin dejar constancia.
  - Que alguien que no sea el propietario pueda borrar algo.
  - Que el archivo de otro cliente quede en la base sin forma de sacarlo.

## Decisiones del usuario (2026-12-14)
- **Mover un estudio:** el estudio completo, con sus adjuntos, se puede mover a **cualquier
  animal**, aunque sea de otro cliente. Queda constancia de cada movimiento.
- **Archivo equivocado:** se **anula** con un motivo. Después, **solo el propietario** puede
  **eliminarlo** de verdad.
- **Agregar archivos después:** un estudio se puede guardar sin archivos y sumarle adjuntos
  más tarde, por ejemplo cuando termina de descargarse la radiografía.
- **Dónde quedan las constancias:** cada una en su lugar natural (enfoque A, abajo).

## Enfoques considerados
- **A) Las constancias en su lugar natural (elegido).**
  - El adjunto eliminado conserva su fila: se vacía el contenido y se guardan quién lo eliminó, cuándo y por qué.
  - Los movimientos van a una tabla `estudio_movimiento`, con una fila por movimiento.
  - La ficha puede mostrar el archivo eliminado en su lugar, y las reglas se controlan con CHECK en la base.
- **B) Tablas de historial aparte**, por ejemplo `adjunto_eliminado`. Al eliminar se borra
  la fila y se copian sus datos. La constancia queda lejos del estudio y obliga a copiar
  campos. Se descartó.
- **C) Una bitácora general para toda la app.** Hoy es más de lo que se necesita. Conviene
  diseñarla cuando aparezcan más casos, con stock y ventas. Se descartó.

## Diseño

### Catálogo (`models/estudios.py`)
- **`TipoEstudio`:** un `StrEnum` con `laboratorio`, `radiografia`, `ecografia`, `citologia`
  y `otro`, en ese orden. Cada valor tiene una `etiqueta` para mostrar ("Radiografía",
  "Ecografía", "Citología", etc.), como `SistemaCorporal`.
- Se guarda como texto con CHECK (patrón `_enum_texto` de la fase 5).

### Modelos (`models/estudios.py`)
**`estudio`:** usa `TimestampMixin`, `AuditoriaMixin` y `AnuladoMixin` (con `check_anulacion()`).
- **Campos:**
  - `paciente_id`: FK a `paciente`, con índice.
  - `consulta_id`: FK a `consulta`, opcional, con índice.
  - `tipo`: `TipoEstudio`.
  - `fecha`: `date`, sin hora.
  - `descripcion`: `Text`, obligatorio. Dice qué se pidió, por ejemplo "Hemograma y bioquímica".
  - `interpretacion`: `Text`, opcional, porque el resultado puede llegar después.
  - `version`: entero, empieza en 1, como en la consulta.
- **Relaciones:**
  - `paciente`.
  - `consulta`.
  - `adjuntos`: carga `selectin` y orden por id.
  - `movimientos`: carga `selectin` y orden por id.
- **Consulta anulada:** el estudio conserva el vínculo con una consulta aunque la consulta
  se anule después, y sigue visible.

**`estudio_adjunto`:** usa `TimestampMixin`, `AuditoriaMixin` y `AnuladoMixin`.
- **Campos:**
  - `estudio_id`: FK a `estudio`, con índice.
  - `nombre_archivo`: `String(255)`.
  - `mime_type`: `String(100)`.
  - `tamano_bytes`: `BigInteger`, mayor que 0.
  - `sha256`: `String(64)`, en hexadecimal y minúsculas.
  - `contenido`: `LargeBinary` (`bytea`), **nullable** y **`deferred`**. Leer la fila no trae el binario.
  - Eliminación: `eliminado` (bool, por defecto false), `motivo_eliminacion`, `eliminado_at` y `eliminado_by` (FK a `usuario`).
- **CHECK:**
  - `tamano_bytes > 0`.
  - `eliminado = (contenido IS NULL)`: hay contenido si y solo si no está eliminado.
  - `eliminado = (motivo_eliminacion IS NOT NULL AND eliminado_at IS NOT NULL AND eliminado_by IS NOT NULL)`.
  - `NOT eliminado OR anulado`: solo se elimina un archivo ya anulado.
  - `check_anulacion()`.
- **Índice único parcial** sobre `(estudio_id, sha256)` con `WHERE NOT anulado`: el mismo
  archivo no se sube dos veces al mismo estudio. Un archivo eliminado siempre está anulado,
  así que también queda fuera del índice. (Decisión mía.)

**`estudio_movimiento`:** solo se inserta, nunca se modifica. Usa `TimestampMixin` y
`AuditoriaMixin`.
- **Campos:**
  - `estudio_id`: FK a `estudio`, con índice.
  - `paciente_origen_id` y `paciente_destino_id`: FKs a `paciente`.
  - `consulta_origen_id` y `consulta_destino_id`: FKs a `consulta`, opcionales.
  - `motivo`: `Text`, obligatorio.
- **CHECK:** `paciente_origen_id <> paciente_destino_id`.
- `created_at` y `created_by` dicen cuándo se movió y quién lo movió.

### DTOs (`services/esquemas.py`)
**`DatosEstudio`:** es inmutable y sirve para el alta y para la edición, que reemplaza todos los campos.
- **Campos:**
  - `tipo`: `TipoEstudio`.
  - `fecha`: no puede ser posterior a hoy.
  - `descripcion`: texto recortado, no vacío, de hasta 10.000 caracteres.
  - `interpretacion`: `TextoOpcional`, de hasta 10.000 caracteres.
  - `consulta_id`: `int | None = None`.

El archivo no va en un DTO: `agregar_adjunto` recibe el nombre y los bytes como argumentos.

### Servicios (`services/estudios.py`)
Siguen las convenciones de la fase 2: `session` + `actor`, `actor_vigente`, `flush()` sin
`commit()` y completar `created_by` / `updated_by`.

| Función | Permiso |
|---|---|
| `registrar_estudio(session, actor, paciente_id, datos)` | `estudios.editar` |
| `editar_estudio(session, actor, estudio_id, datos, *, version_esperada)` | `estudios.editar` |
| `mover_estudio(session, actor, estudio_id, paciente_destino_id, *, consulta_destino_id=None, motivo, version_esperada)` | `estudios.editar` |
| `anular_estudio(session, actor, estudio_id, motivo)` | `registros.anular` |
| `obtener_estudio(session, actor, estudio_id)` | lectura |
| `listar_estudios(session, actor, paciente_id, *, incluir_anulados=False)` | lectura |
| `agregar_adjunto(session, actor, estudio_id, nombre_archivo, contenido, *, max_bytes, mime_type=None)` | `estudios.editar` |
| `leer_contenido_adjunto(session, actor, adjunto_id) -> bytes` | lectura |
| `anular_adjunto(session, actor, adjunto_id, motivo)` | `registros.anular` |
| `eliminar_adjunto(session, actor, adjunto_id, motivo)` | solo el propietario |

**Registrar y editar.** Siguen las reglas comunes de `registros_medicos.py`:
1. `paciente_para_cargar` bloquea al paciente y rechaza uno dado de baja.
   `validar_fecha_en_vida` controla la fecha, con el texto "La fecha del estudio".
2. **`consulta_id`, si viene:**
   - Tiene que existir y ser del **mismo paciente**. Si no, se lanza `DatosInvalidos`.
   - Al registrar, o al cambiar de consulta en una edición, la consulta no puede estar anulada (`DatosInvalidos`).
   - Si la consulta no cambia, se acepta aunque se haya anulado después.
   - No se exige ninguna relación entre la fecha del estudio y la de la consulta: un estudio puede pedirse antes o llegar días después.
3. **Editar:**
   - Bloquea al paciente y después recarga el estudio desde la base con `with_for_update` y `populate_existing`, en el mismo orden que la consulta.
   - Si el estudio está anulado, se lanza `OperacionNoPermitida`.
   - Si la versión no coincide, se lanza `EstudioModificado`. Valida todo antes de tocar el objeto, y si sale bien suma 1 a `version`.
4. `Estudio` se agrega a `_REGISTROS` con la columna `fecha`. Así, `marcar_fallecido` y
   `editar_paciente` respetan también los estudios no anulados.

**Mover (decisión del usuario).**
- **Bloqueos:** se bloquean los dos pacientes **en orden de id**, para que dos movimientos
  cruzados no se traben. Después se recarga y se bloquea el estudio.
- **Validaciones:**
  - El estudio no puede estar anulado (`OperacionNoPermitida`).
  - La versión tiene que coincidir (`EstudioModificado`).
  - El destino tiene que ser distinto del paciente actual (`DatosInvalidos`).
  - El destino tiene que existir (`NoEncontrado`) y estar activo (`OperacionNoPermitida`).
  - La fecha del estudio tiene que caer dentro de la vida del destino (`DatosInvalidos`).
  - Si viene `consulta_destino_id`, tiene que ser del destino y no estar anulada (`DatosInvalidos`). Si no viene, el estudio queda sin consulta.
  - El motivo es obligatorio.
- **Paciente de origen:** no se le exige estar activo. Se puede sacar un estudio de un animal dado de baja o fallecido, porque se está corrigiendo un error.
- **Efecto:**
  - Inserta una fila en `estudio_movimiento` con el paciente y la consulta de origen y de destino.
  - Cambia `paciente_id` y `consulta_id` y suma 1 a `version`.
  - Los adjuntos acompañan al estudio, sin tocarlos.

**Anular el estudio:** se comporta igual que la consulta.
- El motivo es obligatorio y no se deshace. Anular uno ya anulado lanza `OperacionNoPermitida`.
- Suma 1 a `version`.
- No se anulan los adjuntos uno por uno: quedan ocultos porque su estudio está anulado.

**Obtener y listar:**
- `obtener_estudio` devuelve también los anulados, con sus adjuntos (sin contenido) y sus movimientos.
- `listar_estudios`:
  - Si el paciente no existe, se lanza `NoEncontrado`.
  - Ordena por `fecha` descendente y después por id descendente.
  - Por defecto excluye los anulados.
  - Funciona también para pacientes dados de baja o fallecidos.
  - **No carga el contenido** de ningún adjunto. Un test lo comprueba con `sqlalchemy.inspect(adjunto).unloaded`.
- Los adjuntos anulados y eliminados viajan con el estudio, marcados. La interfaz decide
  cómo mostrarlos, por ejemplo con "Mostrar anulados".

**Agregar un adjunto (decisión del usuario: en cualquier momento):**
- **El paciente y el estudio:** primero se bloquea al paciente del estudio con
  `paciente_para_cargar`, y después el estudio con `with_for_update`, en el mismo orden que
  al editar. Rige la regla de la fase 4: a un paciente dado de baja no se le cargan archivos.
  Un animal fallecido sigue activo, así que se le pueden sumar resultados que lleguen
  después, como una necropsia.
- Si el estudio está anulado, se lanza `OperacionNoPermitida`. No se exige versión: agregar
  un archivo no pisa texto ajeno, y no cambia `version`.
- **Validaciones:**
  - `max_bytes` lo pasa quien llama, desde `Settings.max_adjunto_bytes`. Los servicios no leen la configuración. Si el archivo pesa más, se lanza `DatosInvalidos` con el límite en MB. Un archivo vacío también se rechaza.
  - `nombre_archivo` se reduce al nombre, sin carpetas (`PurePath(...).name`), y se recorta. No puede quedar vacío y tiene como máximo 255 caracteres.
  - Si no viene `mime_type`, se deduce de la extensión con `mimetypes.guess_type`. Si no se puede, se usa `application/octet-stream`.
- **Guardado:** el servicio calcula el `sha256`. Si ese archivo ya está, sin anular, en el
  mismo estudio, se lanza `DatosInvalidos` ("Ese archivo ya está adjunto a este estudio").
  El control lo hace el servicio antes de insertar, y el índice único lo respalda.

**Leer el contenido:**
- **Cuándo se puede:**
  - Basta con permiso de lectura.
  - Se pueden leer los adjuntos anulados, para revisar qué se anuló.
  - Si el adjunto está eliminado, se lanza `OperacionNoPermitida`.
- **Integridad:** se vuelve a calcular el SHA-256. Si no coincide, se lanza el error nuevo
  `AdjuntoCorrupto`, que hereda de `DocVetError`. Así nunca se abre un archivo dañado como si
  fuera bueno. (Decisión mía.)

**Anular un adjunto:**
- Se usa `marcar_anulado`, con motivo obligatorio.
- Se lanza `OperacionNoPermitida` si el adjunto ya está anulado o si su estudio está anulado, porque ya está oculto.

**Eliminar un adjunto (decisión del usuario: solo el propietario):**
- **Quién puede:** se recarga el actor con `actor_vigente` y se exige que sea el propietario
  y esté activo. Si no, se lanza `PermisoDenegado` con un mensaje propio. No sirve
  `exigir_propietario`, porque su mensaje habla de gestionar usuarios.
- **Validaciones:**
  - El adjunto tiene que estar anulado, o su estudio. Si no, se lanza `OperacionNoPermitida` ("Anulá el archivo antes de eliminarlo").
  - El motivo es obligatorio.
  - Un adjunto ya eliminado lanza `OperacionNoPermitida`.
- **Efecto:**
  - `contenido = NULL`, `eliminado = True` y se completan `motivo_eliminacion`, `eliminado_at` y `eliminado_by`.
  - Si el adjunto no estaba anulado, porque solo lo estaba su estudio, se anula en el mismo paso con el mismo motivo, para cumplir el CHECK.
  - Se conservan el nombre, el tipo, el tamaño y el hash, como constancia.
- **Lo que no garantiza:** PostgreSQL no borra los bytes del disco al instante. Quedan
  hasta el próximo `VACUUM` y en las copias de seguridad que ya existan. Esto va anotado en
  el código y en el README de la fase 8.

### Errores nuevos (`errores.py`)
- `EstudioModificado(DocVetError)`. El mensaje dice: "Otra persona modificó este estudio.
  Recargalo y volvé a aplicar tus cambios."
- `AdjuntoCorrupto(DocVetError)`. Se lanza cuando el contenido no coincide con su hash.

### Migración
- Se genera una revisión nueva con `uv run alembic revision --autogenerate` y se revisa a mano.
- La revisión crea las tres tablas con sus CHECK, FKs, índices y el índice único parcial.
- El modelo se importa en `models/__init__.py`.
- El test de migraciones existente valida `upgrade` y `downgrade`.

## Decisiones mías (corregibles)
- **La descripción es obligatoria y la interpretación es opcional:** así se puede guardar el estudio mientras se espera el resultado.
- **No se exige relación entre la fecha del estudio y la de la consulta vinculada.**
- **Al mover**, el paciente de origen puede estar inactivo, pero el destino tiene que estar activo.
- **No se acepta el mismo archivo** (mismo hash) dos veces, sin anular, en el mismo estudio.
- **El hash se verifica en cada lectura** y, si no coincide, se lanza `AdjuntoCorrupto`.
- **Sin lista de tipos de archivo permitidos:** se guarda el MIME deducido. Con el límite de tamaño alcanza para esta etapa.
- **`max_bytes` es un argumento obligatorio del servicio:** quien llama lo toma de `Settings`, y los tests no dependen del archivo de configuración.
- **Agregar, anular o eliminar un adjunto no cambia la versión del estudio**: ninguna de esas acciones pisa el texto del estudio.
- **Anular y eliminar un adjunto no exigen que el paciente esté activo**: son correcciones, no cargas nuevas.

## Al cerrar la fase
Hay que actualizar en `docs/PLAN.md` el texto de la fase 6 y la sección 3 del modelo de datos:
- mover estudios y `estudio_movimiento`;
- anular y eliminar adjuntos;
- la versión del estudio;
- notas para la fase 7:
  - la pestaña Estudios lleva "Mostrar anulados";
  - el botón "Agregar archivo" está disponible después de guardar;
  - el diálogo "Mover a otro animal" pide un motivo;
  - "Eliminar archivo" solo aparece para el propietario;
  - si llega `AdjuntoCorrupto`, se muestra el mensaje.

## Para quien implemente
Queda a criterio de quien implemente:
- los nombres de las funciones privadas;
- cómo repartir los tests entre archivos;
- si el bloqueo de los dos pacientes al mover se agrega a `registros_medicos.py`;
- cómo exponer las etiquetas de `TipoEstudio`.
