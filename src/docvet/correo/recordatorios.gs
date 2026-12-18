/**
 * Recordatorios de DocVet: guarda los avisos en esta hoja y los envía el día indicado.
 * DocVet agrega, cambia y cancela los avisos solo. No hace falta editar la hoja.
 *
 * @OnlyCurrentDoc
 */

// Va primera para que el editor la deje elegida: es la única que se ejecuta a mano.
function instalar() {
  ScriptApp.getProjectTriggers().forEach(function (disparador) {
    if (disparador.getHandlerFunction() === 'cadaHora') ScriptApp.deleteTrigger(disparador);
  });
  ScriptApp.newTrigger('cadaHora').timeBased().everyHours(1).create();
}

const VERSION = 2;
const CLAVE_SECRETA = '__CLAVE_SECRETA__';

const ZONA = 'America/Argentina/Buenos_Aires';
const ULTIMA_HORA = 20; // a esta hora, lo que no salió se da por fallido
const DIAS_GUARDADOS = 60;
const NOMBRE_HOJA = 'Recordatorios';
const CARPETA_RESPALDOS = 'Respaldos DocVet';
const RESPALDOS_GUARDADOS = 30;
const COLUMNAS = [
  'clave', 'estado', 'fecha', 'correo', 'cliente', 'animal', 'motivo', 'detalle', 'enviado_at',
];

const INTERRUMPIDO = 'El envío se interrumpió';
const FALLA_DE_GMAIL = 'Gmail no pudo enviarlo';
const SIN_CUPO = 'Se alcanzó el tope diario de Gmail';
const NO_SALIO = 'No se pudo enviar ese día';

// --- Pedidos de DocVet ---

function doPost(e) {
  let pedido;
  try {
    pedido = JSON.parse(e.postData.contents);
  } catch (error) {
    return responder({ ok: false, error: 'pedido', detalle: 'No es JSON' });
  }
  if (!pedido || pedido.clave_secreta !== CLAVE_SECRETA) {
    return responder({ ok: false, error: 'clave', detalle: '' });
  }
  const acciones = {
    sincronizar: sincronizar, vaciar: vaciar, prueba: prueba, respaldo: respaldo,
  };
  if (!Object.prototype.hasOwnProperty.call(acciones, pedido.accion)) {
    return responder({ ok: false, error: 'pedido', detalle: 'Acción desconocida' });
  }
  const bloqueo = LockService.getScriptLock();
  try {
    bloqueo.waitLock(30000);
    const respuesta = acciones[pedido.accion](pedido);
    if (respuesta.ok !== false) {
      respuesta.ok = true;
      respuesta.version = VERSION;
    }
    return responder(respuesta);
  } catch (error) {
    return responder({ ok: false, error: 'interno', detalle: String(error) });
  } finally {
    bloqueo.releaseLock();
  }
}

function responder(datos) {
  return ContentService.createTextOutput(JSON.stringify(datos))
    .setMimeType(ContentService.MimeType.JSON);
}

function sincronizar(pedido) {
  let filas = leerFilas();
  const porClave = {};
  filas.forEach(function (fila) { porClave[fila.clave] = fila; });
  const resultados = [];

  pedido.guardar.forEach(function (aviso) {
    let fila = porClave[aviso.clave];
    if (!fila) {
      fila = { clave: aviso.clave };
      porClave[aviso.clave] = fila;
      filas.push(fila);
    }
    if (!(yaSalio(fila) && fila.fecha === aviso.fecha)) {
      fila.estado = 'programado';
      fila.detalle = '';
      fila.enviado_at = '';
      ['fecha', 'correo', 'cliente', 'animal', 'motivo'].forEach(function (campo) {
        fila[campo] = aviso[campo];
      });
    }
    resultados.push(resultado(fila));
  });

  pedido.cancelar.forEach(function (clave) {
    const fila = porClave[clave];
    if (fila && yaSalio(fila)) {
      resultados.push(resultado(fila));
      return;
    }
    filas = filas.filter(function (otra) { return otra.clave !== clave; });
    delete porClave[clave];
    resultados.push(resultado({ clave: clave, estado: 'cancelado' }));
  });

  pedido.consultar.forEach(function (clave) {
    resultados.push(resultado(porClave[clave] || { clave: clave, estado: 'desconocido' }));
  });

  if (pedido.guardar.length || pedido.cancelar.length) escribirFilas(filas);
  guardarConfig(pedido.config);
  return { resultados: resultados };
}

