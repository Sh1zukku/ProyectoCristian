# Plan: DocVet — Etapa 1: Ficha médica veterinaria

## Contexto
DocVet es una app de escritorio para una veterinaria. Más adelante sumará stock de productos y tickets de venta. Esta primera etapa cubre solo la **ficha médica**: usuarios con permisos, clientes, animales y, por cada animal, tres secciones (historial sanitario, historia clínica y estudios complementarios).
La carpeta del proyecto está vacía, así que se arranca de cero.

**Decisiones tomadas**
- **Lenguaje y datos:** Python con PostgreSQL. Los tests van con pytest.
- **Interfaz:** PySide6 (Qt).
- **Despliegue:** por ahora una sola PC. Después PostgreSQL podría pasar a un servidor en red con varias PCs. Por eso la conexión se configura y no queda fija en el código.
- **Sucursales** (decisión del usuario, 2026-12-10): la app puede usarse en dos sucursales del mismo veterinario líder, que quiere ver los datos de ambas. Para la ficha médica comparten una sola base, sin separar nada por sucursal. La separación se evalúa en la etapa de ventas y stock.
- **Adjuntos:** se guardan dentro de PostgreSQL (`bytea`) en una tabla aparte, y su contenido se carga solo al pedirlo.

## Stack
- **Lenguaje:** Python 3.12 y `pyproject.toml`, con dependencias manejadas por `uv` (o `pip`).
- **Interfaz y datos:** PySide6, SQLAlchemy 2.0 (ORM tipado), psycopg 3 y Alembic para las migraciones.
- **Validación:** pydantic v2 para los DTOs y la validación de formularios en la capa de servicios.
- **Contraseñas:** `argon2-cffi` para el hash.
- **Tests:** pytest, pytest-qt (interfaz) y pytest-cov. El linter es `ruff`.
- **Configuración:** archivo `config.toml` o variable de entorno `DOCVET_DATABASE_URL`. Pasar a un servidor en red es solo cambiar la URL.

## Arquitectura (por capas)
La interfaz no toca el ORM directamente. Así, cuando lleguen stock y ventas, se agregan como módulos nuevos sin rehacer lo anterior.
```
src/docvet/
  config.py            # carga de configuración (URL de la BD, límite de adjuntos)
  db/                  # engine, sessionmaker, Base declarativa, mixins (timestamps, auditoría)
  models/              # usuarios, clientes, pacientes, sanidad, clínica, estudios
  services/            # lógica de negocio + chequeo de permisos (sin Qt)
  auth/                # hashing, sesión actual, permisos
  ui/                  # PySide6: login, ventana principal, vistas y diálogos
  app.py               # punto de entrada
migrations/            # Alembic
tests/                 # unit (servicios/modelos) + ui (pytest-qt)
```

## Modelo de datos
Todas las tablas llevan `created_at`, `updated_at`, `created_by` y `updated_by` (FK a usuario). Los registros médicos no se borran físicamente: usan baja lógica (`anulado`, con motivo), para mantener la trazabilidad de la historia clínica.

**Usuarios y permisos**
- `usuario`: username, nombre, hash de contraseña, `es_propietario` (bool), activo, `es_veterinario` (bool) y `matricula` (opcional). El propietario es veterinario por defecto.
- `permiso_usuario`: (usuario_id, permiso). Los permisos son un enum fijo en código:
  - `clientes.editar`, `pacientes.editar`
  - `sanidad.editar`, `clinica.editar`, `estudios.editar`
  - `registros.anular`
- **Lectura:** siempre permitida para cualquier usuario activo. Es el permiso por defecto del usuario nuevo.
- **Propietario (veterinario):** hace todo, sin chequeo, y es el único que gestiona usuarios y permisos.
- **Primer arranque:** si no hay usuarios, un asistente crea la cuenta del propietario.

