# Opciones para hostear la base de datos

Comparación para decidir más adelante dónde va a correr el PostgreSQL de DocVet. **Todavía no hay nada decidido.**

Precios consultados el **2026-12-17**, en dólares y sin impuestos, salvo los que figuran en pesos. Hay que volver a verificarlos antes de contratar.

## Qué pesa en la decisión
- **Sucursales:** con dos sucursales, ambas comparten una sola base (ver [PLAN.md](PLAN.md)), así que tiene que ser accesible desde las dos.
- **Espacio:** lo que ocupa son los adjuntos, de hasta 25 MB y guardados dentro de la base. Como referencia, 10 estudios diarios de 5 MB suman unos 15 GB al año.
- **Productos:** agregar la lista casi no cambia el costo. Unos miles de productos ocupan pocos MB.
- **Stock y ventas:** DocVet no funciona sin conexión a la base. Si está en la nube, un corte de internet también impide vender.
- **Tipo de conexión:** tiene que ser directa o en "modo sesión". La sincronización de los recordatorios usa un *advisory lock* de sesión, que no funciona con el pooler en modo transacción de Supabase o Neon.

## Comparación

| Opción | Costo mensual con 10 GB | Costo mensual con 50 GB | Ubicación | Quién la mantiene |
|---|---|---|---|---|
| **PC propia + Tailscale** | US$ 0, u 8 por usuario | Igual | La veterinaria | Nosotros |
| **VPS en DonWeb** (2 CPU, 8 GB de RAM, 20 GB de disco) | $12.698 en promo, $28.219 de lista, IVA incluido | Más disco, a cotizar | Argentina | Nosotros |
| **VPS en Lightsail** (2 GB de RAM, 60 GB de disco) | US$ 12 | US$ 12 | São Paulo | Nosotros |
| **VPS en Vultr** (2 GB de RAM, 55 GB de disco) | US$ 15 | US$ 15, muy justo | São Paulo | Nosotros |
| **Neon Launch** | ~US$ 10 | ~US$ 24 | São Paulo | El proveedor |
| **DigitalOcean administrado** (1 GB de RAM) | US$ 15 | ~US$ 24 | EE. UU. | El proveedor |
| **Lightsail administrado** | US$ 15 (1 GB de RAM), o 30 con cifrado | US$ 30 (2 GB de RAM, 80 GB de disco) | São Paulo | El proveedor |
| **Supabase Pro** (1 GB de RAM) | ~US$ 25 | ~US$ 30 | São Paulo | El proveedor |
| **AWS RDS** (1 GB de RAM) | ~US$ 29 (con 20 GB) | ~US$ 36 | São Paulo | El proveedor |

Cómo se calcularon los valores con "~":
- **Neon:** 260 horas de uso al mes con el cómputo mínimo (0,25 CU a US$ 0,106 por CU-hora) y US$ 0,35 por GB. El historial de restauración se cobra aparte.
- **Supabase:** US$ 25 con 8 GB incluidos y US$ 0,125 por GB extra.
- **DigitalOcean:** US$ 15 con 10 GB incluidos y US$ 0,215 por GB extra.
- **AWS RDS:** `db.t4g.micro` a US$ 0,034 por hora las 24 horas y US$ 0,219 por GB. No incluye cargos adicionales, como la IP pública.

## Pros y contras

### PC propia + Tailscale
Una PC del local hace de servidor y la otra sucursal se conecta por una red privada.
- **Pros:**
  - Es la opción más barata y la más rápida dentro del local.
  - Ese local sigue funcionando sin internet.
- **Contras:**
  - La segunda sucursal depende de la luz y de la conexión de la primera.
  - Los respaldos fuera del local son obligatorios y hay que armarlos.
  - Una mini PC dedicada cuesta entre $440.000 y $575.000, aproximadamente.
  - El plan gratis de Tailscale es solo para uso no comercial. WireGuard es una alternativa gratuita, pero más manual.

### VPS (DonWeb, Lightsail o Vultr)
Un servidor alquilado en el que instalamos PostgreSQL.
- **Pros:**
  - Precio fijo y control total.
  - DonWeb cobra en pesos, tiene los datos en el país y anuncia backups incluidos.
- **Contras:**
  - Las actualizaciones, la seguridad, los respaldos y las caídas quedan a nuestro cargo.
  - En DonWeb, los 20 GB se llenan rápido con adjuntos. No se pudo confirmar cuánto dura la promo.

### Neon
- **Pros:**
  - Se paga por uso.
  - Permite volver a un momento de los últimos 7 días.
  - El plan gratis (1 GB) sirve para probar.
