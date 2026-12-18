# Fase 8 — Empaquetado, instalación y copia de seguridad (diseño)

## Intención
Cerrar la etapa 1 dejando DocVet funcionando en la PC de la veterinaria. Quien instala y
actualiza es el desarrollador, en persona. El veterinario solo abre el programa con doble clic.

La base vive **solo en esa PC** (decisión del usuario, 2026-12-18). Por ahora no hay red entre
sucursales. Si la PC se rompe, se la roban o le entra un virus, hoy se pierde todo. Por eso esta
fase suma una **copia de seguridad diaria al Google Drive** de la cuenta de Gmail que ya envía los
recordatorios.

## Objetivos, no objetivos y anti-objetivos
- **Objetivos:**
  - Un ejecutable (carpeta armada con PyInstaller) que corre sin Python, uv ni git en la PC.
  - Una guía de instalación y actualización para el desarrollador (README), con PostgreSQL nativo.
  - Al actualizar, la app aplica sola las migraciones, después de hacer una copia local completa.
  - Una copia diaria de la base, sin el contenido de los archivos adjuntos, a una carpeta del Drive
    de la cuenta de los recordatorios, con rotación.
  - Una forma probada de restaurar esa copia en una PC nueva.
- **No objetivos:**
  - Un instalador tipo Inno Setup o MSI, o actualizaciones automáticas por internet.
  - Una copia de los archivos adjuntos (decisión del usuario, 2026-12-18: «de momento me sirve
    solamente con la copia al drive»).
  - Una base en red o en la nube, o varias PCs.
  - Que el veterinario instale, actualice o restaure solo.
- **Anti-objetivos:**
  - Que una actualización deje la base a medio migrar y sin forma de volver atrás.
  - Que la copia falle durante días sin que nadie se entere.
  - Que la copia trabe la pantalla mientras se usa DocVet.
  - Que al reemplazar la carpeta del programa se pierda la configuración (`.env`).
  - Que la contraseña de la base o la clave secreta del script queden en el log o en un mensaje.

## Decisiones del usuario (2026-12-18)
- Instala y actualiza el desarrollador. La base va solo en la PC de la veterinaria.
- La copia de seguridad entra en esta fase y va al Drive de la cuenta de los recordatorios, sin
  los archivos de los estudios. Si se pierde la PC, los estudios vuelven con su descripción e
  interpretación, pero sin las radiografías, ecografías ni PDF.
- **Esto cambia un anti-objetivo de la 7d.** Allí se dijo: «Que salgan de la PC diagnósticos u
  otros datos clínicos». La copia sí los saca, hacia el Drive privado de la misma cuenta. Va sin
  cifrar: cifrarla obligaría a cuidar una contraseña más, y si se pierde, la copia no sirve.
- Empaquetado con **PyInstaller** (enfoque A).

## Enfoques considerados
- **A) Ejecutable con PyInstaller y migraciones automáticas al abrir (elegido).** En la PC no hay
  herramientas de desarrollo y el veterinario abre con doble clic. Para actualizar se reemplaza una
  carpeta. A cambio hay que mantener la receta de PyInstaller y probar el ejecutable en una PC limpia.
- **B) Código fuente con uv en la PC de la veterinaria.** Casi no requiere construir nada, pero
  deja herramientas de desarrollo instaladas, cada actualización se hace desde la consola y un
  error de `uv sync` se resuelve en el consultorio.
- Descartado: un instalador tipo Inno Setup. Suma trabajo y no hace falta si las instalaciones y
  actualizaciones las hace el desarrollador.
- **PostgreSQL:** se usa el instalador oficial para Windows, no Docker. Queda como servicio que
  arranca con Windows e incluye `pg_dump` y `pg_restore`. Docker Desktop pesa más, depende de WSL2 y
  la base recién arranca cuando alguien inicia sesión. Docker sigue siendo el entorno de desarrollo.

## Diseño

### 1. Ejecutable
- **Receta y comando:** la receta de PyInstaller (`.spec`) va en el repositorio, en modo carpeta
  (*onedir*), con un comando documentado para armarla. El resultado es `dist/DocVet/` con `DocVet.exe`
  y sin consola.
- **Qué tiene que incluir:**
  - Las migraciones de Alembic (`env.py`, `versions/` y lo que use `alembic.ini`).
  - `docvet/correo/recordatorios.gs`, que hoy se lee con `importlib.resources`.
  - La traducción de Qt (`translations/qtbase_es.qm`).
  - Las dependencias con partes nativas: psycopg binario y argon2-cffi.