**Clientes y pacientes**
- `cliente`:
  - Datos personales: nombre, apellido, DNI/CUIT (opcional), observaciones.
  - Contacto: domicilio (calle, número, localidad, provincia, CP), teléfono, teléfono alternativo, correo.
  - Baja lógica: `activo` y `motivo_baja` (opcional). Un cliente dado de baja no se borra ni aparece en la búsqueda normal, pero se puede reactivar (decisión del usuario, 2026-12-09).
  - El DNI/CUIT es opcional, pero si se carga no puede repetirse.
- `paciente`: cliente_id, nombre, especie (texto libre), raza (texto libre, opcional), color (opcional), sexo (macho, hembra o desconocido), castrado (opcional) y fecha_nacimiento (opcional).
  - Si no hay fecha de nacimiento: `edad_declarada_anios`, `edad_declarada_meses` y `edad_declarada_fecha`. La edad sigue avanzando sola desde que se cargó.
  - Otros campos: activo, `motivo_baja` (opcional), fallecido y `fecha_fallecimiento`. Un animal fallecido sigue en la ficha, marcado, y su edad se calcula hasta la fecha de fallecimiento (decisión del usuario, 2026-12-09).
  - La edad se calcula en el servicio: con la fecha de nacimiento si existe, y si no con la edad declarada más el tiempo transcurrido.
  - La especie y la raza son texto libre que carga el veterinario, no un catálogo (decisión del usuario, 2026-12-09). Más adelante, con datos cargados, se puede armar una lista de especies a partir de los valores existentes (por ejemplo, para sugerencias o reportes).
- **Búsqueda:** sin distinguir mayúsculas ni acentos (extensión `unaccent` de PostgreSQL). También busca por DNI/CUIT. En los teléfonos y el DNI/CUIT se comparan solo los dígitos.

**Sección 1 — Historial sanitario**
- `vacuna`: paciente_id, nombre_comercial, laboratorio, numero_lote, fecha_aplicacion y fecha_proxima_dosis. No guarda la fecha de vencimiento del producto (decisión del usuario).
- `antirrabica`: paciente_id, marca_comercial, principio_activo, fecha_administracion, dosis y fecha_proximo_refuerzo (opcional).
- `desparasitacion`: paciente_id, tipo (interna o externa), marca_comercial, principio_activo, fecha_administracion, dosis y fecha_proximo_tratamiento (opcional).
- **Validación:** la fecha de la próxima dosis, refuerzo o tratamiento tiene que ser posterior a la de aplicación.

**Sección 2 — Historia clínica** (`consulta`, una fila por consulta)
- **Fecha:** fecha_consulta y veterinario: un usuario marcado como veterinario, que se elige (por defecto el propietario). Quien carga la consulta queda en la auditoría.
- **Anamnesis:** motivo_consulta, historia y relato_propietario.
- **Examen físico:** peso_kg, temperatura_c, frecuencia_cardiaca (HR), frecuencia_respiratoria (RR), tllc_seg (CRT) y mucosas (MM).
- **Examen por sistemas** (`consulta_sistema`): por cada sistema de un catálogo fijo, estado (normal, anormal o no evaluado) y hallazgos. Un sistema anormal exige hallazgos.
  - Sistemas: tegumentario, ojos, oídos, boca y dientes, linfonódulos, cardiovascular, respiratorio, digestivo, urinario, reproductor, musculoesquelético y nervioso.
  - Al crear la consulta se generan los 12 sistemas. Los que no se indican quedan como "no evaluado" (decisión del usuario, 2026-12-10): así la historia no afirma "normal" sobre algo que no se revisó. La interfaz ofrece "Marcar el resto como normal".
- **Ediciones simultáneas:** la consulta tiene una `version`. Si otra persona la modificó mientras se editaba, se avisa en lugar de pisar los cambios.
- **Evaluación:** diagnosticos_diferenciales, diagnostico_provisorio (presuntivo) y diagnostico_final (definitivo).
- **Plan:** plan_diagnostico, plan_terapeutico, pronostico, indicaciones_propietario y fecha_control.
- **Interfaz:** lista cronológica de consultas y un botón "Nueva consulta" que abre un formulario con pestañas Anamnesis / Examen / Evaluación / Plan.

