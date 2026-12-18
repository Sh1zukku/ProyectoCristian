const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { cuentaFalsa } = require('./google_falso.js');

const CONFIG = { nombre: 'Veterinaria San Roque', telefono: '351 555-1234', hora: 7 };
const LA_VISPERA = '2027-03-11T12:00:00-03:00';
const HOY = '2027-03-12';

const aLas = (hora, dia = HOY) => `${dia}T${String(hora).padStart(2, '0')}:20:00-03:00`;

function aviso(clave, cambios = {}) {
  return {
    clave, fecha: HOY, correo: 'maria@ejemplo.com', cliente: 'María', animal: 'Luna',
    motivo: 'vacunación', ...cambios,
  };
}

function sincronizar(cuenta, { guardar = [], cancelar = [], consultar = [], config = CONFIG }) {
  const respuesta = cuenta.pedir('sincronizar', { config, guardar, cancelar, consultar });
  assert.equal(respuesta.ok, true, JSON.stringify(respuesta));
  return respuesta.resultados;
}

function conAvisos(...avisos) {
  const cuenta = cuentaFalsa(LA_VISPERA);
  sincronizar(cuenta, { guardar: avisos });
  return cuenta;
}

const consultar = (cuenta, clave) => sincronizar(cuenta, { consultar: [clave] })[0];

// --- Pedidos ---

test('rechaza un pedido sin la clave o con otra', () => {
  const cuenta = conAvisos(aviso('a'));
  for (const clave_secreta of [undefined, '', 'otra']) {
    const respuesta = cuenta.recibir(JSON.stringify({ clave_secreta, accion: 'vaciar' }));
    assert.deepEqual([respuesta.ok, respuesta.error], [false, 'clave']);
  }
  assert.equal(cuenta.filas().length, 1);
});

test('rechaza un cuerpo que no es JSON', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  for (const cuerpo of ['hola', '', 'null', '[]']) {
    assert.equal(cuenta.recibir(cuerpo).ok, false);
  }
  assert.equal(cuenta.recibir('hola').error, 'pedido');
});

test('rechaza una acción desconocida', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  assert.equal(cuenta.pedir('borrar').error, 'pedido');
  assert.equal(cuenta.pedir('constructor').error, 'pedido');
});

test('una falla interna se informa y suelta el bloqueo', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  const respuesta = cuenta.pedir('sincronizar', { config: CONFIG }); // faltan las listas
  assert.deepEqual([respuesta.ok, respuesta.error], [false, 'interno']);
  assert.equal(cuenta.bloqueado, false);
});

test('responde una entrada por cada clave', () => {
  const cuenta = conAvisos(aviso('vieja'), aviso('otra'));
  const respuesta = cuenta.pedir('sincronizar', {
    config: CONFIG, guardar: [aviso('nueva')], cancelar: ['vieja'], consultar: ['otra', 'nada'],
  });
  assert.equal(respuesta.version, 2);
  assert.deepEqual(respuesta.resultados, [
    { clave: 'nueva', estado: 'programado', detalle: null, enviado_at: null },
    { clave: 'vieja', estado: 'cancelado', detalle: null, enviado_at: null },
    { clave: 'otra', estado: 'programado', detalle: null, enviado_at: null },
    { clave: 'nada', estado: 'desconocido', detalle: null, enviado_at: null },
  ]);
});

// --- La hoja ---

test('guardar dos veces deja una sola fila', () => {
  const cuenta = conAvisos(aviso('a'));
  sincronizar(cuenta, { guardar: [aviso('a')] });
  assert.equal(cuenta.filas().length, 1);
});

test('guardar con otra fecha mueve el aviso', () => {
  const cuenta = conAvisos(aviso('a'));
  sincronizar(cuenta, { guardar: [aviso('a', { fecha: '2027-03-13' })] });
  cuenta.cadaHora(aLas(8));
  assert.equal(cuenta.correos.length, 0);
  cuenta.cadaHora(aLas(8, '2027-03-13'));
  assert.equal(cuenta.correos.length, 1);
});

test('cancelar borra la fila y repetirlo da lo mismo', () => {
  const cuenta = conAvisos(aviso('a'), aviso('b'));
  for (let vez = 0; vez < 2; vez++) {
    assert.equal(sincronizar(cuenta, { cancelar: ['a'] })[0].estado, 'cancelado');
    assert.deepEqual(cuenta.filas().map((fila) => fila.clave), ['b']);
  }
});

