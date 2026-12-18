// Los servicios de Google que usa recordatorios.gs, en memoria y con un reloj fijo.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const crypto = require('node:crypto');

const RUTA = path.join(__dirname, '../../src/docvet/correo/recordatorios.gs');
const CLAVE = 'clave-de-prueba';

class RangoFalso {
  constructor(hoja, fila, columna, filas, columnas) {
    if (fila + filas - 1 > hoja.maximo) throw new Error('El rango está fuera de la hoja');
    if (filas < 1 || columnas < 1) throw new Error('El rango está vacío');
    Object.assign(this, { hoja, fila, columna, filas, columnas });
  }
  _recorrer(accion) {
    for (let f = 0; f < this.filas; f++) {
      for (let c = 0; c < this.columnas; c++) {
        accion(this.hoja._celda(this.fila + f, this.columna + c), f, c);
      }
    }
    return this;
  }
  setNumberFormat(formato) {
    return this._recorrer((celda) => { celda.formato = formato; });
  }
  setValues(valores) {
    if (valores.length !== this.filas || valores[0].length !== this.columnas) {
      throw new Error('La cantidad de datos no coincide con el rango');
    }
    return this._recorrer((celda, f, c) => {
      const valor = String(valores[f][c]);
      // Como en Google: el apóstrofo inicial marca texto y no queda en el valor.
      if (valor.startsWith("'")) celda.valor = valor.slice(1);
      else if (/^[=+\-@]/.test(valor)) celda.valor = '#ERROR!';
      else if (celda.formato !== '@' && /^\d{4}-\d{2}-\d{2}/.test(valor)) celda.valor = 'fecha';
      else celda.valor = valor;
    });
  }
  getDisplayValues() {
    const valores = Array.from({ length: this.filas }, () => []);
    this._recorrer((celda, f) => valores[f].push(celda.valor));
    return valores;
  }
  clearContent() {
    return this._recorrer((celda) => { celda.valor = ''; });
  }
}

class HojaFalsa {
  constructor() {
    this.celdas = new Map();
    this.maximo = 1000;
  }
  _celda(fila, columna) {
    const clave = `${fila},${columna}`;
    if (!this.celdas.has(clave)) this.celdas.set(clave, { valor: '', formato: 'General' });
    return this.celdas.get(clave);
  }
  getRange(fila, columna, filas = 1, columnas = 1) {
    return new RangoFalso(this, fila, columna, filas, columnas);
  }
  getLastRow() {
    let ultima = 0;
    for (const [clave, celda] of this.celdas) {
      if (celda.valor !== '') ultima = Math.max(ultima, Number(clave.split(',')[0]));
    }
    return ultima;
  }
  getMaxRows() { return this.maximo; }
  insertRowsAfter(_fila, cantidad) { this.maximo += cantidad; }
  setFrozenRows() {}
}