**Sección 3 — Estudios complementarios**
- `estudio`: paciente_id, consulta_id (opcional, para vincularlo a una consulta del mismo paciente), tipo (laboratorio, radiografía, ecografía, citología u otro), fecha, descripción (obligatoria) e interpretación (opcional, porque el resultado puede llegar después).
  - Tiene una `version` para avisar de ediciones simultáneas, como la consulta.
  - Si la consulta vinculada se anula después, el estudio conserva el vínculo y sigue visible.
- **Mover un estudio** (decisión del usuario, 2026-12-14): el estudio completo, con sus adjuntos, se puede pasar a cualquier animal, aunque sea de otro cliente. Cada movimiento queda en `estudio_movimiento` (origen, destino, consultas de origen y destino, quién, cuándo y motivo).
- `estudio_adjunto`: estudio_id, nombre_archivo, mime_type, tamaño_bytes, sha256 y `contenido bytea`.
  - Va en una tabla separada y con carga diferida (`deferred`): listar estudios no trae los binarios.
  - Hay un límite de tamaño configurable (por ejemplo 25 MB por archivo).
  - Los archivos se agregan en cualquier momento a un estudio no anulado: se puede guardar el estudio y sumar la radiografía cuando termine de descargarse (decisión del usuario, 2026-12-14).
  - El mismo archivo (mismo SHA-256) no se adjunta dos veces, sin anular, al mismo estudio. Al leerlo se verifica el hash.
  - **Archivo equivocado** (decisión del usuario, 2026-12-14): se anula con un motivo. Después, **solo el propietario** puede eliminarlo: se vacía el contenido y quedan el nombre, el tipo, el tamaño, el hash y quién, cuándo y por qué lo eliminó.
- **Interfaz:** adjuntar varios archivos, abrirlos (se extraen a un temporal y se abren con la app del sistema) y descargarlos.

## Funcionalidades de interfaz (etapa 1)
1. Login y asistente de primer arranque.
2. Una sola ventana principal. Si entran varios usuarios en la misma PC, cada uno es una **pestaña de esa ventana**, nunca otra ventana. Dentro de cada pestaña: buscador de clientes (por apellido, nombre, teléfono o nombre de mascota).
3. Ficha del cliente: datos y lista de animales.
4. Ficha del animal con 3 pestañas: Sanidad, Historia clínica y Estudios.
5. Administración de usuarios (solo propietario): alta, baja, reseteo de clave y casillas de permisos.
6. Los botones de edición se ocultan o deshabilitan según los permisos. Además, el servicio vuelve a validar el permiso y lanza `PermisoDenegado`, así la seguridad no depende de la interfaz.

## Fases de implementación (con TDD en cada una)
0. ✅ **Guardar el plan para futuras sesiones** (completado 2026-12-08):
   - Copiar este plan a `docs/PLAN.md` dentro del proyecto. Cada sesión futura retoma desde ahí y marca las fases completadas.
   - Crear un `CLAUDE.md` en la raíz que apunte a `docs/PLAN.md`.
   - Registrar en la memoria de Claude un puntero a ese archivo.
1. ✅ **Base del proyecto** (completado 2026-12-08):
   - `pyproject.toml`, estructura de carpetas, configuración de ruff y pytest.
   - Configuración, engine y sesión.
   - Alembic inicializado.
   - Fixture de BD de test.
   - Notas: PostgreSQL de desarrollo corre en Docker (`docker compose up -d`, bases `docvet` y `docvet_test`). La configuración local va en `config.toml` (copiar de `config.example.toml`). El fixture de test exige que la base termine en `_test` porque recrea el esquema `public`. Todavía no hay migraciones: la primera se genera en la fase 2 con `uv run alembic revision --autogenerate`, después de importar los modelos en `migrations/env.py`.
