# Fase 8 — Empaquetado, instalación y copia de seguridad: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que DocVet se instale en la PC de la veterinaria como ejecutable de PyInstaller, que aplique sus migraciones solo tras una copia local, y que suba una copia diaria (sin el contenido de los adjuntos) al Drive de la cuenta de los recordatorios, con una restauración probada.

**Architecture:**
- **Paquete nuevo `docvet/respaldo/`**, sin Qt. Contiene:
  - las herramientas de PostgreSQL (`pg_dump`/`pg_restore`),
  - el archivo de copia (un `.zip` con el dump, el CSV de adjuntos y un manifiesto),
  - la restauración,
  - la preparación de la base al arrancar.
- **Configuración y migraciones:** `docvet/ubicaciones.py` decide dónde viven la configuración, los recursos y las copias locales, según la app corra empaquetada o en desarrollo.
- **Copia a Drive:** la orquesta `services/respaldo.py`, con una tabla de una fila. Se envía por el mismo script de Apps Script, con la nueva acción `respaldo`. En la interfaz la dispara `ui/respaldador.py`, que copia el patrón del `Sincronizador`.
- **Ejecutables:** `DocVet.exe`, sin consola, para la interfaz, y `DocVetAdmin.exe`, con consola, para `verificar` y `restaurar`. Comparten la misma carpeta.

**Tech Stack:** Python 3.12, PySide6, SQLAlchemy 2, Alembic, psycopg 3, pytest/pytest-qt, Node (`node --test`) para el script, PyInstaller ≥ 6.

**Spec:** `docs/superpowers/specs/2026-12-18-fase-8-empaquetado-design.md`

## Global Constraints
- **Convenciones de la fase 2 (`docs/PLAN.md`):**
  - Los servicios reciben `session` y `actor`, hacen `flush()` y nunca `commit()`.
  - El actor se recarga con `actor_vigente`.
  - Los errores de negocio heredan de `DocVetError`.
- **TDD:** cada tarea escribe primero el test que falla.
- **Antes de cada commit:** `uv run ruff check` y `uv run ruff format --check` limpios.
- **Textos al usuario** en castellano rioplatense («revisá», «tocá»), como el resto de la app.
- **Secretos:** la contraseña de la base viaja solo en `PGPASSWORD` del proceso hijo, nunca en argumentos ni en el log. La clave secreta del script tampoco va al log.
- **Copias:**
  - Copias en Drive: se conservan las últimas **30**.
  - Copias locales "antes de actualizar": se conservan las últimas **5**.
  - Copia a Drive cada **24 horas**.
  - Aviso en la ventana a los **3 días** sin una copia exitosa.
  - Tope de envío: **20 MB** ya en base64 (`20 * 1024 * 1024` caracteres).
- **Carpetas en la PC instalada:**
  - Configuración: `%PROGRAMDATA%\DocVet\` (`.env` y `config.toml`).
  - Copias locales: `%PROGRAMDATA%\DocVet\respaldos\`.
  - Carpeta de Drive: «Respaldos DocVet».
  - Si no hay ruta configurada, las herramientas de PostgreSQL se buscan en `C:\Program Files\PostgreSQL\*\bin`, de la versión más alta.
- **Script de Apps Script:** pasa de `VERSION = 1` a `VERSION = 2`.
- **Desarrollo sin cambios:** no se toca el arranque de desarrollo. `uv run python -m docvet` sigue leyendo el `.env` de la carpeta actual y mostrando "faltan tablas". Las migraciones automáticas corren solo con `sys.frozen`.
- **Tests que necesitan `pg_dump` y `pg_restore`:** usan el fixture `herramientas_pg` (Task 3). Si las herramientas no están, se omiten con un motivo visible en `-ra`. Para cerrar la fase tienen que correr, no omitirse.

## Review Focus
1. **Copia a Drive mientras alguien guarda:** si se agrega un adjunto mientras se hace la copia, la restauración no debe fallar por una FK. El dump y el CSV comparten el *snapshot*. Lo cubre el test `test_copia_y_csv_usan_el_mismo_snapshot` (Task 4).
2. **Ruta de herramientas mal configurada o sin PostgreSQL instalado:** la copia o la migración tienen que fallar con un mensaje que diga qué falta, no con un `FileNotFoundError`. Lo cubre `test_bin_configurado_inexistente_da_mensaje_claro` (Task 3).
3. **Restaurar una copia de Drive con adjuntos ya eliminados o anulados:** no puede violar `eliminacion_consistente` ni el índice único por SHA. Lo cubre `test_restaurar_respeta_adjuntos_ya_eliminados` (Task 5).
4. **Cerrar DocVet en medio de una copia:** al salir no se espera, y el `.zip` temporal no queda en la carpeta de temporales del usuario. Lo cubre `test_respaldar_borra_el_zip_temporal_aunque_falle` (Task 8).
5. **Primera copia en una instalación recién hecha,** sin `ultima_copia`: tiene que salir al abrir, no 24 horas después. El aviso de 3 días cuenta desde `created_at`. Lo cubren `test_corresponde_si_nunca_se_copio` y `test_avisa_a_los_3_dias_contando_desde_la_creacion` (Task 8).

---

### Task 1: Ubicaciones y configuración de la PC instalada

**Files:**
- Create: `src/docvet/ubicaciones.py`
- Modify: `src/docvet/config.py` (`Settings.pg_bin`, lectura de `[respaldo] bin`)
- Modify: `src/docvet/app.py` (`main` usa `carpeta_configuracion`; `mensaje_sin_conexion(carpeta)`)
- Modify: `config.example.toml` (sección `[respaldo]` comentada)
- Test: `tests/unit/test_ubicaciones.py`, `tests/unit/test_config.py`, `tests/ui/test_app.py`

**Interfaces:**
- Produces:
  - `empaquetado() -> bool`: `getattr(sys, "frozen", False)`.
  - `carpeta_recursos() -> Path`: `Path(sys._MEIPASS)` si está empaquetado. Si no, la raíz del repositorio (`Path(__file__).resolve().parents[2]`).
  - `carpeta_instalacion(environ: Mapping[str, str] | None = None) -> Path`: `Path(environ.get("PROGRAMDATA", r"C:\ProgramData")) / "DocVet"`.
  - `carpeta_configuracion(environ=None, *, frozen: bool | None = None, cwd: Path | None = None) -> Path`: devuelve `carpeta_instalacion` si está empaquetado y `cwd` (por defecto `Path.cwd()`) si no.
  - `carpeta_respaldos_locales(environ=None) -> Path`: `carpeta_instalacion(environ) / "respaldos"`.
  - `Settings.pg_bin: Path | None = None`, leída de `[respaldo] bin`.
  - `app.mensaje_sin_conexion(carpeta: Path) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
def test_en_desarrollo_la_configuracion_es_la_carpeta_actual(tmp_path):
    assert carpeta_configuracion({}, frozen=False, cwd=tmp_path) == tmp_path


def test_empaquetado_la_configuracion_va_en_programdata(tmp_path):
    env = {"PROGRAMDATA": str(tmp_path)}
    assert carpeta_configuracion(env, frozen=True, cwd=Path("C:/otra")) == tmp_path / "DocVet"
    assert carpeta_respaldos_locales(env) == tmp_path / "DocVet" / "respaldos"


def test_sin_programdata_usa_la_ruta_de_windows():
    assert carpeta_instalacion({}) == Path(r"C:\ProgramData") / "DocVet"


