# Fase 7d — Recordatorios por correo — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que al cargar una próxima fecha se programe un correo al cliente para ese día, que salga aunque la PC esté apagada y que se corrija o cancele solo cuando cambian los datos.

**Architecture:**
- **Comparación, no avisos sueltos:** una consulta calcula qué debería estar programado y se compara con la tabla `recordatorio`. Los servicios de clientes y pacientes no se tocan.
- **Comunicación:** un hilo aparte manda las diferencias por HTTPS a un script de Google Apps Script, que las guarda en una hoja de cálculo y envía los correos con una tarea horaria.
- **Interfaz:** una casilla junto a cada próxima fecha, una pregunta por los avisos anteriores, el estado en la ficha y una pantalla de configuración para el propietario.

**Tech Stack:** Python 3.12, SQLAlchemy 2, Alembic, pydantic v2, PySide6, pytest y pytest-qt. `urllib` de la biblioteca estándar. Google Apps Script (JavaScript V8), probado con `node --test` (Node 24).

**Spec:** `docs/superpowers/specs/2026-12-16-fase-7d-recordatorios-design.md`

## Global Constraints

- **Rama:** `fase-7d-recordatorios`. El PR incluye también el commit `c116a51` de `master` local (decisión del usuario).
- **Sin dependencias nuevas** en `pyproject.toml`.
- **Guardar un registro médico nunca espera ni depende de internet.**
- **Hora de envío:** 7 por defecto, así sale entre las 7 y las 8. Se reintenta cada hora hasta las 20. Nunca se envía otro día.
- **Zona horaria del script:** `America/Argentina/Buenos_Aires`. Las fechas viajan como texto `AAAA-MM-DD`.
- **Hacia Google solo viajan:** clave del aviso, fecha, correo, nombre del cliente, nombre del animal y motivo; y de la veterinaria, nombre, teléfono y hora. Ningún producto, diagnóstico ni nota.
- **Motivos, textuales:** `vacunación`, `refuerzo de la vacuna antirrábica`, `desparasitación interna`, `tratamiento contra pulgas y garrapatas`, `control veterinario`.
- **El log no lleva** nombres, correos ni la clave secreta.
- **Ningún test** usa internet ni envía correos.
- **Reglas de la interfaz:** las de la fase 7. Acciones por `SesionUsuario.intentar`, modales por `contexto.avisos`, textos del usuario como texto plano, castellano con voseo. En el correo al cliente, trato de usted.
- **Tests:** con la base levantada (`docker compose up -d`), `export VIRTUAL_ENV= && uv run pytest`. `uv run ruff check` y `uv run ruff format --check` en verde antes de cada commit.
- **Commits:** terminan con `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Google recibió el pedido, pero la respuesta se perdió:** el reintento no duplica el aviso, y si entre medio se canceló, la cancelación se manda igual. Tests en la tarea 6.
2. **El aviso ya salió hoy y después se edita el registro sin cambiar la fecha:** no sale de nuevo. Tests en las tareas 4 y 6.
3. **Un animal o un cliente con un nombre raro** (`=HYPERLINK(...)`, comillas, saltos de línea, `&`): la hoja lo guarda como texto y el correo lo muestra igual. Tests en la tarea 4.
4. **La dirección pegada está mal** (la del editor, la que termina en `/dev` o una página de Google que pide iniciar sesión): un mensaje claro en castellano, no un error genérico. Tests en las tareas 5 y 10.
5. **DocVet pasó semanas cerrado:** al abrir no programa fechas viejas, no manda cancelaciones de días que pasaron y recupera qué se envió. Test en la tarea 6.

## Decisiones de este plan

- `Recordatorio.estado` suma `pendiente`: la fila existe, con su clave, antes de llamar a Google.
- La configuración viaja en cada comunicación. Cambiar el teléfono no exige reprogramar nada.
- Un aviso `fallido` se vuelve a programar solo si cambia su contenido y la fecha no pasó.
- Dos clientes con el mismo correo reciben un solo mensaje, con «Hola:» si los nombres difieren.

## Archivos

| Archivo | Qué hace |
|---|---|
| `src/docvet/models/recordatorios.py` | `Recordatorio`, `ConfigRecordatorios`, `EstadoRecordatorio` |
| `src/docvet/services/recordatorios.py` | Qué debería estar programado, estado para la ficha, avisos anteriores |
| `src/docvet/services/config_recordatorios.py` | Leer y guardar la configuración |
| `src/docvet/services/sincronizacion.py` | Comparar y comunicar |
| `src/docvet/correo/cliente.py` | Hablar con el script por HTTPS |
| `src/docvet/correo/recordatorios.gs` | El script de Google |
| `src/docvet/ui/segundo_plano.py` | Correr algo en un hilo y recibir el resultado en la interfaz |
| `src/docvet/ui/sincronizador.py` | Cuándo comunicarse |
| `src/docvet/ui/widgets/recordatorio.py` | La casilla «Enviar recordatorio» |
| `src/docvet/ui/avisos_anteriores_dialogo.py` | Elegir qué avisos cancelar |
| `src/docvet/ui/recordatorios.py` | Pantalla de configuración |
| `docs/recordatorios.md` | Guía de instalación para el propietario |

---

### Task 1: Comprobar Google con una cuenta real

**Necesita al usuario.** Si algo no funciona, se para y se revisa el diseño.

**Files:** ninguno del repositorio. El script mínimo y el programa de prueba van en la carpeta temporal de la sesión.

- [ ] **Step 1: Escribir** un script mínimo con `/** @OnlyCurrentDoc */`, `doPost(e)` (devuelve como JSON el `eco` recibido y la cantidad de filas de la hoja), `instalar()` (crea un disparador de `everyHours(1)`) y `cadaHora()` (agrega una fila con la hora).
- [ ] **Step 2: Escribir** las instrucciones para el usuario: crear el Gmail, crear la hoja, Extensiones → Apps Script, pegar, ejecutar `instalar`, autorizar, Implementar → Aplicación web, ejecutar como «Yo», acceso «Cualquier usuario» y pasar la dirección. Anotar los nombres exactos de los botones: se usan en `docs/recordatorios.md`.
- [ ] **Step 3: Probar** con `urllib.request`: un POST de JSON devuelve el eco sin iniciar sesión y siguiendo la redirección. Expected: estado 200 y JSON. Anotar los dominios por los que pasa y qué devuelve una dirección `/dev`.
- [ ] **Step 4: Comprobar** a las dos horas que la hoja tenga filas de `cadaHora`, con la hoja cerrada.

---

### Task 2: Modelos, migración y la casilla en los servicios

**Files:**
- Create: `src/docvet/models/recordatorios.py`, `tests/db/test_modelo_recordatorios.py`, una migración generada con `uv run alembic revision --autogenerate -m "recordatorios"` y revisada a mano
- Modify: `src/docvet/models/{__init__,sanidad,clinica}.py`, `src/docvet/services/esquemas.py`
- Test: además, `tests/services/test_sanidad_*.py`, `tests/services/test_clinica.py`, `tests/ui/test_sanidad_dialogo.py`

**Interfaces — Produces:**
- `enviar_recordatorio: Mapped[bool]` (`default=True`, `server_default=false()`) en `Vacuna`, `Antirrabica`, `Desparasitacion` y `Consulta`.
- `enviar_recordatorio: bool = True` en `DatosVacuna`, `DatosAntirrabica`, `DatosDesparasitacion` y `DatosConsulta`.
- `EstadoRecordatorio(StrEnum)`: `PENDIENTE`, `PROGRAMADO`, `ENVIADO`, `CANCELADO`, `FALLIDO`.
- `Recordatorio`: `id`, `clave: UUID` (única, `default=uuid4`), `vacuna_id | antirrabica_id | desparasitacion_id | consulta_id` (FK opcionales y únicas), `fecha: date`, `huella: str | None` (64), `estado`, `detalle: str | None`, `enviado_at: datetime | None`, y las fechas de `TimestampMixin`. CHECK `ck_recordatorio_un_solo_registro` con `num_nonnulls(...) = 1`.
- `ConfigRecordatorios`: `id` (CHECK `id = 1`), `activo`, `url: str | None`, `clave_secreta`, `nombre_veterinaria`, `telefono: str | None`, `hora_envio` (7 por defecto, CHECK entre 0 y 19), `ultima_comunicacion: datetime | None`, `ultimo_error: str | None`, `version_script: int | None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_exige_exactamente_un_registro(...)            # ninguno y dos → IntegrityError con ck_recordatorio_un_solo_registro
def test_un_registro_tiene_un_solo_recordatorio(...)   # segunda fila con la misma vacuna_id → IntegrityError
def test_la_configuracion_es_una_sola_fila(...)        # id=2 → IntegrityError
def test_hora_de_envio_valida(...)                     # 7 por defecto; 20 → IntegrityError
def test_lo_cargado_antes_de_migrar_no_se_recuerda(...)
    # INSERT en SQL sin la columna → enviar_recordatorio es False, en las cuatro tablas
