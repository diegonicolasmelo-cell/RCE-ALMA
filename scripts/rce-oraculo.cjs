#!/usr/bin/env node
/**
 * Oráculo de paridad del bloque 2 (la pantalla del RCE-KINE: `api(accion, datos, token)` de v2/api.gs).
 *
 * Ejecuta los .gs REALES de Diego con el simulador de Diego (build/sim/sim_srv.js, hojas en memoria) más los .gs
 * que el simulador no carga y que la familia necesita, reproduce guiones de datos INVENTADOS y graba qué respondió
 * cada paso y qué quedó guardado. Las grabaciones son la especificación que debe reproducir el lado Django.
 *
 *   node scripts/rce-oraculo.cjs grabar [familia [nombre…]]     regenera servidor/paridad/rce/<familia>/grabaciones/
 *   node scripts/rce-oraculo.cjs comprobar [familia [nombre…]]  vuelve a ejecutar y falla (código 1) si algo difiere
 *   node scripts/rce-oraculo.cjs ver <familia> <nombre>          resumen legible por paso
 *
 * Sin familia recorre todas las carpetas de servidor/paridad/rce/. El código de Diego se lee de RCE_KINE_DIR (por
 * defecto ~/Developer/RCE-KINE); no se copia aquí ni se modifica. Formato y reglas: servidor/paridad/rce/LEEME.md.
 */
"use strict";

// La zona del proyecto de Apps Script (appsscript.json). Tiene que ir antes de crear cualquier fecha.
process.env.TZ = "America/Santiago";

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");
const { execFileSync } = require("node:child_process");

const RAIZ = path.join(__dirname, "..");
const BASE = path.join(RAIZ, "servidor", "paridad", "rce");
const KINE = process.env.RCE_KINE_DIR || path.join(os.homedir(), "Developer", "RCE-KINE");
const SIM_PATH = path.join(KINE, "build", "sim", "sim_srv.js");
const V2 = path.join(KINE, "v2");
const ZONA = "America/Santiago";

// .gs que el simulador no carga. infra_lock.gs, infra_log.gs e infra_auth.gs reemplazan los dobles del simulador
// (conLock sin candado, auditar con columnas inventadas, autorizar que deja pasar a cualquiera) por los reales.
const EXTRA_GS = ["infra_lock.gs", "infra_log.gs", "infra_auth.gs", "svc_plantillas.gs", "svc_notificaciones.gs",
  "svc_docs.gs", "svc_gsa.gs", "svc_indicadores_celular.gs"];
// svc_indicadores_celular.gs (7.28, familia 2i): _indFuente e _indicadoresDesdeCelular; sin él calcularIndicadores
// responde siempre `fuente: "EVOLUCION"`. Los commits anteriores de RCE-KINE no lo traen: se carga solo si existe.
const EXTRA_GS_SI_EXISTE = new Set(["svc_indicadores_celular.gs"]);
// Funciones sueltas de archivos que no se cargan enteros (mantenimiento.gs trae utilidades de editor).
// svc_gsa.gs: solo gsaDeEpisodio, que obtenerHistorialPaciente llama si existe (familia 2e; el resto de la hoja de
// gases es la familia 2j; la importación por PDF desde Drive la retiró Diego en la 7.29).
const EXTRA_FUNCIONES = { "mantenimiento.gs": ["_cierreDatosAnio", "avisoCierreAnio"], "svc_gsa.gs": ["gsaDeEpisodio"] };
// svc_rem_plantilla.gs (familia 2i-2): solo constantes. Sus `const` se cargan como `var` para que queden globales y
// generarREM (evaluado por el simulador en otro eval) las vea.
const PLANTILLA_REM = "svc_rem_plantilla.gs";
// Hojas que siempre se vuelcan al final (además, cualquier otra que haya cambiado).
const HOJAS_SIEMPRE = ["CONFIG", "AUDIT_LOG", "NOTIFICACIONES"];

// ─────────────────────────────────────────────────────────────────────────────
// Reloj: el SIM de Diego manda; Date y Date.now() lo siguen (en hora de Santiago).
// ─────────────────────────────────────────────────────────────────────────────
const RealDate = Date;
let SIM = { fecha: "2026-07-01", hora: "10:00:00" };
function ahoraMs() { return new RealDate(SIM.fecha + "T" + SIM.hora).getTime(); }
class FechaSim extends RealDate {
  constructor(...a) { if (a.length === 0) super(ahoraMs()); else super(...a); }
  static now() { return ahoraMs(); }
}
FechaSim.UTC = RealDate.UTC;
FechaSim.parse = RealDate.parse;
global.Date = FechaSim;

function fijarReloj(r) {
  if (!r) return;
  if (r.fecha) SIM.fecha = String(r.fecha);
  if (r.hora) SIM.hora = /^\d{2}:\d{2}$/.test(r.hora) ? r.hora + ":00" : String(r.hora);
}