test('entran más avisos que las filas de una hoja nueva', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  const muchos = Array.from({ length: 1200 }, (_, i) => aviso(`a${i}`));
  sincronizar(cuenta, { guardar: muchos });
  assert.equal(cuenta.filas().length, 1200);
});

test('vaciar borra lo pendiente y recuerda lo que ya se envió', () => {
  const cuenta = conAvisos(aviso('hoy'), aviso('despues', { fecha: '2027-03-20' }));
  cuenta.cadaHora(aLas(7));
  assert.equal(cuenta.pedir('vaciar').ok, true);
  assert.deepEqual(cuenta.filas().map((fila) => fila.clave), ['hoy']);
  // Si se vuelve a activar el mismo día, no sale de nuevo.
  assert.equal(sincronizar(cuenta, { guardar: [aviso('hoy')] })[0].estado, 'enviado');
  cuenta.cadaHora(aLas(8));
  assert.equal(cuenta.correos.length, 1);
});

// --- Cuándo se envía ---

test('a las 6 no envía, a las 7 sí', () => {
  const cuenta = conAvisos(aviso('a'));
  cuenta.cadaHora(aLas(6));
  assert.equal(cuenta.correos.length, 0);
  cuenta.cadaHora(aLas(7));
  assert.equal(cuenta.correos.length, 1);
  const { estado, enviado_at } = consultar(cuenta, 'a');
  assert.deepEqual([estado, enviado_at], ['enviado', '2027-03-12T10:20:00.000Z']);
  cuenta.cadaHora(aLas(8));
  assert.equal(cuenta.correos.length, 1);
});

test('respeta la hora elegida', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  sincronizar(cuenta, { guardar: [aviso('a')], config: { ...CONFIG, hora: 10 } });
  cuenta.cadaHora(aLas(9));
  assert.equal(cuenta.correos.length, 0);
  cuenta.cadaHora(aLas(10));
  assert.equal(cuenta.correos.length, 1);
});

test('envía solo los de hoy en hora de Argentina', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  sincronizar(cuenta, {
    guardar: [aviso('hoy'), aviso('mañana', { fecha: '2027-03-13' })],
    config: { ...CONFIG, hora: 0 },
  });
  cuenta.cadaHora('2027-03-12T01:30:00Z'); // en Argentina todavía es el 11
  assert.equal(cuenta.correos.length, 0);
  cuenta.cadaHora('2027-03-12T03:30:00Z');
  assert.equal(cuenta.correos.length, 1);
  assert.equal(consultar(cuenta, 'mañana').estado, 'programado');
});

test('si el envío falla, reintenta y a las 20 queda fallido', () => {
  const cuenta = conAvisos(aviso('a'));
  cuenta.fallaElEnvio = true;
  cuenta.cadaHora(aLas(7));
  assert.equal(consultar(cuenta, 'a').estado, 'programado');
  cuenta.fallaElEnvio = false;
  const otra = conAvisos(aviso('a'));
  otra.fallaElEnvio = true;
  for (let hora = 7; hora <= 20; hora++) otra.cadaHora(aLas(hora));
  const { estado, detalle } = consultar(otra, 'a');
  assert.deepEqual([estado, detalle], ['fallido', 'Gmail no pudo enviarlo']);
  otra.fallaElEnvio = false;
  otra.cadaHora(aLas(21));
  assert.equal(otra.correos.length, 0);
  // La primera cuenta se recuperó a la hora siguiente.
  cuenta.cadaHora(aLas(8));
  assert.equal(cuenta.correos.length, 1);
});

test('si falla uno, los demás salen igual', () => {
  const cuenta = conAvisos(aviso('a'), aviso('b', { correo: 'ana@ejemplo.com' }));
  cuenta.alEnviar = () => { cuenta.fallaElEnvio = cuenta.alEnviar.veces++ === 0; };
  cuenta.alEnviar.veces = 0;
  cuenta.cadaHora(aLas(7));
  assert.deepEqual(cuenta.correos.map((correo) => correo.para), ['ana@ejemplo.com']);
  cuenta.cadaHora(aLas(8));
  assert.equal(cuenta.correos.length, 2);
});