def test_por_defecto_se_recuerda(...)                  # registrar_* sin indicarlo → True, en los cuatro tipos
def test_se_puede_desmarcar_al_editar(...)             # editar_* con enviar_recordatorio=False → False
```
En `test_hay_un_campo_por_cada_dato_del_servicio`, el conjunto esperado pasa a ser `set(model_fields) - {"enviar_recordatorio"}`: no es una columna más del formulario.

- [ ] **Step 2: Run** `uv run pytest tests/db tests/services tests/ui/test_sanidad_dialogo.py -q`. Expected: fallan solo los nuevos.
- [ ] **Step 3: Implement** los modelos, los DTOs y la migración.
- [ ] **Step 4: Run** lo mismo. Expected: PASS, incluidos los tests de migraciones.
- [ ] **Step 5: Commit** `Fase 7d: modelos de recordatorios`

---

### Task 3: Qué avisos corresponden

**Files:**
- Create: `src/docvet/services/recordatorios.py`, `tests/services/test_recordatorios.py`

**Interfaces:**
- Consumes: los modelos de la tarea 2.
- Produces:
```python
class TipoRegistro(StrEnum): VACUNA, ANTIRRABICA, DESPARASITACION, CONSULTA   # «vacuna», «antirrabica»…
type Origen = tuple[TipoRegistro, int]                        # tipo e id del registro

