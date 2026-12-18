# Instalar los recordatorios por correo

DocVet no envía los correos: los envía un programa chico (un «script») que queda guardado en una cuenta
de Gmail. Así salen aunque las PCs de la veterinaria estén apagadas. Se instala una sola vez y no tiene
costo.

## Antes de empezar

- Hace falta un Gmail creado para la veterinaria, no uno personal: los clientes ven esa dirección.
- Abrí una **ventana de incógnito** y entrá solo con esa cuenta. Con varias cuentas abiertas a la vez,
  Google suele mezclar los permisos.
- En DocVet, entrá como propietario y abrí **Recordatorios** desde el menú de la ventana.
- DocVet nunca pide la contraseña del Gmail. No la escribas en ninguna pantalla que no sea la de Google.

## Instalación

1. Entrá a [sheets.new](https://sheets.new). Se crea una hoja de cálculo vacía: ponele de nombre
   «Recordatorios DocVet».
2. En el menú, **Extensiones → Apps Script**. Se abre un editor con unas líneas escritas: borralas.
3. En DocVet, tocá **Copiar script**. Pegalo en el editor y guardá con Ctrl+S.
4. En la barra de arriba del editor hay una lista con nombres: dejá elegido **instalar** y tocá
   **Ejecutar**.
5. Google pide permisos para ver la hoja, enviar correos con esa cuenta, trabajar solo cada hora y
   guardar archivos en su Drive (ahí van las copias de seguridad, en la carpeta «Respaldos DocVet», que
   el script crea solo). Aceptalos. Si dice que no verificó la aplicación, es normal, porque el script es tuyo: tocá
   **Configuración avanzada** y después **Ir a … (no seguro)**.
6. Arriba a la derecha, **Implementar → Nueva implementación**. En el engranaje elegí **Aplicación web** y
   completá:
   - Ejecutar como: **Yo**.
   - Quién tiene acceso: **Cualquier usuario**. Hace falta para que DocVet pueda comunicarse; el script
     solo obedece a quien conoce la clave secreta que tiene adentro.
7. Tocá **Implementar** y copiá la dirección de la aplicación web, la que termina en `/exec`.
8. En DocVet, pegala en **Dirección del script** y tocá **Probar conexión**. Si funciona, escribí tu correo
   y tocá **Enviarme un correo de prueba**.
9. Completá el nombre y el teléfono de la veterinaria, marcá **Enviar recordatorios por correo a los
   clientes** y guardá.

El texto copiado lleva la clave secreta: no lo compartas ni lo publiques.

## Actualizar el script

Cuando DocVet avisa que hay una versión nueva, o después de **Generar otra clave**:

1. Tocá **Copiar script** y reemplazá todo el texto en el editor de Apps Script. Guardá con Ctrl+S.
2. Elegí **instalar** y tocá **Ejecutar**. Los avisos ya programados se conservan.
3. **Implementar → Administrar implementaciones**, el lápiz, Versión: **Nueva versión**, **Implementar**.

La copia de seguridad a Drive necesita la **versión 2** del script: con una versión 1 la copia falla.
Si DocVet avisa que hay que volver a publicar, es esto.

Hecho así, la dirección no cambia. Con «Nueva implementación» sí cambia, y habría que pegar la nueva.

## Cambiar de cuenta o desactivar

- **Otra cuenta:** instalá el script en la cuenta nueva, pegá su dirección y guardá. DocVet vacía la
  anterior y vuelve a programar todo en la nueva.
- **Desactivar:** desmarcá la casilla y guardá. DocVet vacía la cuenta y no sale ningún correo más.

Si DocVet no puede vaciar la cuenta anterior, lo avisa. En ese caso entrá a esa cuenta y borrá el proyecto
de Apps Script; si no, sus avisos podrían seguir saliendo.

## Problemas frecuentes

| Qué pasa | Qué hacer |
| --- | --- |
| Al ejecutar aparece `Cannot read properties of undefined (reading 'postData')` | Estaba elegido `doPost`. Elegí `instalar` y ejecutá de nuevo. |
| «Probar conexión» falla | Revisá que la dirección termine en `/exec` y que el acceso sea «Cualquier usuario». |
| La clave no coincide | Copiá el script de nuevo y publicá una versión nueva (ver «Actualizar el script»). |
| No llega la prueba | Esperá un minuto y mirá en la carpeta de correo no deseado. |
| En la ficha dice que el envío falló | Suele ser una dirección mal escrita: corregila en la ficha del cliente. |
| La copia dice «El script de Gmail está desactualizado…» | Hay instalada una versión vieja del script. Seguí «Actualizar el script»; si Google pide permisos nuevos (Drive), aceptalos al ejecutar **instalar**. |