- **Prueba de humo del ejecutable** (`DocVet.exe --verificar`): sin abrir ventanas, confirma que
  carga la configuración, encuentra las migraciones, el script `.gs` y la traducción, y que conecta
  con la base. Imprime o registra el resultado y sale con un código distinto de cero si algo falla.
  Sirve para comprobar el ejecutable recién armado y, en la veterinaria, para revisar la instalación.
  La carpeta temporal de los adjuntos (`docvet-*`) también se verifica: hay que poder crearla y borrarla.
- **Ubicación de las migraciones:** `db/migraciones.py` hoy busca `alembic.ini` y `migrations/` en la
  raíz del proyecto. Tiene que encontrarlas tanto en desarrollo como en el ejecutable. La forma queda
  a criterio de quien implemente: resolverlo cuando la app corre empaquetada (`sys.frozen`), o mover
  las migraciones dentro del paquete. En cualquier caso, `uv run alembic …` y los tests siguen
  funcionando igual.

### 2. Configuración en la PC instalada
- **Dónde vive:** la configuración (`.env` con `DOCVET_DATABASE_URL`, y `config.toml` opcional) va
  **fuera de la carpeta del programa**, en `%PROGRAMDATA%\DocVet\`. Así, reemplazar la carpeta al
  actualizar no la borra. Las PCs de la veterinaria pueden tener más de un usuario de Windows, y esta
  carpeta es común a todos.
- **Orden de búsqueda:**
  1. Variables ya definidas en el entorno.
  2. `DOCVET_CONFIG`, si apunta a un archivo.
  3. En el ejecutable, `%PROGRAMDATA%\DocVet\`.
  4. En desarrollo, la carpeta actual, como hoy.
- **Mensajes:** el de "sin conexión" tiene que nombrar la ubicación real del archivo. El de "faltan
  tablas", que hoy pide ejecutar `uv run alembic upgrade head`, desaparece en el ejecutable, porque
  las migraciones se aplican solas (ver 3).

### 3. Migraciones al abrir
- **Solo en el ejecutable** (decisión de diseño): en desarrollo la base corre en Docker y no suele
  haber `pg_dump` en la PC. Ahí todo sigue como hoy: el mensaje "faltan tablas" y
  `uv run alembic upgrade head`. La lógica se escribe aparte de `sys.frozen`, para poder probarla
  con tests, y el arranque la usa solo cuando corre empaquetado.
- **Al arrancar**, después de conectar, la app compara la revisión de la base con la que trae el
  programa:
  - **Igual:** sigue normalmente.
  - **Base vacía** (instalación nueva): aplica las migraciones sin preguntar y sigue al asistente de
    primer arranque.
  - **Base más vieja** (actualización):
    1. Avisa: "DocVet se actualizó y tiene que actualizar la base de datos. Antes se hace una copia
       de seguridad."
    2. Hace una **copia local completa, con los archivos adjuntos** (`pg_dump`), en
       `%PROGRAMDATA%\DocVet\respaldos\antes-de-actualizar-<fecha>-<revisión>.dump`.
    3. Recién entonces aplica las migraciones.
    - Si la copia falla, no migra y no abre.
    - Si la migración falla, no abre y el mensaje dice dónde quedó la copia. Cada migración de
      Alembic corre en su transacción, así que en PostgreSQL un error no deja cambios a medias.
  - **Base más nueva que el programa**, o una revisión que el programa no conoce: no abre. Dice que
    el programa es más viejo que la base y que hay que instalar la versión actual.
- **Se conservan** las últimas 5 copias "antes de actualizar" y se borran las más viejas.
- La base es de una sola PC, así que no hace falta coordinar con otras instancias abiertas. Igual
  conviene un *advisory lock* durante la migración, como ya hace la sincronización.

### 4. Copia de seguridad diaria a Drive
**Qué se copia**
- Un `pg_dump` en formato *custom* (comprimido) de toda la base, salvo el contenido de los archivos
  adjuntos:
  - Se excluyen los datos de `estudio_adjunto`.
  - Se agregan sus filas sin la columna `contenido` (por ejemplo, con un `COPY (SELECT …) TO STDOUT`
    a un CSV).
  - Las dos partes viajan en un solo archivo, por ejemplo un `.zip` con el dump, el CSV y un pequeño
    `manifiesto.json` (versión de DocVet, revisión de Alembic, fecha y cantidad de filas).
- El formato exacto del archivo queda a criterio de quien implemente, siempre que la restauración
  (ver 5) lo pueda leer.

**Dónde se guarda**
- En una carpeta del Drive de la cuenta de los recordatorios, llamada «Respaldos DocVet».
- Se conservan las **últimas 30 copias** y el script borra las más viejas, enviándolas a la papelera.

**Cómo llega a Drive**
- El script de Apps Script suma una acción `respaldo`: recibe el nombre, el contenido en base64 y el
  SHA-256, verifica el hash, guarda el archivo y aplica la rotación.
- Usa `DriveApp`, así que al reinstalarlo Google pide permiso para ver y administrar los archivos de
  Drive. `docs/recordatorios.md` lo tiene que decir. Si se usa un alcance más chico, como
  `drive.file` en el manifiesto, mejor, pero no debe complicar la instalación.
- Su `VERSION` pasa a 2, y DocVet ya avisa que hay que volver a publicarlo.
- **Script desactualizado** (decisión de diseño): la copia no depende de la versión guardada, que
  solo se actualiza al sincronizar los recordatorios. Siempre intenta `respaldo`. El script v1
  contesta `{ok: false, error: 'pedido', detalle: 'Acción desconocida'}`; DocVet lee esa respuesta
  como «el script de Gmail está desactualizado: copialo y volvé a publicarlo» y la guarda como error.
  La respuesta exitosa trae la `version`, que se anota igual que al sincronizar.
- **Tamaño máximo:** no hay un límite documentado de cuánto acepta `doPost`. DocVet no envía copias
  de más de **20 MB**, ya codificadas. Si una copia lo supera, falla con un mensaje claro y no se
  parte en pedazos. Hay que probar el envío real con un archivo cercano a ese tamaño.

**Cuándo**
- Al abrir DocVet y después cada hora, en segundo plano (`contexto.ejecutor`), si pasaron **24 horas
  o más** desde la última copia exitosa. Si la PC estuvo apagada, la copia sale al volver a abrirla.
- Sigue el mismo patrón que el `Sincronizador`: nunca interrumpe a quien está trabajando, y un error
  queda guardado y se reintenta en la próxima vuelta.
- Al salir no se espera a una copia en curso: se cancela y se hace la próxima vez.

**Configuración y estado**
- Una tabla de una sola fila, con su migración, guarda:
  - si la copia está activada,
  - la fecha de la última copia exitosa,
  - el último intento y el último error.
- La URL y la clave salen de la configuración de los recordatorios: la copia necesita el script
  instalado.
- **Funciona aunque los recordatorios estén desactivados.** Si desactivarlos hoy borra la URL, hay que
  revisarlo para que la copia siga teniendo a dónde enviar.
- La copia se activa por defecto cuando hay un script configurado.

**Interfaz (solo el propietario)**
- La pantalla que hoy es "Recordatorios" suma una sección "Copia de seguridad en Drive" con:
  - la casilla de activación,
  - la fecha de la última copia y el último error,
  - el botón "Hacer copia ahora".
- Si el menú pasa a llamarse de otra forma (por ejemplo "Google"), es decisión de quien implemente.
- **Aviso en la ventana:** si pasan **3 días** sin una copia exitosa con la copia activada, se avisa a
  todos los usuarios, igual que el aviso de los recordatorios sin comunicación.

**`pg_dump` y `pg_restore`**
- Se buscan en la ruta que indica `config.toml` (`[respaldo] bin = "C:\\Program Files\\PostgreSQL\\17\\bin"`).
  Si no está indicada, se busca la versión más alta en `C:\Program Files\PostgreSQL\*\bin`.
- La contraseña se pasa por la variable de entorno `PGPASSWORD` del proceso hijo, nunca en la línea
  de comandos.
- En el ejecutable, el proceso hijo no tiene que abrir una ventana de consola.

### 5. Restauración
- `DocVet.exe --restaurar <archivo>` restaura una copia de Drive en una base **vacía**: puede tener
  extensiones como `unaccent`, pero no tablas de DocVet. Si las tiene, se niega, salvo que se agregue
  `--reemplazar`. En ese caso primero hace una copia local completa de lo que hay, como "antes de
  restaurar", y después vacía el esquema y restaura.
- Pasos:
  1. Ejecuta `pg_restore` y carga las filas de `estudio_adjunto` desde el CSV.
  2. Si la copia es de una revisión anterior, aplica las migraciones que falten.
- **Los archivos que no viajaron** quedan como **anulados y eliminados**, con el motivo «No incluido
  en la copia de seguridad (restaurada el <fecha>)». Así se aprovechan los estados que ya existen: la
  ficha los muestra marcados y nadie intenta abrirlos. El usuario que figura en la eliminación es el
  propietario.
- También restaura una copia local "antes de actualizar". Esa copia trae los archivos, así que solo
  ejecuta `pg_restore`.
- El README describe el procedimiento completo en una PC nueva:
  1. Instalar PostgreSQL y crear la base vacía.
  2. Copiar DocVet y la configuración.
  3. Descargar la última copia de Drive y ejecutar `--restaurar`.
  4. Abrir DocVet.
- **Recordatorios después de restaurar** (decisión de diseño):
  - La configuración (URL y clave) y el estado de cada aviso vuelven tal como estaban en la copia.
    No se vacía la cuenta: la sincronización normal concilia por clave.
  - Si se vaciara y se dejara todo pendiente, podrían repetirse avisos que ya salieron ese día.
  - Los avisos creados después de la copia siguen en Gmail y salen igual, aunque su registro se haya
    perdido. Es aceptable: esa visita estaba programada.
  - Después de restaurar basta con abrir Recordatorios y tocar "Probar conexión".
- **Volver atrás después de una actualización:**
  1. Abrir la carpeta del programa anterior. Al actualizar, el README pide guardarla renombrada como
     `DocVet-anterior`, en lugar de borrarla.
  2. Ejecutar `DocVet-anterior\DocVet.exe --restaurar <copia antes-de-actualizar> --reemplazar`.

  El programa viejo restaura su propia copia y queda coherente con la revisión de la base.
- **Copia local con revisión más nueva:** si se intenta restaurar una copia de una revisión más nueva
  que la del programa, `--restaurar` se niega.

### 6. Documentación
- **README:** se separa en dos partes:
  - **Desarrollo:** la que existe hoy.
  - **Instalación en la veterinaria**, escrita para el desarrollador:
    - instalar PostgreSQL con el instalador oficial (versión, contraseña, servicio automático y
      acceso solo desde `localhost`);
    - crear el usuario y la base de DocVet y la extensión `unaccent` (ver la migración);
    - armar el ejecutable;
    - copiar la carpeta, crear `%PROGRAMDATA%\DocVet\.env` y el acceso directo;
    - correr `--verificar` y el primer arranque;
    - instalar el script de Gmail, con un enlace a `docs/recordatorios.md`;
    - activar y probar la copia.
  - **Actualizar:**
    1. Cerrar DocVet.
    2. Renombrar la carpeta actual a `DocVet-anterior`, reemplazando la anterior si existe, y
       copiar la nueva.
    3. Abrir DocVet: hace la copia local y migra.
    4. Republicar el script si DocVet lo pide.
  - **Restaurar:** la sección 5.
  - **Notas:** al eliminar un archivo, PostgreSQL no borra los bytes al instante. Quedan hasta el
    próximo `VACUUM`, y en las copias locales "antes de actualizar" que ya existan (las de Drive no
    llevan archivos).
- **`docs/recordatorios.md`:** suma el permiso de Drive y la carpeta de respaldos.
- **`docs/PLAN.md`:** se marca la fase 8 como completada, con sus piezas.

## Tests (TDD)
- **Ubicación de la configuración y de las migraciones:** desarrollo y ejecutable, este último
  simulando `sys.frozen` y `sys._MEIPASS`.
- **Comparación de revisiones al arrancar:**
  - base vacía, base vieja, base al día y base más nueva o desconocida;
  - la copia local se hace antes de migrar y, si falla, no se migra.
- **Copia diaria:**
  - decide si corresponde (24 horas) y guarda el éxito o el error;
  - avisa a los 3 días;
  - no se intenta con el script en versión 1;
  - rechaza las copias de más de 20 MB.
- **Contenido de la copia:** el archivo generado no contiene el `contenido` de los adjuntos, y sí sus
  metadatos. Se prueba con `pg_dump` real si está disponible en el entorno de test, y si no se marca
  como omitido.
- **Restauración de punta a punta** contra una base de test aparte, que termine en `_test` (por
  ejemplo `docvet_restauracion_test`): copia, restauración en vacío, archivos marcados como
  eliminados, rechazo si la base no está vacía, `--reemplazar` con su copia previa y rechazo de una
  copia más nueva que el programa.
- **Script:** la acción `respaldo` (hash, rotación y versión) con los tests de Node de `tests/script/`
  y un `DriveApp` falso. `tests/google_en_memoria.py` suma la acción.
- **Interfaz:** con pytest-qt, la sección de la copia, el botón "Hacer copia ahora" y el aviso de la
  ventana.
- El ejecutable en sí no se arma en los tests: se verifica a mano con `--verificar` y el recorrido
  del README en una PC (o VM) sin Python.

## Qué queda a criterio de quien implemente
- Cómo encontrar las migraciones en el ejecutable (resolver la ruta o mover la carpeta al paquete).
- El formato exacto del archivo de copia y del manifiesto.
- El nombre del menú y la disposición de la sección de la copia.
- Si el alcance de Drive puede reducirse a `drive.file` sin complicar la instalación.
- La versión exacta de PostgreSQL recomendada en el README (la misma que Docker de desarrollo, 16, o
  una más nueva si no cambia nada).