@dataclass(frozen=True)
class AvisoDeseado:
    origen: Origen; fecha: date; correo: str; cliente: str; animal: str; motivo: str
    @property
    def huella(self) -> str: ...        # SHA-256 del JSON con los cinco datos, en orden fijo

def avisos_deseados(session: Session, hoy: date) -> list[AvisoDeseado]
def textos_de_estado(session: Session, actor: Usuario, paciente_id: int, hoy: date) -> dict[Origen, str]

@dataclass(frozen=True)
class AvisoAnterior:
    origen: Origen; fecha: date; descripcion: str             # «Vacuna Quíntuple: 12/01/2027»

def avisos_anteriores(session: Session, actor: Usuario, nuevo: Origen, hoy: date) -> list[AvisoAnterior]
def cancelar_avisos(session: Session, actor: Usuario, origenes: Sequence[Origen]) -> None
```
- `cliente` es solo el nombre de pila. `avisos_deseados` no recibe actor: la usa la sincronización.
- `avisos_anteriores` incluye los del mismo paciente y tipo (en desparasitación, también mismo `tipo`), no anulados, con la casilla marcada y fecha desde `hoy`. Los incluye aunque falte el correo, porque podría cargarse después. Excluye al nuevo.
- `cancelar_avisos` exige `sanidad.editar` o `clinica.editar` según el origen, pone la casilla en `False`, actualiza `updated_by` y, en las consultas, suma 1 a `version`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(...)   # los cinco motivos de Global Constraints
def test_aviso_deseado(...)                  # origen, fecha, correo, "María", "Firulais" y motivo exactos
@pytest.mark.parametrize("cambio", ["sin_casilla", "sin_fecha", "fecha_de_ayer", "anulado", "animal_de_baja",
                                    "animal_fallecido", "cliente_de_baja", "cliente_sin_correo"])
def test_no_corresponde_aviso(...)           # []
def test_la_fecha_de_hoy_corresponde(...)
def test_la_huella_cambia_con_cada_dato(...) # fecha, correo, cliente, animal y motivo; igual si no cambia nada
def test_avisos_anteriores_del_mismo_tipo(...)
    # vacuna con vacuna aunque tengan otro nombre; interna no ve externa; vacuna no ve antirrábica; consulta con consulta
def test_avisos_anteriores_no_mira_la_fecha_del_nuevo(...)   # el nuevo sin próxima fecha también los encuentra
def test_cancelar_avisos(...)                # casilla en False, updated_by del actor, version de la consulta + 1
def test_cancelar_avisos_exige_permiso(...)  # PermisoDenegado y ninguna casilla cambia
def test_textos_de_estado(...)
```
`test_textos_de_estado`, en este orden de prioridad:

| Situación | Texto |
|---|---|
| Sin próxima fecha | `""` |
| Recordatorio `enviado` para esa fecha | `Enviado` |
| Recordatorio `fallido` para esa fecha | `No se envió: {detalle}` |
| Casilla sin marcar o registro anulado | `No` |
| La fecha ya pasó | `No se envió: la fecha ya pasó` |
| Configuración inexistente o inactiva | `Sin configurar` |
| Cliente sin correo | `Sin correo` |
| Animal o cliente de baja, o animal fallecido | `No` |
| `programado` con la huella actual | `Programado` |
| Otro caso | `Pendiente` |

- [ ] **Step 2: Run** `uv run pytest tests/services/test_recordatorios.py -q`. Expected: FAIL, no existe el módulo.
- [ ] **Step 3: Implement.** Una tabla interna describe cada tipo (modelo, columna de próxima fecha, permiso), como `_REGISTROS` en `registros_medicos.py`.
- [ ] **Step 4: Run** lo mismo. Expected: PASS.
- [ ] **Step 5: Commit** `Fase 7d: qué avisos corresponden`

---

### Task 4: El script de Google

**Files:**
- Create: `src/docvet/correo/__init__.py`, `src/docvet/correo/recordatorios.gs`, `tests/script/google_falso.js`, `tests/script/recordatorios.test.js`, `tests/unit/test_script.py`

**Interfaces — Produces:**
- Constantes: `VERSION = 1` y `CLAVE_SECRETA = '__CLAVE_SECRETA__'`, que DocVet reemplaza al copiar.
- `doPost(e)` recibe `{clave_secreta, accion, ...}` y siempre devuelve JSON:
  - `sincronizar`: `{config: {nombre, telefono, hora}, guardar: [{clave, fecha, correo, cliente, animal, motivo}], cancelar: [clave], consultar: [clave]}` → `{ok: true, version, resultados: [{clave, estado, detalle, enviado_at}]}`, con una entrada por cada clave recibida. `estado`: `programado`, `enviado`, `cancelado`, `fallido` o `desconocido` (solo al consultar una clave que no está).
  - `vaciar` → `{ok: true, version}`. `prueba` con `{correo, config}` → `{ok: true, version}`.
  - Errores: `{ok: false, error: 'clave' | 'pedido' | 'interno', detalle}`.
- `instalar()` y `cadaHora()`.

