# WhatsApp con la API de Meta: cuenta, pagos e integración

Pasos para que DocVet mande los recordatorios por WhatsApp con la API de Meta directa (Cloud API). La comparación con otras opciones está en [whatsapp-recordatorios.md](whatsapp-recordatorios.md). **No hay nada implementado ni decidido.**

Consultado el **2026-12-21**. Meta cambia seguido las pantallas y los nombres: algunos botones pueden no llamarse igual.

## Resumen
- **Costo:** $37,68 (o US$ 0,026) por recordatorio entregado, sin abono y antes de impuestos.
- **Pago:** con tarjeta de crédito Visa o Mastercard, cargada en Meta. Argentina está entre los países admitidos.
- **Lo que hay que decidir antes de empezar:** el número de teléfono y la moneda de la cuenta. Los dos son difíciles de cambiar después.
- **Lo que puede demorar:** la verificación del negocio, hasta 14 días laborables. Se puede empezar a enviar sin ella, con un límite de 250 destinatarios por día.

## Qué hay que tener antes
- **Una cuenta personal de Facebook** de quien va a administrar todo. Conviene que sea la del dueño de la veterinaria, para que el negocio quede a su nombre, y sumar a una segunda persona como administradora.
- **Un número de teléfono solo para esto:**
  - Tiene que poder recibir un SMS o una llamada. Un fijo sirve, con verificación por llamada.
  - No puede estar en uso en WhatsApp ni en WhatsApp Business. Para usar uno que ya lo está, primero hay que borrar esa cuenta de WhatsApp.
  - Conviene una línea nueva: así la veterinaria sigue atendiendo desde su WhatsApp de siempre.
- **Una tarjeta de crédito Visa o Mastercard.** Meta aclara que para WhatsApp no acepta American Express ni PayPal.
- **La constancia de inscripción de ARCA**, para verificar el negocio.

## Paso 1: crear la cuenta
Las cuentas se crean en este orden, una dentro de otra:

| Qué es | Para qué sirve |
|---|---|
| **Portfolio comercial** | Representa a la veterinaria ante Meta. Contiene todo lo demás. |
| **App de Meta** | Es la que da acceso a la API. |
| **Cuenta de WhatsApp Business** | Contiene los números. |
| **Cuenta de mensajes** | Tiene la moneda, la tarjeta y las plantillas. Es la que paga. |