2. ✅ **Usuarios y permisos** (completado 2026-12-08): modelos, hash, servicio de autenticación, verificador de permisos y tests de cada regla (propietario todo, usuario nuevo solo lectura, permisos asignados).
   - Convenciones para las fases siguientes:
     - Los servicios reciben `session` y `actor`, hacen `flush()` y nunca `commit()`: la transacción la maneja quien llama (la interfaz).
     - Antes de chequear permisos, recargar el actor con `actor_vigente(session, actor)` (`services/actor.py`), así una baja o un cambio de permisos hecho desde otra PC rige de inmediato.
     - Los modelos usan `TimestampMixin` y `AuditoriaMixin` (`db/mixins.py`), y los servicios completan `created_by` y `updated_by` con `actor.id`.
     - Los errores de negocio heredan de `DocVetError` (`errores.py`). Para distinguir violaciones de unicidad, usar `restriccion_violada(error)` (`db/restricciones.py`) con savepoints (`begin_nested`).
     - Los DTOs de entrada van en `services/esquemas.py` (pydantic). Las claves se manejan como `SecretStr`.
   - Detalles:
     - `permiso_usuario.permiso` es texto. Los valores que esta versión no conoce se leen como `PermisoDesconocido` y se conservan.
     - Un índice único parcial garantiza un solo propietario.
   - Recuperación de acceso del propietario (`services/cuenta.py`):
     - En el primer arranque se genera una **clave de recuperación** (formato `XXXX-XXXX-XXXX-XXXX-XXXX`, sin caracteres que se confundan). Solo se guarda su hash.
     - Sin iniciar sesión, `recuperar_acceso_propietario` define una contraseña nueva con esa clave.
     - Con la sesión iniciada:
       - `cambiar_clave_propia`: cualquier usuario, con su contraseña actual.
       - `cambiar_clave_con_recuperacion`: solo el propietario.
       - `regenerar_clave_recuperacion`: el propietario, con su contraseña actual.
     - La clave de recuperación sirve una sola vez. Cada uso o regeneración devuelve una nueva.
   - **Para la fase 7 (interfaz):**
     - El asistente de primer arranque debe mostrar la clave de recuperación y pedir confirmar que se anotó.
     - El login debe tener la opción "Olvidé mi contraseña".
     - Debe haber una pantalla "Mi cuenta" para cambiar la contraseña y regenerar la clave.
     - Cada vez que un servicio devuelva una clave de recuperación nueva, hay que mostrarla.
3. ✅ **Clientes y pacientes** (completado 2026-12-09): modelos, servicios CRUD con permisos, búsqueda y cálculo de edad. Tests incluidos.
   - Diseño en `docs/superpowers/specs/2026-12-09-fase-3-clientes-pacientes-design.md` y plan en `docs/superpowers/plans/2026-12-09-fase-3-clientes-pacientes.md`.
   - Servicios: `services/clientes.py` (incluye `buscar_clientes`) y `services/pacientes.py`. La edad se calcula con `calcular_edad(paciente, hoy)` (`services/edad.py`).
   - `TextoOpcional` (en `esquemas.py`) recorta los textos y convierte los vacíos en `None`. Usarlo en los DTOs de las fases siguientes.
   - La búsqueda usa la extensión `unaccent`, que crea la migración. En un servidor PostgreSQL ≥ 13, el dueño de la base la puede crear sin ser superusuario.
   - Las fases 4 a 6 deben verificar que el paciente exista con `obtener_paciente`, que lanza `NoEncontrado`. Lo más razonable es que además rechacen la carga de registros nuevos en animales fallecidos o dados de baja, pero eso se decide en cada fase.
