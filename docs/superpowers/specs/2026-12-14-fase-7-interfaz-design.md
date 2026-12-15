# Fase 7 — Interfaz PySide6: diseño

Fecha: 2026-12-14. Rama de trabajo: `fase-7-interfaz` (ver "Entregas" para la división en sub-fases).

> **Cambio del 2026-12-15 (pedido por el usuario):** las sesiones simultáneas van como **pestañas de una única ventana**, no como una ventana por usuario. Este documento ya refleja el cambio.

## Intención

Las fases 2 a 6 dejaron toda la lógica de la ficha médica en servicios sin Qt. Esta fase construye la app de escritorio que la usa: login, primer arranque, buscador, fichas, las tres secciones médicas, administración de usuarios y "Mi cuenta".

**Quién la usa y cómo** (lo contó el usuario):
- Es una veterinaria chica. Comparten la PC el veterinario y el asistente.
- **Veterinario:** carga el resultado de las visitas (historia clínica, sanidad y estudios). Hace cargas largas, de formulario.
- **Asistente:** sobre todo busca datos de clientes y animales, y a veces da de alta animales nuevos. Hace consultas rápidas y altas cortas.
- **Lo que pidió:** poder tener **varias sesiones abiertas a la vez** en la misma PC, una por usuario, porque se turnan frente a la computadora.

## Objetivos
- Todo lo que hoy hacen los servicios se puede hacer desde la interfaz, respetando los permisos.
- Dos (o más) usuarios logueados a la vez en la misma PC, cada uno en su pestaña de la misma ventana, y cada cambio auditado a nombre de quien lo hizo.
- Buscar y abrir un animal es rápido. Cargar una consulta deja consultar el historial al mismo tiempo.
- Lo que carga una sesión (o, más adelante, otra PC) se ve en las demás sin reiniciar.
- Los pendientes "Para la fase 7" de `docs/PLAN.md` quedan cubiertos (ver la lista de control al final).

## Fuera de alcance
- Stock, ventas y tickets.
- Bloqueo por inactividad: el usuario lo descartó porque la veterinaria es chica.
- Trabajar la base en segundo plano (hilos). Se puede sumar si la base pasa a un servidor en red y se nota lento.
- Reportes, impresión y exportación de la ficha.
- Empaquetado e instalador (fase 8).
- Migraciones automáticas al arrancar: la base se prepara con `alembic upgrade head` (fase 8, README).

## Anti-objetivos (sería un fracaso aunque funcione)
- Un cambio queda registrado a nombre de otro usuario porque se escribió en la sesión equivocada.
- Una sesión muestra datos viejos y alguien pisa lo que cargó otro sin enterarse. Hay una excepción aceptada: los diálogos cortos (ver "Ediciones simultáneas").
- Una sesión deja un bloqueo de la base tomado y frena a la otra.
- La interfaz es la única barrera de permisos: el servicio siempre vuelve a validar, y la interfaz solo oculta o deshabilita.
- Un error de validación aparece en inglés o como un traceback.

## Restricciones
- La arquitectura por capas del plan: la interfaz llama a los servicios y no arma consultas ORM propias.
- Los servicios hacen `flush()` y nunca `commit()`: la interfaz maneja la transacción.
- `crear_fabrica_de_sesiones` ya usa `expire_on_commit=False`.
- Los textos de la interfaz van en castellano rioplatense, como el resto del proyecto.
- TDD: cada pantalla se escribe con su test de pytest-qt primero.

## Enfoques considerados

**Cómo se conecta la interfaz con la base:**
- **A) Una conexión corta por acción.** Elegido por el usuario. Cada acción (abrir ficha, buscar, guardar) abre una sesión, llama al servicio, hace commit o rollback y la cierra. Las fichas se recargan al volver a mostrarse. Nunca queda un bloqueo tomado, y las ediciones simultáneas de consultas y estudios se detectan con la `version` que ya tienen.
- **B) Una sesión de base abierta por usuario.** Descartado: cada usuario ve datos viejos y puede dejar tomados los bloqueos (`FOR UPDATE`) que usan los servicios mientras alguien tiene un formulario a medias.
- **C) Como A, pero en segundo plano.** Descartado por ahora: con la base local cada acción tarda milisegundos, y agrega complejidad sin beneficio visible.