test('sin cupo no intenta y reintenta después', () => {
  const cuenta = conAvisos(aviso('a'), aviso('b', { correo: 'ana@ejemplo.com' }));
  cuenta.cupo = 1;
  cuenta.cadaHora(aLas(7));
  assert.equal(cuenta.correos.length, 1);
  cuenta.cadaHora(aLas(20));
  const { estado, detalle } = consultar(cuenta, 'b');
  assert.deepEqual([estado, detalle], ['fallido', 'Se alcanzó el tope diario de Gmail']);
});

test('uno cortado a la mitad queda fallido y no se repite', () => {
  const cuenta = conAvisos(aviso('a'));
  // Google corta la ejecución justo al enviar: no corre ni el catch.
  cuenta.alEnviar = () => {
    cuenta.hojaAlCortar = cuenta.filas();
  };
  cuenta.cadaHora(aLas(7));
  assert.equal(cuenta.hojaAlCortar[0].estado, 'enviando');

  const cortada = conAvisos(aviso('a'));
  const fila = cortada.hojas.Recordatorios;
  const columna = Object.keys(cortada.filas()[0]).indexOf('estado') + 1;
  fila.getRange(2, columna).setValues([['enviando']]);
  // Ni editarlo ese día ni cancelarlo y volver a marcarlo lo manda otra vez.
  assert.equal(sincronizar(cortada, { guardar: [aviso('a')] })[0].estado, 'fallido');
  cortada.cadaHora(aLas(8));
  const { estado, detalle } = consultar(cortada, 'a');
  assert.deepEqual([estado, detalle], ['fallido', 'El envío se interrumpió']);
  sincronizar(cortada, { cancelar: ['a'] });
  sincronizar(cortada, { guardar: [aviso('a', { animal: 'Lunita' })] });
  cortada.cadaHora(aLas(9));
  assert.equal(cortada.correos.length, 0);
});

test('uno de ayer sin enviar queda fallido', () => {
  const cuenta = conAvisos(aviso('a'));
  cuenta.cadaHora(aLas(8, '2027-03-13'));
  assert.equal(cuenta.correos.length, 0);
  const { estado, detalle } = consultar(cuenta, 'a');
  assert.deepEqual([estado, detalle], ['fallido', 'No se pudo enviar ese día']);
});

test('uno fallido se puede volver a programar', () => {
  const cuenta = conAvisos(aviso('a'));
  cuenta.cadaHora(aLas(8, '2027-03-13'));
  const [{ estado, detalle }] =
    sincronizar(cuenta, { guardar: [aviso('a', { fecha: '2027-03-14' })] });
  assert.deepEqual([estado, detalle], ['programado', null]);
  cuenta.cadaHora(aLas(8, '2027-03-14'));
  assert.equal(cuenta.correos.length, 1);
});

test('guardar de nuevo uno ya enviado no lo repite', () => {
  const cuenta = conAvisos(aviso('a'));
  cuenta.cadaHora(aLas(7));
  const [resultado] = sincronizar(cuenta, { guardar: [aviso('a', { animal: 'Lunita' })] });
  assert.equal(resultado.estado, 'enviado');
  cuenta.cadaHora(aLas(8));
  assert.equal(cuenta.correos.length, 1);
  // Con otra fecha es un aviso nuevo.
  sincronizar(cuenta, { guardar: [aviso('a', { fecha: '2027-04-01' })] });
  cuenta.cadaHora(aLas(7, '2027-04-01'));
  assert.equal(cuenta.correos.length, 2);
});

test('cancelar uno ya enviado informa que salió', () => {
  const cuenta = conAvisos(aviso('a'));
  cuenta.cadaHora(aLas(7));
  assert.equal(sincronizar(cuenta, { cancelar: ['a'] })[0].estado, 'enviado');
});

test('al enviar borra correo, cliente y animal', () => {
  const cuenta = conAvisos(aviso('enviado'), aviso('fallido', { fecha: '2027-03-10' }));
  cuenta.cadaHora(aLas(7));
  for (const fila of cuenta.filas()) {
    assert.deepEqual([fila.correo, fila.cliente, fila.animal], ['', '', ''], fila.clave);
  }
});