def test_recursos_empaquetados_salen_de_meipass(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert carpeta_recursos() == tmp_path


def test_recursos_en_desarrollo_son_la_raiz_del_repo():
    assert (carpeta_recursos() / "migrations" / "env.py").is_file()


# tests/unit/test_config.py
def test_lee_la_carpeta_de_herramientas_de_postgres(tmp_path):
    (tmp_path / "config.toml").write_text('[respaldo]\nbin = "C:/PG/17/bin"\n', encoding="utf-8")
    s = load_settings(tmp_path / "config.toml", {"DOCVET_DATABASE_URL": "postgresql+psycopg://x"})
    assert s.pg_bin == Path("C:/PG/17/bin")


def test_sin_seccion_respaldo_pg_bin_es_none(tmp_path):
    s = load_settings(tmp_path / "no.toml", {"DOCVET_DATABASE_URL": "postgresql+psycopg://x"})
    assert s.pg_bin is None


# tests/ui/test_app.py
def test_el_mensaje_sin_conexion_nombra_la_carpeta(tmp_path):
    assert str(tmp_path / ".env") in mensaje_sin_conexion(tmp_path)
```

- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/unit/test_ubicaciones.py tests/unit/test_config.py tests/ui/test_app.py -v`. Expected: FAIL (`ModuleNotFoundError: docvet.ubicaciones` / `AttributeError`).
- [ ] **Step 3: Implement.**
  - **`ubicaciones.py`:** las funciones de Interfaces.
  - **`config.py`:** `[respaldo] bin` tiene que ser texto si está. Si no lo es, lanza `ConfigError("[respaldo] bin debe ser una ruta (texto)")`.
  - **`app.py`:**
    - `MENSAJE_SIN_CONEXION` se reemplaza por `mensaje_sin_conexion(carpeta)`, que nombra `carpeta / ".env"` y `carpeta / "config.toml"`. `verificar_base` recibe la carpeta.
    - En `main`, `carpeta = carpeta_configuracion()`, `cargar_entorno(carpeta)` y `load_settings(carpeta / "config.toml")`. La variable `DOCVET_CONFIG` sigue teniendo prioridad si está definida: hay que respetarla y pasar `None`.
- [ ] **Step 4: Run tests.** Run: `uv run pytest tests/unit tests/ui/test_app.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: ubicaciones de configuración y recursos"`.

### Task 2: Migraciones localizables y estado de la base

**Files:**
- Modify: `src/docvet/db/migraciones.py`
- Test: `tests/db/test_migraciones.py`

**Interfaces:**
- Consumes: `carpeta_recursos()`, `empaquetado()` (Task 1).
- Produces:
  - `configuracion_alembic(database_url: str) -> Config`. Sin cambios en su firma. Empaquetado, usa `Config()` sin archivo y `script_location = carpeta_recursos() / "migrations"`.
  - `class EstadoBase(StrEnum)`: `VACIA = "vacia"`, `AL_DIA = "al_dia"`, `VIEJA = "vieja"`, `NUEVA = "nueva"`. `NUEVA` también cubre una revisión desconocida.
  - `estado_de_la_base(conexion: Connection) -> EstadoBase`. Compara `MigrationContext.configure(conexion).get_current_revision()` con `ScriptDirectory.from_config(...).get_current_head()`. Si `get_revision` no conoce la revisión de la base, devuelve `NUEVA`.
  - `revision_actual(conexion: Connection) -> str | None` y `revision_del_programa() -> str`.
  - `revision_conocida(revision: str) -> bool`.

- [ ] **Step 1: Write the failing tests.** Usan una base aparte, `docvet_migraciones_test`. Se crea y se borra con un fixture de este archivo, a partir de `test_database_url`: se cambia el nombre de la base y se ejecuta `CREATE DATABASE` desde una conexión con AUTOCOMMIT a la de test. Esto evita romper el esquema compartido.

```python
def test_base_sin_tablas_esta_vacia(base_aparte):
    with base_aparte.connect() as c:
        assert estado_de_la_base(c) is EstadoBase.VACIA


def test_base_migrada_esta_al_dia(engine):
    with engine.connect() as c:
        assert estado_de_la_base(c) is EstadoBase.AL_DIA


def test_base_en_una_revision_anterior_esta_vieja(base_aparte, url_aparte):
    command.upgrade(configuracion_alembic(url_aparte), "70a10077b74c")
    with base_aparte.connect() as c:
        assert estado_de_la_base(c) is EstadoBase.VIEJA


def test_revision_desconocida_es_nueva(base_aparte, url_aparte):
    command.upgrade(configuracion_alembic(url_aparte), "head")
    with base_aparte.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = 'ffffffffffff'"))
    with base_aparte.connect() as c:
        assert estado_de_la_base(c) is EstadoBase.NUEVA


def test_empaquetado_encuentra_las_migraciones_en_meipass(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(RAIZ_DEL_REPO), raising=False)
    config = configuracion_alembic("postgresql+psycopg://x")
    assert config.config_file_name is None
    assert Path(config.get_main_option("script_location")) == RAIZ_DEL_REPO / "migrations"
```

- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/db/test_migraciones.py -v`. Expected: FAIL (`ImportError: EstadoBase`).
- [ ] **Step 3: Implement** en `db/migraciones.py`.
  - En desarrollo sigue usando `alembic.ini`.
  - Se mantienen `configure_logger=False` y el escape de `%`.
  - El fixture `base_aparte` va en `tests/conftest.py`, como `crear_base_aparte(nombre)`, porque las Tasks 4 y 5 lo reutilizan. El nombre tiene que terminar en `_test`: validarlo con `validar_url_de_test`.
- [ ] **Step 4: Run tests.** Run: `uv run pytest tests/db -v`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: estado de la base frente a las migraciones"`.

### Task 3: Herramientas de PostgreSQL

**Setup (una vez, en la PC de desarrollo):** instalar las herramientas cliente de PostgreSQL 17 o más nuevas. Sirven contra el servidor 16 de Docker, porque `pg_dump` tiene que ser de una versión igual o mayor que la del servidor. **Hecho (2026-12-18):** quedó PostgreSQL 19 en `C:\Program Files\PostgreSQL\19\bin`, con su servicio en el puerto 5433, sin chocar con Docker en el 5432. `pg_dump` 19 ya se probó contra `docvet_test`.
- Con el instalador de EDB, marcar solo "Command Line Tools".
- O con `winget install PostgreSQL.PostgreSQL.17`. En ese caso, no dejar el servicio corriendo en el puerto 5432, que ya usa Docker.

El fixture las encuentra solo. Si no, se puede indicar la carpeta con `DOCVET_TEST_PG_BIN`. **Pedírselo al usuario si no están: no omitir estos tests para cerrar la fase.**

**Files:**
- Create: `src/docvet/respaldo/__init__.py`, `src/docvet/respaldo/herramientas.py`
- Modify: `src/docvet/errores.py` (`ErrorDeRespaldo(DocVetError)`)
- Modify: `tests/conftest.py` (fixture `herramientas_pg`)
- Test: `tests/respaldo/__init__.py`, `tests/respaldo/test_herramientas.py`

**Interfaces:**
- Produces:
  - `ErrorDeRespaldo(DocVetError)`: su mensaje se puede mostrar y nunca lleva la contraseña.
  - `@dataclass(frozen=True) class HerramientasPg: bin: Path`, con estos métodos:
    - `ejecutar(self, programa: Literal["pg_dump", "pg_restore", "psql"], database_url: str, argumentos: Sequence[str], *, entrada: bytes | None = None) -> bytes`. Arma `-h -p -U -d` desde `sqlalchemy.engine.make_url(database_url)` y pone la contraseña en `PGPASSWORD`. En Windows usa `creationflags=subprocess.CREATE_NO_WINDOW`. Si el código de salida no es 0, lanza `ErrorDeRespaldo(f"{programa} falló: {stderr recortado a 500 caracteres}")`.
    - `version(self) -> str`: la salida de `pg_dump --version`.
  - `buscar_herramientas(configurado: Path | None, programas: Path = Path(r"C:\Program Files\PostgreSQL")) -> HerramientasPg`:
    - Si hay una ruta configurada y no tiene `pg_dump.exe`: `ErrorDeRespaldo("No está pg_dump en <ruta>. Revisá [respaldo] bin en config.toml.")`.
    - Si no hay ruta configurada, busca la carpeta `programas/<N>/bin` de mayor `N` numérico que tenga `pg_dump.exe`. Si no encuentra ninguna: `ErrorDeRespaldo("No se encontraron las herramientas de PostgreSQL (pg_dump). Instalá PostgreSQL o indicá [respaldo] bin en config.toml.")`.
    - En sistemas que no son Windows (CI), el nombre es `pg_dump` sin `.exe`: usar `shutil.which` como último recurso, solo para los tests.
  - Fixture `herramientas_pg` (sesión): `DOCVET_TEST_PG_BIN` o `buscar_herramientas(None)`. Si no hay, `pytest.skip("Faltan pg_dump/pg_restore: …")`.

- [ ] **Step 1: Write the failing tests**

```python
def test_elige_la_version_mas_alta(tmp_path):
    for version in ("9", "16", "17"):
        (tmp_path / version / "bin").mkdir(parents=True)
        (tmp_path / version / "bin" / "pg_dump.exe").touch()
    assert buscar_herramientas(None, tmp_path).bin == tmp_path / "17" / "bin"


def test_bin_configurado_inexistente_da_mensaje_claro(tmp_path):
    with pytest.raises(ErrorDeRespaldo, match=r"\[respaldo\] bin"):
        buscar_herramientas(tmp_path / "nada", tmp_path)


def test_sin_postgres_instalado_lo_dice(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(ErrorDeRespaldo, match="Instalá PostgreSQL"):
        buscar_herramientas(None, tmp_path)


def test_la_clave_va_por_pgpassword_y_no_en_los_argumentos(monkeypatch):
    visto = {}

    def falso(args, **kw):
        visto.update(args=args, env=kw["env"])
        return subprocess.CompletedProcess(args, 0, b"ok", b"")

    monkeypatch.setattr(subprocess, "run", falso)
    HerramientasPg(Path("C:/pg")).ejecutar(
        "pg_dump", "postgresql+psycopg://u:secreta@h:5433/db", ["--version"]
    )
    assert "secreta" not in " ".join(map(str, visto["args"]))
    assert visto["env"]["PGPASSWORD"] == "secreta"
    assert ["-h", "h", "-p", "5433", "-U", "u", "-d", "db"] == visto["args"][1:9]


def test_un_error_no_filtra_la_clave(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda a, **k: subprocess.CompletedProcess(a, 1, b"", b"FATAL: algo")
    )
    with pytest.raises(ErrorDeRespaldo) as e:
        HerramientasPg(Path("C:/pg")).ejecutar("pg_dump", "postgresql+psycopg://u:secreta@h/db", [])
    assert "secreta" not in str(e.value) and "FATAL: algo" in str(e.value)


def test_herramientas_reales_responden(herramientas_pg):
    assert "pg_dump" in herramientas_pg.version()
```

- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/respaldo/test_herramientas.py -v`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement** `herramientas.py` y el fixture, con las firmas de Interfaces.
- [ ] **Step 4: Run tests.** Run: `uv run pytest tests/respaldo -v -ra`. Expected: PASS, y `test_herramientas_reales_responden` no figura como omitido.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: herramientas de PostgreSQL para copias"`.

### Task 4: El archivo de copia

**Files:**
- Create: `src/docvet/respaldo/archivo.py`
- Test: `tests/respaldo/test_archivo.py`

**Interfaces:**
- Consumes: `HerramientasPg` (Task 3), `revision_actual` (Task 2), `crear_base_aparte` (Task 2).
- Produces:
  - `class TipoCopia(StrEnum)`: `SIN_ADJUNTOS = "sin_adjuntos"` (la de Drive) y `COMPLETA = "completa"`.
  - `@dataclass(frozen=True) class Manifiesto`: `formato: int` (= 1), `tipo: TipoCopia`, `revision: str`, `version_docvet: str` (de `importlib.metadata.version("docvet")`), `creada: datetime` (con zona), `adjuntos: int`.
  - `generar_copia(database_url: str, herramientas: HerramientasPg, destino: Path, tipo: TipoCopia) -> Manifiesto`. Escribe un `.zip` con:
    - `docvet.dump`: `pg_dump -Fc --no-owner --no-privileges`. En `SIN_ADJUNTOS`, además `--exclude-table-data=estudio_adjunto`.
    - Solo en `SIN_ADJUNTOS`, `estudio_adjunto.csv`: todas las columnas de `estudio_adjunto` menos `contenido`, con `COPY (SELECT …) TO STDOUT WITH (FORMAT csv, HEADER)`.
    - `manifiesto.json`.
  - **Snapshot compartido:** abrir una conexión psycopg con `REPEATABLE READ`, ejecutar `SELECT pg_export_snapshot()`, hacer el `COPY` en esa transacción y pasar `--snapshot=<id>` a `pg_dump` mientras sigue abierta.
  - `leer_manifiesto(archivo: Path) -> Manifiesto`. Si no es un zip de DocVet o no trae manifiesto: `ErrorDeRespaldo("El archivo no es una copia de DocVet.")`. Si `formato` > 1: `ErrorDeRespaldo("La copia es de una versión más nueva de DocVet.")`.
  - `nombre_copia(tipo_nombre: str, ahora: datetime, revision: str) -> str`: `f"{tipo_nombre}-{ahora:%Y-%m-%d-%H%M}-{revision}.zip"`, por ejemplo `docvet-2026-12-18-0930-cc6d044b76c3.zip`.
  - `conservar_ultimas(carpeta: Path, prefijo: str, cantidad: int) -> list[Path]`: borra los `.zip` más viejos con ese prefijo, ordenados por nombre, y devuelve los borrados.

- [ ] **Step 1: Write the failing tests.** Usan `herramientas_pg` y una base aparte (`docvet_copia_test`) migrada, con un cliente, un animal, un estudio y dos adjuntos, uno de ellos eliminado. Los datos se cargan con los servicios existentes.

```python
def test_copia_sin_adjuntos_no_trae_el_contenido(base_con_datos, herramientas_pg, tmp_path):
    m = generar_copia(
        base_con_datos.url, herramientas_pg, tmp_path / "c.zip", TipoCopia.SIN_ADJUNTOS
    )
    with zipfile.ZipFile(tmp_path / "c.zip") as z:
        assert set(z.namelist()) == {"docvet.dump", "estudio_adjunto.csv", "manifiesto.json"}
        csv_texto = z.read("estudio_adjunto.csv").decode()
        assert "contenido" not in csv_texto.splitlines()[0].split(",")
        assert CONTENIDO_DE_PRUEBA not in z.read("docvet.dump")
    assert m.adjuntos == 2 and m.revision == revision_del_programa()


def test_copia_completa_trae_el_contenido(base_con_datos, herramientas_pg, tmp_path):
    generar_copia(base_con_datos.url, herramientas_pg, tmp_path / "c.zip", TipoCopia.COMPLETA)
    with zipfile.ZipFile(tmp_path / "c.zip") as z:
        assert "estudio_adjunto.csv" not in z.namelist()


def test_copia_y_csv_usan_el_mismo_snapshot(base_con_datos, herramientas_pg, tmp_path, monkeypatch):
    # Mientras corre pg_dump, otra conexión agrega un estudio con su adjunto y confirma:
    # ni el dump ni el CSV lo traen.
    ...  # envolver HerramientasPg.ejecutar para insertar antes de delegar
    assert m.adjuntos == 2


def test_leer_manifiesto_rechaza_un_zip_ajeno(tmp_path):
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr("hola.txt", "x")
    with pytest.raises(ErrorDeRespaldo, match="no es una copia"):
        leer_manifiesto(tmp_path / "x.zip")


def test_conservar_ultimas(tmp_path):
    for dia in range(1, 8):
        (tmp_path / f"antes-de-actualizar-2026-12-0{dia}-0900-abc.zip").touch()
    (tmp_path / "otra-cosa.zip").touch()
    borrados = conservar_ultimas(tmp_path, "antes-de-actualizar-", 5)
    assert [p.name[20:30] for p in borrados] == ["2026-12-01", "2026-12-02"]
    assert (tmp_path / "otra-cosa.zip").exists()
```

- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/respaldo/test_archivo.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `archivo.py`. El zip se escribe primero en `destino.with_suffix(".parcial")` y se renombra al terminar. Si algo falla, el parcial se borra.
- [ ] **Step 4: Run tests.** Run: `uv run pytest tests/respaldo -v -ra`. Expected: PASS, sin omitidos.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: archivo de copia de seguridad"`.

### Task 5: Restauración

**Files:**
- Create: `src/docvet/respaldo/restaurar.py`
- Test: `tests/respaldo/test_restaurar.py`

**Interfaces:**
- Consumes: Tasks 2, 3 y 4.
- Produces: `restaurar(database_url: str, herramientas: HerramientasPg, archivo: Path, *, reemplazar: bool = False, carpeta_respaldos: Path, ahora: datetime) -> Manifiesto`. Pasos:
  1. Lee el manifiesto. Si `revision_conocida(m.revision)` es falso: `ErrorDeRespaldo("La copia es de una versión de DocVet más nueva que este programa. Usá el programa con el que se hizo.")`.
  2. **"Vacía"** significa que no hay tablas en `public`, aunque haya extensiones.
     - Si no está vacía y no se pasó `reemplazar`: `ErrorDeRespaldo("La base ya tiene datos. Para pisarlos, agregá --reemplazar.")`.
     - Con `reemplazar`, primero hace `generar_copia(..., COMPLETA)` en `carpeta_respaldos / nombre_copia("antes-de-restaurar", ahora, revision_actual)`, y después `DROP SCHEMA public CASCADE; CREATE SCHEMA public`.
  3. Ejecuta `pg_restore --no-owner --no-privileges --exit-on-error -d …` sobre `docvet.dump`, extraído a una carpeta temporal.
  4. En `SIN_ADJUNTOS`:
     - Carga el CSV en una tabla temporal con `COPY … FROM STDIN`.
     - Hace `INSERT INTO estudio_adjunto` con `contenido = NULL`, `anulado = true` y `eliminado = true`.
     - A las filas que no estaban anuladas les pone `motivo_anulacion`, `anulado_at` y `anulado_by` (el propietario).
     - A las que no estaban eliminadas les pone `motivo_eliminacion = f"No incluido en la copia de seguridad (restaurada el {ahora:%d/%m/%Y})"`, `eliminado_at = ahora` y `eliminado_by` (el propietario).
     - Las que ya estaban anuladas o eliminadas conservan sus datos originales.
     - Al final, `setval` de la secuencia con `max(id)`.
     - Todo en una transacción.
  5. Si `m.revision` no es la del programa, ejecuta `actualizar_a_head(database_url)`.

- [ ] **Step 1: Write the failing tests.** Usan una base de origen con datos (el fixture de la Task 4) y una base destino aparte (`docvet_restauracion_test`).

```python
def test_restaurar_copia_de_drive_en_base_vacia(copia_drive, destino, herramientas_pg, tmp_path):
    restaurar(destino.url, herramientas_pg, copia_drive, carpeta_respaldos=tmp_path, ahora=AHORA)
    with Session(destino.engine) as s:
        adjuntos = s.scalars(select(EstudioAdjunto).order_by(EstudioAdjunto.id)).all()
        assert all(a.eliminado and a.anulado and a.contenido is None for a in adjuntos)
        assert adjuntos[0].motivo_eliminacion == "No incluido en la copia de seguridad (restaurada el 18/12/2026)"
        assert s.scalar(select(func.count()).select_from(Cliente)) == 1

def test_restaurar_respeta_adjuntos_ya_eliminados(copia_drive, destino, herramientas_pg, tmp_path):
    restaurar(destino.url, herramientas_pg, copia_drive, carpeta_respaldos=tmp_path, ahora=AHORA)
    # el adjunto que ya estaba eliminado conserva su motivo y quién lo eliminó
    ...

def test_despues_de_restaurar_se_pueden_agregar_adjuntos(...):
    # la secuencia quedó bien: agregar_adjunto no choca con un id existente
    ...

def test_restaurar_copia_completa_trae_los_archivos(copia_completa, destino, herramientas_pg, tmp_path):
    ...  # leer_contenido_adjunto devuelve los bytes originales

def test_rechaza_una_base_con_datos(copia_drive, destino_con_datos, herramientas_pg, tmp_path):
    with pytest.raises(ErrorDeRespaldo, match="--reemplazar"):
        restaurar(destino_con_datos.url, herramientas_pg, copia_drive, carpeta_respaldos=tmp_path, ahora=AHORA)

def test_reemplazar_hace_antes_una_copia_completa(copia_drive, destino_con_datos, herramientas_pg, tmp_path):
    restaurar(destino_con_datos.url, herramientas_pg, copia_drive,
              reemplazar=True, carpeta_respaldos=tmp_path, ahora=AHORA)
    [previa] = tmp_path.glob("antes-de-restaurar-*.zip")
    assert leer_manifiesto(previa).tipo is TipoCopia.COMPLETA

def test_rechaza_una_copia_mas_nueva_que_el_programa(copia_drive_con_revision_desconocida, destino, herramientas_pg, tmp_path):
    with pytest.raises(ErrorDeRespaldo, match="más nueva"):
        ...

def test_una_copia_vieja_queda_migrada(copia_en_revision_anterior, destino, herramientas_pg, tmp_path):
    ...  # estado_de_la_base(destino) is EstadoBase.AL_DIA
```

- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/respaldo/test_restaurar.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `restaurar.py`.
- [ ] **Step 4: Run tests.** Run: `uv run pytest tests/respaldo -v -ra`. Expected: PASS, sin omitidos.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: restauración de copias"`.

### Task 6: Preparar la base al abrir el ejecutable

**Files:**
- Create: `src/docvet/respaldo/arranque.py`
- Modify: `src/docvet/app.py` (`main`: con `empaquetado()`, llama a `preparar_base` antes de `preparar_contexto`)
- Test: `tests/respaldo/test_arranque.py`, `tests/ui/test_app.py`

**Interfaces:**
- Consumes: `estado_de_la_base`, `actualizar_a_head` (Task 2); `generar_copia`, `nombre_copia`, `conservar_ultimas` (Task 4); `buscar_herramientas` (Task 3).
- Produces: `preparar_base(database_url: str, buscar: Callable[[], HerramientasPg], carpeta_respaldos: Path, *, avisar: Callable[[str], None], ahora: datetime) -> EstadoBase`. Devuelve el estado que encontró y, según cuál, hace lo siguiente:
  - `AL_DIA`: nada.
  - `VACIA`: `actualizar_a_head` sin avisar.
  - `VIEJA`:
    1. `avisar(MENSAJE_ACTUALIZAR)`, con el texto `"DocVet se actualizó y tiene que actualizar la base de datos. Antes se hace una copia de seguridad."`.
    2. `buscar()` y `generar_copia(COMPLETA)` en `carpeta_respaldos / nombre_copia("antes-de-actualizar", ahora, revision_actual)`.
    3. `conservar_ultimas(carpeta, "antes-de-actualizar-", 5)`.
    4. `actualizar_a_head`.
    - Si la copia falla, lanza `ErrorDeArranque("No se pudo hacer la copia antes de actualizar: <detalle>. La base no se modificó.")` y no migra.
    - Si la migración falla, lanza `ErrorDeArranque(f"No se pudo actualizar la base de datos. La copia previa está en {ruta}.")`.
  - `NUEVA`: `ErrorDeArranque("Este programa es más viejo que la base de datos. Instalá la versión actual de DocVet.")`.
  - Todo corre con `pg_advisory_lock` de una clave propia (`_BLOQUEO_MIGRACION`, distinta de la de la sincronización), tomado en una conexión aparte durante el proceso.
  - `ErrorDeArranque` se mueve de `app.py` a `docvet/errores.py`. `app.py` lo reexporta para no romper sus imports.

- [ ] **Step 1: Write the failing tests.** Usan una base aparte y un `buscar` falso, o `herramientas_pg` donde haga falta la copia real.

```python
def test_base_vacia_se_migra_sin_avisar(base_aparte_url, tmp_path):
    avisos = []
    estado = preparar_base(base_aparte_url, _no_llamar, tmp_path, avisar=avisos.append, ahora=AHORA)
    assert estado is EstadoBase.VACIA and avisos == []
    # y queda AL_DIA

def test_base_vieja_copia_antes_de_migrar(base_vieja_url, herramientas_pg, tmp_path):
    avisos = []
    preparar_base(base_vieja_url, lambda: herramientas_pg, tmp_path, avisar=avisos.append, ahora=AHORA)
    [copia] = tmp_path.glob("antes-de-actualizar-*.zip")
    assert leer_manifiesto(copia).revision == "70a10077b74c"
    assert avisos == [MENSAJE_ACTUALIZAR]

def test_si_la_copia_falla_no_migra(base_vieja_url, tmp_path):
    def sin_herramientas(): raise ErrorDeRespaldo("No se encontraron …")
    with pytest.raises(ErrorDeArranque, match="no se modificó"):
        preparar_base(base_vieja_url, sin_herramientas, tmp_path, avisar=lambda _: None, ahora=AHORA)
    # la revisión sigue siendo 70a10077b74c

def test_base_mas_nueva_no_abre(base_nueva_url, tmp_path):
    with pytest.raises(ErrorDeArranque, match="más viejo"):
        ...

def test_conserva_las_ultimas_5_copias_de_actualizacion(...): ...
```

En `tests/ui/test_app.py`: `test_en_desarrollo_no_se_prepara_la_base` monkeypatchea `preparar_base` para fallar si se llama, con `empaquetado()` falso, y verifica que `main` no la invoca. Para eso hay que extraer el arranque a `abrir_contexto(settings, avisos, archivos, *, empaquetado: bool)` y probar esa función, no `main` completo.

- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/respaldo/test_arranque.py tests/ui/test_app.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** En `app.py`, el `avisar` es `QMessageBox.information`. El trabajo corre en el hilo de la interfaz, antes de mostrar el login. Es aceptable porque ocurre solo al actualizar.
- [ ] **Step 4: Run tests.** Run: `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: migraciones automáticas al abrir el ejecutable"`.

### Task 7: Acción `respaldo` en el script y en el cliente

**Files:**
- Modify: `src/docvet/correo/recordatorios.gs` (`VERSION = 2`, acción `respaldo`, quitar `@OnlyCurrentDoc` solo si impide `DriveApp`)
- Modify: `tests/script/google_falso.js` (`DriveApp` y `Utilities.base64Decode`/`computeDigest` falsos), `tests/script/recordatorios.test.js`
- Modify: `src/docvet/correo/cliente.py` (`ScriptRemoto.respaldar`, `ScriptDesactualizado`, tope de tamaño)
- Modify: `src/docvet/errores.py` (`ScriptDesactualizado(ErrorDeCorreo)`, `CopiaDemasiadoGrande(ErrorDeRespaldo)`)
- Modify: `tests/google_en_memoria.py` (`respaldar`, `respaldos: list[tuple[str, bytes]]`, `acepta_respaldo: bool = True`)
- Test: `tests/unit/test_cliente_script.py`, o el archivo de tests de `cliente.py` que ya exista; buscarlo con `grep -rl ClienteScript tests`.

**Interfaces:**
- Produces:
  - **En el script:**
    - Pedido: `{accion: "respaldo", nombre: string, contenido: base64, sha256: hex}`.
    - Respuesta: `{ok: true, version: 2, archivo: nombre}`.
    - Si el SHA-256 no coincide: `{ok: false, error: "pedido", detalle: "Hash distinto"}`.
    - Guarda en la carpeta «Respaldos DocVet» de la raíz de Drive, y la crea si no existe. Después manda a la papelera (`setTrashed(true)`) los archivos de esa carpeta que pasen de los **30** más recientes por nombre.
  - **En el cliente:**
    - `ScriptRemoto.respaldar(self, nombre: str, contenido: bytes) -> int`, que devuelve la versión del script.
    - En `ClienteScript`, si `len(base64) > MAX_RESPALDO_BASE64` (`20 * 1024 * 1024`), lanza `CopiaDemasiadoGrande("La copia pesa más de 20 MB y Google podría no aceptarla. Avisá al técnico.")` sin enviar nada.
    - Si la respuesta es `error == "pedido"` con `detalle == "Acción desconocida"`, lanza `ScriptDesactualizado("El script de Gmail está desactualizado: copialo y volvé a publicarlo.")`.
    - La espera para este pedido es de 300 s, no de 60.
  - `GoogleEnMemoria.respaldar`: si `acepta_respaldo` es falso, lanza `ScriptDesactualizado(...)`. Si no, guarda el pedido y devuelve `self.version`.

- [ ] **Step 1: Write the failing tests.**
  - **Node:**
    - `test('respaldo guarda el archivo en la carpeta y responde la versión 2')`
    - `test('respaldo crea la carpeta si no existe')`
    - `test('respaldo rechaza un hash distinto')`
    - `test('respaldo deja solo las 30 más recientes y manda el resto a la papelera')`
    - `test('respaldo exige la clave')`
  - **Python:**

```python
def test_respaldar_envia_base64_y_hash(
    servidor_falso,
): ...  # el cuerpo trae accion, nombre, contenido, sha256
def test_script_v1_se_lee_como_desactualizado(servidor_falso):
    servidor_falso.responder({"ok": False, "error": "pedido", "detalle": "Acción desconocida"})
    with pytest.raises(ScriptDesactualizado):
        cliente.respaldar("a.zip", b"x")


def test_copia_de_mas_de_20mb_no_se_envia(servidor_falso):
    with pytest.raises(CopiaDemasiadoGrande):
        cliente.respaldar("a.zip", b"x" * (16 * 1024 * 1024))
    assert servidor_falso.pedidos == []
```

  Seguir el mecanismo que ya usan los tests del cliente para falsear HTTP.
- [ ] **Step 2: Run to verify they fail.** Run: `node --test tests/script/` y `uv run pytest tests -k "cliente or script" -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** En el `.gs`, la acción entra en la tabla `acciones` de `doPost`. Se usan `Utilities.base64Decode`, `Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, bytes)` (en hexadecimal) y `DriveApp.getFoldersByName`/`createFolder`/`createFile(Utilities.newBlob(bytes, "application/zip", nombre))`. Para la rotación: `getFiles()`, ordenar por `getName()` de forma descendente y mandar a la papelera desde el índice 30.
- [ ] **Step 4: Run tests.** Run: `node --test tests/script/` y `uv run pytest -q`. Expected: PASS. El test existente que compara `version_incluida()` tiene que pasar a esperar 2.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: el script guarda copias en Drive"`.

