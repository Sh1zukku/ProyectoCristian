# Fase 9: Recordatorios por WhatsApp con links wa.me — diseño

## Contexto
DocVet ya avisa por correo a los clientes el día de la próxima visita (fase 7d). La veterinaria quiere avisar también por WhatsApp sin trámites con Meta ni costo. Para eso se usan links wa.me (ver `docs/whatsapp-recordatorios.md`): DocVet arma el mensaje y quien atiende lo envía desde su WhatsApp.

Además, el cliente tiene que haber aceptado recibir recordatorios. Hoy no hay forma de registrarlo: se agregan en el cliente una casilla de consentimiento y otra por cada canal (correo y WhatsApp). Sin consentimiento no se pueden cargar recordatorios. Los teléfonos se toman como argentinos, salvo que se marquen como internacionales.

**Resultado esperado:** al entrar a DocVet, cada usuario ve una pestaña «Recordatorios de hoy» con los clientes a avisar ese día. Cada fila tiene el link de WhatsApp y una casilla «Enviado».

## Decisiones del usuario (2026-12-23)
- **Dónde va:** una pestaña más en la zona de pestañas de la sesión, junto a las fichas. Viene abierta al iniciar cada sesión, y un botón la vuelve a abrir.
- **Qué muestra:**
  - La fecha del día, sincronizada con la PC. Si cambia el día con la app abierta, se actualiza.
  - Por cliente: su nombre, el o los motivos de la visita, el link y la casilla «Enviado».
  - Un botón pasa a los recordatorios del día siguiente.
- **Consentimiento:**
  - Casilla «Quiere recordatorios» en el alta y la edición del cliente, con dos casillas debajo: «Por correo» y «Por WhatsApp».
  - Sin marcar, no se genera ningún recordatorio para ese cliente, ni por correo ni por WhatsApp.
  - Sin marcar, tampoco deja cargar recordatorios nuevos: la casilla del registro aparece deshabilitada y el servicio lo rechaza.
  - Cada canal se respeta por separado: sin «Por correo» no sale el correo, y sin «Por WhatsApp» el cliente no aparece en la pestaña.
- **Clientes ya cargados:** arrancan marcados los que tienen algún recordatorio vigente, así no se cancelan sus correos programados. El resto arranca sin marcar.
- **Teléfonos:**
  - Cada teléfono (principal y alternativo) tiene su casilla «Número internacional», que viene desmarcada.
  - Desmarcada, el número se toma como argentino y DocVet le agrega el `+54`.
  - Marcada, hay que escribir el número con el `+` y el código de su país.
- **Quién marca «Enviado»:** cualquier usuario activo, incluso uno de solo lectura.
- **Texto del mensaje:**
  ```
  Hola Ana, te escribimos de Veterinaria San Roque.
  Te recordamos que hoy, 23/12/2026, le toca a:
  - Luna: vacunación
  - Luna: desparasitación interna
  - Tom: control veterinario
  ¡Te esperamos!
  ```
  Para el día siguiente dice «mañana, 24/12/2026».
- **Teléfono no válido:** la fila muestra «Teléfono no válido» en lugar del link y un botón para abrir la ficha del cliente. Primero se prueba con el teléfono principal y, si no sirve, con el alternativo.
- **Marca «Enviado»:** una por cliente y día (enfoque A).

## Enfoques considerados
- **A. Una marca por cliente y día (elegido por el usuario):** es lo más simple. Un aviso que se agrega después de marcar la fila queda tapado por la marca.
- **B. Una marca por cada aviso:** la fila vuelve a quedar sin marcar si aparece un aviso nuevo. Se descartó por simplicidad.
- **Reusar la tabla `recordatorio`:** descartado, porque esa tabla refleja lo que confirmó Google y mezclar los canales complica `sincronizar`.

## Diseño

### Datos (una migración Alembic)
- **Consentimiento, en `cliente`:** `recordatorios_por_correo` y `recordatorios_por_whatsapp`, boolean, no nulos, con `server_default false`.
  - «Quiere recordatorios» no se guarda aparte: está marcada si hay al menos un canal. Una propiedad `acepta_recordatorios` del modelo lo calcula, y en las consultas se usa `or_` de las dos columnas.
  - La migración pone **los dos canales** en `true` para los clientes con algún registro con `enviar_recordatorio`, no anulado y con la próxima fecha desde hoy. Así siguen como estaban: con correo y apareciendo en la pestaña de WhatsApp.
  - Esa regla aplica a vacuna, antirrábica, desparasitación y consulta. Las columnas de fecha están en `_TIPOS` de `services/recordatorios.py`.