Reglas que los tests fijan:
- Hoja `Recordatorios` con formato de texto `@`. Ninguna celda se escribe con un valor que empiece con `=`, `+`, `-` o `@` sin un apóstrofo adelante.
- `guardar` sobre un aviso `enviado` o `enviando` con la misma fecha no lo toca. Con otra fecha, lo reemplaza.
- `cancelar` sobre uno `enviado` devuelve `enviado`. Sobre uno inexistente, `cancelado`.
- Orden al enviar: marcar `enviando`, `SpreadsheetApp.flush()`, `MailApp.sendEmail`, marcar `enviado`. Si `sendEmail` lanza un error, vuelve a `programado` y se reintenta a la hora siguiente. Un `enviando` encontrado al empezar pasa a `fallido`.
- `doPost` y `cadaHora` toman `LockService.getScriptLock()`.

- [ ] **Step 1: Write the failing tests.** `google_falso.js` carga el `.gs` con `node:vm` y simula `SpreadsheetApp`, `MailApp`, `LockService`, `PropertiesService`, `ContentService`, `ScriptApp` y `Utilities.formatDate`, con un reloj que el test fija.

```js
test('rechaza un pedido sin la clave o con otra')          // error 'clave'; la hoja no cambia
test('rechaza un cuerpo que no es JSON')                   // error 'pedido'
test('guardar dos veces deja una sola fila')
test('guardar con otra fecha mueve el aviso')
test('cancelar borra la fila y repetirlo da lo mismo')
test('a las 6 no envía, a las 7 sí')                       // con hora 7
test('envía solo los de hoy en hora de Argentina')         // a la 01:30 UTC todavía es el día anterior
test('junta los avisos del mismo correo, sin distinguir mayúsculas')
test('dos clientes con el mismo correo')                   // «Hola:»
test('si el envío falla, reintenta y a las 20 queda fallido')   // detalle 'Gmail no pudo enviarlo'
test('sin cupo no intenta y reintenta después')            // detalle final 'Se alcanzó el tope diario de Gmail'
test('uno cortado a la mitad queda fallido y no se repite')     // detalle 'El envío se interrumpió'
test('uno de ayer sin enviar queda fallido')               // detalle 'No se pudo enviar ese día'
test('guardar de nuevo uno ya enviado no lo repite')
test('al enviar borra correo, cliente y animal')
test('a los 60 días borra la fila')
test('un nombre que empieza con = se guarda y se envía como texto')
test('un nombre con salto de línea no rompe el asunto')    // el salto pasa a ser un espacio
test('instalar dos veces deja un solo disparador')
test('correo con un animal')   // asunto, cuerpo y nombre del remitente exactos, abajo
test('asunto con varios animales')
test('sin teléfono')           // «Ante cualquier duda puede responder este correo.»
```
Texto exacto:
```
Asunto: Recordatorio: hoy Luna tiene cuidados pendientes

Hola María:

Le recordamos que hoy, 12/03/2027, corresponde:

  • Luna: vacunación
  • Luna: tratamiento contra pulgas y garrapatas

Ante cualquier duda puede responder este correo o llamar al 351 555-1234.

Veterinaria San Roque
```
Con varios animales: `Recordatorio: hoy sus mascotas tienen cuidados pendientes`.

`test_script.py` corre `node --test tests/script/` y falla si Node falla. Si no hay Node instalado, se saltea con un motivo visible.

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_script.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `recordatorios.gs`.
- [ ] **Step 4: Run** lo mismo. Expected: PASS.
- [ ] **Step 5: Commit** `Fase 7d: script de Google para enviar los recordatorios`

---

### Task 5: Cliente HTTP

**Files:**
- Create: `src/docvet/correo/cliente.py`, `tests/unit/test_cliente_correo.py`
- Modify: `src/docvet/errores.py`

**Interfaces — Produces:**
```python
class ErrorDeCorreo(DocVetError)          # en errores.py: no se pudo hablar con el script

def validar_url(url: str) -> str          # la devuelve sin espacios, o lanza DatosInvalidos
@dataclass(frozen=True)
class DatosEnvio: nombre: str; telefono: str | None; hora: int
@dataclass(frozen=True)
class Resultado: clave: UUID; estado: str; detalle: str | None; enviado_at: datetime | None
@dataclass(frozen=True)
class Respuesta: version: int; resultados: list[Resultado]

class ScriptRemoto(Protocol):
    def sincronizar(self, envio: DatosEnvio, guardar: Sequence[tuple[UUID, AvisoDeseado]],
                    cancelar: Sequence[UUID], consultar: Sequence[UUID]) -> Respuesta: ...
    def vaciar(self) -> int: ...          # versión del script
    def probar(self, envio: DatosEnvio, correo: str) -> int: ...
class ClienteScript(ScriptRemoto):
    def __init__(self, url: str, clave_secreta: str, *, espera: float = 60) -> None
def texto_del_script(clave_secreta: str) -> str   # el .gs del paquete, con importlib.resources
def version_incluida() -> int
```
- Solo se aceptan direcciones `https://script.google.com/macros/s/…/exec`. Las redirecciones, solo a `script.google.com` y `script.googleusercontent.com` por HTTPS, más lo anotado en la tarea 1. Los dominios permitidos son una constante del módulo que los tests reemplazan para usar el servidor local.

Mensajes:

| Caso | Mensaje |
|---|---|
| Dirección inválida | `La dirección tiene que empezar con https://script.google.com/ y terminar en /exec.` |
| Sin conexión o demora excesiva | `No se pudo conectar con Google. Revisá la conexión a internet.` |
| Respuesta que no es JSON | `Google no respondió como se esperaba. Revisá que la aplicación web tenga acceso para «Cualquier usuario».` |
| Error `clave` | `El script no reconoce a DocVet. Copialo de nuevo y volvé a publicarlo.` |
| Otro error | `El script de Gmail informó un error.` |

- [ ] **Step 1: Write the failing tests**, con `http.server` local en un hilo:

```python
def test_sincronizar_manda_el_pedido_y_lee_la_respuesta(...)   # JSON exacto; la clave va en el cuerpo, no en la dirección
def test_sigue_la_redireccion_con_get(...)
def test_no_sigue_una_redireccion_a_otro_dominio(...)          # ErrorDeCorreo; el otro servidor no recibe nada
@pytest.mark.parametrize(...)  # cada fila de la tabla → ErrorDeCorreo o DatosInvalidos con el mensaje
def test_mensajes(...)
@pytest.mark.parametrize("url", ["http://script.google.com/macros/s/x/exec", "https://script.google.com/macros/s/x/dev",
    "https://script.google.com/home/projects/x/edit", "https://script.google.com.malo.com/macros/s/x/exec", ""])
def test_direcciones_rechazadas(...)
def test_el_error_no_lleva_la_clave_secreta(...)               # ni en str(error) ni en el log
def test_el_script_lleva_la_clave(...)                         # no queda __CLAVE_SECRETA__
```
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_cliente_correo.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** con `urllib.request` y un `HTTPRedirectHandler` propio. Comprobar con `uv build` que el `.gs` queda dentro del wheel.
- [ ] **Step 4: Run** lo mismo. Expected: PASS.
- [ ] **Step 5: Commit** `Fase 7d: comunicación con el script de Gmail`

---

### Task 6: Configuración y sincronización

**Files:**
- Create: `src/docvet/services/config_recordatorios.py`, `src/docvet/services/sincronizacion.py`, `tests/services/test_config_recordatorios.py`, `tests/services/test_sincronizacion.py`, `tests/google_en_memoria.py`
- Modify: `src/docvet/services/esquemas.py`

**Interfaces — Produces:**
```python
class DatosRecordatorios(BaseModel):      # esquemas.py
    activo: bool; url: str | None; nombre_veterinaria: Texto120Obligatorio; telefono: Texto120; hora_envio: int  # 0 a 19

def obtener_config(session, actor) -> ConfigRecordatorios            # solo el propietario; la crea si falta
def guardar_config(session, actor, datos: DatosRecordatorios) -> ConfigRecordatorios
def regenerar_clave_secreta(session, actor) -> ConfigRecordatorios

@dataclass(frozen=True)
class Resumen: comunicado: bool; ocupado: bool; cambios: int; pendientes: int; error: str | None
def sincronizar(fabrica: Callable[[], Session], crear_script: Callable[[str, str], ScriptRemoto], hoy: date) -> Resumen
def contar_pendientes(session: Session, hoy: date) -> int
def hay_que_avisar(session: Session, hoy: date, ahora: datetime) -> bool
```
- `clave_secreta`: `secrets.token_urlsafe(32)`. `activo` exige `url`.
- `guardar_config` con otra `url`, o al desactivar, deja en `pendiente` y sin huella los avisos `programado`. Los `enviado` no cambian. Vaciar la cuenta anterior es tarea de la pantalla (tarea 10), antes de llamarla.
- `sincronizar`, en pasos cortos y sin ninguna transacción abierta mientras espera a Google:
  1. `pg_try_advisory_lock` en una sesión propia, que se suelta al terminar. Si está tomado, devuelve `ocupado=True`.
  2. Calcula las diferencias, crea las filas `pendiente` que falten y confirma.
  3. Llama al script en grupos de hasta 100 avisos. Sin diferencias, llama igual una vez: sirve para mandar la configuración y probar la conexión.
  4. Guarda los resultados de cada grupo apenas llegan. La huella guardada es la de lo que se mandó.
- Diferencias, para cada registro:

| Deseado | Fila | Acción |
|---|---|---|
| sí | no hay, `pendiente` o `cancelado` | guardar |
| sí | `programado` con otra huella | guardar |
| sí | `enviado` con otra fecha | guardar |
| sí | `fallido` con otra huella | guardar |
| sí | `programado` para hoy con la misma huella | consultar |
| no | `pendiente` o `programado`, fecha desde hoy | cancelar |
| no | `pendiente` o `programado`, fecha anterior a hoy | consultar |
| cualquier otro caso | | nada |

  Si al consultar llega `desconocido`, la fila queda `fallido` con el detalle `No hay constancia del envío`.
- `hay_que_avisar`: activo, con pendientes o con `ultimo_error`, y sin comunicación hace más de una hora.

- [ ] **Step 1: Write the failing tests.** `GoogleEnMemoria` implementa `ScriptRemoto`, con `avisos`, `pedidos`, `caido: bool` y `perder_respuesta: bool`.