### Task 8: Configuración y servicio de la copia a Drive

**Files:**
- Create: `src/docvet/models/respaldo.py` (`ConfigRespaldo`). Registrarlo en `models/__init__.py`.
- Create: `migrations/versions/<fecha>_<rev>_respaldo.py` (`uv run alembic revision --autogenerate -m respaldo`, revisada a mano)
- Create: `src/docvet/services/respaldo.py`
- Modify: `src/docvet/app.py` (`_verificar_tablas`: la tabla más nueva pasa a ser `config_respaldo`)
- Test: `tests/db/test_modelo_respaldo.py`, `tests/services/test_respaldo.py`

**Interfaces:**
- Consumes: `generar_copia`, `nombre_copia`, `TipoCopia.SIN_ADJUNTOS` (Task 4); `HerramientasPg` (Task 3); `ScriptRemoto.respaldar`, `ScriptDesactualizado` (Task 7); `ConfigRecordatorios` (url, clave_secreta, version_script).
- Produces:
  - `ConfigRespaldo(TimestampMixin, AuditoriaMixin, Base)`, tabla `config_respaldo`, con `CheckConstraint("id = 1")` y estos campos: `id`, `activo: bool` (default y server_default `true`), `ultima_copia: datetime | None`, `ultimo_intento: datetime | None`, `ultimo_error: str | None` y `ultimo_archivo: str | None`.
  - `obtener_config_respaldo(session, actor) -> ConfigRespaldo`: solo el propietario. Crea la fila con `insert … on_conflict_do_nothing`, como `config_recordatorios._leer`.
  - `activar_respaldo(session, actor, activo: bool) -> ConfigRespaldo`: solo el propietario.
  - `@dataclass(frozen=True) class Destino: url: str; clave_secreta: str`.
  - `destino_del_respaldo(session) -> Destino | None`: la URL y la clave de `ConfigRecordatorios`, **aunque los recordatorios estén inactivos**. Devuelve `None` si no hay URL o la copia no está activa.
  - `corresponde_copiar(session, ahora: datetime) -> bool`: hay destino y (`ultima_copia` es `None` o `ahora - ultima_copia >= timedelta(hours=24)`).
  - `hay_que_avisar_respaldo(session, ahora: datetime) -> bool`: hay destino y `ahora - (ultima_copia or created_at) > timedelta(days=3)`.
  - `class ResultadoRespaldo(StrEnum)`: `HECHA`, `NO_CORRESPONDE`, `FALLIDA`.
  - `respaldar_en_drive(fabrica: Callable[[], Session], crear_script: Callable[[str, str], ScriptRemoto], buscar: Callable[[], HerramientasPg], database_url: str, ahora: datetime, *, forzar: bool = False) -> ResultadoRespaldo`. Pasos:
    1. En una transacción corta, lee el destino y decide si corresponde. Con `forzar`, alcanza con que haya destino.
    2. Genera la copia en un `tempfile.TemporaryDirectory()` con el nombre `nombre_copia("docvet", ahora, revision)`.
    3. Llama a `crear_script(url, clave).respaldar(nombre, bytes)`.
    4. En otra transacción anota el resultado:
       - **Éxito:** `ultima_copia = ultimo_intento = ahora`, `ultimo_error = None`, `ultimo_archivo = nombre`, y `config_recordatorios.version_script = version`.
       - **Error** (`DocVetError`): `ultimo_intento = ahora`, `ultimo_error = mensaje_de_error(error)`, devuelve `FALLIDA` y lo registra en el log `docvet`.
    - Un error inesperado que no sea `DocVetError` se anota con el mensaje genérico y se vuelve a lanzar.
  - `mensaje_de_error` ya existe en `docvet.ui.errores`. Si importarlo desde un servicio crea dependencia con Qt, hay que mover la función pura a `docvet/errores.py` y reexportarla en `ui/errores.py`.