test('a los 60 días borra la fila', () => {
  const cuenta = conAvisos(aviso('a'));
  cuenta.cadaHora(aLas(7));
  cuenta.cadaHora(aLas(7, '2027-05-11')); // 60 días después
  assert.equal(cuenta.filas().length, 1);
  cuenta.cadaHora(aLas(7, '2027-05-12'));
  assert.equal(cuenta.filas().length, 0);
});

// --- Nombres raros ---

test('un nombre que empieza con = se guarda y se envía como texto', () => {
  for (const nombre of ['=HYPERLINK("http://x")', '+Luna', '-Luna', '@Luna', "'Luna", 'A & "B"']) {
    const cuenta = conAvisos(aviso('a', { animal: nombre }));
    // Una segunda escritura de la misma hoja tampoco lo cambia.
    sincronizar(cuenta, { guardar: [aviso('b', { fecha: '2027-05-01' })] });
    assert.equal(cuenta.filas()[0].animal, nombre);
    cuenta.cadaHora(aLas(7));
    assert.ok(cuenta.correos[0].cuerpo.includes(`  • ${nombre}: vacunación`), nombre);
  }
});

test('un nombre con salto de línea no rompe el asunto', () => {
  const cuenta = conAvisos(aviso('a', { animal: 'Luna\r\nBella' }));
  cuenta.cadaHora(aLas(7));
  assert.equal(
    cuenta.correos[0].asunto, 'Recordatorio: hoy Luna Bella tiene cuidados pendientes');
});

// --- Instalación ---

test('instalar dos veces deja un solo disparador', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  cuenta.instalar();
  cuenta.instalar();
  assert.deepEqual(
    cuenta.disparadores.map((uno) => [uno.getHandlerFunction(), uno.horas]), [['cadaHora', 1]]);
});

test('instalar es la primera función, la que el editor deja elegida', () => {
  const fuente = require('node:fs').readFileSync(
    require('node:path').join(__dirname, '../../src/docvet/correo/recordatorios.gs'), 'utf8');
  assert.equal(/^function (\w+)/m.exec(fuente)[1], 'instalar');
});

// --- El correo ---

const CUERPO = `Hola María:

Le recordamos que hoy, 12/03/2027, corresponde:

  • Luna: vacunación
  • Luna: tratamiento contra pulgas y garrapatas

Ante cualquier duda puede responder este correo o llamar al 351 555-1234.

Veterinaria San Roque`;

test('correo con un animal', () => {
  const cuenta = conAvisos(
    aviso('a'), aviso('b', { motivo: 'tratamiento contra pulgas y garrapatas' }));
  cuenta.cadaHora(aLas(7));
  assert.deepEqual(cuenta.correos, [{
    para: 'maria@ejemplo.com',
    asunto: 'Recordatorio: hoy Luna tiene cuidados pendientes',
    cuerpo: CUERPO,
    nombre: 'Veterinaria San Roque',
  }]);
});

test('dos avisos iguales van en un solo renglón', () => {
  const cuenta = conAvisos(aviso('a'), aviso('b'));
  cuenta.cadaHora(aLas(7));
  assert.equal(cuenta.correos[0].cuerpo.split('Luna: vacunación').length, 2);
});

test('asunto con varios animales', () => {
  const cuenta = conAvisos(aviso('a'), aviso('b', { animal: 'Toto' }));
  cuenta.cadaHora(aLas(7));
  assert.equal(
    cuenta.correos[0].asunto, 'Recordatorio: hoy sus mascotas tienen cuidados pendientes');
});

test('junta los avisos del mismo correo, sin distinguir mayúsculas', () => {
  const cuenta = conAvisos(
    aviso('a'), aviso('b', { correo: 'Maria@Ejemplo.com', motivo: 'control veterinario' }),
    aviso('c', { correo: 'ana@ejemplo.com' }));
  cuenta.cadaHora(aLas(7));
  assert.equal(cuenta.correos.length, 2);
  assert.ok(cuenta.correos[0].cuerpo.startsWith('Hola María:'));
  assert.ok(cuenta.correos[0].cuerpo.includes('Luna: control veterinario'));
});

test('dos clientes con el mismo correo', () => {
  const cuenta = conAvisos(aviso('a'), aviso('b', { cliente: 'Juan', animal: 'Toto' }));
  cuenta.cadaHora(aLas(7));
  assert.equal(cuenta.correos.length, 1);
  assert.ok(cuenta.correos[0].cuerpo.startsWith('Hola:\n'));
});