function partes(d, tz) {
  const f = new Intl.DateTimeFormat("en-CA", { timeZone: tz || ZONA, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23", weekday: "short" });
  const o = {};
  f.formatToParts(d).forEach((p) => { o[p.type] = p.value; });
  return o;
}
function formatDate(d, tz, fmt) {
  const p = partes(d, tz);
  const ms = String(new RealDate(d.getTime()).getUTCMilliseconds()).padStart(3, "0");
  return String(fmt).replace(/'([^']*)'|yyyy|MM|dd|HH|mm|ss|SSS|EEE/g, (m, lit) => {
    if (lit !== undefined) return lit;
    switch (m) {
      case "yyyy": return p.year; case "MM": return p.month; case "dd": return p.day;
      case "HH": return p.hour; case "mm": return p.minute; case "ss": return p.second; case "SSS": return ms;
      case "EEE": return p.weekday;
      default: return m;
    }
  });
}

// Candado: siempre se obtiene, salvo los intentos que el paso declare en "candadoFalla" (contados desde 1).
const CANDADO = { intentos: 0, fallas: new Set() };
function intentoCandado() { CANDADO.intentos++; return !CANDADO.fallas.has(CANDADO.intentos); }

let CUENTA_ID = 0;
function idSim() { CUENTA_ID++; return "IDSIM" + String(CUENTA_ID).padStart(4, "0") + "Z"; }
function aleatorio(semilla) {   // mulberry32: Math.random reproducible
  let a = semilla >>> 0;
  return function () { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const RANDOM_REAL = Math.random;

// ─────────────────────────────────────────────────────────────────────────────
// Carga del código de Diego (fresca por escenario)
// ─────────────────────────────────────────────────────────────────────────────
let ESQUEMA = null;
function esquema() {
  if (ESQUEMA) return ESQUEMA;
  const src = fs.readFileSync(path.join(V2, "esquema.gs"), "utf8") + "\n;ESQUEMA";
  ESQUEMA = vm.runInNewContext(src, {}, { filename: "esquema.gs" });
  return ESQUEMA;
}

/** El texto de `function nombre(...) {...}` de un archivo (llaves balanceadas; las funciones elegidas no tienen
 *  llaves dentro de textos). */
function extraerFuncion(fuente, nombre) {
  const i = fuente.indexOf("function " + nombre + "(");
  if (i === -1) throw new Error("oráculo: no encuentro " + nombre);
  let j = fuente.indexOf("{", i), prof = 0;
  for (; j < fuente.length; j++) {
    if (fuente[j] === "{") prof++;
    else if (fuente[j] === "}" && --prof === 0) return fuente.slice(i, j + 1);
  }
  throw new Error("oráculo: llaves sin cerrar en " + nombre);
}

// Tokens de Google inventados del escenario: {token: {email, aud, verificado, expMin, name}}.
let TOKENS = {};
function tokeninfo(url) {
  const m = /[?&]id_token=([^&]*)/.exec(String(url));
  const t = m ? decodeURIComponent(m[1]) : "";
  const c = TOKENS[t];
  if (!c) return { getResponseCode: () => 400, getContentText: () => '{"error":"invalid_token"}' };
  const cuerpo = { aud: c.aud, email: c.email, email_verified: c.verificado === false ? "false" : "true",
    exp: String(Math.floor(Date.now() / 1000) + 60 * (c.expMin === undefined ? 60 : c.expMin)), name: c.name || "" };
  return { getResponseCode: () => 200, getContentText: () => JSON.stringify(cuerpo) };
}

function cargar() {
  delete require.cache[require.resolve(SIM_PATH)];
  const S = require(SIM_PATH);
  SIM = S.SIM;
  CUENTA_ID = 0;
  Math.random = aleatorio(20261210);
  const U = global.Utilities;
  U.getUuid = () => idSim();
  U.formatDate = (d, tz, f) => formatDate(d, tz, f);
  U.base64EncodeWebSafe = (b) => Buffer.from(Array.isArray(b) ? b.map((x) => x & 255) : Buffer.from(String(b)))
    .toString("base64").replace(/\+/g, "-").replace(/\//g, "_");
  global.LockService = { getScriptLock: () => ({
    tryLock: () => intentoCandado(),
    waitLock: () => { if (!intentoCandado()) throw new Error("Lock timeout: another process was holding the lock for too long."); },
    releaseLock: () => {}, hasLock: () => true,
  }) };
  global.UrlFetchApp = { fetch: (url) => tokeninfo(url) };
  global.Logger = { log: () => {} };
  // `const ERR` vive en el eval del simulador y no se ve desde este: se expone el mismo objeto de infra_respuesta.gs.
  global.ERR = vm.runInNewContext(fs.readFileSync(path.join(V2, "infra_respuesta.gs"), "utf8") + "\n;ERR", {});
  const codigo = EXTRA_GS.filter((f) => !EXTRA_GS_SI_EXISTE.has(f) || fs.existsSync(path.join(V2, f)))
    .map((f) => fs.readFileSync(path.join(V2, f), "utf8"));
  for (const archivo of Object.keys(EXTRA_FUNCIONES)) {
    const fuente = fs.readFileSync(path.join(V2, archivo), "utf8");
    EXTRA_FUNCIONES[archivo].forEach((n) => codigo.push(extraerFuncion(fuente, n)));
  }
  (0, eval)(codigo.join("\n;\n"));
  (0, eval)(fs.readFileSync(path.join(V2, PLANTILLA_REM), "utf8").replace(/^const /gm, "var "));
  global.uid = (p) => (p || "ID") + "_" + idSim();
  // COL (esquema.gs, «derivados»): el simulador no carga esquema.gs y desegresarPaciente lo lee (familia 2c).
  global.COL = {};
  const E = esquema();
  Object.keys(E).forEach((h) => { const m = {}; E[h].cols.forEach((c, i) => { m[c[0]] = i + 1; }); global.COL[h] = m; });
  // En producción repoLeerTodos/repoLeerFiltrado arman objetos nuevos desde la hoja; el simulador devuelve las filas
  // vivas y obtenerTodasLasCamas las muta (OCUPADA, DIA_ESTADIA…). Aquí se devuelven copias, como en Apps Script.
  const leerTodos = global.repoLeerTodos, leerFiltrado = global.repoLeerFiltrado;
  global.repoLeerTodos = (...a) => leerTodos(...a).map((r) => Object.assign({}, r));
  global.repoLeerFiltrado = (...a) => leerFiltrado(...a).map((r) => Object.assign({}, r));
  return S;
}

// ─────────────────────────────────────────────────────────────────────────────
// Hojas del celular (escenarios con "movil": true; familia 2b, unir estadías de 0b22283)
// ─────────────────────────────────────────────────────────────────────────────
// COORD_MOVIL_DUPLICADOS / COORD_MOVIL_UNIR (svc_movil_unir.gs) leen y reescriben las hojas MOVIL_* con
// SpreadsheetApp, que el simulador no tiene. Solo en esos escenarios se carga svc_movil_unir.gs entero, de
// svc_movil.gs las piezas que usa (mov_HOJAS, mov_hojaPorNombre, mov_borrarFilas_, mov_registrarAuditoria) y un libro
// en memoria con las 5 hojas y sus encabezados. Los demás escenarios no cambian.
const HOJAS_MOVIL = { MOVIL_EPISODIOS: ["id", "episodioId", "registradoEn", "json"],
  MOVIL_CONTROLES: ["id", "episodioId", "registradoEn", "json"], MOVIL_EVENTOS: ["id", "episodioId", "registradoEn", "json"],
  MOVIL_APK: ["id", "episodioId", "registradoEn", "json"], MOVIL_AUDITORIA: ["registradoEn", "usuario", "accion", "detalle"] };
class RangoMovil {
  constructor(hoja, fila, col, nf, nc) { Object.assign(this, { hoja, fila, col, nf: nf || 1, nc: nc || 1 }); }
  getValues() {
    const out = [];
    for (let i = 0; i < this.nf; i++) {
      const f = this.hoja.filas[this.fila - 1 + i] || [];
      const r = [];
      for (let j = 0; j < this.nc; j++) { const v = f[this.col - 1 + j]; r.push(v === undefined || v === null ? "" : v); }
      out.push(r);
    }
    return out;
  }
  setValues(m) {
    if (!Array.isArray(m) || m.length !== this.nf || m.some((r) => !Array.isArray(r) || r.length !== this.nc)) {
      throw new Error("The number of rows/columns in the data does not match the range (" + this.hoja.nombre + ")");
    }
    for (let i = 0; i < this.nf; i++) {
      const idx = this.fila - 1 + i;
      while (this.hoja.filas.length <= idx) this.hoja.filas.push([]);
      const f = this.hoja.filas[idx];
      for (let j = 0; j < this.nc; j++) {
        while (f.length < this.col - 1 + j) f.push("");
        f[this.col - 1 + j] = m[i][j] === undefined || m[i][j] === null ? "" : m[i][j];
      }
    }
    return this;
  }
}
class HojaMovil {
  constructor(nombre, cab) { this.nombre = nombre; this.filas = [cab.slice()]; }
  getName() { return this.nombre; }
  getLastRow() {
    let n = this.filas.length;
    while (n > 0 && this.filas[n - 1].every((v) => v === "" || v === undefined || v === null)) n--;
    return n;
  }
  getLastColumn() { return this.filas.reduce((a, f) => Math.max(a, f.length), 0); }
  getRange(fila, col, nf, nc) { return new RangoMovil(this, fila, col, nf, nc); }
  appendRow(v) { this.filas.length = this.getLastRow(); this.filas.push(v.map((x) => (x === undefined || x === null ? "" : x))); return this; }
  deleteRows(i, n) { this.filas.splice(i - 1, n); }
  deleteRow(i) { this.filas.splice(i - 1, 1); }
}
let LIBRO_MOVIL = null;
function cargarMovil() {
  const hojas = new Map();
  Object.keys(HOJAS_MOVIL).forEach((n) => hojas.set(n, new HojaMovil(n, HOJAS_MOVIL[n])));
  LIBRO_MOVIL = { hojas, getSheetByName: (n) => hojas.get(n) || null, flush: () => {} };
  const fuente = fs.readFileSync(path.join(V2, "svc_movil.gs"), "utf8");
  const m = /var mov_HOJAS = \{[^}]*\};/.exec(fuente);
  if (!m) throw new Error("oráculo: no encuentro mov_HOJAS en svc_movil.gs");
  const codigo = [m[0].replace(/^var /, "global.")].concat(["mov_hojaPorNombre", "mov_borrarFilas_", "mov_registrarAuditoria"]
    .map((n) => extraerFuncion(fuente, n)), fs.readFileSync(path.join(V2, "svc_movil_unir.gs"), "utf8"));
  (0, eval)(codigo.join("\n;\n"));
  global.SpreadsheetApp = { getActiveSpreadsheet: () => LIBRO_MOVIL, getActive: () => LIBRO_MOVIL, flush: () => {} };
}
function sembrarMovil(hoja, f) {
  const h = LIBRO_MOVIL && LIBRO_MOVIL.getSheetByName(hoja);
  if (!h) throw new Error("siembra: " + hoja + " necesita \"movil\": true en el escenario");
  h.appendRow(h.filas[0].map((c) => (f[c] === undefined ? "" : (f[c] && typeof f[c] === "object" ? JSON.stringify(f[c]) : f[c]))));
}
function volcarMovil() {
  const out = {};
  if (!LIBRO_MOVIL) return out;
  LIBRO_MOVIL.hojas.forEach((h, n) => {
    const cab = h.filas[0];
    out[n] = h.filas.slice(1, h.getLastRow()).map((f) => { const o = {}; cab.forEach((c, i) => { o[c] = valorCelda(f[i]); }); return o; });
  });
  return out;
}

// ─────────────────────────────────────────────────────────────────────────────
// Escenarios
// ─────────────────────────────────────────────────────────────────────────────
function carpeta(familia, sub) { return path.join(BASE, familia, sub); }
function familias() {
  return fs.readdirSync(BASE).filter((f) => fs.existsSync(path.join(BASE, f, "escenarios"))).sort();
}
function leerEscenario(familia, nombre) {
  const e = JSON.parse(fs.readFileSync(path.join(carpeta(familia, "escenarios"), nombre + ".json"), "utf8"));
  if (!e.hereda) return e;
  const b = leerEscenario(familia, e.hereda);
  const r = Object.assign({}, b, e);
  for (const k of ["config", "propiedades", "tokens", "coordinacion"]) r[k] = Object.assign({}, b[k] || {}, e[k] || {});
  r.siembra = Object.assign({}, b.siembra || {});
  for (const h of Object.keys(e.siembra || {})) r.siembra[h] = (b.siembra && b.siembra[h] || []).concat(e.siembra[h]);
  r.pasos = (b.pasos || []).concat(e.pasos || []);
  delete r.hereda;
  return r;
}
function nombresEscenarios(familia) {
  return fs.readdirSync(carpeta(familia, "escenarios"))
    .filter((f) => f.endsWith(".json") && !f.startsWith("_")).map((f) => f.slice(0, -5)).sort();
}

function sembrar(siembra, S) {
  for (const hoja of Object.keys(siembra || {})) {
    siembra[hoja].forEach((f) => {
      if (Object.prototype.hasOwnProperty.call(HOJAS_MOVIL, hoja)) return sembrarMovil(hoja, f);
      const fila = Object.assign({}, f);
      for (const k of Object.keys(fila)) if (fila[k] && typeof fila[k] === "object") fila[k] = JSON.stringify(fila[k]);
      if (hoja === "CAMAS_ESTADO") {
        const c = S.DB.CAMAS_ESTADO.find((x) => String(x.ID_CAMA) === String(fila.ID_CAMA));
        if (c) Object.assign(c, fila); else S.DB.CAMAS_ESTADO.push(fila);
        return;
      }
      (S.DB[hoja] = S.DB[hoja] || []).push(fila);
    });
  }
}

// «coord:N» en los datos de un paso: el token de coordinación que devolvió el paso N (COORD_ENTRAR).
// «dato:N:campo» (familia 2c): `data[campo]` de la respuesta del paso N (p. ej. el idArchivo que devolvió DAR_ALTA).
function conTokens(v, anteriores) {
  if (typeof v === "string") {
    const d = /^«dato:(\d+):([A-Za-z_]+)»$/.exec(v);
    if (d) {
      const r = anteriores[Number(d[1])];
      return r && r.data && r.data[d[2]] !== undefined ? r.data[d[2]] : "dato-que-no-existe";
    }
    const m = /^«coord:(\d+)»$/.exec(v);
    if (!m) return v;
    const r = anteriores[Number(m[1])];
    return r && r.data && r.data.token ? r.data.token : "token-que-no-existe";
  }
  if (Array.isArray(v)) return v.map((x) => conTokens(x, anteriores));
  if (v && typeof v === "object") { const o = {}; for (const k of Object.keys(v)) o[k] = conTokens(v[k], anteriores); return o; }
  return v;
}

// GENERAR_REM (familia 2i-2) además escribe la hoja visual REM_28 con SpreadsheetApp, que el simulador no tiene
// (getActiveSpreadsheet lanza). Solo durante ese paso se pone un libro de mentira que acepta las llamadas de formato y
// guarda los valores escritos: de ellos se graban, aparte de la respuesta (`hojaREM28` del paso), las filas de la
// plantilla donde generarREM escribe cifras (_REM_POS). Django no hace la hoja; su prueba compara esas cifras.
let HOJA_REM28 = null;
function libroDeMentira() {
  const hojas = {};
  const rango = (fila) => new Proxy({}, { get: (_, m) => (...a) => {
    if (m === "setValues" && hojas.REM_28 && hojas.REM_28._rango === fila) hojas.REM_28.valores = { fila, m: a[0] };
    return rango(fila);
  } });
  const hoja = (nombre) => {
    const h = { _filas: 1000, _cols: 26 };
    return Object.assign(h, {
      clear: () => {}, getMaxRows: () => h._filas, getMaxColumns: () => h._cols,
      insertColumnsAfter: (x, n) => { h._cols += n; }, insertRowsAfter: (x, n) => { h._filas += n; },
      getRange: (fila) => { h._rango = fila; return rango(fila); },
      setColumnWidth: () => {}, setRowHeights: () => {}, setFrozenRows: () => {}, _nombre: nombre,
    });
  };
  return {
    flush: () => {},
    BorderStyle: { SOLID_MEDIUM: "SOLID_MEDIUM", DOUBLE: "DOUBLE" },
    getActiveSpreadsheet: () => ({
      getSheetByName: (n) => hojas[n] || null,
      insertSheet: (n) => (hojas[n] = hoja(n)),
    }),
    _hojas: hojas,
  };
}
function cifrasREM28(libro) {
  const h = libro._hojas.REM_28;
  if (!h || !h.valores) return null;
  const P = global._REM_POS, F0 = global._REM_TPL_FILA0;
  const filas = [P.totalIng, P.pti, P.egAlta, P.egFallece, P.b2Kine, P.b2Total, P.b3Kine, P.b3Total, P.b4Kine,
    P.b4Total, P.b6Fisio, P.b6Ejerc, P.b6Educ, P.b6Resp, P.b6Total]
    .concat(Object.keys(P.diag).map((d) => P.diag[d]), Object.keys(P.cod).map((c) => P.cod[c]));
  const out = {};
  filas.sort((a, b) => a - b).forEach((f) => { out[String(f)] = h.valores.m[f - F0]; });
  return out;
}

function ejecutarPaso(paso, S, anteriores) {
  fijarReloj(paso.reloj);
  CANDADO.intentos = 0;
  CANDADO.fallas = new Set(paso.candadoFalla || []);
  try {
    if (paso.sembrar) { sembrar(paso.sembrar, S); return { _sembrado: Object.keys(paso.sembrar) }; }
    if (paso.config) { Object.assign(S.CONFIG, paso.config); return { _config: paso.config }; }
    if (paso.propiedades) {
      const P = global.PropertiesService.getScriptProperties();
      for (const k of Object.keys(paso.propiedades)) {
        const v = paso.propiedades[k];
        if (v === null) P.deleteProperty(k); else P.setProperty(k, typeof v === "string" ? v : JSON.stringify(v));
      }
      return { _propiedades: Object.keys(paso.propiedades) };
    }
    if (paso.api !== undefined) {
      // En Apps Script cada petición es un proceso nuevo: los memos de módulo no sobreviven de una a otra (api()
      // solo olvida el de CONFIG y catálogos; el de ventiladores por cama de svc_eventos.gs, no).
      global._ventPorCamaMemo = null;
      // El simulador guarda CONFIG en un mapa y deja la hoja vacía; obtenerHistoricos lee la hoja: se refleja el mapa.
      S.DB.CONFIG = Object.keys(S.CONFIG).map((k) => ({ CLAVE: k, VALOR: S.CONFIG[k] }));
      const datos = paso.datos === undefined ? {} : conTokens(paso.datos, anteriores || []);
      const sheetsSim = global.SpreadsheetApp;
      const libro = paso.api === "GENERAR_REM" ? libroDeMentira() : null;
      if (libro) global.SpreadsheetApp = libro;
      let r;
      try { r = global.api(paso.api, datos, paso.token === undefined ? null : paso.token); } finally {
        global.SpreadsheetApp = sheetsSim;
        if (libro) HOJA_REM28 = cifrasREM28(libro);
      }
      return r === undefined ? { _sinRespuesta: true } : JSON.parse(JSON.stringify(r));
    }
    throw new Error("paso sin acción");
  } catch (e) {
    return { _excepcion: String(e && e.message || e) };
  } finally {
    CANDADO.fallas = new Set();
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Volcado final
// ─────────────────────────────────────────────────────────────────────────────
function valorCelda(v) {
  if (v === undefined || v === null) return "";
  if (v instanceof RealDate) return formatDate(v, ZONA, "yyyy-MM-dd");
  if (typeof v === "number" && !isFinite(v)) return "";
  if (typeof v === "object") return JSON.stringify(v);
  return v;
}
function volcarHoja(DB, hoja, avisos) {
  const filas = DB[hoja] || [];
  const def = esquema()[hoja];
  if (!def) return filas.map((f) => { const o = {}; Object.keys(f).sort().forEach((k) => { o[k] = valorCelda(f[k]); }); return o; });
  const cols = def.cols.map((c) => c[0]);
  const fuera = new Set();
  const out = filas.map((f) => {
    Object.keys(f).forEach((k) => { if (cols.indexOf(k) === -1) fuera.add(k); });
    const o = {}; cols.forEach((c) => { o[c] = valorCelda(f[c]); }); return o;
  });
  if (fuera.size) avisos.push(hoja + ": claves que la planilla no guardaría (no se vuelcan): " + Array.from(fuera).sort().join(", "));
  return out;
}

// ─────────────────────────────────────────────────────────────────────────────
// Un escenario de punta a punta
// ─────────────────────────────────────────────────────────────────────────────
function ejecutar(familia, nombre) {
  const esc = leerEscenario(familia, nombre);
  const S = cargar();
  LIBRO_MOVIL = null;
  if (esc.movil) cargarMovil();
  TOKENS = esc.tokens || {};
  fijarReloj(esc.reloj);
  // Base: hojas vacías salvo las fases clínicas que siembra el simulador; camas libres; CONFIG del escenario.
  for (const h of Object.keys(S.DB)) if (h !== "CATALOGOS") S.DB[h] = [];
  for (const k of Object.keys(S.CONFIG)) delete S.CONFIG[k];
  Object.assign(S.CONFIG, { NUM_CAMAS: "12", AUTH_DEV_MODE: "FALSE", OAUTH_CLIENT_ID: "cliente-inventado.apps.test" },
    esc.config || {});
  const nCamas = esc.camas || parseInt(S.CONFIG.NUM_CAMAS, 10);
  for (let i = 1; i <= nCamas; i++) S.DB.CAMAS_ESTADO.push({ ID_CAMA: String(i), OCUPADA: false });
  const P = global.PropertiesService.getScriptProperties();
  for (const k of Object.keys(esc.propiedades || {})) {
    const v = esc.propiedades[k];
    P.setProperty(k, typeof v === "string" ? v : JSON.stringify(v));
  }
  sembrar(esc.siembra, S);
  // Cuentas de coordinación del escenario (coord1…3): su clave con la función real de Diego (huella con sal).
  for (const u of Object.keys(esc.coordinacion || {})) {
    const c = esc.coordinacion[u];
    global._coordGuardarClave(u, c.clave);
    global._coordMarcarTemporal(u, c.temporal === true);
  }
  const dbIni = {};
  for (const h of Object.keys(S.DB)) dbIni[h] = JSON.stringify(S.DB[h]);
  const movilIni = volcarMovil();
  const propsIni = {};
  P.getKeys().forEach((k) => { propsIni[k] = P.getProperty(k); });

  const consola = { log: console.log, warn: console.warn, error: console.error, info: console.info };
  console.log = console.warn = console.error = console.info = () => {};
  const pasos = [];
  let final;
  try {
    const crudas = [];
    (esc.pasos || []).forEach((p) => {
      HOJA_REM28 = null;
      const r = { respuesta: ejecutarPaso(p, S, crudas) };
      if (HOJA_REM28) r.hojaREM28 = HOJA_REM28;
      crudas.push(r.respuesta);
      if (p.nota) r.nota = p.nota;
      pasos.push(r);
    });
    const avisos = [];
    const hojas = {};
    hojas.CONFIG = Object.keys(S.CONFIG).map((k) => ({ CLAVE: k, VALOR: valorCelda(S.CONFIG[k]) }));
    HOJAS_SIEMPRE.filter((h) => h !== "CONFIG").forEach((h) => { hojas[h] = volcarHoja(S.DB, h, avisos); });
    Object.keys(S.DB).sort().forEach((h) => {
      if (HOJAS_SIEMPRE.indexOf(h) !== -1) return;
      if (JSON.stringify(S.DB[h]) !== (dbIni[h] === undefined ? "[]" : dbIni[h])) hojas[h] = volcarHoja(S.DB, h, avisos);
    });
    const movilFin = volcarMovil();
    Object.keys(movilFin).forEach((h) => { if (JSON.stringify(movilFin[h]) !== JSON.stringify(movilIni[h])) hojas[h] = movilFin[h]; });
    const propiedades = {};
    const claves = new Set(Object.keys(propsIni).concat(P.getKeys()));
    Array.from(claves).sort().forEach((k) => { const v = P.getProperty(k); if (v !== propsIni[k]) propiedades[k] = v; });
    final = { hojas, propiedades };
    if (avisos.length) final.avisosEsquema = avisos;
  } finally {
    Object.assign(console, consola);
    Math.random = RANDOM_REAL;
  }
  const g = { oraculo: { repo: "RCE-KINE", commit: commitKine() }, familia, escenario: esc.nombre || nombre,
    reloj: esc.reloj || null, pasos, final };
  return enmascarar(g);
}

function enmascarar(g) {
  const s = JSON.stringify(g)
    .replace(/IDSIM\d{4,}Z/g, "«id»")
    .replace(/\bAUD_\d{10,}_[0-9A-Z]*/g, "«id»")
    // Secretos de un solo uso y marcas de corrección con Math.random: no se comparan sus cifras (familia 2b).
    .replace(/"pinTemporal":"\d{6}"/g, '"pinTemporal":"«pin»"')
    .replace(/"temporal":"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}"/g, '"temporal":"«clave»"')
    .replace(/"ID_EVENTO":"(anul|corr)[0-9a-z]+"/g, '"ID_EVENTO":"$1«az»"');
  return JSON.parse(s);
}

let _commit = null;
function commitKine() {
  if (_commit) return _commit;
  try { _commit = execFileSync("git", ["-C", KINE, "rev-parse", "HEAD"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim(); } catch (e) {
    // Sin .git (código subido con `git archive` al servidor, rce-cifras.cjs): el commit va en KINE/COMMIT.
    try { _commit = fs.readFileSync(path.join(KINE, "COMMIT"), "utf8").trim() || "desconocido"; } catch (e2) { _commit = "desconocido"; }
  }
  return _commit;
}

// Formato estable y legible: objetos chicos en una línea; las filas de las hojas, una por línea.
function fmt(v, ind, ruta) {
  const s = JSON.stringify(v);
  if (s === undefined) return "null";
  const enFila = ruta.length === 4 && ruta[0] === "final" && ruta[1] === "hojas";
  if (v === null || typeof v !== "object" || enFila || s.length <= 110) return s;
  const ind2 = ind + "  ";
  if (Array.isArray(v)) return "[\n" + v.map((x, i) => ind2 + fmt(x, ind2, ruta.concat(i))).join(",\n") + "\n" + ind + "]";
  const ks = Object.keys(v).filter((k) => JSON.stringify(v[k]) !== undefined);
  return "{\n" + ks.map((k) => ind2 + JSON.stringify(k) + ": " + fmt(v[k], ind2, ruta.concat(k))).join(",\n") + "\n" + ind + "}";
}
function texto(g) { return fmt(g, "", []) + "\n"; }

// ─────────────────────────────────────────────────────────────────────────────
// Modos
// ─────────────────────────────────────────────────────────────────────────────
function escribir(msg) { process.stdout.write(msg + "\n"); }

function primeraDiferencia(a, b, ruta) {
  ruta = ruta || "";
  if (JSON.stringify(a) === JSON.stringify(b)) return null;
  if (a && b && typeof a === "object" && typeof b === "object" && Array.isArray(a) === Array.isArray(b)) {
    const ks = Array.from(new Set(Object.keys(a).concat(Object.keys(b))));
    for (const k of ks) { const d = primeraDiferencia(a[k], b[k], ruta + (Array.isArray(a) ? "[" + k + "]" : "." + k)); if (d) return d; }
  }
  return ruta + ": guardado " + JSON.stringify(a) + " · ahora " + JSON.stringify(b);
}

function resumenRespuesta(r) {
  if (!r || typeof r !== "object") return JSON.stringify(r);
  if (r._sembrado) return "sembrado: " + r._sembrado.join(", ");
  if (r._config) return "CONFIG " + JSON.stringify(r._config);
  if (r._propiedades) return "propiedades: " + r._propiedades.join(", ");
  if (r._excepcion) return "EXCEPCIÓN " + r._excepcion;
  if (r.ok === false) return "ok:false [" + r.codigo + "] " + r.error;
  const d = r.data;
  if (d && typeof d === "object" && !Array.isArray(d)) {
    return "ok " + Object.keys(d).map((k) => Array.isArray(d[k]) ? k + ":" + d[k].length : k + "=" + JSON.stringify(d[k]).slice(0, 50)).join(" ");
  }
  return "ok " + JSON.stringify(d).slice(0, 160);
}

function ver(familia, nombre) {
  const g = JSON.parse(fs.readFileSync(path.join(carpeta(familia, "grabaciones"), nombre + ".json"), "utf8"));
  const esc = leerEscenario(familia, nombre);
  escribir("Escenario " + familia + "/" + g.escenario + " · RCE-KINE " + g.oraculo.commit.slice(0, 10) + "\n" + (esc.descripcion || ""));
  g.pasos.forEach((p, i) => {
    const e = esc.pasos[i] || {};
    const que = e.api !== undefined ? "api " + e.api + (e.token ? " (" + e.token + ")" : " (sin token)")
      : e.sembrar ? "SIEMBRA" : e.config ? "CONFIG" : e.propiedades ? "PROPIEDADES" : "?";
    escribir(String(i).padStart(2) + ". " + (e.reloj ? "[" + (e.reloj.fecha || "") + " " + (e.reloj.hora || "") + "] " : "") + que + (p.nota ? " — " + p.nota : ""));
    escribir("      → " + resumenRespuesta(p.respuesta));
  });
  escribir("Final · filas por hoja: " + Object.keys(g.final.hojas).map((h) => h + "=" + g.final.hojas[h].length).join(" "));
  escribir("Final · propiedades cambiadas: " + (Object.keys(g.final.propiedades).join(", ") || "ninguna"));
  if (g.final.avisosEsquema) escribir("Avisos: " + g.final.avisosEsquema.join(" | "));
}

function main() {
  const [modo, ...resto] = process.argv.slice(2);
  if (!fs.existsSync(SIM_PATH)) { escribir("No encuentro " + SIM_PATH + " (RCE_KINE_DIR)."); process.exit(2); }
  if (modo === "ver") {
    if (resto.length < 2) { escribir("Uso: rce-oraculo.cjs ver <familia> <nombre>"); process.exit(2); }
    return ver(resto[0], resto[1]);
  }
  if (modo !== "grabar" && modo !== "comprobar") {
    escribir("Uso: node scripts/rce-oraculo.cjs grabar|comprobar [familia [nombre…]] · ver <familia> <nombre>");
    process.exit(2);
  }
  const lista = resto.length ? [resto[0]] : familias();
  let fallas = 0, pasos = 0, total = 0;
  for (const familia of lista) {
    const nombres = resto.length > 1 ? resto.slice(1) : nombresEscenarios(familia);
    const dirG = carpeta(familia, "grabaciones");
    if (!fs.existsSync(dirG)) fs.mkdirSync(dirG, { recursive: true });
    for (const n of nombres) {
      total++;
      const g = ejecutar(familia, n);
      pasos += g.pasos.length;
      const t = texto(g);
      const archivo = path.join(dirG, n + ".json");
      if (modo === "grabar") { fs.writeFileSync(archivo, t); escribir("grabado  " + familia + "/" + n + " (" + g.pasos.length + " pasos)"); continue; }
      if (!fs.existsSync(archivo)) { fallas++; escribir("FALTA    " + familia + "/" + n + ": no hay grabación guardada"); continue; }
      const guardado = fs.readFileSync(archivo, "utf8");
      if (guardado === t) { escribir("igual    " + familia + "/" + n + " (" + g.pasos.length + " pasos)"); continue; }
      const sinCommit = (x) => Object.assign({}, x, { oraculo: { repo: x.oraculo.repo } });
      const d = primeraDiferencia(sinCommit(JSON.parse(guardado)), sinCommit(JSON.parse(t)));
      if (!d) { escribir("igual    " + familia + "/" + n + " (mismo comportamiento con otro commit de RCE-KINE)"); continue; }
      fallas++;
      escribir("DIFIERE  " + familia + "/" + n + " · " + d.slice(0, 600));
    }
  }
  escribir((modo === "grabar" ? "Grabados " : "Comprobados ") + total + " escenarios, " + pasos + " pasos" + (fallas ? " · " + fallas + " con diferencias" : ""));
  if (fallas) process.exit(1);
}

// scripts/rce-cifras.cjs (comparación de REM 28 e indicadores mes a mes) reusa la carga del código de Diego, la siembra,
// el reloj y el libro de mentira de GENERAR_REM. Como script, el comportamiento no cambia.
module.exports = {
  KINE, SIM_PATH, V2, RAIZ, cargar, sembrar, fijarReloj, libroDeMentira, cifrasREM28, esquema, valorCelda, commitKine,
  formatDate, reloj: () => SIM,
};

if (require.main === module) main();