- **Teléfonos, en `cliente`:** `telefono_internacional` y `telefono_alternativo_internacional`, boolean, no nulos, con `server_default false`.
- Tabla nueva `aviso_whatsapp`:
  - Columnas: `id`, `cliente_id` (FK), `fecha` (date) y `enviado` (bool). Lleva `TimestampMixin` y `AuditoriaMixin`.
  - Único por `(cliente_id, fecha)`.
  - Desmarcar pone `enviado = false` y no borra la fila, así queda quién lo cambió.

### Servicios (sin Qt)
- **`services/recordatorios.py`:**
  - `avisos_deseados` agrega la condición `Cliente.recordatorios_por_correo`. Así el correo respeta el consentimiento sin tocar `sincronizar`: los correos de un cliente que lo desmarca se cancelan en la siguiente comparación.
  - `_texto` muestra «El cliente no quiere recordatorios» si no tiene ningún canal, y «Sin correo» si no tiene «Por correo» o no tiene dirección cargada.
  - Al desmarcar el consentimiento, los registros conservan su casilla. Como los avisos se calculan, dejan de salir. Si se vuelve a marcar, vuelven los que sigan vigentes. Decisión de diseño (no la pidió el usuario): evita tocar registros médicos desde el cliente.
- **No cargar recordatorios sin consentimiento:**
  - Los servicios que guardan `enviar_recordatorio` lanzan un error nuevo, `ClienteSinRecordatorios` (hereda de `DocVetError`), si recibe `True` y el cliente no acepta recordatorios. Son `registrar_*` y `editar_*` en `services/sanidad.py`, y `registrar_consulta` y `editar_consulta` en `services/clinica.py`.
  - Al editar un registro que ya tenía la casilla marcada, la interfaz manda `False`.
  - El chequeo va en un ayudante común en `services/registros_medicos.py`, junto a `paciente_para_cargar`.
- **`services/esquemas.py` y `services/clientes.py`:**
  - `DatosCliente` suma los dos canales y las dos marcas de número internacional. `services/clientes.py` los guarda como el resto de los campos.
  - Validación en `DatosCliente`:
    - Si un teléfono está marcado como internacional, tiene que empezar con `+`. El mensaje es «Un número internacional se escribe con + y el código del país».
    - Si no está marcado y empieza con un `+` que no es `+54`, el mensaje es «Si el número es de otro país, marcá "Número internacional"».
    - Fuera de eso, el teléfono sigue siendo texto libre. Los datos ya cargados no se corrigen solos: si no se pueden convertir, aparecen como «Teléfono no válido».
- **`services/whatsapp.py` (nuevo):**
  - `numero_whatsapp(texto, internacional) -> str | None`: pasa un teléfono de texto libre a formato wa.me.
    - **Internacional:** deja el código de país del `+` y los dígitos. Es válido si quedan entre 8 y 15 dígitos.
    - **Argentino** (desmarcado):
      - Deja solo los dígitos, quita `+54`, `0054` o `54`, el `9` y el `0` de la característica.
      - Si al número le sobra un `15` después de la característica, lo quita. La característica puede tener 2, 3 o 4 dígitos. Por eso el `15` se quita solo si quedan 12 dígitos y hay una única posición posible. Si hay duda, devuelve `None`: más vale «Teléfono no válido» que un link a otro número.
      - Es válido si quedan 10 dígitos, y devuelve `549` + esos dígitos.
    - Si no es válido, devuelve `None`.
  - `avisos_whatsapp(session, actor, fecha) -> list[AvisoCliente]`:
    - Exige lectura.
    - Toma los registros cuya próxima fecha es igual a `fecha`, con las mismas condiciones que `avisos_deseados` salvo la de tener correo: marcados, no anulados, animal activo y vivo, cliente activo y con `recordatorios_por_whatsapp`.
    - Agrupa por cliente y ordena por apellido y nombre.
    - Cada `AvisoCliente` lleva el id y el nombre del cliente, el teléfono elegido (el principal y, si no sirve, el alternativo), el número wa.me o `None`, la lista `(animal, motivo)`, si está enviado y el link armado.
    - Reutiliza `_TIPOS` y `motivo`. Conviene sacar a una función compartida la consulta base de registros, que hoy está dentro de `avisos_deseados`.
  - `texto_mensaje(nombre_cliente, veterinaria, fecha, hoy, avisos) -> str`: el texto de arriba.
    - Si no hay configuración de recordatorios, o la fila no tiene nombre de veterinaria, se omite «te escribimos de …».
    - El link es `https://wa.me/<número>?text=<texto con urllib.parse.quote>`.
  - `marcar_enviado(session, actor, cliente_id, fecha, enviado: bool)`:
    - Exige lectura (cualquier usuario activo) y hace un upsert sobre `aviso_whatsapp` con `created_by` y `updated_by`.
    - Lanza `NoEncontrado` si el cliente no existe.