```python
# configuración
def test_solo_el_propietario(...)                          # leer y guardar: PermisoDenegado para el empleado
def test_activar_exige_la_direccion(...)                   # DatosInvalidos
def test_cambiar_la_direccion_reprograma(...)              # programado → pendiente; enviado no cambia
def test_desactivar_reprograma_al_volver_a_activar(...)
# sincronización
def test_programa_uno_nuevo(...)                           # llega a Google; fila programado con su huella
def test_sin_cambios_no_vuelve_a_mandar(...)               # segunda vez: guardar y cancelar vacíos
@pytest.mark.parametrize(...)                              # fecha, correo del cliente, nombre del animal
def test_un_cambio_lo_actualiza_con_la_misma_clave(...)
@pytest.mark.parametrize(...)                              # casilla, anulación, fallecimiento, bajas, correo borrado
def test_lo_que_deja_de_corresponder_se_cancela(...)
def test_reactivar_lo_programa_de_nuevo(...)
def test_sin_conexion_queda_pendiente_y_despues_sale(...)  # ultimo_error guardado y luego None
def test_respuesta_perdida_no_duplica(...)                 # un solo aviso en Google
def test_respuesta_perdida_y_despues_cancelado(...)        # Google queda vacío
def test_enviado_hoy_y_editado_no_se_repite(...)
def test_enviado_y_con_fecha_nueva_se_programa(...)
def test_semanas_cerrado(...)                              # no guarda ni cancela fechas viejas; trae los resultados
def test_fallido_solo_se_reintenta_si_cambia(...)
def test_mas_de_cien_avisos_van_en_grupos(...)             # 250 → 3 pedidos; si falla el 2.º, el 1.º queda guardado
def test_dos_pcs_a_la_vez(engine, ...)                     # la segunda devuelve ocupado y no llama a Google
def test_desactivado_no_llama_a_google(...)
def test_un_cambio_durante_la_llamada_no_se_pierde(...)    # se edita mientras Google responde: la próxima vez se manda
def test_hay_que_avisar(...)                               # 59 minutos no, 61 sí; sin pendientes ni error, no
```
- [ ] **Step 2: Run** `uv run pytest tests/services/test_config_recordatorios.py tests/services/test_sincronizacion.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** lo mismo. Expected: PASS.
- [ ] **Step 5: Commit** `Fase 7d: sincronización de los recordatorios`

---

### Task 7: Comunicarse en segundo plano

**Files:**
- Create: `src/docvet/ui/segundo_plano.py`, `src/docvet/ui/sincronizador.py`, `tests/ui/test_segundo_plano.py`, `tests/ui/test_sincronizador.py`
- Modify: `src/docvet/ui/{contexto,ventana_principal,sesion_usuario}.py`, `src/docvet/app.py`, `tests/ui/{conftest,soporte,test_ventana_principal}.py`

**Interfaces — Produces:**
```python
class Ejecutor(Protocol):                                     # segundo_plano.py
    def ejecutar[T](self, tarea: Callable[[], T], al_terminar: Callable[[T], None],
                    al_fallar: Callable[[Exception], None]) -> None: ...
    def esperar(self, segundos: float) -> bool: ...
class EjecutorHilo(QObject)        # threading.Thread(daemon=True); los avisos vuelven al hilo de Qt por una señal

class Sincronizador(QObject):                                 # sincronizador.py
    terminado = Signal(object)                                # Resumen
    def __init__(self, contexto: ContextoApp, crear_script=ClienteScript) -> None
    def iniciar(self) -> None                                 # ahora y cada 15 minutos
    def pedir(self) -> None
    def cerrar(self, segundos: float = 5) -> None