**Navegación dentro de la sesión de un usuario** (vistos en bocetos):
- **Buscador fijo a la izquierda y fichas en pestañas a la derecha.** Elegido por el usuario.
- **Una pantalla por vez, con "Volver".** Descartado: solo deja ver una ficha a la vez.

**Dónde se escribe una consulta:**
- **En una pestaña propia, al lado de la ficha.** Elegido por el usuario.
- **En un diálogo modal.** Descartado: no deja mirar el historial mientras se escribe.

**Varias sesiones en la misma PC:**
- **Una sola ventana, con una pestaña por usuario logueado.** Elegido por el usuario el 2026-12-15, sin bloqueo por inactividad.
- **Una ventana por usuario logueado.** Fue la elección inicial y se implementó en la 7a. Reemplazada: al usarla, el usuario esperaba pestañas. Se pierde ver dos usuarios lado a lado; el riesgo de escribir en la sesión equivocada se compensa con la identidad visible (ver "Arranque y sesiones de usuario").
- **Un solo usuario con "Cambiar usuario"**. Descartado.

## Diseño

### Arranque y sesiones de usuario
- `python -m docvet` (`__main__.py` → `app.py`):
  1. Carga `Settings`.
  2. Crea el engine y la fábrica de sesiones.
  3. Comprueba que la base responda y tenga el esquema.
  4. Si no hay usuarios (`hay_usuarios`), abre el **asistente de primer arranque**. Si hay, abre el **login**.
- Un error de configuración o de conexión muestra un mensaje claro (qué falta y dónde se configura) y cierra la app.
- **Una única ventana principal, con una pestaña por usuario.** Es `VentanaPrincipal`, y el contenido de cada pestaña es un `SesionUsuario`. El objeto `Usuario` que devuelve `autenticar` queda como actor de esa sesión. El menú es uno solo y actúa sobre la sesión de la pestaña activa. Desde el menú "Sesión":
  - **"Abrir otra sesión…"** muestra el login. Si es correcto, abre una pestaña para ese usuario en la misma ventana. Si ese usuario ya tiene una pestaña, se activa esa en lugar de abrir otra (decisión mía).
  - **"Cerrar sesión"** cierra la pestaña de ese usuario, y pregunta antes si tiene cambios sin guardar. Si era la última, se oculta la ventana y vuelve el login.
  - La ✕ de la pestaña de un usuario equivale a "Cerrar sesión" de ese usuario.
  - **"Salir"** cierra todas las sesiones y la app. Si alguna tiene cambios sin guardar, pregunta una sola vez e indica de quién son. La X de la ventana equivale a "Salir" (decisión mía).
- **Identidad visible:** cada pestaña de usuario lleva su nombre y un círculo de su color. Adentro, la barra superior de la sesión muestra el nombre y el rol (Propietario, Veterinario o Usuario) sobre un color propio del usuario. El título de la ventana es `DocVet — <nombre>`, con el usuario de la pestaña activa.
  - El color sale de una paleta fija de 8 colores, según `usuario.id % 8`. Así no hace falta migrar (decisión mía).
- Un `ContextoApp` (o similar) reúne `Settings`, la fábrica de sesiones de la base y los avisos. Se pasa a la ventana y a cada sesión: nada global.

