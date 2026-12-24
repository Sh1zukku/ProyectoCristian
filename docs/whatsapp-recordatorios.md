# Recordatorios por WhatsApp

Comparación de opciones para mandar los recordatorios de DocVet por WhatsApp, además del correo. **La API de Meta sigue sin decidir.** Los links wa.me ya se implementaron en la fase 9 (pestaña «Recordatorios de hoy»). Los pasos para configurar la API de Meta, con la cuenta y los pagos, están en [whatsapp-api-meta.md](whatsapp-api-meta.md).

Precios consultados el **2026-12-19**, en dólares y sin impuestos. Las tarifas de Meta se verificaron en su lista oficial el **2026-12-21**. Hay que volver a mirarlas antes de contratar.

## Cómo se cobra
- **Por mensaje entregado:** desde julio de 2025, Meta cobra cada mensaje de plantilla entregado y ya no por conversación. El precio depende de la categoría del mensaje y del país de quien lo recibe.
- **Categoría:** un recordatorio de vacuna o de control es un mensaje de "utilidad", la categoría más barata, mientras no tenga contenido promocional. Si lleva una oferta pasa a ser "marketing", que cuesta más del doble.
- **Precio para Argentina:** US$ 0,026 por mensaje de utilidad y US$ 0,0618 por mensaje de marketing, según la lista oficial de Meta vigente desde el 1 de octubre de 2026. En pesos son $37,68 y $89,56. Woztell (US$ 0,0312) e Infobip (US$ 0,035) publican valores más altos, que no son los de Meta.
- **Conversación abierta:** desde el 1 de octubre de 2026 también se cobran los mensajes de utilidad que se mandan dentro de una conversación abierta de 24 horas. Antes eran gratis.
- **Plantillas:** cada mensaje se arma con una plantilla que Meta aprueba antes. Por ejemplo: "Hola {nombre}, a {mascota} le toca la vacuna {vacuna} el {fecha}".
- **Consentimiento:** el cliente tiene que haber aceptado recibir mensajes por WhatsApp. Habría que registrarlo en su ficha.

## Opciones

| Opción | Abono mensual | Costo por mensaje | Comentario |
|---|---|---|---|
| **API de Meta directa** (Cloud API) | US$ 0 | Solo la tarifa de Meta (US$ 0,026) | Es la más barata. Conviene verificar el negocio en Meta y hay que tener un número de teléfono propio para esto. |
| **Twilio** | US$ 0 | Tarifa de Meta + US$ 0,005 | Es la más fácil de programar desde Python. Cobra US$ 0,001 por cada mensaje fallido. |
| **360dialog** | ~€ 49 (Regular) | Tarifa de Meta, sin recargo | Solo conviene con mucho volumen. El abono es un dato de terceros que no se confirmó en su página. |
| **Links wa.me** | US$ 0 | US$ 0 | No es automático: DocVet abre WhatsApp con el mensaje escrito y alguien de la veterinaria lo envía. |

No se recomiendan las librerías no oficiales que automatizan WhatsApp Web, como whatsapp-web.js. Son gratis, pero violan los términos de WhatsApp y el número de la veterinaria puede quedar bloqueado.

## Cómo funcionaría con links wa.me
Es **un link por cliente**: cada uno abre un solo chat, con el mensaje ya escrito. No se puede armar un link que les escriba a todos los clientes del día.

```
https://wa.me/<número con código de país>?text=<mensaje codificado>
```

Sin el número, WhatsApp deja elegir varios contactos a mano, pero todos reciben el mismo texto. No sirve para nombrar a cada animal.

**En DocVet** sería una pantalla «Recordatorios de hoy», con la lista de clientes y un botón **Enviar por WhatsApp** en cada fila:
1. El botón abre el chat del cliente con el mensaje escrito.
2. Quien atiende lo envía desde WhatsApp.
3. Vuelve a DocVet, marca el aviso como enviado y sigue con el próximo.

Si un cliente tiene varios avisos ese día, se juntan en un solo mensaje.

**Limitaciones:**
- **Sin confirmación:** DocVet sabe que se abrió el link, pero no si el mensaje se envió. Por eso hay que marcarlo a mano.
- **Depende de una persona:** si un día nadie abre la pantalla, esos recordatorios no salen.
- **Teléfonos:** hoy son texto libre. Hay que convertirlos al formato internacional, igual que con la API.

**Cuándo conviene:** con unos 5 a 15 recordatorios por día (una estimación) y alguien que se ocupe a diario. No requiere trámites con Meta y los mensajes salen del WhatsApp que los clientes ya conocen. Con más volumen, o si nadie puede hacerlo todos los días, conviene la API.

## Costo mensual estimado

| Recordatorios por mes | API de Meta directa | Twilio |
|---|---|---|
| 100 | ~US$ 2,6 | ~US$ 3,1 |
| 300 | ~US$ 7,8 | ~US$ 9,3 |
| 1.000 | ~US$ 26 | ~US$ 31 |

Los valores se calcularon con la tarifa de Meta de US$ 0,026 por mensaje. Para Twilio se sumaron US$ 0,005 por mensaje.

## Recomendación
- **Para empezar sin costo:** los links wa.me, si la veterinaria acepta enviar cada mensaje a mano.
- **Para que sea automático:** la API de Meta directa, que no tiene abono. Twilio es una alternativa si se prefiere una integración más simple, a cambio de unos centavos más por mensaje.

En los dos casos automáticos, el costo para una veterinaria es de unos pocos dólares por mes.

## Fuentes
- [Precios y listas de tarifas oficiales (Meta)](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)
- [Calculadora con tarifas 2026 de Meta (WhatSetter)](https://www.whatsetter.com/tools/whatsapp-api-pricing-calculator)
- [Tarifas para Argentina (srileo)](https://srileo.com/elily/tools/whatsapp-api-pricing-calculator/argentina/)
- [Tarifas por país (FormBeep)](https://formbeep.com/whatsapp-api-pricing/)
- [Precios de Woztell](https://woztell.com/whatsapp-business-pricing/)
- [Precios de Infobip](https://www.infobip.com/whatsapp-business/pricing)
- [Precios de WhatsApp en Twilio](https://www.twilio.com/en-us/whatsapp/pricing)
- [Aviso de Twilio sobre el cambio de octubre de 2026](https://support.twilio.com/hc/en-us/articles/53100480177819-Notice-Changes-to-WhatsApp-s-Pricing-October-2026)
- [Cambio de Meta a cobro por mensaje (Twilio)](https://www.twilio.com/en-us/changelog/meta-is-updating-whatsapp-pricing-on-july-1--2025?pp=iaqb)
- [Precios de 360dialog](https://docs.360dialog.com/docs/get-started/pricing)
- [Comparación de precios de 360dialog (Invent)](https://www.useinvent.com/blog/360dialog-pricing-whatsapp-api-plans-per-number-meta-fees-monthly-cost-alternative)