test('sin teléfono', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  sincronizar(cuenta, { guardar: [aviso('a')], config: { ...CONFIG, telefono: null } });
  cuenta.cadaHora(aLas(7));
  assert.ok(cuenta.correos[0].cuerpo.includes(
    '\n\nAnte cualquier duda puede responder este correo.\n\n'));
});

test('el correo de prueba llega a la dirección indicada', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  const respuesta = cuenta.pedir('prueba', { correo: 'dueno@ejemplo.com', config: CONFIG });
  assert.deepEqual(respuesta, { ok: true, version: 2 });
  assert.deepEqual(
    cuenta.correos.map((correo) => [correo.para, correo.nombre]),
    [['dueno@ejemplo.com', 'Veterinaria San Roque']]);
});

test('si la prueba no sale, lo informa', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  cuenta.fallaElEnvio = true;
  assert.equal(
    cuenta.pedir('prueba', { correo: 'dueno@ejemplo.com', config: CONFIG }).error, 'interno');
});


// --- Copias de seguridad ---

const sha256 = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');

function respaldar(cuenta, nombre, bytes, cambios = {}) {
  return cuenta.pedir('respaldo', {
    nombre, contenido: Buffer.from(bytes).toString('base64'), sha256: sha256(bytes), ...cambios,
  });
}

test('respaldo guarda el archivo en la carpeta y responde la versión 2', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  const bytes = Buffer.from([0, 1, 2, 250, 255]);
  const nombre = 'docvet-2027-03-11-1200-abc.zip';
  assert.deepEqual(respaldar(cuenta, nombre, bytes), { ok: true, version: 2, archivo: nombre });
  const archivos = cuenta.carpeta('Respaldos DocVet');
  assert.equal(archivos.length, 1);
  assert.equal(archivos[0].nombre, nombre);
  assert.deepEqual(archivos[0].bytes, bytes);
  assert.equal(archivos[0].tipo, 'application/zip');
});

test('respaldo crea la carpeta si no existe', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  assert.deepEqual(cuenta.carpetas, []);
  respaldar(cuenta, 'docvet-2027-03-11-1200-a.zip', 'uno');
  respaldar(cuenta, 'docvet-2027-03-12-1200-a.zip', 'dos');
  assert.deepEqual(cuenta.carpetas.map((c) => c.nombre), ['Respaldos DocVet']);
  assert.equal(cuenta.carpeta('Respaldos DocVet').length, 2);
});

test('respaldo rechaza un hash distinto', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  const respuesta = respaldar(cuenta, 'a.zip', 'uno', { sha256: sha256('otro') });
  assert.deepEqual(respuesta, { ok: false, error: 'pedido', detalle: 'Hash distinto' });
  assert.deepEqual(cuenta.carpetas, []);
});

test('respaldo deja solo las 30 más recientes y manda el resto a la papelera', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  const nombre = (n) => `docvet-2027-01-${String(n).padStart(2, '0')}-0800-abc.zip`;
  for (let n = 1; n <= 31; n++) respaldar(cuenta, nombre(n), `copia ${n}`);
  cuenta.carpetas.push({ nombre: 'Otra', archivos: [{ nombre: 'a.zip', enPapelera: false }] });
  const archivos = cuenta.carpeta('Respaldos DocVet');
  assert.deepEqual(
    archivos.filter((a) => a.enPapelera).map((a) => a.nombre), [nombre(1)]);
  respaldar(cuenta, 'docvet-2027-02-01-0800-abc.zip', 'nueva'); // llega una más
  assert.deepEqual(
    archivos.filter((a) => a.enPapelera).map((a) => a.nombre), [nombre(1), nombre(2)]);
  assert.equal(archivos.filter((a) => !a.enPapelera).length, 30);
  assert.equal(cuenta.carpetas[1].archivos[0].enPapelera, false);
});

test('respaldo exige la clave', () => {
  const cuenta = cuentaFalsa(LA_VISPERA);
  const respuesta = cuenta.recibir(JSON.stringify({
    clave_secreta: 'otra', accion: 'respaldo', nombre: 'a.zip',
    contenido: Buffer.from('x').toString('base64'), sha256: sha256('x'),
  }));
  assert.deepEqual([respuesta.ok, respuesta.error], [false, 'clave']);
  assert.deepEqual(cuenta.carpetas, []);
});
