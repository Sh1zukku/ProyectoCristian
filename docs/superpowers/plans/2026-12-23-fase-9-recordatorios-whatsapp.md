# Fase 9: Recordatorios por WhatsApp — Plan de implementación

> **Para quien ejecute el plan:** usar superpowers:subagent-driven-development (recomendado) o superpowers:executing-plans para implementarlo tarea por tarea. Cada paso tiene una casilla (`- [ ]`) para seguir el avance.

**Objetivo:** una pestaña «Recordatorios de hoy», abierta al iniciar cada sesión, con un link wa.me por cliente y una casilla «Enviado». Además:
- el consentimiento del cliente por canal;
- el rechazo de recordatorios sin consentimiento;
- la marca de número internacional en cada teléfono.

**Arquitectura:**
- El consentimiento y las marcas de número internacional son columnas nuevas de `cliente`, y «Enviado» va en una tabla nueva, `aviso_whatsapp`.
- La lista del día se calcula con la misma consulta base que los correos, extraída de `avisos_deseados`.
- La lógica va en `services/whatsapp.py`, sin Qt. La pestaña nueva, `ui/whatsapp.py`, sigue las convenciones de las otras.

**Tecnologías:** Python 3.12, SQLAlchemy 2.0, Alembic, pydantic v2, PySide6 y pytest con pytest-qt.

**Diseño:** [docs/superpowers/specs/2026-12-23-fase-9-recordatorios-whatsapp-design.md](../specs/2026-12-23-fase-9-recordatorios-whatsapp-design.md). Leerlo junto con este plan.

## Restricciones generales
- **Comportamiento:**
  - Los servicios hacen `flush()`, nunca `commit()`, y recargan el actor con `actor_vigente` antes de chequear permisos.
  - Los errores de negocio heredan de `DocVetError` y se escriben en castellano.
- **Datos:**
  - Las columnas nuevas de `cliente` son booleanas, no nulas y con `server_default false`: `recordatorios_por_correo`, `recordatorios_por_whatsapp`, `telefono_internacional` y `telefono_alternativo_internacional`.
  - «Quiere recordatorios» no se guarda: es `recordatorios_por_correo or recordatorios_por_whatsapp`.
- **Teléfonos:**
  - Uno argentino válido da `549` + 10 dígitos.
  - Uno internacional, entre 8 y 15 dígitos con el código de país.
  - Si hay duda, el resultado es `None`.
- **Textos fijos:**
  - Pestaña: «Recordatorios de hoy». Botones: «Hoy», «Mañana», «Enviar por WhatsApp» y «Abrir ficha». Casilla: «Enviado».
  - Celdas: «Teléfono no válido» y, sin ningún teléfono, «Sin teléfono».
  - Lista vacía: «No hay recordatorios para este día».
- **Texto del mensaje:**
  ```
  Hola {nombre}, te escribimos de {veterinaria}.
  Te recordamos que {hoy|mañana|el}, {dd/mm/aaaa}, le toca a:
  - {animal}: {motivo}
  ¡Te esperamos!
  ```
  Sin nombre de veterinaria, la primera línea es «Hola {nombre}.».
  Con la fecha de hoy dice «hoy, 23/12/2026». Con la de mañana, «mañana, 24/12/2026». Con cualquier otra, «el 26/12/2026».
- **Enlace:** `https://wa.me/{número}?text={urllib.parse.quote(texto, safe="")}`.
- **Calidad:** `uv run ruff check` y `uv run ruff format --check` sin errores al final de cada tarea.

## Ajustes al diseño, decididos al planificar
- **Registros sin próxima fecha:** el rechazo por falta de consentimiento solo aplica si el registro tiene próxima fecha. Los DTOs traen `enviar_recordatorio=True` por defecto y la casilla lo conserva aunque no haya fecha. Si el rechazo aplicara siempre, no se podría cargar una vacuna sin próxima dosis en un cliente sin consentimiento.
- **Pestaña al iniciar:** se abre en `VentanaPrincipal._crear_sesion` y no en `SesionUsuario.__init__`. Así los tests que construyen `SesionUsuario` directamente no cambian. El comportamiento para el usuario es el mismo.
- **Casilla «Enviado»:**
  - No emite `datos_modificados`, porque esa señal también dispara una comunicación con Google.
  - Recarga solo la pestaña.
  - Para ver las marcas hechas desde otra PC, la pestaña recarga cada minuto mientras está visible. Lo hace con el mismo temporizador que revisa el cambio de día.