### Acceso a datos desde la interfaz
- Un único ayudante centraliza el ciclo "abrir sesión → servicio → commit/rollback → cerrar". Por ejemplo, `ejecutar(fn)` o un context manager `transaccion()`. Todas las pantallas lo usan.
- **Los datos que una pantalla muestra se leen dentro de esa misma sesión.** Se cargan en los widgets o en objetos simples antes de cerrarla, para no tocar relaciones perezosas de objetos desconectados (eso fallaría con `DetachedInstanceError`).
- **Recarga:** cada ficha se recarga cuando su pestaña vuelve a estar visible (también al cambiar de usuario), cuando la ventana vuelve a tener el foco y después de cada acción que la modifica. Así lo que carga otra sesión aparece sin hacer nada.
- **Errores:**
  - `DocVetError` → mensaje con el texto del error, que ya está en castellano.
  - `ConsultaModificada` / `EstudioModificado` → mensaje y opción "Recargar". El borrador no se descarta sin preguntar.
  - `AdjuntoCorrupto` → mensaje, y el archivo no se abre.
  - `PermisoDenegado` → mensaje, y se refrescan los permisos de la sesión (pudieron haber cambiado desde otra sesión).
  - `pydantic.ValidationError` → se traduce a castellano, se marca el campo y se muestra el mensaje junto al formulario. Los mensajes propios de los validadores (`ValueError`) ya están en castellano: se les quita el prefijo de pydantic. Las restricciones genéricas (obligatorio, largo máximo, fuera de rango, formato) se traducen con un mapeo por tipo de error y nombre de campo.
  - Cualquier otra excepción → mensaje genérico ("Ocurrió un error inesperado") y registro en un log. La ventana no se cae.
- **Permisos en pantalla:** los botones de edición se ocultan o deshabilitan con `tiene_permiso(actor, ...)`. Los permisos se refrescan con `actor_vigente` cada vez que se recarga una ficha.
- **Ediciones simultáneas** (decisión del usuario, 2026-12-14):
  - En las consultas y los estudios, la `version` detecta el conflicto (ver más abajo).
  - En los clientes, los animales y los tres registros de sanidad, **gana el último que guarda**. Estos servicios no tienen `version` y no se agrega.
  - Para achicar el riesgo, cada diálogo de edición lee los datos de la base al abrirse, nunca de lo que muestra la ficha.
- **Usuario dado de baja con la sesión abierta** (decisión mía):
  - En la próxima recarga o acción de esa sesión, o al pasar a su pestaña, `actor_vigente` muestra que el usuario ya no está activo (o que no existe).
  - Se muestra "Tu usuario fue dado de baja" y la sesión se cierra sin preguntar por los cambios sin guardar. Si había pestañas de consulta con cambios, el aviso dice que esos cambios no se guardaron. Si era la última sesión, vuelve al login.
  - Resetearle la contraseña no le cierra la sesión: la clave nueva rige en el próximo login.
  - Un cambio de permisos solo actualiza qué botones se ven.

### Ventana principal
```
┌ Sesión ▾  Usuarios  Mi cuenta ────────────────────────────────────────────┐
│ [● Dra. Pérez ✕] [● Juan Gómez ✕]                                         │
│ ● Dra. Pérez · Veterinario                                                │
│ [Buscar: apellido, nombre, teléfono, mascota] │ [Gómez, Laura] [Toby ✕] … │
│ Gómez, Laura · 11-4455-6677                    │                            │
│    Toby · Mishi                                │     ficha seleccionada     │
│ Gómez, Raúl · …                                │                            │
│ ☐ Incluir dados de baja      [+ Nuevo cliente] │                            │
└───────────────────────────────────────────────────────────────────────────┘
```
- **Buscador** (panel izquierdo, siempre visible):
  - Busca mientras se escribe, con una demora corta (unos 300 ms) usando `buscar_clientes`.
  - Cada resultado muestra el apellido y el nombre, el teléfono y los nombres de sus animales. Al hacer doble clic en el cliente se abre su ficha. Al hacer doble clic en un animal se abre la ficha del animal.
  - La casilla "Incluir dados de baja" muestra también a los clientes inactivos, marcados.
  - El botón "+ Nuevo cliente" requiere `clientes.editar`.
- **Pestañas de fichas** (derecha):
  - Si un cliente o animal ya está abierto, se activa su pestaña en vez de abrir otra.
  - Las pestañas se cierran con ✕. Las que tienen cambios sin guardar muestran ● y preguntan antes de cerrarse.
- **Menú:**
  - "Usuarios" aparece solo cuando la pestaña activa es la del propietario.
  - "Mi cuenta" aparece para todos.