/** Salió, o pudo haber salido: para la misma fecha no se envía de nuevo. */
function yaSalio(fila) {
  return fila.estado === 'enviado' || fila.estado === 'enviando'
    || fila.detalle === INTERRUMPIDO;
}

function resultado(fila) {
  const cortado = fila.estado === 'enviando';
  return {
    clave: fila.clave,
    estado: cortado ? 'fallido' : fila.estado,
    detalle: (cortado ? INTERRUMPIDO : fila.detalle) || null,
    enviado_at: fila.enviado_at || null,
  };
}

/** Los que ya salieron quedan, sin datos personales, para no repetirlos si se reactiva. */
function vaciar() {
  escribirFilas(leerFilas().filter(yaSalio));
  return {};
}

function prueba(pedido) {
  const nombre = enUnRenglon(pedido.config.nombre);
  MailApp.sendEmail(
    pedido.correo,
    'Prueba de los recordatorios de DocVet',
    'Si está leyendo este correo, los recordatorios de ' + nombre + ' funcionan.\n\n' + nombre,
    { name: nombre });
  return {};
}

/** Guarda una copia de seguridad en Drive y deja solo las más recientes. */
function respaldo(pedido) {
  const bytes = Utilities.base64Decode(pedido.contenido);
  const resumen = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, bytes)
    .map(function (byte) { return ('0' + (byte & 0xff).toString(16)).slice(-2); }).join('');
  if (resumen !== pedido.sha256) {
    return { ok: false, error: 'pedido', detalle: 'Hash distinto' };
  }
  const nombre = String(pedido.nombre);
  const carpetas = DriveApp.getFoldersByName(CARPETA_RESPALDOS);
  const carpeta = carpetas.hasNext() ? carpetas.next() : DriveApp.createFolder(CARPETA_RESPALDOS);
  carpeta.createFile(Utilities.newBlob(bytes, 'application/zip', nombre));
  // Los nombres empiezan con la fecha: por nombre, de la más nueva a la más vieja.
  const archivos = [];
  const todos = carpeta.getFiles();
  while (todos.hasNext()) archivos.push(todos.next());
  archivos.sort(function (a, b) { return a.getName() < b.getName() ? 1 : -1; });
  archivos.slice(RESPALDOS_GUARDADOS).forEach(function (archivo) { archivo.setTrashed(true); });
  return { archivo: nombre };
}

// --- La tarea horaria ---

function cadaHora() {
  const bloqueo = LockService.getScriptLock();
  bloqueo.waitLock(30000);
  try {
    const ahora = new Date();
    const hoy = Utilities.formatDate(ahora, ZONA, 'yyyy-MM-dd');
    const hora = Number(Utilities.formatDate(ahora, ZONA, 'H'));
    const filas = leerFilas().filter(function (fila) {
      return diasEntre(fila.fecha, hoy) <= DIAS_GUARDADOS;
    });
    filas.forEach(function (fila) {
      if (fila.estado === 'enviando') {
        darPorFallido(fila, INTERRUMPIDO);
      } else if (fila.estado === 'programado'
          && (fila.fecha < hoy || (fila.fecha === hoy && hora >= ULTIMA_HORA))) {
        darPorFallido(fila, fila.detalle || NO_SALIO);
      }
    });
    escribirFilas(filas);
    const config = leerConfig();
    if (hora >= config.hora && hora < ULTIMA_HORA) enviarLosDe(hoy, filas, config);
  } finally {
    bloqueo.releaseLock();
  }
}

function enviarLosDe(hoy, filas, config) {
  const grupos = {};
  filas.forEach(function (fila) {
    if (fila.estado !== 'programado' || fila.fecha !== hoy) return;
    const correo = fila.correo.toLowerCase();
    (grupos[correo] = grupos[correo] || []).push(fila);
  });
  Object.keys(grupos).forEach(function (correo) {
    const grupo = grupos[correo];
    if (MailApp.getRemainingDailyQuota() < 1) {
      grupo.forEach(function (fila) { fila.detalle = SIN_CUPO; });
      escribirFilas(filas);
      return;
    }
    // Se marca antes de enviar: si Google corta acá, se prefiere un aviso menos a uno repetido.
    const mensaje = armarCorreo(hoy, grupo, config);
    grupo.forEach(function (fila) { fila.estado = 'enviando'; });
    escribirFilas(filas);
    SpreadsheetApp.flush();
    let salio = true;
    try {
      MailApp.sendEmail(grupo[0].correo, mensaje.asunto, mensaje.cuerpo, { name: mensaje.nombre });
    } catch (error) {
      salio = false;
    }
    grupo.forEach(function (fila) {
      if (salio) {
        fila.estado = 'enviado';
        fila.detalle = '';
        fila.enviado_at = new Date().toISOString();
        borrarDatosPersonales(fila);
      } else {
        fila.estado = 'programado';
        fila.detalle = FALLA_DE_GMAIL;
      }
    });
    escribirFilas(filas);
    SpreadsheetApp.flush();
  });
}