## Puntos a revisar
Casos que el diseño implica y que ningún test cubriría si no se los nombra. Cada uno tiene su test en la tarea indicada.
1. **Vacuna sin próxima dosis** en un cliente sin consentimiento, con el `enviar_recordatorio=True` por defecto: se guarda sin error (tarea 4).
2. **Nombres con `&`, `?`, `#`, ñ o tildes** en el cliente o el animal: el enlace los codifica y no corta el texto (tarea 6).
3. **Animal fallecido o dado de baja con aviso para hoy**, junto a un hermano vivo: solo aparece el vivo, en la misma fila del cliente (tarea 6).
4. **Cambio de día mientras se mira «Mañana»:** la pestaña vuelve al nuevo «Hoy» (tarea 10).
5. **Cliente sin ningún teléfono cargado:** la fila muestra «Sin teléfono» y «Abrir ficha», nunca un enlace vacío (tareas 6 y 10).

---

### Tarea 1: Columnas del cliente, tabla `aviso_whatsapp` y migración

**Archivos:**
- Modificar: `src/docvet/models/cliente.py`.
- Crear: `src/docvet/models/whatsapp.py` (`AvisoWhatsapp`). Importarlo en `src/docvet/models/__init__.py` y en `migrations/env.py`, como los demás modelos.
- Crear: `migrations/versions/20261223_<id>_recordatorios_whatsapp.py`, con `down_revision = "94ff891aae2b"`.
- Tests: `tests/db/test_modelo_cliente_paciente.py`, `tests/db/test_modelo_whatsapp.py` (nuevo) y `tests/db/test_migraciones.py`.
- Modificar: `tests/services/conftest.py` y `tests/ui/conftest.py`. `DATOS_CLIENTE` pasa a tener `recordatorios_por_correo=True, recordatorios_por_whatsapp=True`, para que los tests actuales que cargan recordatorios sigan andando después de la tarea 4. Este cambio va recién en la tarea 2, cuando `DatosCliente` tenga los campos.

**Interfaces:**
- Produce:
  - `Cliente.recordatorios_por_correo: bool`, `Cliente.recordatorios_por_whatsapp: bool`, `Cliente.telefono_internacional: bool`, `Cliente.telefono_alternativo_internacional: bool` y la propiedad `Cliente.acepta_recordatorios -> bool`.
  - `AvisoWhatsapp`, con `id`, `cliente_id`, `fecha: date`, `enviado: bool`, `TimestampMixin` y `AuditoriaMixin`. Tabla `aviso_whatsapp`, con el único `uq_aviso_whatsapp_cliente_fecha` sobre `(cliente_id, fecha)` y la constante `UQ_AVISO_CLIENTE_FECHA`.

- [ ] **Paso 1: escribir los tests que fallan.**
  - `test_cliente_nuevo_no_acepta_recordatorios`: los cuatro booleanos son `False` y `acepta_recordatorios is False`. Con solo `recordatorios_por_whatsapp=True`, `acepta_recordatorios is True`.
  - `test_aviso_whatsapp_unico_por_cliente_y_fecha`: un segundo `AvisoWhatsapp` con el mismo cliente y la misma fecha da `IntegrityError` con `restriccion_violada(error) == UQ_AVISO_CLIENTE_FECHA`.
  - `test_migracion_marca_los_canales_de_clientes_con_recordatorios_vigentes`:
    - Con `base_aparte` y `url_aparte`, `command.upgrade(..., "94ff891aae2b")` y SQL directo, cargar cuatro clientes:
      - (a) con una vacuna con `enviar_recordatorio` y `fecha_proxima_dosis` mañana;
      - (b) con una consulta con `fecha_control` ayer;
      - (c) con una desparasitación anulada para mañana;
      - (d) sin registros.
    - Después de `upgrade head`, solo (a) tiene los dos canales en `true`. Los cuatro tienen las marcas de número internacional en `false`.
  - Los tests actuales `test_las_migraciones_dejan_el_esquema_igual_a_los_modelos` y `..._se_pueden_revertir_y_volver_a_aplicar` tienen que seguir pasando.
- [ ] **Paso 2:** `uv run pytest tests/db -k "acepta or aviso_whatsapp or marca_los_canales" -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar los modelos y la migración.**
  - La migración agrega las columnas y crea la tabla.
  - Después hace un `UPDATE cliente SET recordatorios_por_correo = true, recordatorios_por_whatsapp = true` para los `id` que salen de un `UNION` de las cuatro tablas:
    - `vacuna` con `fecha_proxima_dosis`;
    - `antirrabica` con `fecha_proximo_refuerzo`;
    - `desparasitacion` con `fecha_proximo_tratamiento`;
    - `consulta` con `fecha_control`.
  - Cada tabla se une con `paciente` y filtra `enviar_recordatorio AND NOT anulado AND <proxima> >= CURRENT_DATE`.
  - `downgrade` borra la tabla y las columnas.
- [ ] **Paso 4:** `uv run pytest tests/db -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: consentimiento del cliente y avisos de WhatsApp en la base».