4. ✅ **Historial sanitario** (completado 2026-12-10): vacunas, antirrábica y desparasitaciones, con sus validaciones y tests.
   - Diseño en `docs/superpowers/specs/2026-12-10-fase-4-historial-sanitario-design.md` y plan en `docs/superpowers/plans/2026-12-10-fase-4-historial-sanitario.md`.
   - Modelos en `models/sanidad.py`. Servicios en `services/sanidad.py`, con cinco funciones por tipo: `registrar_*`, `editar_*`, `anular_*`, `obtener_*` y `listar_*`.
   - **Anulación** (para las fases 5 y 6):
     - Los registros médicos usan `AnuladoMixin` y agregan `check_anulacion()` a su `__table_args__` (`db/mixins.py`).
     - Anular requiere `registros.anular` y un motivo. No se deshace, y un registro anulado no se edita.
     - `listar_*` oculta los anulados salvo `incluir_anulados=True`, y `obtener_*` los devuelve.
   - **Reglas de fechas** (decisiones del usuario, 2026-12-10). Aplican a todos los registros médicos:
     - No se cargan registros en pacientes dados de baja.
     - La fecha del registro va desde el nacimiento real, si está cargado, hasta el fallecimiento inclusive.
     - `marcar_fallecido` rechaza una fecha anterior a un registro no anulado. `editar_paciente` rechaza una fecha de nacimiento posterior a uno.
     - Las fases 5 y 6 tienen que agregar su tabla a `_REGISTROS` en `services/registros_medicos.py`.
   - **Para la fase 7:** la pestaña Sanidad lleva una casilla "Mostrar anulados".
5. ✅ **Historia clínica** (completado 2026-12-10): consulta, examen por sistemas, veterinarios, anulación, control de versión y tests.
   - Diseño en `docs/superpowers/specs/2026-12-10-fase-5-historia-clinica-design.md` y plan en `docs/superpowers/plans/2026-12-10-fase-5-historia-clinica.md`.
   - Modelos en `models/clinica.py` (`Consulta`, `ConsultaSistema`, `SistemaCorporal` con su `etiqueta`, `EstadoSistema`). Servicios en `services/clinica.py`: `registrar_consulta`, `editar_consulta(..., version_esperada=)`, `anular_consulta`, `obtener_consulta` y `listar_consultas`.
   - Usuarios: `definir_veterinario` (solo propietario) y `listar_veterinarios` (cualquier usuario activo), en `services/usuarios.py`.
   - Las reglas comunes de los registros médicos están en `services/registros_medicos.py`: `paciente_para_cargar`, `validar_fecha_en_vida`, `marcar_anulado` y `rango_fechas_registros`. La fase 6 las reutiliza y agrega su tabla a `_REGISTROS`.
   - **Para la fase 6:** `estudio.consulta_id` apunta a `consulta`. Sugerencia: los estudios de una consulta anulada conservan el vínculo y siguen visibles.
   - **Para la fase 7:**
     - El selector de veterinario preselecciona al primero de `listar_veterinarios`.
     - El formulario de la consulta tiene un botón "Marcar el resto como normal" y muestra los sistemas con `sistemas_en_orden`.
     - Al guardar se pasa la `version` con la que se abrió la consulta; si llega `ConsultaModificada`, se muestra el mensaje y se ofrece recargar.
     - La pestaña Historia clínica lleva una casilla "Mostrar anuladas".
     - La administración de usuarios permite marcar veterinarios y cargar su matrícula.
6. ✅ **Estudios y adjuntos** (completado 2026-12-14): subida, lectura, límite de tamaño, hash, carga diferida, mover estudios entre animales y anular o eliminar archivos. Tests incluidos.
   - Diseño en `docs/superpowers/specs/2026-12-14-fase-6-estudios-adjuntos-design.md` y plan en `docs/superpowers/plans/2026-12-14-fase-6-estudios-adjuntos.md`.
   - Modelos en `models/estudios.py` (`Estudio`, `EstudioAdjunto`, `EstudioMovimiento`, `TipoEstudio` con su `etiqueta`).
   - Servicios:
     - `services/estudios.py`: `registrar_estudio`, `editar_estudio(..., version_esperada=)`, `mover_estudio(..., motivo=, version_esperada=)`, `anular_estudio`, `obtener_estudio` y `listar_estudios`.
     - `services/adjuntos.py`: `agregar_adjunto(..., max_bytes=)`, `leer_contenido_adjunto`, `anular_adjunto` y `eliminar_adjunto` (solo el propietario, y solo un archivo anulado o de un estudio anulado).
   - `registros_medicos.py` suma `bloquear_paciente` (bloquea sin exigir que esté activo) y `Estudio` en `_REGISTROS`.
   - **Para la fase 8 (README):** al eliminar un archivo, PostgreSQL no borra los bytes del disco al instante. Quedan hasta el próximo `VACUUM` y en las copias de seguridad que ya existan.
   - **Para la fase 7:**
     - La pestaña Estudios lleva una casilla "Mostrar anulados". Los archivos anulados y eliminados se muestran marcados.
     - El botón "Agregar archivo" está disponible después de guardar el estudio. Se pasa `Settings.max_adjunto_bytes` a `agregar_adjunto`.
     - El diálogo "Mover a otro animal" pide el animal de destino, una consulta opcional de ese animal y un motivo.
     - "Eliminar archivo" solo aparece para el propietario.
     - Si llega `EstudioModificado`, se muestra el mensaje y se ofrece recargar. Si llega `AdjuntoCorrupto`, se muestra el mensaje y no se abre el archivo.