- [ ] **Step 1: Write the failing tests.** Cubren el modelo (una fila, `activo` por defecto) y el servicio, con `GoogleEnMemoria` y un `buscar` que devuelve `herramientas_pg`. Para que `respaldar_en_drive` sea testeable sin `pg_dump`, se agrega el parámetro opcional `generar: Callable[[str, Path], str] = _generar_real`, que devuelve la revisión.

```python
def test_corresponde_si_nunca_se_copio(db_session, con_script): assert corresponde_copiar(db_session, AHORA)
def test_no_corresponde_antes_de_24_horas(db_session, con_script, copiada_hace_23h): assert not corresponde_copiar(...)
def test_sin_url_no_corresponde(db_session): assert not corresponde_copiar(db_session, AHORA)
def test_con_recordatorios_desactivados_igual_copia(db_session, con_script_inactivo): assert corresponde_copiar(...)
def test_desactivada_no_copia(db_session, con_script, propietario):
    activar_respaldo(db_session, propietario, False); assert not corresponde_copiar(...)
def test_avisa_a_los_3_dias_contando_desde_la_creacion(db_session, con_script): ...
def test_respaldar_sube_y_anota(fabrica, google, con_script):
    assert respaldar_en_drive(fabrica, google.crear, _sin_pg, URL, AHORA, generar=_falso) is ResultadoRespaldo.HECHA
    assert google.respaldos[0][0].startswith("docvet-") and leer(ConfigRespaldo).ultimo_error is None
def test_script_desactualizado_queda_como_error(fabrica, google, con_script):
    google.acepta_respaldo = False
    assert respaldar_en_drive(...) is ResultadoRespaldo.FALLIDA
    assert "desactualizado" in leer(ConfigRespaldo).ultimo_error
def test_respaldar_borra_el_zip_temporal_aunque_falle(...): ...  # el directorio temporal no existe al volver
def test_forzar_copia_aunque_se_haya_copiado_hace_poco(...): ...
def test_solo_el_propietario_configura(db_session, empleado):
    with pytest.raises(PermisoDenegado): obtener_config_respaldo(db_session, empleado)
def test_copia_real_de_punta_a_punta(fabrica, google, con_script, herramientas_pg, test_database_url):
    respaldar_en_drive(fabrica, google.crear, lambda: herramientas_pg, test_database_url, AHORA)
    nombre, contenido = google.respaldos[0]
    # el zip se puede leer con leer_manifiesto (escribirlo en tmp_path)
```

  `fabrica` es el fixture que ya usan los tests de `sincronizacion`: reutilizarlo.

- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/db/test_modelo_respaldo.py tests/services/test_respaldo.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** el modelo, la migración (revisarla y probar `downgrade`), el servicio y el cambio en `_verificar_tablas`. Ajustar el test parametrizado de `test_verificar_base_sin_tablas`.
- [ ] **Step 4: Run tests.** Run: `uv run pytest -q`. Expected: PASS. `test_las_migraciones_dejan_el_esquema_igual_a_los_modelos` también tiene que pasar.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: servicio de copia de seguridad en Drive"`.

### Task 9: Interfaz de la copia

**Files:**
- Create: `src/docvet/ui/respaldador.py`
- Create: `src/docvet/ui/respaldo.py` (`SeccionRespaldo(QGroupBox)`)
- Modify: `src/docvet/ui/recordatorios.py` (agrega la sección al final de `RecordatoriosPestana`)
- Modify: `src/docvet/ui/ventana_principal.py` (`conectar_respaldador`, `etiqueta_respaldo`, la acción del menú pasa a llamarse "Recordatorios y copia")
- Modify: `src/docvet/ui/contexto.py` (`respaldar_ahora: Callable[[], None] = lambda: None`)
- Modify: `src/docvet/app.py` (crea el `Respaldador` con `lambda: buscar_herramientas(settings.pg_bin)`, lo conecta, `iniciar()` y `cerrar()` al salir)
- Test: `tests/ui/test_respaldador.py`, `tests/ui/test_respaldo_seccion.py`, `tests/ui/test_ventana_principal.py` (o el archivo existente de la ventana)