### Tarea 2: Consentimiento y teléfonos en `DatosCliente`

**Archivos:**
- Modificar: `src/docvet/services/esquemas.py` (`DatosCliente`), `tests/services/conftest.py` y `tests/ui/conftest.py` (`DATOS_CLIENTE`).
- Tests: `tests/unit/test_esquemas_cliente.py` (nuevo) y `tests/services/test_clientes.py`.

**Interfaces:**
- Produce: `DatosCliente` con `recordatorios_por_correo: bool = False`, `recordatorios_por_whatsapp: bool = False`, `telefono_internacional: bool = False` y `telefono_alternativo_internacional: bool = False`. `_guardar` de `services/clientes.py` ya guarda todo lo que devuelve `model_dump()`, así que no cambia.

- [ ] **Paso 1: escribir los tests que fallan.**
  - `test_numero_internacional_sin_mas_se_rechaza`: `telefono="598 99 123 456", telefono_internacional=True` da `ValidationError`, y el mensaje contiene «Un número internacional se escribe con + y el código del país». Lo mismo con `telefono_alternativo`.
  - `test_mas_de_otro_pais_sin_marca_se_rechaza`: `telefono="+598 99 123 456"` da un error cuyo mensaje contiene «Si el número es de otro país, marcá "Número internacional"».
  - `test_mas_54_sin_marca_se_acepta`: `telefono="+54 9 351 123 4567"` es válido.
  - `test_marca_internacional_sin_telefono_se_acepta`: `telefono=None, telefono_internacional=True` es válido.
  - `test_editar_cliente_guarda_canales_y_marcas` (servicio): los cuatro valores se leen de la base después de `editar_cliente`.
- [ ] **Paso 2:** `uv run pytest tests/unit/test_esquemas_cliente.py tests/services/test_clientes.py -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar.**
  - Agregar los campos y un `model_validator(mode="after")` que revise los dos pares de teléfono y marca.
  - El `+` se mira sobre el texto ya recortado. «Otro país» es un texto que empieza con `+` y cuyos dígitos no empiezan con `54`.
  - Actualizar los dos `DATOS_CLIENTE` de los tests.
- [ ] **Paso 4:** `uv run pytest tests/unit tests/services/test_clientes.py -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: el cliente elige los canales y marca los teléfonos internacionales».

### Tarea 3: El correo respeta el consentimiento

**Archivos:**
- Modificar: `src/docvet/services/recordatorios.py`.
- Tests: `tests/services/test_recordatorios.py`.

**Interfaces:**
- Produce, en `services/recordatorios.py` (para la tarea 6):
  - `registros_con_aviso(session: Session, clase: TipoRegistro, *condiciones: ColumnElement[bool]) -> Iterable[tuple[Any, Paciente, Cliente]]`. Trae los registros con la casilla marcada, no anulados, con el animal activo y vivo y el cliente activo, más las condiciones extra. Ordena por id del registro.
  - `proxima_de(clase: TipoRegistro) -> InstrumentedAttribute[date]`.
  - `motivo_de(clase: TipoRegistro, registro: Any) -> str`.
  - `avisos_deseados` pasa a usar `registros_con_aviso` con `proxima >= hoy`, `Cliente.correo.is_not(None)` y `Cliente.recordatorios_por_correo`.

- [ ] **Paso 1: escribir los tests que fallan.**
  - `test_cliente_sin_correo_como_canal_no_tiene_avisos`: con un cliente con correo, `recordatorios_por_correo=False` y `recordatorios_por_whatsapp=True`, `avisos_deseados(...)` no incluye su vacuna.
  - `test_estado_sin_consentimiento`: con ningún canal, `textos_de_estado` da «El cliente no quiere recordatorios».
  - `test_estado_solo_whatsapp`: con solo WhatsApp, da «Sin correo».
  - Los tests actuales de `test_recordatorios.py` y `test_sincronizacion.py` siguen pasando.
- [ ] **Paso 2:** `uv run pytest tests/services/test_recordatorios.py -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar.**
  - Extraer la consulta.
  - En `_texto`, después del chequeo de `activos`:
    - sin ningún canal, «El cliente no quiere recordatorios»;
    - sin el canal de correo o sin correo cargado, «Sin correo».
  - Actualizar el docstring del módulo con la condición nueva.
- [ ] **Paso 4:** `uv run pytest tests/services -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: el correo solo sale si el cliente lo aceptó».

### Tarea 4: Sin consentimiento no se cargan recordatorios

**Archivos:**
- Modificar: `src/docvet/errores.py`, `src/docvet/services/registros_medicos.py`, `src/docvet/services/sanidad.py` (`_registrar` y `_editar`) y `src/docvet/services/clinica.py` (`registrar_consulta` y `editar_consulta`).
- Tests: `tests/services/test_sanidad_vacunas.py`, `tests/services/test_sanidad_antirrabica_desparasitacion.py` y `tests/services/test_clinica.py`.