7. ✅ **Interfaz PySide6** (completado 2026-12-15): login, primer arranque, búsqueda, fichas, pestañas y administración de usuarios. Tests de humo con pytest-qt.
   - Diseño en `docs/superpowers/specs/2026-12-14-fase-7-interfaz-design.md`. Se entrega en tres sub-fases (7a, 7b y 7c), cada una con su plan y su PR.
   - **7a completada (2026-12-14):** arranque (`python -m docvet`), primer arranque, login, "Olvidé mi contraseña", varias sesiones a la vez, Mi cuenta y administración de usuarios. Plan en `docs/superpowers/plans/2026-12-14-fase-7a-base-y-cuentas.md`.
     - **Cambio del 2026-12-15 (pedido por el usuario):** las sesiones son pestañas de una única ventana. La 7a abría una ventana por usuario. `VentanaPrincipal` tiene el menú y las pestañas de usuarios; `SesionUsuario` es el contenido de cada usuario. La ✕ de una pestaña cierra esa sesión y la X de la ventana sale de la app.
     - Piezas para la 7b y la 7c:
       - Las acciones van por `SesionUsuario.intentar` (sesión corta, errores en castellano y revisión del usuario si llega `PermisoDenegado`).
       - Las fichas se abren con `SesionUsuario.abrir_pestana(clave, titulo, crear)`. Una pestaña con borrador define `tiene_cambios()`.
       - Los botones se refrescan con la señal `actor_actualizado`, que también se emite al cambiar de usuario.
       - Los modales pasan por `contexto.avisos`, que los tests reemplazan con `AvisosFalsos`.
     - La app lee el `.env` de la carpeta desde donde se ejecuta, como las migraciones.
   - **7b completada (2026-12-15):** buscador, fichas del cliente y del animal en pestañas, alta, edición, baja, reactivación y fallecimiento. Plan en `docs/superpowers/plans/2026-12-14-fase-7b-buscador-y-fichas.md`.
     - Piezas para la 7c:
       - Las secciones de `FichaAnimal.secciones` son provisorias: se reemplazan por Sanidad, Historia clínica y Estudios.
       - Las fichas heredan de `Ficha` (`ui/ficha.py`). `leer` trae todo lo que se muestra, `mostrar` actualiza la pantalla y `puede(permiso)` decide qué botones se ven.
       - Las recargas automáticas muestran los errores en la etiqueta `estado`, nunca en un modal.
       - Toda acción que guarda emite `sesion.datos_modificados` (`Ficha.ejecutar` ya lo hace). Con esa señal se recargan las fichas y el buscador.
       - Los datos cargados se muestran como texto plano (`etiqueta_valor`), y en títulos y botones se usa `sin_atajo`.
   - **7c completada (2026-12-15):** secciones Sanidad, Historia clínica y Estudios (con archivos y "Mover a otro animal") y pestaña de consulta. Plan en `docs/superpowers/plans/2026-12-15-fase-7c-secciones-medicas.md`.
     - Piezas reutilizables:
       - `SeccionAnimal` (`ui/seccion.py`) es la base de una sección de la ficha. `SeccionConDetalle` (`ui/seccion_detalle.py`) agrega la lista con el detalle al lado.
       - `ui/widgets/`: `fecha.py` (`campo_fecha`, `CampoFechaOpcional` y `sin_rueda`), `tabla.py` (`crear_tabla` y `llenar_tabla`, que conserva la fila elegida) y `detalle.py` (`PanelDetalle`).
       - Los archivos del disco pasan por `contexto.archivos`, que los tests reemplazan con `ArchivosFalsos`.
       - Con un conflicto de versión, `sesion.confirmar_recarga` ofrece "Recargar" o "Seguir editando".
     - **Para la fase 8:** si se arma un ejecutable, comprobar que incluya la traducción de Qt (`translations/qtbase_es.qm`; sin ella los botones salen en inglés y queda un aviso en el log) y que pueda crear y borrar la carpeta temporal donde se extraen los adjuntos (`docvet-*`).
   - **7d completada (2026-12-17):** recordatorios por correo a los clientes el día de la próxima visita, enviados por un script en la cuenta de Gmail de la veterinaria. Diseño en `docs/superpowers/specs/2026-12-16-fase-7d-recordatorios-design.md`, plan en `docs/superpowers/plans/2026-12-16-fase-7d-recordatorios.md` y guía de instalación en `docs/recordatorios.md`.
     - **Pendiente, con la cuenta real:** instalar el script definitivo y comprobar que un aviso llega con la PC apagada.
     - Piezas reutilizables:
       - `contexto.ejecutor` corre una tarea en segundo plano y entrega el resultado en el hilo de la interfaz. Los tests lo reemplazan con `EjecutorInmediato` o `EjecutorDiferido`.
       - `avisos_deseados` (`services/recordatorios.py`) decide qué avisos corresponden. Los servicios de clientes, animales y registros no saben de recordatorios: `sincronizar` compara y manda las diferencias.
       - `sesion.datos_modificados` también pide una comunicación con Google. Nada que escuche `recordatorios_actualizados` puede emitirla, porque se comunicaría sin parar.
       - Si cambia `correo/recordatorios.gs`, hay que subir su `VERSION`: así DocVet avisa que se vuelva a publicar.
       - `tests/google_en_memoria.py` reemplaza a Google. La lógica del script se prueba con Node (`tests/script/`).
     - **Para la fase 8:** el ejecutable tiene que incluir `docvet/correo/recordatorios.gs`, y el README tiene que enlazar `docs/recordatorios.md`.