**Interfaces:**
- Consumes: `respaldar_en_drive`, `ResultadoRespaldo`, `hay_que_avisar_respaldo`, `obtener_config_respaldo`, `activar_respaldo` (Task 8).
- Produces:
  - `class Respaldador(QObject)`:
    - Señal `terminado = Signal(object)`, que emite un `ResultadoRespaldo`.
    - `__init__(contexto, crear_script=ClienteScript, buscar=…)`.
    - `iniciar()`: arranca el reloj de **1 hora** y llama a `pedir()`.
    - `pedir(forzar: bool = False)`: si ya hay una copia en curso, la ignora. Un `forzar` pedido durante una copia se ejecuta al terminar.
    - `cerrar()`: detiene el reloj y no espera.
    - Todo corre con `contexto.ejecutor`.
  - `VentanaPrincipal.conectar_respaldador(r: Respaldador)`: pone `contexto.respaldar_ahora = lambda: r.pedir(forzar=True)`. En cada `terminado` evalúa `hay_que_avisar_respaldo` y muestra u oculta `etiqueta_respaldo` con el texto `"Hace más de 3 días que no se hace una copia de seguridad en Drive. El propietario puede revisarlo en Recordatorios y copia."`. La barra de estado se ve si alguna de las dos etiquetas está visible.
  - `SeccionRespaldo(sesion)`:
    - casilla «Hacer una copia diaria en Drive» (`activar_respaldo`, se guarda al cambiar);
    - etiqueta «Última copia: dd/mm/aaaa hh:mm» o «Todavía no se hizo ninguna»;
    - etiqueta de último error, visible solo si hay uno;
    - botón «Hacer copia ahora», deshabilitado sin URL de script, que llama a `contexto.respaldar_ahora()` y muestra «Haciendo la copia…» hasta el próximo `terminado`;
    - se refresca con `terminado`, que le llega por la ventana mediante una señal de la sesión, `respaldo_actualizado`, siguiendo el patrón de `comunicado`.