**Interfaces:**
- Produce:
  - `class ClienteSinRecordatorios(DocVetError)`.
  - `exigir_consentimiento(paciente: Paciente, enviar_recordatorio: bool, proxima: date | None) -> None`, en `registros_medicos.py`.
    - Si `enviar_recordatorio and proxima is not None and not paciente.cliente.acepta_recordatorios`, lanza el error con el mensaje «El cliente no quiere recordatorios: activalos en su ficha o desmarcá la casilla.».
    - Sanidad toma la próxima fecha con un `_CAMPO_PROXIMA` por modelo, igual que `_CAMPO_FECHA`. Clínica usa `datos.fecha_control`.
    - El chequeo va después de `validar_fecha_en_vida` y antes de `_aplicar`.

- [ ] **Paso 1: escribir los tests que fallan.** Usar un cliente sin canales, creado con `DatosCliente(nombre=..., apellido=...)` sin los campos nuevos.
  - `test_registrar_vacuna_con_recordatorio_sin_consentimiento_falla`: con `fecha_proxima_dosis` y `enviar_recordatorio=True`, lanza `ClienteSinRecordatorios` y no queda ninguna vacuna.
  - `test_registrar_vacuna_sin_recordatorio_sin_consentimiento_funciona`: con `enviar_recordatorio=False`, funciona.
  - `test_vacuna_sin_proxima_dosis_no_exige_consentimiento` (punto a revisar 1): con `fecha_proxima_dosis=None` y el `enviar_recordatorio=True` por defecto, funciona.
  - `test_editar_vacuna_con_recordatorio_sin_consentimiento_falla`, y el equivalente parametrizado para antirrábica y desparasitación.
  - `test_registrar_y_editar_consulta_con_control_sin_consentimiento_falla`: con `fecha_control` y `enviar_recordatorio=True`.
- [ ] **Paso 2:** `uv run pytest tests/services -k consentimiento -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar** el error, el ayudante y las cuatro llamadas.
- [ ] **Paso 4:** `uv run pytest tests/services -v`. Resultado esperado: PASA, sin romper los tests actuales gracias al `DATOS_CLIENTE` de la tarea 2.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: no se cargan recordatorios sin consentimiento del cliente».

### Tarea 5: `numero_whatsapp`

**Archivos:**
- Crear: `src/docvet/services/whatsapp.py`.
- Tests: `tests/unit/test_numero_whatsapp.py`.

**Interfaces:**
- Produce: `numero_whatsapp(texto: str | None, internacional: bool) -> str | None`.

- [ ] **Paso 1: escribir el test que falla.** `test_numero_whatsapp`, parametrizado con `(texto, internacional, esperado)`:

  | Texto | Internacional | Resultado |
  |---|---|---|
  | `"011 15-1234-5678"` | no | `"5491112345678"` |
  | `"(011) 1234-5678"` | no | `"5491112345678"` |
  | `"+54 9 351 123 4567"` | no | `"5493511234567"` |
  | `"0351-4123456"` | no | `"5493514123456"` |
  | `"0054 9 351 4123456"` | no | `"5493514123456"` |
  | `"2954 15 123456"` | no | `"5492954123456"` |
  | `"15-1234-5678"` | no | `None` (sin característica) |
  | `"4123456"` | no | `None` |
  | `""` | no | `None` |
  | `None` | no | `None` |
  | `"+598 99 123 456"` | sí | `"59899123456"` |
  | `"+1 (555) 123-4567"` | sí | `"15551234567"` |
  | `"+12345"` | sí | `None` (menos de 8) |
  | `"598 99 123 456"` | sí | `None` (sin +) |

- [ ] **Paso 2:** `uv run pytest tests/unit/test_numero_whatsapp.py -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar.** El cuerpo no lo determinan la firma ni los tests, así que se fija acá:
  ```python
  digitos = re.sub(r"\D", "", texto or "")
  if internacional:
      return digitos if (texto or "").strip().startswith("+") and 8 <= len(digitos) <= 15 else None
  for prefijo in ("0054", "54"):
      if digitos.startswith(prefijo) and len(digitos) > 10:
          digitos = digitos.removeprefix(prefijo)
          break
  if len(digitos) == 11 and digitos.startswith("9"):
      digitos = digitos[1:]
  digitos = digitos.removeprefix("0")
  if len(digitos) == 12:
      # «15» después de una característica de 2, 3 o 4 dígitos, solo si la posición es única
      posiciones = [n for n in (2, 3, 4) if digitos[n : n + 2] == "15"]
      digitos = digitos[: posiciones[0]] + digitos[posiciones[0] + 2 :] if len(posiciones) == 1 else ""
  # Ninguna característica empieza con 15: es un celular sin característica.
  return "549" + digitos if len(digitos) == 10 and not digitos.startswith("15") else None
  ```