8. ✅ **Empaquetado, instalación y copia de seguridad** (completado 2026-12-18): ejecutable con PyInstaller, migraciones al abrir, copia diaria a Drive y restauración. Diseño en `docs/superpowers/specs/2026-12-18-fase-8-empaquetado-design.md`, plan en `docs/superpowers/plans/2026-12-18-fase-8-empaquetado.md`; instalación, actualización y restauración en el README.
   - **Pendiente, con la PC y la cuenta reales:**
     - Instalar en la veterinaria.
     - Probar la copia en Drive con el tamaño real de los datos y con un archivo cercano a 20 MB (el límite de `doPost` del script no está documentado).
     - Probar una restauración completa.
     - Ejecutar una vez de punta a punta el camino principal de `pg_restore` con herramientas y servidor de la misma versión (en desarrollo solo corrió el alternativo, por la diferencia 19/16).
     - Mirar en pantalla el asistente de primer arranque y el aviso de actualización del ejecutable.
   - Piezas:
     - `docvet/respaldo/` (archivo de copia, herramientas de PostgreSQL, arranque con migración y restauración), `services/respaldo.py`, `ui/respaldador.py` y `ui/respaldo.py` (sección en Recordatorios y copia).
     - `admin.py` (`DocVetAdmin.exe`) y `empaquetado/` (receta `docvet.spec` y puntos de entrada). Se arma con `uv run pyinstaller empaquetado/docvet.spec --noconfirm`.
     - `ubicaciones.py`: configuración en `%PROGRAMDATA%\DocVet\` (`.env`, `config.toml`) y copias locales en `%PROGRAMDATA%\DocVet\respaldos\`.
   - **Cambio respecto del diseño:** `DocVet.exe --verificar` y `--restaurar` pasaron a `DocVetAdmin.exe verificar` y `DocVetAdmin.exe restaurar <archivo> [--reemplazar]`, un ejecutable de consola aparte, porque `DocVet.exe` no tiene consola.
   - Si cambia `correo/recordatorios.gs`, subir su `VERSION` (hoy 2; la copia a Drive la exige).
9. ✅ **Recordatorios por WhatsApp con links wa.me** (completada el 2026-12-23): pestaña «Recordatorios de hoy», abierta al iniciar cada sesión, con un link wa.me por cliente y una casilla «Enviado». Además, el consentimiento del cliente por canal (correo y WhatsApp) y la marca de número internacional en cada teléfono. Diseño en `docs/superpowers/specs/2026-12-23-fase-9-recordatorios-whatsapp-design.md` y plan en `docs/superpowers/plans/2026-12-23-fase-9-recordatorios-whatsapp.md`.
   - Sin consentimiento no se pueden cargar recordatorios nuevos, y no sale ningún aviso.
   - Los clientes ya cargados con recordatorios vigentes arrancan con los dos canales marcados.
   - **Pendiente, con la PC real:** la prueba manual del diseño (sección Verificación) con `uv run python -m docvet` y WhatsApp instalado.
   - Piezas reutilizables:
     - `registros_con_aviso` (`services/recordatorios.py`): la consulta base de los avisos, compartida por los correos y por WhatsApp.
     - `services/whatsapp.py`: lista del día por cliente, texto del mensaje, enlace wa.me y marca «Enviado».
     - `abrir_enlace` en `ContextoApp.archivos` (`ui/archivos.py`, con su falso en los tests): abre un enlace en el programa del sistema.
     - `ui/whatsapp.py`: la pestaña «Recordatorios de hoy», que se abre al iniciar cada sesión (`VentanaPrincipal._crear_sesion`) y desde el menú.
   - **Ajuste de las pruebas:** `DATOS_CLIENTE` ahora trae consentimiento, porque sin él no se cargan recordatorios. Las pruebas que cuentan pestañas suman la de «Recordatorios de hoy».

## Para la próxima versión
- **Activar el ícono** (preparado el 2026-12-26, todavía sin usar; diseño en `docs/superpowers/specs/2026-12-26-icono-design.md`):
  1. En `empaquetado/docvet.spec`, agregar `icon=os.path.join(RAIZ, "empaquetado", "docvet.ico")` a los dos `EXE`.
  2. Para el ícono de las ventanas: sumar `docvet.ico` a `datas` en `docvet.spec` y llamar a `setWindowIcon` sobre la `QApplication`, resolviendo la ruta tanto en el ejecutable como con `uv run python -m docvet`.
  3. Armar el ejecutable y mirar el ícono en el Explorador, el acceso directo y la barra de tareas.

## Estrategia de tests
- Se usa un PostgreSQL real con una base `docvet_test`, porque SQLite no se comporta igual con `bytea`, los enums y las fechas.
- La URL se toma de `DOCVET_TEST_DATABASE_URL`.
- El esquema se crea una vez por sesión con las migraciones de Alembic, lo que también valida las migraciones.
- Cada test corre dentro de una transacción que se revierte al final.
- Tests de servicios (la mayoría), de modelos y restricciones, y de humo de la interfaz con pytest-qt.

## Verificación
- `uv run pytest --cov=docvet`: todos los tests en verde.
- `uv run alembic upgrade head` sobre una base vacía, y `alembic downgrade base` / `upgrade` para validar las migraciones.
- `uv run python -m docvet`:
  1. Crear el propietario y crear un usuario empleado.
  2. Verificar que el empleado solo ve los datos, y que puede editar cuando se le asigna un permiso.
  3. Cargar un cliente con 2 animales, una vacuna, una antirrábica, una desparasitación y una consulta completa.
  4. Cargar un estudio con un PDF y una imagen, abrirlos y comprobar que se ven correctamente.