- [ ] **Step 1: Write the failing tests** (pytest-qt, `EjecutorInmediato`/`EjecutorDiferido`, `GoogleEnMemoria`):
  - `test_respaldador_pide_al_iniciar_y_cada_hora`
  - `test_respaldador_no_superpone_copias`
  - `test_forzar_durante_una_copia_la_repite_al_terminar`
  - `test_cerrar_no_espera_la_copia_en_curso` (con `EjecutorDiferido`)
  - `test_la_ventana_avisa_a_los_3_dias_sin_copia`
  - `test_la_ventana_oculta_el_aviso_tras_una_copia_exitosa`
  - `test_seccion_muestra_ultima_copia_y_error`
  - `test_hacer_copia_ahora_sin_script_esta_deshabilitado`
  - `test_hacer_copia_ahora_sube_una_copia` (con `respaldar_en_drive` y `generar` falso, inyectados en el `Respaldador`)
  - `test_desmarcar_la_casilla_desactiva_la_copia`
  - `test_la_seccion_solo_la_ve_el_propietario`: la pantalla entera ya es solo del propietario, así que alcanza con verificar que sigue así.
- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/ui/test_respaldador.py tests/ui/test_respaldo_seccion.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Seguir `ui/sincronizador.py` y `_avisar_recordatorios` de la ventana como modelos.
- [ ] **Step 4: Run tests.** Run: `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: copia de seguridad en la interfaz"`.

### Task 10: `DocVetAdmin` (verificar y restaurar)

**Ajuste al diseño:** `DocVet.exe` se arma sin consola, así que no puede mostrar la salida de `--verificar` ni de `--restaurar`. Esas órdenes van en un segundo ejecutable con consola, `DocVetAdmin.exe`, en la misma carpeta:
- `DocVetAdmin.exe verificar`
- `DocVetAdmin.exe restaurar <archivo> [--reemplazar]`

**Files:**
- Create: `src/docvet/admin.py`
- Test: `tests/respaldo/test_admin.py`

**Interfaces:**
- Consumes: `carpeta_configuracion`, `carpeta_respaldos_locales`, `carpeta_recursos` (Task 1); `configuracion_alembic` (Task 2); `buscar_herramientas` (Task 3); `restaurar` (Task 5); `version_incluida` (`correo/cliente.py`); `app.instalar_traduccion`, `Temporales` (`ui/archivos.py`).
- Produces:
  - `@dataclass(frozen=True) class Chequeo: nombre: str; ok: bool; detalle: str`.
  - `verificar_instalacion(settings: Settings, carpeta_respaldos: Path) -> list[Chequeo]`. Hace estos chequeos, en este orden:
    1. «Configuración»: settings cargada.
    2. «Base de datos»: conecta y muestra `estado_de_la_base`.
    3. «Migraciones»: `ScriptDirectory` encuentra el head.
    4. «Script de Gmail»: `version_incluida()`.
    5. «Traducción de Qt»: `QTranslator.load` con un `QCoreApplication`.
    6. «Archivos temporales»: crear y borrar una carpeta `docvet-*`.
    7. «Carpeta de copias»: crearla si falta y escribir y borrar un archivo.
    8. «Herramientas de PostgreSQL»: `version()`.

    Cada chequeo atrapa sus propias excepciones y no detiene a los demás.
  - `main(argv: list[str] | None = None) -> int`:
    - Usa `argparse` con los subcomandos `verificar` y `restaurar`.
    - Imprime `✔`/`✘ nombre: detalle` y sale con 0 solo si todos dan ok.
    - `restaurar` imprime el manifiesto y «Listo. Abrí DocVet y probá la conexión de los recordatorios.».
    - Un `ErrorDeRespaldo` se imprime y sale con 1.
    - Carga el entorno igual que `app.main`: `cargar_entorno(carpeta_configuracion())`.

- [ ] **Step 1: Write the failing tests**

```python
def test_verificar_todo_bien(settings_de_test, herramientas_pg, tmp_path, monkeypatch):
    chequeos = verificar_instalacion(settings_de_test, tmp_path / "respaldos")
    assert [c.nombre for c in chequeos if not c.ok] == []

def test_verificar_sigue_aunque_falle_la_base(tmp_path):
    settings = Settings(database_url="postgresql+psycopg://x:y@localhost:1/nada")
    chequeos = verificar_instalacion(settings, tmp_path)
    assert not next(c for c in chequeos if c.nombre == "Base de datos").ok
    assert next(c for c in chequeos if c.nombre == "Script de Gmail").ok

def test_main_verificar_sale_con_1_si_algo_falla(capsys, monkeypatch): ...
def test_main_restaurar_sin_reemplazar_en_base_con_datos_sale_con_1(capsys, ...): ...  # imprime "--reemplazar"
```