- [ ] **Paso 4:** `uv run pytest tests/unit/test_numero_whatsapp.py -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: teléfonos en formato de WhatsApp».

### Tarea 6: Avisos del día, texto y enlace

**Archivos:**
- Modificar: `src/docvet/services/whatsapp.py`.
- Tests: `tests/services/test_whatsapp.py` (nuevo).

**Interfaces:**
- Consume, de la tarea 3: `registros_con_aviso`, `proxima_de`, `motivo_de` y `TipoRegistro`.
- Produce:
  ```python
  @dataclass(frozen=True)
  class AvisoCliente:
      cliente_id: int
      cliente: str                         # «Pérez, María»
      telefono: str | None                 # el que se usó, tal como está cargado
      numero: str | None                   # formato wa.me, o None
      motivos: tuple[tuple[str, str], ...] # (animal, motivo), por animal y luego por tipo
      enviado: bool
      enlace: str | None                   # None si no hay número
  ```
  - `avisos_whatsapp(session: Session, actor: Usuario, fecha: date, hoy: date) -> list[AvisoCliente]`:
    - Exige lectura.
    - Une `registros_con_aviso(..., proxima == fecha, Cliente.recordatorios_por_whatsapp)` de los cuatro tipos y agrupa por cliente, ordenando por apellido y nombre.
    - Usa el teléfono principal si `numero_whatsapp` lo convierte; si no, el alternativo. Si ninguno se convierte, usa el primero que esté cargado, con `numero=None`.
    - Toma `enviado` de `AvisoWhatsapp` para `(cliente_id, fecha)`.
    - Para el texto toma `ConfigRecordatorios.nombre_veterinaria`, si existe la fila.
  - `texto_mensaje(nombre: str, veterinaria: str | None, fecha: date, hoy: date, motivos: Sequence[tuple[str, str]]) -> str`.
  - `enlace_whatsapp(numero: str, texto: str) -> str`.

- [ ] **Paso 1: escribir los tests que fallan.** Para cargar los registros se usan los servicios de sanidad y clínica.
  - `test_texto_mensaje_hoy`: compara con el texto completo del diseño (Ana, Veterinaria San Roque, Luna con vacunación y desparasitación interna, Tom con control veterinario, `hoy`).
  - `test_texto_mensaje_manana_y_otro_dia`: «mañana, 24/12/2026» y «el 26/12/2026».
  - `test_texto_mensaje_sin_veterinaria`: la primera línea es «Hola Ana.».
  - `test_enlace_codifica_caracteres_especiales` (punto a revisar 2): con el texto `"Hola Ñandú & Co? #1"`, `enlace_whatsapp("5493511234567", texto)` da `https://wa.me/5493511234567?text=Hola%20%C3%91and%C3%BA%20%26%20Co%3F%20%231`.
  - `test_agrupa_los_avisos_del_dia_por_cliente`:
    - el cliente tiene dos animales, con una vacuna y un control el mismo día, y una antirrábica al día siguiente;
    - con `fecha=hoy` sale una fila con dos motivos, y con `fecha=mañana`, una fila con uno.
  - `test_excluye` (punto a revisar 3), parametrizado:
    - registro anulado;
    - animal fallecido o dado de baja;
    - cliente dado de baja;
    - `recordatorios_por_whatsapp=False`;
    - `enviar_recordatorio=False`.

    Con el hermano vivo, la fila del cliente queda y lleva solo el motivo del vivo.
  - `test_telefono_alternativo_y_sin_telefono` (punto a revisar 5):
    - principal no válido y alternativo válido: usa el alternativo;
    - ninguno válido: `numero is None` y `enlace is None`;
    - sin teléfonos: `telefono is None`.
  - `test_usuario_inactivo_no_lee`: `PermisoDenegado`.
- [ ] **Paso 2:** `uv run pytest tests/services/test_whatsapp.py -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar** con las firmas de arriba.
- [ ] **Paso 4:** `uv run pytest tests/services/test_whatsapp.py -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: recordatorios del día para WhatsApp».

### Tarea 7: `marcar_enviado`

**Archivos:**
- Modificar: `src/docvet/services/whatsapp.py`.
- Tests: `tests/services/test_whatsapp.py`.

**Interfaces:**
- Produce: `marcar_enviado(session: Session, actor: Usuario, cliente_id: int, fecha: date, enviado: bool) -> None`.
  - Exige lectura.
  - Busca la fila `(cliente_id, fecha)` con `with_for_update`. Si no está, la crea con `created_by`; si está, cambia `enviado` y `updated_by`.
  - Si dos PCs la crean a la vez, el único se resuelve con un savepoint y `restriccion_violada`: vuelve a leer y actualiza.