/** Carga el script en una cuenta nueva. `ahora` es una fecha ISO con su zona. */
function cuentaFalsa(ahora) {
  const cuenta = {
    ahora: new Date(ahora),
    correos: [],
    cupo: 100,
    fallaElEnvio: false,
    alEnviar: null,
    disparadores: [],
    propiedades: {},
    hojas: {},
    bloqueado: false,
    carpetas: [],
  };
  class Reloj extends Date {
    constructor(...datos) { super(...(datos.length ? datos : [cuenta.ahora.getTime()])); }
    static now() { return cuenta.ahora.getTime(); }
  }
  const bloqueo = {
    waitLock() {
      if (cuenta.bloqueado) throw new Error('No se pudo tomar el bloqueo');
      cuenta.bloqueado = true;
    },
    releaseLock() { cuenta.bloqueado = false; },
  };
  const exigirBloqueo = () => {
    if (!cuenta.bloqueado) throw new Error('Se tocó la hoja sin tomar el bloqueo');
  };
  const carpetaDeDrive = (carpeta) => ({
    createFile(blob) {
      exigirBloqueo();
      carpeta.archivos.push({ ...blob, enPapelera: false });
      return blob;
    },
    getFiles() {
      const vivos = carpeta.archivos.filter((archivo) => !archivo.enPapelera);
      let i = 0;
      return {
        hasNext: () => i < vivos.length,
        next() {
          const archivo = vivos[i++];
          return {
            getName: () => archivo.nombre,
            setTrashed: (valor) => { archivo.enPapelera = valor; },
          };
        },
      };
    },
  });
  const contexto = vm.createContext({
    Date: Reloj,
    console,
    SpreadsheetApp: {
      getActiveSpreadsheet: () => ({
        getSheetByName: (nombre) => { exigirBloqueo(); return cuenta.hojas[nombre] || null; },
        insertSheet: (nombre) => (cuenta.hojas[nombre] = new HojaFalsa()),
      }),
      flush() {},
    },
    MailApp: {
      getRemainingDailyQuota: () => cuenta.cupo,
      sendEmail(para, asunto, cuerpo, opciones) {
        if (cuenta.alEnviar) cuenta.alEnviar();
        if (cuenta.fallaElEnvio) throw new Error('Servicio no disponible');
        if (/[\r\n]/.test(asunto)) throw new Error('Asunto inválido');
        cuenta.cupo -= 1;
        cuenta.correos.push({ para, asunto, cuerpo, nombre: opciones.name });
      },
    },
    LockService: { getScriptLock: () => bloqueo },
    PropertiesService: {
      getScriptProperties: () => ({
        getProperty: (clave) => cuenta.propiedades[clave] ?? null,
        setProperty: (clave, valor) => { cuenta.propiedades[clave] = valor; },
      }),
    },
    ContentService: {
      MimeType: { JSON: 'application/json' },
      createTextOutput: (texto) => ({ texto, setMimeType(tipo) { this.tipo = tipo; return this; } }),
    },
    ScriptApp: {
      getProjectTriggers: () => [...cuenta.disparadores],
      deleteTrigger: (viejo) => {
        cuenta.disparadores = cuenta.disparadores.filter((uno) => uno !== viejo);
      },
      newTrigger: (funcion) => ({
        timeBased: () => ({
          everyHours: (horas) => ({
            create: () => cuenta.disparadores.push({ horas, getHandlerFunction: () => funcion }),
          }),
        }),
      }),
    },
    DriveApp: {
      getFoldersByName(nombre) {
        const halladas = cuenta.carpetas.filter((carpeta) => carpeta.nombre === nombre);
        let i = 0;
        return {
          hasNext: () => i < halladas.length,
          next: () => carpetaDeDrive(halladas[i++]),
        };
      },
      createFolder(nombre) {
        const carpeta = { nombre, archivos: [] };
        cuenta.carpetas.push(carpeta);
        return carpetaDeDrive(carpeta);
      },
    },
    Utilities: {
      DigestAlgorithm: { SHA_256: 'SHA_256' },
      base64Decode: (texto) => [...Buffer.from(texto, 'base64')].map((b) => (b > 127 ? b - 256 : b)),
      // Como en Google, los bytes van con signo.
      computeDigest(algoritmo, bytes) {
        if (algoritmo !== 'SHA_256') throw new Error(`Algoritmo sin simular: ${algoritmo}`);
        const resumen = crypto.createHash('sha256').update(Buffer.from(bytes)).digest();
        return [...resumen].map((b) => (b > 127 ? b - 256 : b));
      },
      newBlob: (bytes, tipo, nombre) => ({ bytes: Buffer.from(bytes), tipo, nombre }),
      formatDate(fecha, zona, formato) {
        const partes = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
          timeZone: zona, year: 'numeric', month: '2-digit', day: '2-digit',
          hour: '2-digit', hourCycle: 'h23',
        }).formatToParts(fecha).map(({ type, value }) => [type, value]));
        if (formato === 'yyyy-MM-dd') return `${partes.year}-${partes.month}-${partes.day}`;
        if (formato === 'H') return String(Number(partes.hour));
        throw new Error(`Formato sin simular: ${formato}`);
      },
    },
  });
  const fuente = fs.readFileSync(RUTA, 'utf8').replace('__CLAVE_SECRETA__', CLAVE);
  vm.runInContext(fuente, contexto);

  cuenta.recibir = (texto) => {
    const salida = contexto.doPost({ postData: { contents: texto } });
    if (salida.tipo !== 'application/json') throw new Error('La respuesta no es JSON');
    return JSON.parse(salida.texto);
  };
  cuenta.pedir = (accion, datos = {}) =>
    cuenta.recibir(JSON.stringify({ clave_secreta: CLAVE, accion, ...datos }));
  cuenta.cadaHora = (cuando) => {
    if (cuando) cuenta.ahora = new Date(cuando);
    contexto.cadaHora();
  };
  /** Los archivos de la carpeta, incluidos los de la papelera. */
  cuenta.carpeta = (nombre) => cuenta.carpetas.find((c) => c.nombre === nombre).archivos;
  cuenta.instalar = () => contexto.instalar();
  /** Las filas de la hoja como objetos, según su encabezado. */
  cuenta.filas = () => {
    const hoja = cuenta.hojas.Recordatorios;
    if (!hoja || hoja.getLastRow() < 2) return [];
    const [titulos, ...filas] = hoja.getRange(1, 1, hoja.getLastRow(), 9).getDisplayValues();
    return filas.map((fila) => Object.fromEntries(fila.map((v, i) => [titulos[i], v])));
  };
  return cuenta;
}

module.exports = { cuentaFalsa, CLAVE };