### Ficha del cliente (pestaña)
- Muestra los datos personales y de contacto, en solo lectura, con un botón "Editar" que abre un diálogo con `DatosCliente`.
- Botones "Dar de baja" (con motivo) y "Reactivar".
- **Lista de animales:** usa `listar_pacientes`. Los dados de baja y los fallecidos aparecen marcados, y la lista muestra la edad (`calcular_edad`). Al hacer doble clic se abre la ficha del animal.
- Botón "+ Nuevo animal": abre un diálogo con `DatosPaciente`. En ese diálogo se elige entre fecha de nacimiento o edad declarada, y nunca ambas.
- Las ediciones requieren `clientes.editar` y `pacientes.editar`.

### Ficha del animal (pestaña)
```
Toby · Perro, Caniche · Macho castrado · 7 años 3 meses · Dueña: Gómez, Laura  [Editar datos]
[ Sanidad ] [ Historia clínica ] [ Estudios ]
```
- **Encabezado fijo:**
  - Nombre, especie, raza, sexo, castrado y edad.
  - El dueño, como enlace que abre la ficha del cliente.
  - Las marcas "FALLECIDO (fecha)" o "DADO DE BAJA", bien visibles.
  - Acciones: "Editar datos", "Dar de baja", "Reactivar" y "Marcar fallecido".
- **Sanidad:**
  - Tres secciones apiladas (Vacunas, Antirrábica y Desparasitaciones), cada una con su tabla, su botón "+ Agregar" y las acciones Editar y Anular sobre la fila elegida.
  - Cada registro se carga en un diálogo chico.
  - Una casilla "Mostrar anulados" muestra los anulados tachados y con su motivo.
- **Historia clínica:**
  - A la izquierda, la lista cronológica (fecha, motivo y veterinario) con la casilla "Mostrar anuladas". A la derecha, el detalle de la consulta elegida, en solo lectura, con Editar y Anular.
  - "+ Nueva consulta" y "Editar" abren la **pestaña de consulta** (ver más abajo).
- **Estudios:**
  - A la izquierda, la lista (fecha, tipo y descripción) con la casilla "Mostrar anulados". A la derecha, el detalle: datos, consulta vinculada y **lista de archivos**.
  - Los archivos anulados y eliminados aparecen marcados.
  - Acciones sobre el estudio:
    - "+ Nuevo estudio" y "Editar", en un diálogo.
    - "Anular".
    - "Mover a otro animal": un diálogo con un buscador de clientes que permite elegir el animal de destino, una consulta opcional de ese animal y un motivo.
  - Acciones sobre los archivos:
    - "Agregar archivo(s)": una selección múltiple, disponible solo para un estudio ya guardado y no anulado. Pasa `Settings.max_adjunto_bytes`.
    - "Abrir": lo extrae a un temporal y lo abre con la app del sistema.
    - "Descargar…": lo guarda donde se elija.
    - "Anular".
    - "Eliminar": solo lo ve el propietario.
- Animal dado de baja: se ocultan o deshabilitan las altas de registros médicos (los servicios igual las rechazan). Animal fallecido: se puede cargar hasta la fecha de fallecimiento (lo valida el servicio).

### Pestaña de consulta
- Título "Toby · Consulta nueva" o "Toby · Consulta 12/12/2026". Muestra ● si hay cambios sin guardar.
- **Cabecera:** fecha y veterinario. El selector de veterinario usa `listar_veterinarios` y preselecciona al primero. Al editar, preselecciona el de la consulta.
- **Sub-pestañas:**
  - **Anamnesis:** motivo (obligatorio), historia y relato del propietario.
  - **Examen:**
    - El examen físico (peso, temperatura, FC, FR, TLLC y mucosas).
    - Los 12 sistemas, en el orden de `SistemaCorporal` / `sistemas_en_orden`, cada uno con su estado (normal, anormal o no evaluado) y sus hallazgos.
    - Botón "Marcar el resto como normal", que solo cambia los que están "no evaluado".
    - Un sistema anormal sin hallazgos se marca en el formulario antes de guardar.
  - **Evaluación:** diferenciales, provisorio y final.
  - **Plan:** diagnóstico, terapéutico, pronóstico, indicaciones y fecha de control.