- [ ] **Paso 1: escribir los tests que fallan.**
  - `test_solo_lectura_puede_marcar`: un empleado sin permisos marca, y `avisos_whatsapp(...)[0].enviado is True`.
  - `test_desmarcar_conserva_la_fila`: después de marcar y desmarcar queda una sola fila, con `enviado is False` y `updated_by` igual al último actor.
  - `test_cliente_inexistente`: `NoEncontrado`.
  - `test_la_marca_es_por_dia`: marcar hoy no marca mañana.
- [ ] **Paso 2:** `uv run pytest tests/services/test_whatsapp.py -k marca -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar.**
- [ ] **Paso 4:** `uv run pytest tests/services/test_whatsapp.py -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: marcar recordatorios de WhatsApp como enviados».

### Tarea 8: Diálogo y ficha del cliente

**Archivos:**
- Modificar: `src/docvet/ui/cliente_dialogo.py` y `src/docvet/ui/ficha_cliente.py`.
- Tests: `tests/ui/test_cliente_dialogo.py` y `tests/ui/test_ficha_cliente.py`.

**Interfaces:**
- Produce, en `ClienteDialogo`:
  - las casillas `casilla_recordatorios` («Quiere recordatorios»), `casilla_correo` («Por correo») y `casilla_whatsapp` («Por WhatsApp»);
  - `internacional: dict[str, QCheckBox]`, con las claves `"telefono"` y `"telefono_alternativo"` y el texto «Número internacional»;
  - `ETIQUETAS_CLIENTE` no cambia.
- Produce, en `FichaCliente`: la etiqueta `valor_recordatorios`, que muestra uno de estos textos:
  - «Por correo y WhatsApp»;
  - «Solo por correo»;
  - «Solo por WhatsApp»;
  - «No».

- [ ] **Paso 1: escribir los tests que fallan.**
  - `test_alta_viene_sin_recordatorios`: las tres casillas desmarcadas y los canales deshabilitados.
  - `test_marcar_recordatorios_marca_los_dos_canales`: al marcar la principal, los dos canales quedan habilitados y marcados.
  - `test_desmarcar_los_dos_canales_desmarca_la_principal`: al desmarcar los dos canales se desmarca la principal, y los canales vuelven a quedar deshabilitados.
  - `test_guarda_canales_e_internacional`: con «Solo WhatsApp» y `telefono="+598 99 123 456"` marcado como internacional, se guarda y la base tiene esos valores.
  - `test_internacional_sin_mas_muestra_error`: el mensaje del diálogo contiene «Un número internacional se escribe con +».
  - `test_editar_carga_los_valores`: el diálogo abre con lo guardado.
  - `test_ficha_muestra_recordatorios`: parametrizado con los cuatro textos.
- [ ] **Paso 2:** `uv run pytest tests/ui/test_cliente_dialogo.py tests/ui/test_ficha_cliente.py -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar.**
  - La casilla principal se marca o desmarca con `toggled`.
  - Los cuatro booleanos se suman a `valores` antes de `construir`.
- [ ] **Paso 4:** `uv run pytest tests/ui/test_cliente_dialogo.py tests/ui/test_ficha_cliente.py -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: consentimiento y teléfonos internacionales en la ficha del cliente».

### Tarea 9: Casilla del registro según el consentimiento

**Archivos:**
- Modificar: `src/docvet/ui/widgets/recordatorio.py`, `src/docvet/ui/sanidad_dialogo.py` y `src/docvet/ui/consulta_pestana.py`.
- Tests: `tests/ui/test_casilla_recordatorio.py`, `tests/ui/test_sanidad_dialogo.py` y `tests/ui/test_consulta_pestana.py`.

**Interfaces:**
- Produce: `CasillaRecordatorio.mostrar(correo: str | None, activos: bool, *, por_correo: bool, por_whatsapp: bool) -> None`.
  - El texto de la casilla pasa a «Enviar recordatorio ese día».
  - **Sin ningún canal:**
    - `fijar(False)`, y la casilla queda deshabilitada aunque haya fecha;
    - la ayuda dice `SIN_CONSENTIMIENTO` = «El cliente no quiere recordatorios. Se activan desde la ficha del cliente.», con o sin fecha.
  - **Con canales:** la ayuda se arma con estas partes, unidas por « y »:
    - «por correo a {correo}», si `por_correo and activos and correo`;
    - «por WhatsApp», si `por_whatsapp`.

    Si hay alguna parte, el texto es «Se enviará » + partes. Si `por_correo` y no hay configuración o no hay correo, se agrega en otra línea `SIN_CONFIGURAR` o `SIN_CORREO`.
  - Los dos `_Leido` agregan `por_correo` y `por_whatsapp` desde `paciente.cliente`.