- [ ] **Step 2: Run to verify they fail.** Run: `uv run pytest tests/respaldo/test_admin.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `admin.py`.
- [ ] **Step 4: Run tests.** Run: `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: DocVetAdmin para verificar y restaurar"`.

### Task 11: Receta de PyInstaller y prueba del ejecutable

**Files:**
- Modify: `pyproject.toml` (`pyinstaller>=6.10` en `[dependency-groups] dev`)
- Create: `empaquetado/docvet.spec`, `empaquetado/docvet_gui.py`, `empaquetado/docvet_admin.py`
- Modify: `.gitignore` (`build/`, `dist/`)

**Interfaces:**
- Consumes: `docvet.app.main`, `docvet.admin.main`.
- Produces:
  - **Comando:** `uv run pyinstaller empaquetado/docvet.spec --noconfirm` arma `dist/DocVet/` con `DocVet.exe` (`console=False`) y `DocVetAdmin.exe` (`console=True`).
  - **Receta:** dos `Analysis`, dos `EXE` con `exclude_binaries=True` y un solo `COLLECT(name="DocVet")`, que junta los binarios y datos de ambos.
  - **`datas`:**
    - `(<repo>/migrations, "migrations")`, excluyendo `__pycache__`;
    - `collect_data_files("docvet")`, que trae `correo/recordatorios.gs`.
  - **`hiddenimports`:** `collect_submodules("alembic")`, `"logging.config"` y `collect_submodules("docvet.models")`. Las migraciones se cargan desde archivos sueltos, así que PyInstaller no ve sus imports.
  - **Traducción:** el hook de PySide6 ya junta `qtbase_*.qm` con `QtCore`. `verificar` lo confirma.

- [ ] **Step 1: Escribir la receta y los dos puntos de entrada**, de dos líneas cada uno: `from docvet.app import main; raise SystemExit(main())`, y lo mismo con `docvet.admin`.
- [ ] **Step 2: Armar.** Run: `uv sync` y después `uv run pyinstaller empaquetado/docvet.spec --noconfirm`. Expected: termina sin errores y existen `dist/DocVet/DocVet.exe` y `dist/DocVet/DocVetAdmin.exe`.
- [ ] **Step 3: Verificar contra la base de desarrollo.** Run (PowerShell), con `DOCVET_DATABASE_URL` tomada del `.env`:

  ```
  $env:DOCVET_DATABASE_URL="<url de .env>"
  $env:PROGRAMDATA="<scratchpad>"
  dist\DocVet\DocVetAdmin.exe verificar
  ```

  Expected: los 8 chequeos con ✔. Si «Traducción de Qt» falla, agregar `qtbase_es.qm` explícitamente a `datas` desde `QLibraryInfo` y volver a armar.
- [ ] **Step 4: Probar la migración automática.** Crear una base vacía `docvet_exe_test`, apuntar la URL a ella y abrir `dist\DocVet\DocVet.exe`. Expected: llega al asistente de primer arranque. Bajarla a la revisión `70a10077b74c` con `uv run alembic downgrade 70a10077b74c` contra esa URL y volver a abrir. Expected: el aviso de actualización y una copia `antes-de-actualizar-*.zip` en `<PROGRAMDATA>\DocVet\respaldos\`. Al terminar, borrar la base.
- [ ] **Step 5: Probar `restaurar`** con esa copia sobre la misma base, usando `--reemplazar`. Expected: «Listo…» y una `antes-de-restaurar-*.zip`.
- [ ] **Step 6: Commit** — `git commit -m "Fase 8: receta de PyInstaller"`.

### Task 12: Documentación y cierre

**Files:**
- Modify: `README.md`, `docs/recordatorios.md`, `docs/PLAN.md`

- [ ] **Step 1: README.** Se reorganiza en estas secciones:
  - **«Desarrollo»:** lo actual, más las herramientas cliente de PostgreSQL para los tests de copias y `DOCVET_TEST_PG_BIN`.
  - **«Instalación en la veterinaria»:**
    - PostgreSQL 17 con el instalador de EDB: servicio automático y puerto 5432.
    - Por qué alcanza con escuchar en `localhost`: la base es de una sola PC.
    - Crear el usuario `docvet` y la base `docvet` con `psql`, incluidos los comandos exactos: `CREATE ROLE docvet LOGIN PASSWORD '…'; CREATE DATABASE docvet OWNER docvet;`. `unaccent` la crea la migración.
    - Armar el ejecutable con el comando de la Task 11.
    - Copiar `dist\DocVet` a `C:\Program Files\DocVet`.
    - Crear `C:\ProgramData\DocVet\.env` con `DOCVET_DATABASE_URL` y, opcional, `config.toml` con `[respaldo] bin`.
    - Crear `C:\ProgramData\DocVet\respaldos` y dar permiso de escritura a los usuarios con `icacls "C:\ProgramData\DocVet\respaldos" /grant *S-1-5-32-545:(OI)(CI)M`.
    - Crear el acceso directo a `DocVet.exe`.
    - Correr `DocVetAdmin.exe verificar`.
    - Primer arranque.
    - Instalar el script de Gmail, con un enlace a [docs/recordatorios.md](docs/recordatorios.md).
    - Comprobar que «Hacer copia ahora» deja un archivo en la carpeta «Respaldos DocVet» del Drive.
  - **«Actualizar»:** los pasos del diseño, incluido renombrar a `DocVet-anterior`.
  - **«Restaurar en una PC nueva»** y **«Volver atrás después de una actualización»:** sección 5 del diseño, con `DocVetAdmin.exe`.
  - **«Notas»:**
    - Los bytes de un archivo eliminado quedan hasta el próximo `VACUUM` y en las copias locales que ya existan.
    - Las copias de Drive no llevan los archivos de los estudios.
- [ ] **Step 2: `docs/recordatorios.md`.**
  - El permiso de Drive en el paso 5 y la carpeta «Respaldos DocVet».
  - En «Actualizar el script», que la versión 2 hace falta para la copia.
  - En «Problemas frecuentes», una fila para «La copia dice que el script está desactualizado».
- [ ] **Step 3: `docs/PLAN.md`.**
  - Marcar la fase 8 como ✅ con la fecha.
  - Dejar el diseño, el plan y las piezas: `docvet/respaldo/`, `services/respaldo.py`, `DocVetAdmin`, las ubicaciones en `%PROGRAMDATA%` y el cambio de `--verificar` a `DocVetAdmin.exe verificar`.
  - Anotar como pendiente, con la cuenta y la PC reales: instalar, probar la copia en Drive con el tamaño real y probar una restauración.
- [ ] **Step 4: Verificación final.**
  - Run: `uv run pytest --cov=docvet -ra` → todo en verde y ningún test de `tests/respaldo` omitido.
  - Run: `node --test tests/script/` → PASS.
  - Run: `uv run ruff check` y `uv run ruff format --check` → limpio.
  - Run: `uv run alembic downgrade base` y `uv run alembic upgrade head` contra la base de desarrollo → sin errores.
- [ ] **Step 5: Commit** — `git commit -m "Fase 8: documentación de instalación, actualización y restauración"`.