- **Guardar:**
  - Al editar, pasa la `version` con la que se abrió la consulta.
  - Si llega `ConsultaModificada`, avisa y ofrece "Recargar", que descarta los cambios propios y vuelve a leer, o "Seguir editando".
  - Al guardar bien, cierra la pestaña y recarga la ficha.
- Varias pestañas de consulta pueden estar abiertas a la vez (por ejemplo, de animales distintos).

### Primer arranque, login y Mi cuenta
- **Asistente de primer arranque:**
  1. Pide usuario, nombre y contraseña (dos veces) del propietario.
  2. Muestra la **clave de recuperación**, con un botón "Copiar", y una casilla obligatoria "La anoté en un lugar seguro" antes de continuar.
  3. Entra directo a la ventana principal.
- **Login:**
  - Pide usuario y contraseña, con el enlace "Olvidé mi contraseña".
  - Ese enlace abre un diálogo que pide la clave de recuperación y una contraseña nueva (`recuperar_acceso_propietario`). Aclara que es solo para el propietario: los demás usuarios le piden al propietario que les resetee la clave.
  - Muestra la clave de recuperación nueva que devuelve el servicio.
- **Mi cuenta:**
  - Para cualquier usuario: "Cambiar mi contraseña".
  - Solo para el propietario: "Regenerar clave de recuperación" y "Cambiar contraseña con la clave de recuperación".
- **Cada vez que un servicio devuelve una clave de recuperación nueva**, se muestra con el mismo diálogo del primer arranque: "Copiar" y la confirmación de que se anotó.

### Administración de usuarios (solo propietario)
- **Tabla de usuarios:** usuario, nombre, activo, veterinario, matrícula y permisos.
- **Acciones:**
  - "Nuevo usuario" (`NuevoUsuario`).
  - "Dar de baja" y "Reactivar".
  - "Resetear contraseña".
  - Casillas de permisos con las etiquetas en castellano, por ejemplo "Editar clientes" para `clientes.editar` (`asignar_permisos`).
  - "Es veterinario" y la matrícula (`definir_veterinario`).
- El propietario figura en la lista, pero no se le pueden quitar permisos (los tiene todos). Sí puede cargar su matrícula.
- La administración se abre como una pestaña más dentro de la sesión del propietario (decisión mía, por coherencia).

### Estructura de código
```
src/docvet/
  __main__.py            # python -m docvet
  app.py                 # arranque: settings, engine, primer arranque/login, ContextoApp
  ui/
    contexto.py          # ContextoApp, transaccion()
    errores.py           # traducción de excepciones y ValidationError a mensajes
    colores.py           # paleta por usuario
    widgets/             # piezas reutilizables (campo de fecha opcional, selector de veterinario,
                         #   diálogo de motivo, diálogo de clave de recuperación, buscador de clientes)
    login.py, primer_arranque.py, mi_cuenta.py, usuarios.py
    ventana_principal.py   # ventana única: menú y una pestaña por usuario
    sesion_usuario.py      # contenido de cada usuario: barra, buscador y fichas
    buscador.py
    ficha_cliente.py, ficha_animal.py
    sanidad.py, clinica.py (lista + pestaña de consulta), estudios.py
```
Es orientativa: el plan puede reagruparla.

### Tests (pytest-qt)
- Usan la base de test real y el `db_session` existente. El `ContextoApp` de los tests entrega esa sesión: el commit pasa a ser un savepoint y todo se revierte al final.
- **Por pantalla**, al menos:
  - Se abre con datos reales.
  - Una acción feliz guarda y la pantalla se actualiza.
  - Con un usuario sin permiso, los botones de edición no están disponibles.
  - Un error del servicio se muestra como mensaje, sin cerrar la ventana.
- **Casos clave:**
  - Primer arranque → clave de recuperación → ventana principal.
  - Login incorrecto.
  - Dos sesiones de usuarios distintos: lo que guarda una aparece en la otra al volver a su pestaña, y el `created_by` es el de cada uno.
  - Conflicto de versión en la consulta y en el estudio.
  - "Marcar el resto como normal".
  - Adjuntar, abrir (simulando la app del sistema) y descargar un archivo. Un archivo corrupto no se abre.
  - Mover un estudio.
  - Eliminar un archivo: el botón solo aparece para el propietario.
  - Traducción de `ValidationError`.