- [ ] **Paso 1: escribir los tests que fallan.** Reemplazar el test actual del texto de la casilla y `test_ayuda` por una versión parametrizada:

  | Correo | Configurados | Por correo | Por WhatsApp | Ayuda con fecha |
  |---|---|---|---|---|
  | `"maria@ejemplo.com"` | sí | sí | sí | «Se enviará por correo a maria@ejemplo.com y por WhatsApp» |
  | `"maria@ejemplo.com"` | sí | sí | no | «Se enviará por correo a maria@ejemplo.com» |
  | `None` | sí | sí | sí | «Se enviará por WhatsApp» + `"\n"` + `SIN_CORREO` |
  | `"maria@ejemplo.com"` | no | sí | no | `SIN_CONFIGURAR` |
  | cualquiera | — | no | no | `SIN_CONSENTIMIENTO`, con la casilla deshabilitada y `valor() is False` |

  - `test_dialogo_sanidad_cliente_sin_consentimiento`: con un cliente sin canales, la casilla está deshabilitada y desmarcada, y guardar una vacuna con próxima dosis funciona y guarda `enviar_recordatorio=False`.
  - El mismo test para la consulta, con fecha de control.
- [ ] **Paso 2:** `uv run pytest tests/ui/test_casilla_recordatorio.py tests/ui/test_sanidad_dialogo.py tests/ui/test_consulta_pestana.py -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar.** `seguir` habilita la casilla solo si hay fecha y el cliente acepta. Guardar la aceptación en el widget.
- [ ] **Paso 4:** `uv run pytest tests/ui -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: la casilla del recordatorio respeta el consentimiento».

### Tarea 10: Pestaña «Recordatorios de hoy»

**Archivos:**
- Crear: `src/docvet/ui/whatsapp.py`.
- Modificar: `src/docvet/ui/archivos.py` (`Archivos.abrir_enlace` y `ArchivosQt.abrir_enlace`) y `tests/ui/soporte.py` (`ArchivosFalsos.abrir_enlace`, que guarda en `self.enlaces: list[str]`).
- Tests: `tests/ui/test_recordatorios_del_dia.py` (nuevo).

**Interfaces:**
- Consume: `avisos_whatsapp`, `marcar_enviado` y `AvisoCliente` (tareas 6 y 7), y `sesion.intentar`, `sesion.abrir_cliente`, `crear_tabla` y `llenar_tabla`.
- Produce:
  - `Archivos.abrir_enlace(url: str) -> bool`. `ArchivosQt` usa `QDesktopServices.openUrl(QUrl(url))`.
  - `class RecordatoriosDelDiaPestana(QWidget)`, construida con `__init__(sesion: SesionUsuario, hoy: Callable[[], date] = date.today)`, con:
    - los widgets `titulo_fecha`, `boton_hoy`, `boton_manana`, `tabla`, `estado` y `vacio` («No hay recordatorios para este día»);
    - la propiedad `dia: date`;
    - los métodos `ver_hoy()`, `ver_manana()`, `recargar()` y `revisar_dia()`, este último llamado por un `QTimer` de 60 000 ms;
    - los accesos por fila `boton_enviar(fila) -> QPushButton | None`, `boton_ficha(fila) -> QPushButton | None` y `casilla_enviado(fila) -> QCheckBox`.
  - **Título:**
    - con el día de hoy: «Hoy, martes 23/12/2026»;
    - con el de mañana: «Mañana, miércoles 24/12/2026».

    Los nombres de los días salen de una tupla propia en castellano, sin `locale`.
  - **Columnas:** Cliente, Teléfono, Motivos («Luna: vacunación», uno por línea), WhatsApp y Enviado.

- [ ] **Paso 1: escribir los tests que fallan.** Usar `hoy` inyectado con una lista mutable.
  - `test_muestra_el_dia_y_cambia_a_manana`: el título y las filas de hoy; con `ver_manana()`, las de mañana.
  - `test_cambio_de_dia_vuelve_a_hoy` (punto a revisar 4): con la vista en «Mañana», se avanza `hoy` un día y se llama a `revisar_dia()`. Resulta `dia == nuevo hoy` y el título dice «Hoy, …».
  - `test_enviar_abre_el_enlace`: un clic en `boton_enviar(0)` deja `archivos.enlaces == [aviso.enlace]`.
  - `test_casilla_enviado_persiste`: un clic en `casilla_enviado(0)`, después `recargar()`, y sigue marcada.
  - `test_telefono_no_valido_ofrece_abrir_ficha` (punto a revisar 5):
    - la celda dice «Teléfono no válido», o «Sin teléfono» si no hay ninguno;
    - `boton_enviar(0) is None`;
    - un clic en `boton_ficha(0)` abre la ficha del cliente en la sesión.
  - `test_doble_clic_abre_la_ficha`.
  - `test_sin_avisos_muestra_vacio`.
  - `test_recarga_con_error_va_a_estado`: con `base_caida` de `tests/ui/soporte.py`, el error queda en `estado` y no aparece ningún modal (`avisos` vacío).