```
- `ContextoApp` suma `ejecutor: Ejecutor` y `sincronizar: Callable[[], None] = lambda: None`. En los tests, `EjecutorInmediato` en `soporte.py`: los tests de la interfaz comparten una conexión y no admiten hilos.
- `pedir()` con una comunicación en curso anota una repetición al terminar. Con `ocupado=True`, repite a los 30 segundos.
- `SesionUsuario.recordatorios_actualizados = Signal()`. Cada `datos_modificados` llama a `contexto.sincronizar()`. Cuando `terminado` trae `cambios > 0`, la ventana emite `recordatorios_actualizados` en sus sesiones. Esta señal no vuelve a sincronizar.
- `VentanaPrincipal.etiqueta_recordatorios`, en la barra de estado y oculta por defecto: `Hay recordatorios sin comunicar a Google. Se reintenta solo.` Se actualiza al `terminado`, según `hay_que_avisar`.

- [ ] **Step 1: Write the failing tests**

```python
def test_el_resultado_vuelve_al_hilo_de_qt(qtbot)            # la tarea corre en otro hilo; al_terminar, en el principal
def test_una_falla_llega_a_al_fallar(qtbot)
def test_esperar_corta_a_tiempo(qtbot)                       # tarea de 2 s, esperar(0.1) → False sin demorar
def test_guardar_en_la_interfaz_pide_sincronizar(...)
def test_pedidos_durante_uno_en_curso_se_juntan(...)         # 3 pedidos → una sola repetición
def test_ocupado_reintenta(...)
def test_al_terminar_se_recargan_las_fichas_sin_bucle(...)   # una sola llamada a sincronizar
def test_un_error_inesperado_no_abre_un_modal(...)           # avisos.errores == []
def test_la_ventana_avisa_si_hace_mas_de_una_hora(...)
def test_al_salir_espera_lo_pendiente(...)                   # closeEvent llama a cerrar(5)
```
- [ ] **Step 2: Run** `uv run pytest tests/ui -q`. Expected: fallan solo los nuevos.
- [ ] **Step 3: Implement** y conectarlo en `app.main`, después de `preparar_contexto`.
- [ ] **Step 4: Run** lo mismo. Expected: PASS.
- [ ] **Step 5: Commit** `Fase 7d: comunicación en segundo plano`

---

### Task 8: La casilla y los avisos anteriores

**Files:**
- Create: `src/docvet/ui/widgets/recordatorio.py`, `src/docvet/ui/avisos_anteriores_dialogo.py`, `tests/ui/test_casilla_recordatorio.py`, `tests/ui/test_avisos_anteriores.py`
- Modify: `src/docvet/ui/{sanidad_dialogo,consulta_pestana,sesion_usuario}.py`, `src/docvet/services/recordatorios.py`, `tests/ui/{test_sanidad_dialogo,test_consulta_pestana}.py`

**Interfaces — Produces:**
- `recordatorios.recordatorios_activos(session, actor) -> bool`: para cualquier usuario activo, sin exponer la configuración.
- `CasillaRecordatorio(QWidget)`: `casilla` («Enviar recordatorio por correo ese día»), `ayuda: QLabel`, señal `cambio`, `seguir(campo: CampoFechaOpcional)`, `mostrar(correo: str | None, activos: bool)`, `fijar(valor: bool)` y `valor() -> bool`.
  - Sin próxima fecha se deshabilita, pero conserva su valor.
  - Ayuda: `Se enviará a {correo}`, `El cliente no tiene correo: no se enviará hasta que lo cargues.` o `Los recordatorios no están configurados. El propietario los activa en «Recordatorios».`. La última tiene prioridad.
- `AvisosAnterioresDialogo(sesion, anteriores: list[AvisoAnterior])`: `lista` con casillas sin marcar, `boton_cancelar_avisos` («Cancelar los elegidos», deshabilitado sin elección), `boton_conservar` («Conservar todos») y `elegidos() -> list[Origen]`.
- `SesionUsuario.preguntar_avisos_anteriores(nuevo: Origen) -> None`: lee los anteriores y, si hay, abre el diálogo y cancela los elegidos. Se llama solo después de un alta y antes de emitir `datos_modificados`. El registro ya está guardado: cerrar el diálogo o un error acá no lo deshace.

- [ ] **Step 1: Write the failing tests**

```python
def test_viene_marcada_y_se_habilita_con_la_fecha(...)
@pytest.mark.parametrize(...)  # los tres textos de ayuda
def test_ayuda(...)
def test_el_correo_se_muestra_como_texto_plano(...)        # textFormat PlainText
def test_se_guarda_y_se_relee(...)                         # en los tres tipos sanitarios y en la consulta
def test_desmarcarla_es_un_cambio_sin_guardar(...)         # ConsultaPestana.tiene_cambios()
def test_el_alta_pregunta_por_los_anteriores(...)          # los cuatro tipos
def test_la_edicion_no_pregunta(...)
def test_sin_anteriores_no_pregunta(...)
def test_cancelar_los_elegidos(...)                        # solo los elegidos quedan sin casilla; el nuevo conserva su aviso
def test_cerrar_el_dialogo_conserva_todos(...)
def test_cancelar_desde_otra_consulta_no_pisa_la_que_esta_abierta(...)
    # la consulta anterior estaba abierta y su version cambió: al guardarla aparece el aviso de recarga que ya existe
