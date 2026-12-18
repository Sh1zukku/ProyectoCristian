# DocVet

Ficha médica para veterinaria (Python + PostgreSQL + PySide6).

El plan de desarrollo está en [docs/PLAN.md](docs/PLAN.md).

## Desarrollo

Requisitos: [uv](https://docs.astral.sh/uv/) y Docker Desktop.

1. Copiar `.env.example` como `.env` y cambiar la contraseña en las tres URLs y en `POSTGRES_PASSWORD`.
2. (Opcional) Copiar `config.example.toml` como `config.toml` para ajustar opciones sin secretos.
3. Levantar PostgreSQL (crea las bases `docvet` y `docvet_test`):
   ```
   docker compose up -d
   ```
4. Instalar dependencias y aplicar migraciones:
   ```
   uv sync
   uv run alembic upgrade head
   ```
5. Correr los tests:
   ```
   uv run pytest
   ```

### Herramientas de PostgreSQL para los tests de copias

Los tests de `tests/respaldo` necesitan `pg_dump`, `pg_restore` y `psql` en la PC (se instalan con PostgreSQL
o con sus «Command Line Tools»). Se buscan solas en `C:\Program Files\PostgreSQL\*\bin` (la versión más
alta). Si están en otra carpeta, definí `DOCVET_TEST_PG_BIN` con la ruta de esa carpeta `bin`. Sin las
herramientas, esos tests se omiten.

Las herramientas pueden ser de una versión más nueva que el servidor de Docker (por ejemplo 19 contra 16):
la restauración tiene un camino alternativo (vía `psql`) para esa diferencia.

Tests del script de Gmail (Node):

```
node --test tests/script/*.test.js
```

`.env` y `config.toml` no se suben a git.

## Instalación en la veterinaria

Pasos para quien instala DocVet en persona en la PC de la veterinaria.

La base de datos es de una sola PC, así que PostgreSQL solo necesita escuchar en `localhost`: no se abre a
la red.

1. **PostgreSQL 17.** Instalalo con el instalador de EDB: servicio automático (viene así por defecto) y
   puerto 5432. Anotá la contraseña del usuario `postgres`. Dejá tildadas las «Command Line Tools»: DocVet usa
   `pg_dump` y `pg_restore` para las copias.
2. **Crear el usuario y la base.** Abrí `psql` (por ejemplo `"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres`)
   y ejecutá, con una contraseña propia (la contraseña va dentro de la URL del `.env`: usá solo letras y
   números, o codificá `@ : / # %`):
   ```sql
   CREATE ROLE docvet LOGIN PASSWORD 'una-contraseña-propia';
   CREATE DATABASE docvet OWNER docvet;
   ```
   La extensión `unaccent` la crea la migración. El acceso tiene que ser solo desde esa PC: dejá (o verificá)
   `listen_addresses = 'localhost'` en `postgresql.conf` (carpeta `data` de la instalación).
3. **Armar el ejecutable** (en la PC de desarrollo):
   ```
   uv run pyinstaller empaquetado/docvet.spec --noconfirm
   ```
   Queda `dist\DocVet\` con `DocVet.exe` (la aplicación) y `DocVetAdmin.exe` (consola, para verificar y restaurar).
4. **Copiar `dist\DocVet`** a `C:\Program Files\DocVet`.
5. **Configuración.** Creá la carpeta `C:\ProgramData\DocVet` y adentro el archivo `.env`:
   ```
   DOCVET_DATABASE_URL=postgresql+psycopg://docvet:<contraseña>@localhost:5432/docvet
   ```
   Opcional, `C:\ProgramData\DocVet\config.toml`:
   ```toml
   [respaldo]
   bin = "C:\\Program Files\\PostgreSQL\\17\\bin"   # carpeta de pg_dump; sin esto se usa la versión más alta instalada

   [adjuntos]
   max_mb = 25                                         # tamaño máximo de un archivo adjunto
   ```
6. **Permisos.** En una consola de administrador, cerrá `C:\ProgramData\DocVet` para que los usuarios
   comunes solo puedan leerla, y creá la carpeta de copias locales, que sí necesitan poder escribir (los
   argumentos van entre comillas por los paréntesis):
   ```
   mkdir C:\ProgramData\DocVet\respaldos
   icacls "C:\ProgramData\DocVet" /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-32-545:(OI)(CI)RX"
   icacls "C:\ProgramData\DocVet\respaldos" /grant "*S-1-5-32-545:(OI)(CI)M"
   ```
   Por defecto, cualquier usuario de Windows puede crear archivos en `ProgramData`. Sin este paso, otro usuario
   podría dejar ahí un `config.toml` cuyo `[respaldo] bin` apunte a un programa suyo, y DocVet lo ejecutaría.
   Para comprobarlo, `icacls "C:\ProgramData\DocVet"` tiene que mostrar `BUILTIN\Usuarios:(OI)(CI)(RX)` (o
   `BUILTIN\Users`) como único permiso de ese grupo. Si más adelante editás el `.env` o el `config.toml`,
   hacelo como administrador.
7. **Acceso directo** a `C:\Program Files\DocVet\DocVet.exe` en el escritorio.
8. **Verificar la instalación:**
   ```
   "C:\Program Files\DocVet\DocVetAdmin.exe" verificar
   ```
   Comprueba: Configuración, Base de datos, Migraciones, Script de Gmail, Traducción de Qt, Archivos
   temporales, Carpeta de copias y Herramientas de PostgreSQL. Si alguno falla, el mensaje dice qué corregir.
9. **Primer arranque.** Abrí DocVet: aplica las migraciones solo (base vacía) y sigue al asistente que crea
   al propietario.
10. **Script de Gmail** (recordatorios y copias): seguí [docs/recordatorios.md](docs/recordatorios.md). La copia
    necesita la versión 2 del script y el permiso de Drive.
11. **Comprobar la copia:** como propietario, abrí **Recordatorios y copia** y tocá **Hacer copia ahora**.
    Tiene que aparecer un archivo en la carpeta «Respaldos DocVet» del Drive de esa cuenta.

La copia a Drive sale una vez por día, guarda las últimas 30 y no lleva el contenido de los archivos de
los estudios. Si pasan 3 días sin una copia exitosa, DocVet lo avisa en la ventana.

## Actualizar

1. Cerrá DocVet.
2. Renombrá `C:\Program Files\DocVet` a `DocVet-anterior` (reemplazando la anterior si existe) y copiá
   la carpeta nueva `dist\DocVet` a `C:\Program Files\DocVet`. La configuración vive en
   `C:\ProgramData\DocVet` y no se toca.
3. Abrí DocVet. Si la base es más vieja, avisa, hace una copia local completa (con archivos adjuntos) en
   `C:\ProgramData\DocVet\respaldos\antes-de-actualizar-*.zip` y recién entonces migra. Se guardan las últimas 5. Si
   la copia o la migración fallan, no abre y dice dónde quedó la copia.
4. Si DocVet avisa que hay que volver a publicar el script de Gmail, hacelo según «Actualizar el script» en
   [docs/recordatorios.md](docs/recordatorios.md).

Si la base es más nueva que el programa, DocVet no abre: hay que instalar la versión actual.

## Restaurar en una PC nueva

1. Instalá PostgreSQL y creá la base vacía (pasos 1 y 2 de «Instalación en la veterinaria»).
2. Copiá DocVet y creá `C:\ProgramData\DocVet\.env` (pasos 4 a 6).
3. Con DocVet cerrado, bajá la última copia de la carpeta «Respaldos DocVet» del Drive y restaurala:
   ```
   "C:\Program Files\DocVet\DocVetAdmin.exe" restaurar C:\ruta\copia.zip
   ```
   Si la base ya tiene tablas de DocVet, se niega salvo que agregues `--reemplazar`: en ese caso primero
   guarda una copia local «antes-de-restaurar-*.zip» de lo que había, y después restaura.
4. Abrí DocVet y, en **Recordatorios**, tocá «Probar conexión». La configuración y el estado de los avisos
   vuelven como estaban; no se vacía la cuenta de Gmail.

Las copias de Drive no llevan el contenido de los archivos de los estudios: al restaurar, esos archivos
quedan anulados y eliminados, con el motivo «No incluido en la copia de seguridad (restaurada el
dd/mm/aaaa)». Una copia local «antes de actualizar» sí los trae. Si la copia es de una revisión más nueva que
la del programa, `restaurar` se niega.

## Volver atrás después de una actualización

1. Cerrá DocVet y restaurá la copia «antes de actualizar» con el programa anterior:
   ```
   "C:\Program Files\DocVet-anterior\DocVetAdmin.exe" restaurar "C:\ProgramData\DocVet\respaldos\antes-de-actualizar-<fecha>-<revisión>.zip" --reemplazar
   ```
2. Dejá la versión anterior en uso, renombrando las carpetas de a una con un nombre temporal:
   `DocVet` → `DocVet-nueva`, `DocVet-anterior` → `DocVet` y `DocVet-nueva` → `DocVet-anterior`.

El programa viejo restaura su propia copia, así que queda coherente con la base.

## Notas

- Al eliminar un archivo, PostgreSQL no borra los bytes del disco al instante: quedan hasta el próximo
  `VACUUM` y en las copias locales que ya existan.
- Las copias de Drive no llevan los archivos de los estudios; las copias locales sí.