- **Contras:**
  - La factura varía según el uso.
  - La base se duerme a los 5 minutos sin actividad y la primera consulta demora un poco. Se puede desactivar, pero sube el costo.

### Supabase Pro
- **Pros:**
  - Precio bastante predecible y buen panel.
  - Respaldo diario, guardado 7 días.
  - Incluye 100 GB para archivos, útiles si algún día los adjuntos salen de la base.
- **Contras:**
  - Se pagan funciones que DocVet no usa.
  - Hay que desactivar su API pública para no exponer tablas.
  - El plan gratis no sirve para producción: 500 MB, sin respaldos y se pausa tras una semana sin uso.

### Lightsail administrado
- **Pros:**
  - Precio fijo con disco incluido.
  - Permite restaurar a un momento anterior.
- **Contras:**
  - El plan de US$ 15 no cifra los datos.
  - Incluye 100 GB de tráfico al mes. Pasado ese límite, el tráfico de salida se cobra aparte.

### DigitalOcean administrado
- **Pros:** simple y barato.
- **Contras:** no tiene región en Sudamérica. DocVet hace muchas consultas cortas, así que se sentiría más lento.

### AWS RDS
- **Pros:** muy sólido y con margen para crecer.
- **Contras:** es el más caro y el más complejo de configurar, y tiene cargos adicionales.

## Recomendación
1. **Una sola sucursal:** PC propia con respaldo automático en la nube. Backblaze B2 da 10 GB gratis y después cobra US$ 5 por TB al mes.
2. **Dos sucursales:** Supabase Pro si se prefiere un costo estable, o Neon si se quiere gastar menos.
3. **Pagar en pesos o tener los datos en Argentina:** DonWeb, si alguien se ocupa del servidor.

## Antes de pasar a la nube
- **Seguridad:** cada PC guarda la clave de la base y los permisos se controlan en la app. Conviene exigir SSL y limitar el acceso por VPN o IP.
- **Pantalla congelada:** DocVet consulta la base en el mismo hilo que la interfaz. Con adjuntos grandes por internet se va a trabar, así que habría que pasar ese trabajo a segundo plano.
- **Impuestos:** al pagar al exterior con tarjeta se pueden sumar 21% de IVA y 30% de percepción a cuenta de Ganancias. Hay que confirmarlo con un contador.
- **Datos personales:** ni Brasil ni EE. UU. figuran entre los países que la AAIP considera adecuados. Se pueden usar, pero con cláusulas contractuales o con el consentimiento de los clientes.

## Datos que faltan para decidir
- Si la segunda sucursal es segura.
- Cuántos estudios con archivos se cargan por semana y cuánto pesan.

## Fuentes
- **Supabase:** [precios](https://supabase.com/pricing.md), [conexión](https://supabase.com/docs/guides/database/connecting-to-postgres.md) y [regiones](https://supabase.com/docs/guides/platform/regions.md)
- **Neon:** [planes](https://neon.com/docs/introduction/plans), [regiones](https://neon.com/docs/introduction/regions) y [pooler](https://neon.com/docs/connect/connection-pooling)
- **DigitalOcean:** [precios](https://docs.digitalocean.com/products/databases/postgresql/details/pricing/) y [regiones](https://docs.digitalocean.com/products/databases/postgresql/details/availability/)
- **AWS:** [Lightsail](https://aws.amazon.com/lightsail/pricing/) y [lista de precios de RDS en São Paulo](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/sa-east-1/index.csv)
- **Otros proveedores:** [Vultr](https://api.vultr.com/v2/plans?per_page=500), [DonWeb](https://donweb.com/es-ar/hosting-cloud-servers-vps), [Tailscale](https://tailscale.com/pricing) y [Backblaze B2](https://www.backblaze.com/cloud-storage/pricing)
- **Mini PC:** [MercadoLibre](https://listado.mercadolibre.com.ar/n150) y [XoraOne](https://www.xoraone.com.ar/productos/mini-pc-xoraone-go-intel-n150-16gb-ram-512gb-ssd-windows-11-pro/)
- **Datos personales:** [AAIP, transferencias internacionales](https://www.argentina.gob.ar/aaip/datospersonales/transferencias-internacionales)
- **Impuestos:** [iProfesional](https://www.iprofesional.com/finanzas/448460-como-impacta-la-baja-del-30-en-consumos-con-tarjeta-tras-el-fin-del-impuesto-pais) y [Global66](https://www.global66.com/blog/como-afectan-los-impuestos-a-tus-gastos-digitales/)