```
- [ ] **Step 2: Run** `uv run pytest tests/ui -q`. Expected: fallan solo los nuevos.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** lo mismo. Expected: PASS.
- [ ] **Step 5: Commit** `Fase 7d: casilla de recordatorio y avisos anteriores`

---

### Task 9: El estado en la ficha

**Files:**
- Modify: `src/docvet/ui/{sanidad,historia_clinica,seccion}.py`, `tests/ui/{test_sanidad,test_historia_clinica}.py`

**Interfaces — Consumes:** `textos_de_estado` (tarea 3) y `recordatorios_actualizados` (tarea 7).
- Sanidad: columna «Recordatorio» antes de «Anulación». Historia clínica: fila «Recordatorio» después de «Fecha de control», solo si hay fecha.
- `SeccionAnimal` se recarga también con `recordatorios_actualizados`.

- [ ] **Step 1: Write the failing tests**

```python
def test_columna_recordatorio(...)                         # «Pendiente» y, tras sincronizar, «Programado» sin tocar nada
def test_error_de_envio_se_lee_completo(...)               # «No se envió: …» también en la ayuda de la celda
def test_detalle_de_la_consulta(...)
def test_consulta_sin_fecha_de_control_no_muestra_la_fila(...)
def test_la_recarga_conserva_la_fila_elegida(...)
```
- [ ] **Step 2: Run** `uv run pytest tests/ui/test_sanidad.py tests/ui/test_historia_clinica.py -q`. Expected: fallan solo los nuevos.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [ ] **Step 5: Commit** `Fase 7d: estado del recordatorio en la ficha`

---

### Task 10: Pantalla de configuración y guía

**Files:**
- Create: `src/docvet/ui/recordatorios.py`, `tests/ui/test_recordatorios_config.py`, `docs/recordatorios.md`
- Modify: `src/docvet/ui/{sesion_usuario,ventana_principal}.py`

**Interfaces — Produces:** `RecordatoriosPestana(sesion, crear_script=ClienteScript)`, que se abre con `SesionUsuario.abrir_recordatorios()` y con `VentanaPrincipal.accion_recordatorios`, visible solo para el propietario.
- **Campos:** `casilla_activo`, `campo_url`, `campo_nombre`, `campo_telefono`, `campo_hora` (0 a 19) y `campo_prueba` (correo de destino). Define `tiene_cambios()`.
- **Botones:** `boton_copiar`, `boton_regenerar`, `boton_probar` (llama a `sincronizar` sin avisos), `boton_prueba` y `boton_guardar`. Los que usan internet van por `contexto.ejecutor` y se deshabilitan mientras tanto.
- **Estado:** última comunicación, avisos pendientes, último error y, si `version_script < version_incluida()`, `Hay una versión nueva del script: copialo y volvé a publicarlo.`
- **Guardar con otra dirección o al desactivar:** primero `vaciar()` en la cuenta anterior. Si falla, `avisos.confirmar` con `No se pudo vaciar la cuenta anterior: podrían salir avisos repetidos. Para evitarlo, entrá a esa cuenta y borrá el script. ¿Seguir igual?`. Si no se confirma, no se guarda nada.
- **Regenerar la clave:** confirma antes, porque hay que volver a copiar y publicar el script.
- **Guía:** los pasos de `docs/recordatorios.md`, con los nombres de los botones anotados en la tarea 1, resumidos en la pantalla. Incluye cómo actualizar el script sin que cambie la dirección (nueva versión de la misma implementación) y la pantalla de Google que avisa que la aplicación no está verificada.

- [ ] **Step 1: Write the failing tests**

```python
def test_solo_la_ve_el_propietario(...)
def test_guardar_y_releer(...)                             # hora 7 por defecto
def test_direccion_invalida_muestra_el_mensaje(...)        # el de la tarea 5; no guarda
def test_copiar_deja_el_script_en_el_portapapeles(...)     # con la clave secreta guardada
def test_probar_conexion(...)                              # bien: informa; mal: el mensaje en línea, no un modal
def test_correo_de_prueba(...)                             # llega a campo_prueba; con un correo inválido no llama
def test_cambiar_de_cuenta_vacia_la_anterior(...)
def test_si_la_anterior_no_responde_pide_confirmacion(...) # «No» conserva la dirección vieja
def test_desactivar_vacia_la_cuenta(...)
def test_avisa_si_el_script_es_viejo(...)
def test_cerrar_la_pestana_con_una_prueba_en_curso(...)    # no falla al llegar la respuesta
```
- [ ] **Step 2: Run** `uv run pytest tests/ui/test_recordatorios_config.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** la pantalla y escribir la guía.
- [ ] **Step 4: Run** `uv run pytest tests/ui -q`. Expected: PASS.
- [ ] **Step 5: Commit** `Fase 7d: configuración de los recordatorios`

---

### Task 11: Recorrido completo, prueba real y documentación

**Files:**
- Modify: `tests/ui/test_recorrido.py`, `docs/PLAN.md`, `docs/superpowers/specs/2026-12-16-fase-7d-recordatorios-design.md`, este plan

- [ ] **Step 1: Write the test** `test_recorrido_de_un_recordatorio`, con `GoogleEnMemoria`: configurar, cargar un cliente con correo y una vacuna con próxima dosis → Google tiene el aviso. Cambiar la fecha → se mueve. Cargar otra vacuna y cancelar el anterior → queda solo el nuevo. Marcar el fallecimiento → no queda ninguno.
- [ ] **Step 2: Run** `uv run pytest tests/ui/test_recorrido.py -q`. Expected: PASS. Si falla, corregirlo en su tarea, con su propio test.
- [ ] **Step 3: Capturas** offscreen del diálogo sanitario, la sub-pestaña Plan, el diálogo de avisos anteriores, la ficha y la configuración, con tema claro y oscuro, a 1200×760. Revisar textos cortados y contraste.
- [ ] **Step 4: Run** `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check` y un arranque de `python -m docvet`. Expected: todo en verde y sin errores en el log.
- [ ] **Step 5: Prueba real, con el usuario,** siguiendo `docs/recordatorios.md`: instalar, correo de prueba, y programar, mover y cancelar un aviso mirando la hoja. Dejar uno para el día siguiente con la PC apagada y comprobar que llega entre las 7 y las 8.
- [ ] **Step 6: Update** `docs/PLAN.md` («7d completada», con las piezas reutilizables y, para la fase 8, que el ejecutable incluya `recordatorios.gs`) y el spec, con lo que haya cambiado.
- [ ] **Step 7: Commit** `Fase 7d: recorrido completo y documentación`. Después, revisión final de la rama y PR a `master`.