- [ ] **Paso 2:** `uv run pytest tests/ui/test_recordatorios_del_dia.py -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar.**
  - **Lectura:** por `sesion.intentar`, con `mostrar=self.estado.setText`.
  - **Recargas:**
    - con `actor_actualizado`, con `datos_modificados` y en `showEvent`;
    - en `revisar_dia`, solo si `isVisible()`; si cambió el día, primero vuelve a hoy.
  - **Casilla «Enviado»:** llama a `marcar_enviado` y después a `recargar()`, sin emitir `datos_modificados`.
- [ ] **Paso 4:** `uv run pytest tests/ui/test_recordatorios_del_dia.py -v`. Resultado esperado: PASA.
- [ ] **Paso 5: commit.** Mensaje: «Fase 9: pestaña de recordatorios del día con links de WhatsApp».

### Tarea 11: Pestaña abierta al iniciar, menú y cierre de la fase

**Archivos:**
- Modificar: `src/docvet/ui/sesion_usuario.py` (`abrir_recordatorios_del_dia`) y `src/docvet/ui/ventana_principal.py` (`_crear_sesion` y `_crear_menu`).
- Modificar: `docs/PLAN.md` (fase 9 completada), `CLAUDE.md` (estado) y `docs/whatsapp-recordatorios.md` (implementado con links wa.me).
- Tests: `tests/ui/test_ventana_principal.py`, `tests/ui/test_recorrido.py`, y los tests de la ventana que cuentan pestañas.

**Interfaces:**
- Produce:
  - `SesionUsuario.abrir_recordatorios_del_dia() -> RecordatoriosDelDiaPestana`, con `abrir_pestana("recordatorios_dia", "Recordatorios de hoy", ...)`.
  - `VentanaPrincipal.accion_recordatorios_dia`, con el texto «Recordatorios de hoy», va en la barra de menú antes de «Recordatorios y copia».

- [ ] **Paso 1: escribir los tests que fallan.**
  - `test_la_sesion_abre_con_recordatorios_de_hoy`: después de `ventana.abrir(usuario)`, la pestaña actual de la sesión es una `RecordatoriosDelDiaPestana` con el título «Recordatorios de hoy».
  - `test_el_menu_reabre_la_pestana`: se cierra la pestaña, `accion_recordatorios_dia.trigger()`, y vuelve a estar abierta. Si ya estaba abierta, no se duplica.
  - En `test_recorrido.py`, agregar al final del recorrido:
    - el cliente tiene WhatsApp y un control para hoy;
    - la pestaña lo muestra;
    - se marca «Enviado».
- [ ] **Paso 2:** `uv run pytest tests/ui/test_ventana_principal.py -v`. Resultado esperado: FALLA.
- [ ] **Paso 3: implementar.** `_crear_sesion` llama a `sesion.abrir_recordatorios_del_dia()` después de `addTab`. Ajustar los tests de `test_ventana_principal.py` y `test_sesion_usuario.py` que cuentan pestañas, sumando la nueva.
- [ ] **Paso 4: verificación completa.**
  - `uv run pytest`: todo PASA.
  - `uv run ruff check` y `uv run ruff format --check`: sin errores.
  - `uv run alembic downgrade -1` y después `uv run alembic upgrade head` sobre la base de desarrollo: sin errores.
- [ ] **Paso 5: documentación.**
  - Marcar la fase 9 como completada en `docs/PLAN.md`, con estas piezas reutilizables:
    - `registros_con_aviso`;
    - `services/whatsapp.py`;
    - `abrir_enlace`;
    - el ajuste de las pruebas: `DATOS_CLIENTE` con consentimiento.
  - Actualizar el estado en `CLAUDE.md`.
  - En `docs/whatsapp-recordatorios.md`, anotar que se implementaron los links wa.me.
- [ ] **Paso 6: commit.** Mensaje: «Fase 9: recordatorios de hoy al iniciar la sesión y cierre de la fase».
- [ ] **Paso 7: prueba manual.** Hacer la prueba manual del diseño (sección Verificación, pasos 1 a 7) con `uv run python -m docvet`.
- [ ] **Paso 8: revisión final y PR.** Revisar toda la rama, subirla y abrir el PR a `master`. El PR lo une el usuario.
