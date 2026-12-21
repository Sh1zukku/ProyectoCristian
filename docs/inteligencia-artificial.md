# Opciones de inteligencia artificial para DocVet

Comparación para decidir más adelante si DocVet suma IA y cuál. **Todavía no hay nada decidido ni implementado.**

Precios consultados el **2026-12-17**, en dólares y sin impuestos, salvo los que figuran en pesos. Hay que volver a verificarlos antes de contratar.

## Qué se busca
Definido por el usuario el 2026-12-17:
- **Completar una visita:** el veterinario dicta un resumen o escribe notas sueltas, y la IA llena los campos de la consulta. Él revisa y guarda.
- **Chatbot sobre las fichas:** responde con los datos cargados en DocVet. Por ejemplo: "¿cuándo fue la última antirrábica de Luna?".
- **Chatbot clínico:** ayuda con dosis, interacciones y diagnósticos diferenciales.
- **Quién lo usa:** solo el veterinario. No se evaluó un chatbot para clientes.
- **Privacidad:** los datos pueden salir a un servicio de internet, con recaudos. No se evaluaron modelos que corran en una PC propia.
- **Volumen:** entre 15 y 40 consultas por día. Los costos se calcularon con 1.000 visitas al mes.

## Resumen
- **Completar la visita** es lo más útil y lo menos riesgoso: cuesta entre US$ 10 y 30 al mes, y el veterinario revisa antes de guardar.
- **El chatbot sobre fichas** puede ser fiable si solo lee DocVet y muestra de qué registro sale cada dato.
- **El chatbot clínico** no es fiable solo con un modelo. Necesita una fuente veterinaria validada y que las dosis las calcule el código.

## Modelos de IA para integrar en DocVet

| Modelo | Precio por millón de tokens (entrada / salida) | Completar 1.000 visitas | 500 preguntas sobre fichas | 300 preguntas clínicas |
|---|---|---|---|---|
| **Claude Haiku 5.5** | 0,10 / 0,50 | ~US$ 1 | ~US$ 1 | No recomendado |
| **GPT-6 Luna** | 0,10 / 0,50 | ~US$ 1 | ~US$ 1 | No recomendado |
| **Mistral Large** | 0,50 / 1,50 | ~US$ 4 | ~US$ 3 | No recomendado |
| **GPT-6.1 Terra** | 1 / 5 | ~US$ 11 | ~US$ 6 | No recomendado |
| **Gemini 4 Hydrogen** | 1,50 / 7,50 | ~US$ 16 | ~US$ 9 | Ver condiciones de uso |
| **Claude Sonnet 5.5** | 2 / 10 | ~US$ 21 | ~US$ 12 | ~US$ 18 |
| **GPT-6.2 Sol** | 2 / 10 | ~US$ 21 | ~US$ 12 | ~US$ 18 |
| **Claude Opus 5.5** | 4 / 20 | ~US$ 42 | ~US$ 24 | ~US$ 36 |

Los costos son estimaciones, no mediciones. Suponen estos tokens de entrada y de salida:
- **Visita:** 3.000 y 1.500.
- **Pregunta sobre fichas:** 8.000 y 800.
- **Pregunta clínica:** 20.000 y 2.000, porque incluye los documentos de consulta.

### Claude (Anthropic)
- **Pros:**
  - Opus 5.5 lidera junto con Gemini 4 Neon el benchmark veterinario VetEval (76,8 y 73,8 puntos).
  - No entrena con los datos de la API y los borra a los 30 días, con excepciones.
- **Contras:** en esta comparación no transcribe audio, así que el dictado necesita otro servicio.

### GPT (OpenAI)
- **Pros:**
  - Texto y transcripción con un solo proveedor, y precios para todos los niveles.
  - No entrena con los datos de la API por defecto. Guarda registros hasta 30 días.
- **Contras:** sus modelos quedaron algo por debajo en VetEval. GPT-6.2 Astra sacó 71,4.

### Gemini (Google)
- **Pros:** buen resultado en VetEval y transcripción barata.
- **Contras:**
  - Sus condiciones prohíben usarlo "en la práctica clínica". No aclaran si incluye la veterinaria, así que conviene descartarlo hasta confirmarlo.
  - El plan gratis usa los datos para mejorar sus productos.

### Mistral
- **Pros:** muy barato.
- **Contras:** no se encontraron resultados veterinarios suyos.

> **Sesgos a tener en cuenta:** esta comparación la armó Claude, un modelo de Anthropic. VetEval lo opera viggoVet, una empresa que también hace IA veterinaria, y aclara que sus resultados no habilitan a ningún modelo para uso clínico.

## Transcripción del dictado
Calculado con 2 minutos por visita, unas 33 horas al mes.