- Los `QMessageBox` y `QFileDialog` se reemplazan en los tests (con monkeypatch o una capa fina inyectable) para que no bloqueen.

### Entregas
Cada sub-fase va en su rama (desde `master` actualizado) con su PR, y `docs/PLAN.md` marca la fase 7 como completada recién al terminar la 7c.
- **7a — Base y cuentas:** `__main__`/`app`, `ContextoApp` y `transaccion`, traducción de errores, colores, primer arranque, login, "Olvidé mi contraseña", ventana principal vacía con menú y varias sesiones, Mi cuenta y administración de usuarios.
- **7b — Buscador y fichas:** buscador, pestañas, ficha del cliente, ficha del animal (encabezado y acciones del paciente) y diálogos de cliente y animal.
- **7c — Secciones médicas:** Sanidad, Historia clínica (lista y pestaña de consulta), Estudios (adjuntos y mover) y la verificación manual del plan.

La rama `fase-7-interfaz`, creada al empezar, se usa para este diseño y para la 7a.

Cada sub-fase tiene su propio plan en `docs/superpowers/plans/`, escrito al empezarla (decisión mía). Así las piezas compartidas que se definen en la 7a se ajustan con lo aprendido antes de planear la 7b y la 7c. Esas piezas son `transaccion()`, la traducción de errores y el buscador de clientes reutilizable, que también usa "Mover a otro animal".

## Lista de control: pendientes "Para la fase 7" de `docs/PLAN.md`
- [x] El primer arranque muestra la clave de recuperación y pide confirmar que se anotó.
- [x] El login tiene "Olvidé mi contraseña".
- [x] "Mi cuenta" permite cambiar la contraseña y regenerar la clave.
- [x] Se muestra cada clave de recuperación nueva.
- [x] Sanidad: casilla "Mostrar anulados".
- [x] Consulta: el selector de veterinario preselecciona al primero de `listar_veterinarios`.
- [x] Consulta: "Marcar el resto como normal" y los sistemas con `sistemas_en_orden`.
- [x] Consulta: `version` al guardar, y `ConsultaModificada` → mensaje y "Recargar".
- [x] Historia clínica: casilla "Mostrar anuladas".
- [x] Usuarios: marcar veterinarios y cargar la matrícula.
- [x] Estudios: casilla "Mostrar anulados", y los archivos anulados y eliminados marcados.
- [x] Estudios: "Agregar archivo" solo con el estudio guardado, pasando `max_adjunto_bytes`.
- [x] Estudios: "Mover a otro animal" (destino, consulta opcional y motivo).
- [x] Estudios: "Eliminar archivo" solo para el propietario.
- [x] Estudios: `EstudioModificado` → "Recargar", y `AdjuntoCorrupto` → mensaje, sin abrir.

## Decisiones de la 7c
- Hay un solo borrador de consulta nueva por animal: "+ Nueva consulta" activa el que ya está abierto.
- Después de guardar una consulta se cierra su pestaña y queda activa la ficha del animal.
- El estado de cada sistema son botones de opción: un solo clic por sistema.
- La rueda del mouse no cambia las fechas ni los selectores de los formularios médicos.
- "Mostrar anulados" de Estudios vale también para los archivos. Los archivos de un estudio anulado se ven todos.
- "Abrir" acepta solo una lista fija de extensiones (documentos, imágenes, video y audio). El resto, como los programas, solo se descarga.
- Si el veterinario de una consulta ya no está activo, al editarla sigue elegido y no se cambia solo.
- Si el registro elegido deja de estar en la lista (por ejemplo, se anuló), queda elegido el más reciente.

## Lo que queda para quien construye
- La disposición fina de cada formulario, los tamaños y los atajos de teclado.
- Cómo se presentan los resultados del buscador (lista con árbol o tabla).
- El formato exacto de los mensajes, siempre en castellano y sin trazas.
- El reparto de archivos dentro de `ui/`.
