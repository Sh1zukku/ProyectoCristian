# Fase 7d — Recordatorios por correo (diseño)

## Intención
Cuando se carga la fecha de una próxima visita, el dueño del animal recibe un correo ese
mismo día para que no se olvide. Cubre las cuatro fechas que ya existen en la ficha:

| Registro | Fecha | Cómo se nombra en el correo |
|---|---|---|
| Vacuna | Próxima dosis | vacunación |
| Antirrábica | Próximo refuerzo | refuerzo de la vacuna antirrábica |
| Desparasitación interna | Próximo tratamiento | desparasitación interna |
| Desparasitación externa | Próximo tratamiento | tratamiento contra pulgas y garrapatas |
| Consulta | Fecha de control | control veterinario |

La PC de la veterinaria no está siempre encendida. Por eso el envío lo hace un script
instalado en la cuenta de Gmail de la veterinaria, que corre en los servidores de Google.

## Objetivos, no objetivos y anti-objetivos
- **Objetivos:**
  - Programar, mover y cancelar cada recordatorio según lo que se carga en DocVet.
  - Enviar el día indicado aunque la PC esté apagada.
  - Mostrar en la ficha en qué estado está cada recordatorio.
  - Una pantalla para que el propietario configure la cuenta, con guía paso a paso.
- **No objetivos:**
  - Recordatorios sin un registro médico detrás, o avisos varios días antes.
  - WhatsApp o SMS.
  - Editar la redacción del correo desde la app.
  - Leer en DocVet las respuestas de los clientes o los correos rebotados.
- **Anti-objetivos:**
  - Que no haya internet y eso impida o demore guardar un registro médico.
  - Que un cliente reciba dos veces el mismo aviso.
  - Que llegue un aviso de un animal fallecido o de una dosis que ya se aplicó.
  - Que un recordatorio falle sin que nadie se entere.
  - Que salgan de la PC diagnósticos u otros datos clínicos.

## Decisiones del usuario (2026-12-16)
- El recordatorio es opcional y viene **marcado por defecto**.
- Sale **el día de la visita, entre las 7 y las 8**.
- Al cargar un registro nuevo, DocVet **pregunta** si se cancelan los avisos anteriores del mismo
  tipo, en los cuatro tipos de registro. Si hay una fecha nueva, genera su aviso.
- Se usa un **Gmail común creado para esto**. No hay dominio propio, así que no es un
  «no-reply» ni se pide que no respondan: las respuestas llegan a ese Gmail.
- El recordatorio se programa al cargar la fecha, y después se puede modificar o cancelar.
- El envío lo hace un **script en la cuenta de Gmail** (enfoque A).

## Enfoques considerados
- **A) Script de Google Apps Script en la cuenta de Gmail (elegido).** Es gratis, envía con
  la PC apagada y permite cambiar de cuenta. A cambio hay que instalarlo una vez y los datos
  del aviso quedan en la cuenta de Google de la veterinaria hasta el envío.
- **B) DocVet envía por Gmail al abrirse.** Se instala más fácil, pero si ese día no se abre
  la app el aviso no sale. Se descartó porque la PC no siempre está encendida.
- **C) La función «Programar envío» de Gmail.** No se encontró forma de usarla desde otro
  programa: la API de Gmail no la documenta. Se descartó.

## Cómo funciona
```
Se guarda un registro ─► PostgreSQL (siempre, con o sin internet)
                              │
             DocVet compara, en segundo plano:
        lo que debería estar programado / lo que Google ya tiene
                              │ solo las diferencias
                              ▼
        Script en Gmail ─► hoja de cálculo «Recordatorios DocVet»
                              │ una vez por hora
                              ▼
                   envía los avisos de ese día
```

### Qué debería estar programado
Un registro tiene recordatorio si se cumple todo esto:
- la casilla está marcada y hay próxima fecha, de hoy en adelante;
- el registro no está anulado;
- el animal está activo y no falleció;
- el cliente está activo y tiene correo.

DocVet calcula esa lista con una consulta y la compara con lo último que confirmó Google. Los
servicios de clientes y pacientes no cambian: corregir un correo, renombrar un animal, darlo
de baja, reactivarlo o marcar su fallecimiento se reflejan solos en la siguiente comparación.

### Cuando la dosis se aplica antes de la fecha
Si el animal tiene un aviso para enero y la dosis se aplica en diciembre, el de enero sobra.
DocVet no lo cancela solo: **pregunta siempre** (decisión del usuario).

- Después de guardar un registro **nuevo**, si el animal tiene otros avisos vigentes del mismo
  tipo, DocVet los muestra y pregunta cuáles cancelar. Ninguno viene elegido.
