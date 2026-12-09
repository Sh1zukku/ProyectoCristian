# Fase 3 — Clientes y pacientes (diseño corto)

## Intención
Cargar los clientes de la veterinaria y sus animales, encontrarlos rápido desde el buscador
de la ventana principal y mostrar la edad de cada animal. Es la base sobre la que se
cuelgan la sanidad, la historia clínica y los estudios (fases 4 a 6).

## Objetivos / no objetivos
- **Objetivos:** modelos `cliente` y `paciente`, servicios de alta, edición, baja y
  reactivación con permisos, búsqueda y cálculo de edad. Todo con tests (TDD).
- **No objetivos:** interfaz (fase 7), lista o sugerencias de especies (más adelante, a
  partir de los datos cargados), traspaso de un animal a otro cliente.
- **Anti-objetivo:** que un error de carga obligue a borrar datos. Nada se borra físicamente.

## Decisiones del usuario (2026-12-09)
- La especie y la raza son **texto libre**, no un catálogo.
- Los clientes tienen **baja lógica** (`activo`, `motivo_baja` opcional) y se pueden reactivar.
- La búsqueda **no distingue mayúsculas ni acentos**. En los teléfonos se comparan solo los dígitos.
- El DNI/CUIT es opcional, pero **no puede repetirse** si se carga.
- Un animal **fallecido** sigue en la ficha, marcado.
- Se guarda la **fecha de fallecimiento**, y la edad de un fallecido se calcula hasta esa fecha
  (pedido durante la implementación). `marcar_fallecido` usa la fecha de hoy si no se indica otra.
  Un CHECK mantiene `fallecido` y `fecha_fallecimiento` sincronizados.

## Enfoques considerados (búsqueda sin acentos)
- **A. Normalizar en la consulta (elegido):** `unaccent(lower(campo)) LIKE unaccent(lower(:texto))`.
  Es simple, no agrega columnas y alcanza para una veterinaria (miles de registros).
- **B. Columnas normalizadas con índice `pg_trgm`:** escala a cientos de miles de registros,
  pero agrega columnas que hay que mantener sincronizadas. Se descartó por ser complejidad
  sin beneficio hoy. Se puede migrar a B sin cambiar la firma del servicio.

## Diseño
**Modelos** (`models/cliente.py`, `models/paciente.py`; ambos con `TimestampMixin` y `AuditoriaMixin`):
- `cliente`:
  - Datos personales: nombre, apellido, `dni_cuit` (único, nullable), observaciones.
  - Domicilio: calle, numero, localidad, provincia, cp.
  - Contacto: telefono, telefono_alternativo, correo.
  - Baja: activo, motivo_baja.
- `paciente`:
  - Datos: cliente_id (FK), nombre, especie (texto), raza, color, sexo (`macho` / `hembra` / `desconocido`, texto con CHECK), castrado (bool nullable).
  - Edad: fecha_nacimiento, edad_declarada_anios, edad_declarada_meses, edad_declarada_fecha.
  - Estado: activo, motivo_baja, fallecido.
  - CHECK: no puede haber fecha de nacimiento y edad declarada a la vez.
- **Migración:** `CREATE EXTENSION IF NOT EXISTS unaccent` y las dos tablas.

**Servicios** (`services/clientes.py`, `services/pacientes.py`). Siguen las convenciones de la fase 2: `session` + `actor`, `actor_vigente`, `flush()` sin `commit()` y DTOs en `esquemas.py`.
- **Lectura:** cualquier usuario activo.
- **Clientes:** `crear_cliente`, `editar_cliente`, `dar_de_baja_cliente(motivo=None)` y `reactivar_cliente` requieren `clientes.editar`.
- **Pacientes:** `crear_paciente`, `editar_paciente`, `dar_de_baja_paciente(motivo=None)`, `reactivar_paciente` y `marcar_fallecido` requieren `pacientes.editar`.
- `buscar_clientes(texto, incluir_inactivos=False)` divide el texto en palabras: cada una tiene que coincidir en alguno de estos datos (así "maria perez" encuentra a María Pérez). Busca coincidencias parciales en:
  - apellido, nombre y nombre de algún animal del cliente;
  - teléfono, teléfono alternativo y DNI/CUIT, comparando solo dígitos y solo si el texto tiene al menos 3 (búsqueda por DNI/CUIT pedida por el usuario el 2026-12-09).

  Ordena por apellido y nombre, con un máximo de 50 resultados.
- `listar_pacientes(cliente_id)`, `obtener_cliente` y `obtener_paciente`.
- `calcular_edad(paciente, hoy) -> Edad(anios, meses) | None` es una función pura:
  - Con fecha de nacimiento, calcula desde ahí.
  - Con edad declarada, estima la fecha de nacimiento (`edad_declarada_fecha` menos la edad declarada) y calcula desde esa fecha.
  - Sin ninguno de los dos datos, devuelve `None`.
- **Errores nuevos:** `ClienteDuplicado`, para un DNI/CUIT repetido. Se detecta con un savepoint y `restriccion_violada`.

## Decisiones mías (corregibles)
- **DNI/CUIT:** se guarda solo con dígitos, así "20-12345678-9" y "20123456789" se reconocen como el mismo.
- **Correo:** se valida con un patrón simple, para no sumar la dependencia `email-validator`.
- **Dar de baja un cliente** no da de baja sus animales. Pero no se pueden agregar animales a un cliente dado de baja (`OperacionNoPermitida`).
- **Bajas y reactivaciones** usan los permisos `clientes.editar` / `pacientes.editar`. `registros.anular` queda para los registros médicos.
- **Validaciones:**
  - La fecha de nacimiento no puede ser futura.
  - Los meses declarados van de 0 a 11.
  - La edad declarada exige años y fecha de carga.
- **Búsqueda vacía:** devuelve los primeros 50 clientes activos, ordenados.

## Para quien implemente
Los nombres internos, la forma de los DTOs y cómo dividir los tests.