| Servicio | Costo mensual | A favor | En contra |
|---|---|---|---|
| **Gemini Transcribe 1** | ~US$ 6 | Vocabulario propio de hasta 1.000 términos | Condiciones de uso de Google |
| **ElevenLabs Scribe** | ~US$ 7 a 8 | Más de 90 idiomas y versión médica | Un proveedor más |
| **OpenAI gpt-transcribe** | ~US$ 9 | Acepta palabras clave, como nombres de fármacos | Hay que probarlo con términos veterinarios |
| **Deepgram Nova-3** | ~US$ 10 a 12 | En vivo, con US$ 200 de crédito inicial | Un proveedor más |
| **Google Speech-to-Text** | ~US$ 32 | Muy establecido | El más caro |

## Productos ya hechos

| Producto | Precio mensual | A favor | En contra |
|---|---|---|---|
| **Naria** (Argentina) | $9.500 por veterinario, o $19.500 hasta 5 | Cita Plumb's, el vademécum argentino y SENASA; calcula dosis | No menciona dictado ni integración |
| **CoVet** | US$ 46 a 99 por usuario | Arma la nota de la visita | Hay que confirmar si genera notas en español |
| **Scribenote** | Gratis, o desde US$ 79 por veterinario | Tiene plan gratis | No confirma español |

Ninguno muestra una API pública: habría que copiar y pegar en DocVet, y la historia clínica podría quedar repartida en dos sistemas.

## Cómo hacerlo fiable
- **Visita:**
  - La IA deja vacío lo que no se dijo, y los sistemas no mencionados quedan como "no evaluado".
  - Nada se guarda sin revisión. Conviene resaltar los campos que completó la IA.
- **Fichas:** acceso de solo lectura, a través de los servicios de DocVet. Cada respuesta muestra de qué registro sale, y si el dato no está, dice "no figura".
- **Clínica:**
  - Responde solo con documentos cargados, y los cita.
  - Las dosis las calcula el código a partir de una tabla validada, no el modelo.
  - Hace falta una fuente con licencia. Plumb's cuesta US$ 169 al año por usuario, pero solo menciona API en su plan para farmacias con varias sucursales.
- **Privacidad:** enviar especie, peso y notas, sin nombre, DNI ni teléfono del cliente. El dictado puede incluirlos igual, así que conviene avisar a los clientes.
- **Sin internet:** la IA no funciona, pero la carga manual tiene que seguir igual.

## Recomendación
1. **Empezar por las notas escritas** con Claude Sonnet 5.5 o GPT-6.2 Sol, y probar si alcanzan los modelos de US$ 1.
2. **Sumar el dictado** con OpenAI o ElevenLabs.
3. **Agregar el chatbot sobre fichas.** Las tres partes juntas rondan los US$ 40 a 45 al mes.
4. **Para lo clínico, probar Naria primero.** Es barata y ya cita fuentes. Integrar un chatbot propio sumaría US$ 18 a 36 al mes, más la fuente y bastante desarrollo.

Antes de elegir, conviene probar 2 o 3 modelos con unas 30 visitas reales anonimizadas, contando los campos mal completados y los datos inventados.

## Datos que faltan para decidir
- Si la veterinaria tiene una fuente de dosis con licencia, como Plumb's o un vademécum. De eso depende si conviene un chatbot clínico propio.
- Si las condiciones de Gemini alcanzan a la práctica veterinaria.
- Qué tan bien transcribe cada servicio los términos veterinarios en español.

## Fuentes
- **Claude:** [precios](https://platform.claude.com/docs/en/about-claude/pricing), [retención de datos](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data) y [condiciones comerciales](https://www.anthropic.com/legal/commercial-terms)
- **OpenAI:** [precios](https://developers.openai.com/api/docs/pricing) y [uso de los datos](https://developers.openai.com/api/docs/guides/your-data)
- **Gemini:** [precios](https://ai.google.dev/gemini-api/docs/pricing) y [condiciones de uso](https://ai.google.dev/gemini-api/terms)
- **Mistral:** [precios](https://mistral.ai/pricing)
- **Transcripción:** [ElevenLabs](https://elevenlabs.io/pricing/api), [Deepgram](https://deepgram.com/pricing) y [Google Speech-to-Text](https://cloud.google.com/speech-to-text/pricing)
- **Productos:** [Naria](https://www.naria.com.ar/), [Naria para clínicas](https://www.naria.com.ar/clinicas), [CoVet](https://co.vet/pricing/) y [Scribenote](https://www.scribenote.com/pricing)
- **Referencias veterinarias:** [VetEval](https://veteval.ai/) y [Plumb's](https://plumbs.com/pricing/)