- «Mismo tipo» es: vacuna con vacuna, antirrábica con antirrábica, desparasitación interna con
  interna, externa con externa, y consulta con consulta.
- Pregunta aunque el registro nuevo no tenga próxima fecha, y aunque los recordatorios no estén
  configurados: al activarlos saldrían todos.
- Si el registro nuevo tiene próxima fecha y la casilla marcada, genera su propio aviso para esa
  fecha, se cancelen o no los anteriores.
- Cancelar equivale a desmarcar la casilla del registro anterior. Se puede volver a marcar
  editándolo. Anular el registro nuevo no recupera los avisos cancelados.

### Cuándo se comunica con Google
- Al abrir la app, después de cada guardado y cada 15 minutos con la app abierta.
- En un hilo aparte: la pantalla nunca espera a internet.
- Con un bloqueo en PostgreSQL (*advisory lock*), para que dos PCs no lo hagan a la vez.
- Al salir con cambios pendientes, espera hasta 5 segundos. Lo que no llegó a salir queda
  pendiente hasta la próxima vez que se abra DocVet.

**Límite conocido:** si un recordatorio se cancela sin internet y DocVet no vuelve a
conectarse antes de la fecha, el correo sale igual.

## Datos
- **`enviar_recordatorio`** (bool) en `vacuna`, `antirrabica`, `desparasitacion` y `consulta`.
  Los DTOs lo toman como `True` por defecto. Los registros que ya existan al migrar quedan en
  `False`, para no escribirles a clientes por cargas anteriores a esta función.
- **`recordatorio`**: lo último que se sabe de cada aviso.
  - `clave` (UUID): lo identifica en Google.
  - Cuatro FK opcionales, una por tipo de registro, con un CHECK de que haya exactamente una.
    Cada una es única: un registro tiene un solo recordatorio.
  - `fecha`, `huella` (hash del contenido confirmado), `estado` (`pendiente`, `programado`,
    `enviado`, `cancelado` o `fallido`), `detalle` del error y `enviado_at`.
  - La fila se crea como `pendiente` antes de hablar con Google. Así, si la respuesta se pierde,
    el reintento usa la misma clave y no duplica el aviso.
- **`config_recordatorios`**, de una sola fila: activo, dirección del script, clave secreta,
  nombre de la veterinaria, teléfono, hora de envío, última comunicación y último error. Va en
  la base y no en `config.toml` para configurarla una sola vez para todas las PCs.

Un aviso ya enviado no se repite para la misma fecha, aunque cambien otros datos. Si cambia la
fecha, se programa de nuevo.

## El script de Google
- Va en el paquete de DocVet. El propietario lo copia con un botón, ya con la clave secreta
  incluida, y lo pega en una hoja de cálculo nueva de la cuenta de Gmail.
- **Recibe de DocVet**, por HTTPS y con la clave en el cuerpo: guardar o reemplazar avisos,
  cancelarlos, consultar estados, vaciar todo y enviar un correo de prueba. Repetir un pedido
  da el mismo resultado, así que DocVet puede reintentar sin riesgo.
- **Guarda en la hoja** la clave del aviso, la fecha, el correo, el nombre del cliente, el
  nombre del animal y el motivo. Nada más. Los valores se escriben siempre como texto, para
  que un nombre que empiece con «=» no se interprete como fórmula.
- **Cada hora**, desde la hora elegida (7 por defecto, así salen entre las 7 y las 8) y hasta las 20, envía los avisos de ese
  día. Si algo falla de forma pasajera o se agota el cupo, reintenta a la hora siguiente. A las
  20, lo que no salió queda como fallido: no se envía al otro día, porque diría «hoy».
- **Junta en un solo correo** los avisos del mismo día para la misma dirección.
- **Marca el aviso antes de enviarlo.** Si se corta justo en el medio, queda como fallido y no
  se reenvía: se prefiere un aviso menos antes que uno repetido.
- Usa un bloqueo para que un envío y un cambio desde DocVet no se crucen.
- Al vaciar, conserva sin datos personales lo que ya salió. Así, desactivar y volver a
  activar el mismo día no repite un aviso.
- Al enviar, borra los datos personales de la fila. La clave y el resultado se conservan 60
  días para que DocVet los lea. Al cancelar, borra la fila.
- Las fechas van como texto (`2027-03-12`) y se comparan en la hora de Argentina.
- Informa su versión. Si DocVet trae una más nueva, la pantalla de configuración lo avisa.

El tope de una cuenta gratuita es de 100 destinatarios por día.

### El correo
Texto simple, sin datos clínicos:

