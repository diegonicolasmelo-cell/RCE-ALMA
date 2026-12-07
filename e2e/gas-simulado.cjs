/**
 * Un Google Apps Script de mentira para probar el Codigo.gs REAL en Node: hojas en
 * memoria, propiedades, candado, digestos y las salidas de HtmlService/ContentService.
 * No reemplaza el ensayo contra Google, pero corre las mismas funciones del servidor.
 */
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const crypto = require("node:crypto");

function crearHoja(nombre, contar = () => {}) {
  const filas = [];
  const ancho = () => filas.reduce((m, f) => Math.max(m, f.length), 0);
  const rango = (fila, col, nf = 1, nc = 1) => ({
    getValues: () => {
      const valores = Array.from({ length: nf }, (_, i) => Array.from({ length: nc }, (_, j) => (filas[fila - 1 + i] ?? [])[col - 1 + j] ?? ""));
      contar(nombre, nf * nc, valores);
      return valores;
    },
    setValues: (vals) => {
      vals.forEach((v, i) => {
        const r = (filas[fila - 1 + i] ??= []);
        v.forEach((x, j) => (r[col - 1 + j] = x));
      });
    },
    getValue: () => (filas[fila - 1] ?? [])[col - 1] ?? "",
    setValue: (x) => {
      const r = (filas[fila - 1] ??= []);
      r[col - 1] = x;
    }
  });
  return {
    nombre,
    filas,
    getName: () => nombre,
    getLastRow: () => filas.length,
    appendRow: (r) => filas.push([...r]),
    getRange: rango,
    getDataRange: () => rango(1, 1, filas.length, ancho()),
    deleteRow: (i) => filas.splice(i - 1, 1),
    deleteRows: (i, n) => filas.splice(i - 1, n),
    clear: () => filas.splice(0, filas.length),
    setFrozenRows: () => {}
  };
}

/** `codigo`: otra version del servidor (para medir antes/despues); por defecto, el Codigo.gs del repo. */
function crearAppsScriptSimulado({ codigo: rutaCodigo } = {}) {
  const hojas = new Map();
  /** Celdas, caracteres y llamadas getValues por hoja (para medir lo que cuesta cada llamada). */
  const lecturas = { celdas: new Map(), caracteres: new Map(), llamadas: new Map() };
  const contar = (nombre, n, valores) => {
    const sumar = (m, x) => m.set(nombre, (m.get(nombre) ?? 0) + x);
    sumar(lecturas.celdas, n);
    sumar(lecturas.caracteres, valores.reduce((t, f) => t + f.reduce((u, v) => u + String(v).length, 0), 0));
    sumar(lecturas.llamadas, 1);
  };
  const propiedades = new Map();
  const libro = {
    getSheetByName: (n) => hojas.get(n) ?? null,
    insertSheet: (n) => {
      const h = crearHoja(n, contar);
      hojas.set(n, h);
      return h;
    }
  };
  // CacheService con el tope real de Google (100 KB por valor); sin vencimiento: las pruebas lo vacian a mano.
  const cache = new Map();
  const TOPE_CACHE = 100 * 1024;
  const guardarEnCache = (k, v) => {
    if (String(v).length > TOPE_CACHE) throw new Error("Argumento demasiado grande: value");
    cache.set(k, String(v));
  };
  const cacheScript = {
    get: (k) => (cache.has(k) ? cache.get(k) : null),
    getAll: (ks) => Object.fromEntries(ks.filter((k) => cache.has(k)).map((k) => [k, cache.get(k)])),
    put: (k, v) => guardarEnCache(k, v),
    putAll: (o) => Object.entries(o).forEach(([k, v]) => guardarEnCache(k, v)),
    remove: (k) => cache.delete(k),
    removeAll: (ks) => ks.forEach((k) => cache.delete(k))
  };
  const salidaTexto = (texto) => ({ texto, setMimeType() { return this; } });
  const global = {
    SpreadsheetApp: { getActiveSpreadsheet: () => libro },
    PropertiesService: {
      getScriptProperties: () => ({
        getProperty: (k) => (propiedades.has(k) ? propiedades.get(k) : null),
        setProperty: (k, v) => propiedades.set(k, String(v)),
        deleteProperty: (k) => propiedades.delete(k)
      })
    },
    CacheService: { getScriptCache: () => cacheScript },
    LockService: { getScriptLock: () => ({ tryLock: () => true, waitLock: () => {}, releaseLock: () => {} }) },
    Utilities: {
      DigestAlgorithm: { SHA_256: "sha256" },
      computeDigest: (_alg, texto) => [...crypto.createHash("sha256").update(String(texto), "utf8").digest()].map((b) => (b > 127 ? b - 256 : b)),
      base64Encode: (bytes) => Buffer.from(bytes.map((b) => b & 255)).toString("base64"),
      getUuid: () => crypto.randomUUID()
    },
    Logger: { log: () => {} },
    ContentService: { MimeType: { JSON: "json" }, createTextOutput: salidaTexto },
    HtmlService: {
      createHtmlOutputFromFile: (archivo) => {
        const salida = { archivo, titulo: null, metas: {}, setTitle(t) { this.titulo = t; return this; }, addMetaTag(k, v) { this.metas[k] = v; return this; } };
        return salida;
      }
    },
    JSON,
    Date,
    String,
    Object,
    Boolean,
    Math
  };
  const ctx = vm.createContext(global);
  const codigo = fs.readFileSync(rutaCodigo ?? path.join(__dirname, "..", "backend", "apps-script", "Codigo.gs"), "utf8");
  vm.runInContext(codigo, ctx, { filename: "Codigo.gs" });
  const llamar = (fn, ...args) => ctx[fn](...args);
  return { llamar, hojas, propiedades, cache, lecturas, ctx };
}

module.exports = { crearAppsScriptSimulado };