### Interfaz
- **`ui/whatsapp.py` (nuevo), `RecordatoriosDelDiaPestana`:**
  - **Encabezado:** «Hoy, martes 23/12/2026», con botones «Hoy» y «Mañana».
  - **Tabla** (con `crear_tabla` y `llenar_tabla` de `ui/widgets/tabla.py`), con estas columnas:
    - Cliente.
    - Teléfono.
    - Motivos: una línea por animal y motivo.
    - Link: botón «Enviar por WhatsApp», o «Teléfono no válido» con un botón «Abrir ficha».
    - Enviado: casilla.
  - **Acciones:**
    - Doble clic en la fila abre la ficha del cliente (`sesion.abrir_cliente`).
    - El link se abre con un método nuevo `abrir_enlace(url)` en `contexto.archivos`, que usa `QDesktopServices.openUrl`. Los tests lo reemplazan con `ArchivosFalsos`.
    - La casilla «Enviado» llama a `marcar_enviado` por `sesion.intentar` y emite `datos_modificados`, para que otras pestañas recarguen.
  - **Recarga:**
    - Con `datos_modificados` y `actor_actualizado`, y al mostrarse (`showEvent`).
    - Un `QTimer` de un minuto compara `date.today()` con el día mostrado. Si cambió el día, recarga y vuelve a «Hoy».
    - Las recargas automáticas muestran los errores en una etiqueta `estado`, nunca en un modal (convención de la 7b).
  - Sin avisos, muestra «No hay recordatorios para este día».
- **`SesionUsuario`:**
  - `abrir_recordatorios_del_dia()` usa `abrir_pestana("recordatorios_dia", "Recordatorios de hoy", …)`.
  - Se llama al terminar `__init__`, así la pestaña viene abierta al iniciar cada sesión. La pestaña se puede cerrar como las demás.
- **`VentanaPrincipal._crear_menu`:** nueva acción «Recordatorios de hoy» en la barra de menú, junto a «Recordatorios y copia».
- **`ClienteDialogo`:**
  - **Consentimiento:**
    - La casilla «Quiere recordatorios» tiene debajo «Por correo» y «Por WhatsApp».
    - Al marcarla se marcan los dos canales.
    - Los canales se habilitan solo con ella marcada.
    - Si se desmarcan los dos canales, se desmarca sola.
    - En el alta viene sin marcar: el consentimiento es explícito.
  - **Teléfonos:** al lado de cada uno va la casilla «Número internacional», desmarcada por defecto.
- **`FichaCliente`:** muestra «Recordatorios: por correo y WhatsApp», «Recordatorios: solo por correo», «Recordatorios: solo por WhatsApp» o «Recordatorios: no». Cada teléfono internacional se muestra con su `+`.
- **`CasillaRecordatorio`** (`ui/widgets/recordatorio.py`):
  - El texto pasa a «Enviar recordatorio ese día».
  - `mostrar` recibe los canales del cliente.
  - **Sin ningún canal:** la casilla queda deshabilitada y desmarcada, y la ayuda dice «El cliente no quiere recordatorios. Se activan desde la ficha del cliente.». Así no se pueden cargar recordatorios nuevos.
  - **Con canales:** la ayuda dice por dónde saldrá: «Se enviará por correo a ana@… y por WhatsApp», o solo uno de los dos.
  - Hay que ajustar `sanidad_dialogo.py` y `consulta_pestana.py`, que la usan.