```
De:     Veterinaria San Roque
Asunto: Recordatorio: hoy Luna tiene cuidados pendientes

Hola María:

Le recordamos que hoy, 12/03/2027, corresponde:

  • Luna: vacunación
  • Luna: tratamiento contra pulgas y garrapatas

Ante cualquier duda puede responder este correo o llamar al 351 555-1234.

Veterinaria San Roque
```
Con varios animales, el asunto es «Recordatorio: hoy sus mascotas tienen cuidados
pendientes». No se habla de «turno», porque DocVet no maneja horarios.

## Pantallas
**Al cargar un registro sanitario**, y lo mismo junto a la fecha de control de la consulta:
```
Próxima dosis:  [✓] [12/03/2027 ▾]
                [✓] Enviar recordatorio por correo ese día
                    Se enviará a maria@ejemplo.com
```
- Sin próxima fecha, la casilla está deshabilitada.
- Sin correo cargado, dice «El cliente no tiene correo: no se enviará hasta que lo cargues».
  La casilla queda marcada y, cuando se carga el correo, el aviso se programa solo.

**En la ficha**, una columna «Recordatorio» en las tablas de Sanidad y una fila en el detalle de
la consulta. Textos posibles: «Programado», «Pendiente», «Enviado», «No se envió: motivo», «Sin
correo», «Sin configurar», «No» o vacío si no hay fecha. «Enviado» significa que Gmail aceptó el
correo, no que el cliente lo haya leído: un rebote llega a la casilla de Gmail.

**Menú «Recordatorios»**, solo para el propietario:
- los datos de `config_recordatorios` y la guía de instalación;
- los botones «Copiar script», «Probar conexión» y «Enviarme un correo de prueba»;
- la fecha de la última comunicación, la cantidad de avisos pendientes y el último error.

**Aviso general:** si hay cambios sin comunicar hace más de una hora, la ventana principal lo
muestra en una línea discreta, para cualquier usuario. Si los recordatorios no están
configurados, no molesta: solo el formulario lo aclara junto a la casilla.

## Cambiar de cuenta de Gmail
Se instala el script en la cuenta nueva y se reemplaza la dirección en la pantalla. DocVet
primero se comunica con la cuenta anterior, para enterarse de lo que ya salió, después la vacía y
programa todo en la nueva. Si la
anterior no responde, no cambia en silencio: explica que podrían salir avisos repetidos y cómo
desactivar el script a mano, y pide confirmación. Desactivar los recordatorios hace lo mismo:
vacía los avisos de la cuenta, porque si no seguirían saliendo.

## Seguridad y permisos
- La casilla se edita con el mismo permiso que su registro. La configuración, solo el
  propietario. El estado lo ve cualquier usuario activo.
- La dirección del script es accesible desde internet, pero rechaza todo pedido sin la clave
  secreta, que DocVet genera al azar y se puede regenerar. Nunca va en la dirección ni en el log.
- DocVet solo acepta direcciones `https://script.google.com/…` y solo sigue redirecciones a
  dominios de Google.
- El script pide permiso para esa hoja, para enviar correo y para crear su tarea horaria. No pide
  leer la casilla.
- El log no lleva nombres ni correos de clientes.

## Tests
- **Servicios y modelos,** con PostgreSQL real: cada regla de «qué debería estar programado»,
  la cancelación de avisos anteriores, las restricciones, los permisos y la migración.
- **Comparación:** altas, cambios, cancelaciones, reintentos, respuesta perdida, dos PCs a la vez
  y cambio de cuenta. Se usa un Google falso en memoria.
- **Cliente HTTP:** contra un servidor local, con redirección, clave rechazada, respuesta que no
  es JSON y demora excesiva.
- **Script:** su lógica se prueba fuera de Google con servicios simulados.
- **Interfaz:** pytest-qt, con el Google falso. Ningún test envía correos ni usa internet.
- **Prueba real:** necesita la cuenta de Gmail de la veterinaria. La hace el usuario con la guía:
  instalar, enviar un correo de prueba, y programar, mover y cancelar un aviso.

## Riesgo a despejar primero
**Despejado el 2026-12-16** con un script mínimo en la cuenta real: un POST sin sesión iniciada
responde 200 con JSON, después de una redirección a `script.googleusercontent.com`.

Que un programa externo pueda llamar al script sin iniciar sesión en Google («Cualquier
usuario») está confirmado por la comunidad, no por la documentación oficial leída. Lo primero de
la implementación es un script mínimo en una cuenta real para comprobarlo, junto con la
redirección de la respuesta. Si no funcionara, se revisa este diseño antes de seguir.

## Queda a criterio de quien lo construya
- Nombres internos, división en módulos y formato de los mensajes con el script.
- Cantidad de avisos por pedido y forma de probar el script.
- Biblioteca HTTP: se prefiere la estándar de Python, para no sumar dependencias.