1. Entrar a [developers.facebook.com](https://developers.facebook.com/) con la cuenta de Facebook y registrarse como desarrollador.
2. En el panel de apps, tocar **Create App** y poner un nombre y un correo.
3. Elegir el caso de uso **Connect with customers through WhatsApp**.
4. Elegir el portfolio comercial de la veterinaria o crear uno. El nombre tiene que ser el legal, igual al de la constancia de ARCA.
5. Tocar **Create app** y después **Start using the API**.
6. En **API Setup**, crear la cuenta de WhatsApp Business y la cuenta de mensajes. **Acá se elige la moneda:** ver el paso 2 antes de confirmar.
7. Anotar el **ID de la cuenta de mensajes**.

### Probar sin usar el número propio
Meta da un número de prueba. En **API Setup**: tocar **Generate access token**, elegir ese número en **From**, cargar un celular propio en **To** y tocar **Send message**. El celular tiene que estar en la lista de destinatarios de prueba; si no, da el error `131030`.

## Paso 2: moneda y pagos

### Elegir la moneda
Se elige al crear la cuenta de mensajes y **después no se cambia**. Meta tiene una API para migrar, pero crea otra cuenta de mensajes y hay que volver a cargar la tarjeta a mano.

| Tarifa para Argentina | En pesos (ARS) | En dólares (USD) |
|---|---|---|
| **Utilidad** (recordatorios) | $37,6798 | US$ 0,026 |
| **Marketing** (promociones) | $89,562 | US$ 0,0618 |

Son las listas oficiales vigentes desde el 1 de octubre de 2026. Las que Meta ya publicó para el 1 de enero de 2027 no cambian para Argentina.

**Recomendación:** pesos, si se va a pagar con una tarjeta argentina. El precio no se mueve con el dólar entre una lista y la siguiente. Los dólares convienen si el resumen se paga con dólares propios, por la percepción del 30 % (ver «Impuestos»).

### Cargar la tarjeta
Lo hace quien administra los pagos de la cuenta de mensajes. El dueño de la cuenta ya tiene ese permiso. Antes hay que haber terminado el paso 1.

1. Entrar a la [configuración de Meta Business Suite](https://business.facebook.com/latest/settings).
2. Ir a **Facturación y pagos** y después a **Cuentas de mensajes**.
3. En la cuenta de la veterinaria, tocar **Agregar método de pago**.
4. Seguir los pasos, cargar los datos de la tarjeta y tocar **Guardar**.
5. Completar los datos de la empresa. Puede pedir información fiscal (el CUIT).
6. Comprobar que la tarjeta aparezca en la cuenta de mensajes. No alcanza con tenerla cargada en una cuenta publicitaria o en Meta Pay.

### Cuándo se cobra
- **Qué se cobra:** cada mensaje **entregado**. Los que no llegan no se pagan.
- **Cuándo se debita:** según guías de terceros, al llegar a un monto que Meta fija para cada cuenta y, por el saldo que quede, una vez por mes. No se encontró ese monto en una página oficial: se ve en el [centro de facturación](https://business.facebook.com/latest/billing_hub/).
- **Si el pago falla:** los mensajes dejan de salir y la API devuelve el error `131042`. Por eso DocVet tendría que mostrar ese error.
- **Mensajes gratis:** los 1.000 por mes que ofrece Meta son para responder consultas. **No cubren los recordatorios.**

### Impuestos
La lista de Meta no los incluye. **Conviene confirmarlos con el contador**, porque dependen de la condición fiscal y del banco.

- **IVA del 21 %:** el banco lo suma a los servicios digitales del exterior. Para un responsable inscripto puede ser distinto. No se pudo confirmar cómo lo aplica cada banco a WhatsApp.
- **Percepción del 30 %** (RG 5617/2024), a cuenta de Ganancias o Bienes Personales:
  - Alcanza a los servicios de no residentes pagados con tarjeta, solo por la parte **que se paga en pesos** y si hay que comprar divisas para cancelarla.
  - A fines de 2025, varios medios anunciaron que se eliminaba. El texto oficial actualizado no muestra ese cambio.
  - No quedó claro si corresponde cuando Meta factura directamente en pesos.
- **Ingresos Brutos:** puede sumarse, según la provincia.

### Costo mensual estimado

| Recordatorios por mes | Sin impuestos | Con IVA y percepción (+51 %) |
|---|---|---|
| 100 | ~$3.770 | ~$5.700 |
| 300 | ~$11.300 | ~$17.100 |
| 1.000 | ~$37.700 | ~$56.900 |

La última columna es el caso más caro, sin contar Ingresos Brutos.

## Paso 3: verificar el negocio
No es obligatorio para empezar, pero es una de las formas de pasar de 250 a 2.000 destinatarios por día. Para los recordatorios de una veterinaria, 250 debería alcanzar.

1. Entrar al [Centro de seguridad](https://business.facebook.com/settings/security) con control total del portfolio.
2. Tocar **Iniciar verificación**. Si dice que no cumple los requisitos, por ahora no hace falta hacerla.
3. Cargar nombre legal, dirección, teléfono y sitio web, **exactamente como figuran en el documento**. El sitio tiene que abrir con `https://`.
4. Si el negocio no aparece en la lista, elegir **Mi negocio no aparece** y subir un documento.
5. Confirmar el vínculo con el negocio por correo, teléfono, SMS, WhatsApp o dominio.
6. Esperar la respuesta: hasta 14 días laborables.

**Documentos:** Meta acepta certificado fiscal oficial, habilitación o registro del negocio, estatuto y extracto bancario. Tienen que estar vigentes y mostrar el nombre legal, junto con la dirección o el teléfono. Para Argentina, las guías locales indican la constancia de ARCA. No se encontró una regla oficial para monotributistas.

Si después se cambia el nombre, la dirección o el teléfono, hay que verificar de nuevo.

## Paso 4: registrar el número propio
1. En el Administrador de WhatsApp, agregar el número y el **nombre para mostrar**, que es el que ven los clientes y que Meta puede revisar.
2. Verificarlo con el código que llega por SMS o llamada.
3. Registrarlo en la API. Esto **no se puede hacer desde las pantallas de Meta**: es un pedido `POST` a `/<ID del número>/register` con un PIN de seis dígitos.
4. **Guardar el PIN**: hace falta para volver a registrar el número. Hay un máximo de 10 intentos cada 72 horas.

## Paso 5: crear la clave de acceso permanente
La clave de **API Setup** es temporal y solo sirve para probar.

1. En la configuración del negocio, ir a **Usuarios del sistema** y tocar **Agregar**.
2. Asignarle la app (**Administrar app**) y la cuenta de WhatsApp, con control total.
3. Tocar **Generar token**, elegir la app y el vencimiento.
4. Marcar los permisos `business_management`, `whatsapp_business_management` y `whatsapp_business_messaging`.
5. Guardar la clave en un lugar seguro. Quien la tenga puede enviar mensajes **que paga la veterinaria**: no va en el repositorio ni por correo.

Si se elige un vencimiento, hay que renovarla antes de esa fecha o los recordatorios dejan de salir.

## Paso 6: crear la plantilla
Un recordatorio siempre lo inicia la veterinaria, así que solo puede salir con una plantilla aprobada. Se crea en el Administrador de WhatsApp y la revisión puede tardar hasta 24 horas.

- **Nombre:** `recordatorio_turno_sanitario` (minúsculas y guiones bajos)
- **Idioma:** español de Argentina (`es_AR`)
- **Categoría:** utilidad
- **Texto propuesto:**

> Hola {{1}}. Te recordamos que {{2}} tiene pendiente {{3}} para el {{4}}. Para coordinar un turno, comunicate con {{5}} al {{6}}. Si no querés recibir más recordatorios, avisanos a ese número.

Las variables son cliente, animal, motivo, fecha, veterinaria y teléfono.

- **Sin promociones:** si Meta la considera promocional, la aprueba como **marketing** y cada mensaje pasa a costar $89,56. Hay que mirar la categoría final, no solo que diga «aprobada». Se puede pedir una revisión dentro de los 60 días.
- **Sin marcas ni ofertas de productos:** la política de WhatsApp prohíbe vender o promocionar productos médicos y medicamentos. No menciona a las veterinarias. Avisar que toca un refuerzo no es vender, pero ofrecer la vacuna podría traer problemas.

## Paso 7: consentimiento de los clientes
Meta exige que el cliente haya dado su número **y** aceptado recibir mensajes de esa veterinaria. Puede ser en papel, en persona o por escrito, y tiene que quedar claro el nombre del negocio. También hay que respetar a quien pida no recibir más.

Tener el teléfono cargado en la ficha no alcanza.

## Cómo encajaría en DocVet
Hoy un script de Google Apps Script manda los correos cada hora, aunque las PCs estén apagadas (ver [recordatorios.md](recordatorios.md)).

**Recomendación:** que ese mismo script llame también a la API de Meta. Así se conserva el envío con las PCs apagadas y no hace falta un servidor. La alternativa, enviar desde DocVet, es más simple, pero exige una PC prendida.

El envío es un único pedido:

```http
POST https://graph.facebook.com/v27.0/<ID del número>/messages
Authorization: Bearer <clave de acceso>
Content-Type: application/json

{
  "messaging_product": "whatsapp",
  "to": "<número con código de país>",
  "type": "template",
  "template": {
    "name": "recordatorio_turno_sanitario",
    "language": { "code": "es_AR" },
    "components": [
      { "type": "body", "parameters": [{ "type": "text", "text": "Ana" }] }
    ]
  }
}
```

El ejemplo muestra un solo parámetro: hay que mandar uno por cada variable de la plantilla.

Lo que habría que desarrollar:
- **Ficha del cliente:** una casilla «Acepta recordatorios por WhatsApp», con la fecha en que aceptó.
- **Teléfonos:** hoy son texto libre. Hay que convertirlos al formato internacional y avisar cuando no se pueda. Con celulares argentinos hay que probar el formato con números reales.
- **Avisos:** hoy un cliente sin correo no genera ninguno, y cada registro guarda un solo estado. Con dos canales, cada uno necesita el suyo.
- **Configuración:** ID del número, nombre de la plantilla y un botón para enviar una prueba.
- **Clave de acceso:** en las propiedades del script, no en la base de datos ni en el código.
- **Script:** una versión nueva, con permiso para conectarse a servicios externos. Hay que volver a publicarlo.
- **Errores:** mostrar al menos `131042` (pago), `131026` (no se pudo entregar), `132001` (plantilla) y `190` (clave vencida).

**Límite a tener en cuenta:** la API contesta que aceptó el mensaje, no que llegó. Para saber si se entregó hay que recibir avisos de Meta (*webhooks*) en un servidor público con HTTPS. Apps Script no parece adecuado para eso, porque no permite leer la firma con la que Meta los autentica. Para una primera versión alcanza con «aceptado por WhatsApp» y mirar las entregas en el Administrador de WhatsApp.

Las respuestas de los clientes a ese número tampoco se verían en DocVet. Por eso la plantilla indica a qué teléfono comunicarse.

## Lista de control
- [ ] Decidir quién administra la cuenta, qué número se usa y en qué moneda
- [ ] Consultar los impuestos con el contador
- [ ] Crear el portfolio, la app y la cuenta de mensajes
- [ ] Enviar un mensaje con el número de prueba
- [ ] Cargar la tarjeta en la cuenta de mensajes
- [ ] Iniciar la verificación del negocio
- [ ] Agregar, verificar y registrar el número, y guardar el PIN
- [ ] Crear el usuario del sistema y su clave
- [ ] Crear la plantilla y confirmar que quedó como **utilidad**
- [ ] Empezar a registrar el consentimiento de los clientes
- [ ] Recién entonces, desarrollar la integración

## Qué no se pudo confirmar
- El monto que dispara el cobro en la tarjeta.
- Los impuestos exactos sobre una cuenta en pesos.
- Si Meta acepta siempre la constancia de un monotributista.
- El formato de celular argentino que mejor funciona con la API.

## Fuentes

**Meta**
- [Primeros pasos con la API](https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started)
- [Precios y listas de tarifas](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)
- [Cambio de moneda](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/change-billing-currency)
- [Cómo agregar una tarjeta de crédito](https://www.facebook.com/business/help/488291839463771) y [países admitidos](https://www.facebook.com/business/help/419761233006366)
- [Cómo verificar el negocio](https://www.facebook.com/business/help/2058515294227817) y [documentos aceptados](https://www.facebook.com/business/help/159334372093366)
- [Números de teléfono](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/phone-numbers) y [registro](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/registration)
- [Claves de acceso](https://developers.facebook.com/documentation/business-messaging/whatsapp/access-tokens)
- [Límites de envío](https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits)
- [Plantillas](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview) y [categorías](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/template-categorization)
- [Consentimiento](https://developers.facebook.com/documentation/business-messaging/whatsapp/getting-opt-in) y [política de WhatsApp Business](https://whatsappbusiness.com/es-la/policy/)
- [Webhooks](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview) y [códigos de error](https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes)

**Impuestos**
- [RG 5617/2024, texto actualizado](https://www.argentina.gob.ar/normativa/nacional/norma-407430/actualizacion)
- [IVA a servicios digitales (Mercado Pago)](https://www.mercadopago.com.ar/ayuda/iva-servicios-digitales-internacionales_28153)
- [Impuestos al pagar Meta Ads en Argentina (OLPA)](https://olpagroup.com/como-pagar-meta-ads-en-argentina/)
- [Anuncio del fin de la percepción (Diario Nuevo Día)](https://www.eldiarionuevodia.com.ar/nacionales/confirman-una-gran-noticia-para-pagos-en-el-exterior-5256/)

**Guías de terceros**
- [Verificación en Argentina (Fudo)](https://soporte.fu.do/es/articles/15545002-como-verificar-tu-negocio-en-meta)
- [Cobros de Meta por WhatsApp (BusinessChat)](https://help.businesschat.io/en/articles/13259162-comprehensive-guide-to-managing-meta-whatsapp-payments)
- [Cuándo se debita la tarjeta (Entagl)](https://www.entagl.com/blog/whatsapp-reply-charges-october-2026)