### Lo que queda a criterio de quien implementa
- Nombres internos, la forma exacta de las columnas y el estilo visual de la pestaña.
- Cómo se ordenan los motivos dentro de un cliente: por animal y luego por tipo.

## Pasos de trabajo (flujo del proyecto)
1. Crear la rama `fase-9-recordatorios-whatsapp` desde `master` actualizado.
2. Guardar este diseño en `docs/superpowers/specs/2026-12-23-fase-9-recordatorios-whatsapp-design.md`. Agregar la fase 9 en `docs/PLAN.md` y actualizar el estado en `CLAUDE.md`.
3. Hacer el plan con superpowers:writing-plans, en `docs/superpowers/plans/2026-12-23-fase-9-recordatorios-whatsapp.md`.
4. Ejecutar con TDD, en este orden:
   - migración y modelo;
   - consentimiento por canal y validación de teléfonos en `DatosCliente`;
   - consentimiento en `avisos_deseados`;
   - rechazo de recordatorios nuevos sin consentimiento en sanidad y clínica;
   - `numero_whatsapp`;
   - `avisos_whatsapp`, texto y link;
   - `marcar_enviado`;
   - diálogo y ficha del cliente;
   - casilla del registro;
   - la pestaña;
   - apertura por defecto y menú.
5. Revisión final de la rama y PR a `master`. El PR lo une el usuario.

## Verificación
- **Tests** (`uv run pytest`), entre otros:
  - `tests/db/test_migraciones.py`: la migración marca los dos canales solo a los clientes con recordatorios vigentes, y se puede bajar y volver a subir.
  - `tests/unit/test_esquemas_cliente*`: un número internacional sin `+` se rechaza, un `+` de otro país sin la marca se rechaza y un `+54` sin la marca se acepta.
  - `tests/services/test_recordatorios.py`: un cliente sin «Por correo» no tiene avisos de correo, y `_texto` lo informa.
  - Tests de sanidad y clínica: registrar o editar con la casilla marcada en un cliente sin consentimiento lanza `ClienteSinRecordatorios`, y con la casilla desmarcada funciona.
  - `tests/services/test_whatsapp.py`:
    - normalización argentina: `011 15-1234-5678`, `+54 9 351 123 4567` y `0351-4123456`; los números locales sin característica dan `None`;
    - normalización internacional: `+598 99 123 456` da `59899123456`;
    - agrupado por cliente, día de hoy y de mañana;
    - exclusiones: anulado, fallecido, baja, sin «Por WhatsApp» y casilla desmarcada;
    - texto y link codificado, y `marcar_enviado` con un usuario de solo lectura.
  - `tests/ui/test_recordatorios_del_dia.py` (pytest-qt):
    - la pestaña abre al iniciar la sesión, y cambia de «Hoy» a «Mañana»;
    - el cambio de día vuelve a cargar, con la fecha inyectada;
    - el link llama a `ArchivosFalsos.abrir_enlace`, y la casilla persiste;
    - un teléfono no válido muestra «Abrir ficha».
  - Tests existentes ajustados: diálogo de cliente, `CasillaRecordatorio` y `test_recorrido.py`.
- **Calidad:** `uv run ruff check` y `uv run ruff format --check`.
- **Prueba manual** con `uv run python -m docvet`:
  1. Cargar un cliente con consentimiento y teléfono, con un animal con una vacuna cuya próxima dosis sea hoy y un control mañana.
  2. Ver la pestaña abierta al entrar, abrir el link (WhatsApp con el texto escrito) y marcar «Enviado».
  3. Abrir otra sesión y ver la marca.
  4. Pasar a «Mañana».
  5. Desmarcar «Por WhatsApp» y comprobar que la fila desaparece.
  6. Desmarcar «Quiere recordatorios» y comprobar que la casilla de un registro nuevo queda deshabilitada.
  7. Cargar un teléfono internacional sin `+` y comprobar que no deja guardar.