function armarCorreo(hoy, grupo, config) {
  const nombre = enUnRenglon(config.nombre);
  const telefono = enUnRenglon(config.telefono);
  const animales = sinRepetir(grupo.map(function (fila) { return enUnRenglon(fila.animal); }));
  const clientes = sinRepetir(grupo.map(function (fila) { return enUnRenglon(fila.cliente); }));
  const renglones = sinRepetir(grupo.map(function (fila) {
    return '  • ' + enUnRenglon(fila.animal) + ': ' + enUnRenglon(fila.motivo);
  }));
  return {
    nombre: nombre,
    asunto: 'Recordatorio: hoy ' + (animales.length === 1
      ? animales[0] + ' tiene cuidados pendientes'
      : 'sus mascotas tienen cuidados pendientes'),
    cuerpo: [
      clientes.length === 1 ? 'Hola ' + clientes[0] + ':' : 'Hola:',
      '',
      'Le recordamos que hoy, ' + hoy.split('-').reverse().join('/') + ', corresponde:',
      '',
    ].concat(renglones, [
      '',
      'Ante cualquier duda puede responder este correo'
        + (telefono ? ' o llamar al ' + telefono : '') + '.',
      '',
      nombre,
    ]).join('\n'),
  };
}

function darPorFallido(fila, detalle) {
  fila.estado = 'fallido';
  fila.detalle = detalle;
  borrarDatosPersonales(fila);
}

function borrarDatosPersonales(fila) {
  fila.correo = fila.cliente = fila.animal = fila.motivo = '';
}

function diasEntre(desde, hasta) {
  return Math.round((Date.parse(hasta) - Date.parse(desde)) / 86400000);
}

function enUnRenglon(texto) {
  return String(texto || '').replace(/\s+/g, ' ').trim();
}

function sinRepetir(textos) {
  return textos.filter(function (texto, i) { return textos.indexOf(texto) === i; });
}

// --- La hoja y la configuración ---

function abrirHoja() {
  const libro = SpreadsheetApp.getActiveSpreadsheet();
  let hoja = libro.getSheetByName(NOMBRE_HOJA);
  if (!hoja) {
    hoja = libro.insertSheet(NOMBRE_HOJA);
    hoja.getRange(1, 1, 1, COLUMNAS.length).setValues([COLUMNAS]);
    hoja.setFrozenRows(1);
  }
  return hoja;
}

function leerFilas() {
  const hoja = abrirHoja();
  const cantidad = hoja.getLastRow() - 1;
  if (cantidad < 1) return [];
  return hoja.getRange(2, 1, cantidad, COLUMNAS.length).getDisplayValues()
    .filter(function (valores) { return valores[0] !== ''; })
    .map(function (valores) {
      const fila = {};
      COLUMNAS.forEach(function (columna, i) { fila[columna] = valores[i]; });
      return fila;
    });
}

/** Reemplaza todas las filas. Primero escribe y después borra las que sobran. */
function escribirFilas(filas) {
  const hoja = abrirHoja();
  const habia = hoja.getLastRow() - 1;
  if (filas.length) {
    const faltan = filas.length + 1 - hoja.getMaxRows();
    if (faltan > 0) hoja.insertRowsAfter(hoja.getMaxRows(), faltan);
    hoja.getRange(2, 1, filas.length, COLUMNAS.length)
      .setNumberFormat('@')
      .setValues(filas.map(function (fila) {
        return COLUMNAS.map(function (columna) { return comoTexto(fila[columna]); });
      }));
  }
  if (habia > filas.length) {
    hoja.getRange(filas.length + 2, 1, habia - filas.length, COLUMNAS.length).clearContent();
  }
}

/** Con un apóstrofo adelante, Google no interpreta el valor como una fórmula. */
function comoTexto(valor) {
  const texto = String(valor === undefined || valor === null ? '' : valor);
  return /^[=+\-@']/.test(texto) ? "'" + texto : texto;
}

function leerConfig() {
  const guardada = PropertiesService.getScriptProperties().getProperty('config');
  return guardada ? JSON.parse(guardada) : { nombre: '', telefono: '', hora: 7 };
}

function guardarConfig(config) {
  PropertiesService.getScriptProperties().setProperty('config', JSON.stringify(config));
}
