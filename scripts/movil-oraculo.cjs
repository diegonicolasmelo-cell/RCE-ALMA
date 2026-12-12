#!/usr/bin/env node
/**
 * Oráculo de paridad del bloque 1 (las «puertas del celular» del RCE-KINE).
 *
 * Ejecuta los .gs REALES de Diego (svc_movil.gs, webapp.gs, svc_kaptus.gs, svc_pulse.gs y el resto que carga
 * build/sim/sim_srv.js) con hojas en memoria, reproduce guiones de datos INVENTADOS y graba qué respondió cada
 * paso y qué quedó guardado. Las grabaciones son la especificación que debe reproducir el lado Django.
 *
 *   node scripts/movil-oraculo.cjs grabar [nombre…]   regenera servidor/paridad/movil/grabaciones/<nombre>.json
 *   node scripts/movil-oraculo.cjs comprobar [nombre…] vuelve a ejecutar y falla (código 1) si algo difiere
 *   node scripts/movil-oraculo.cjs ver <nombre>        resumen legible por paso
 *
 * El código de Diego se lee de RCE_KINE_DIR (por defecto ~/Developer/RCE-KINE); no se copia aquí ni se modifica.
 * Formato de escenarios y grabaciones, qué se simula y qué no: servidor/paridad/movil/LEEME.md.
 */
"use strict";

// La zona del proyecto de Apps Script (appsscript.json): new Date('yyyy-MM-ddTHH:mm') se lee en hora de Santiago,
// igual que en Google. Tiene que ir antes de crear cualquier fecha.
process.env.TZ = "America/Santiago";

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");
const crypto = require("node:crypto");
const { execFileSync } = require("node:child_process");

const RAIZ = path.join(__dirname, "..");
const DIR = path.join(RAIZ, "servidor", "paridad", "movil");
const ESCENARIOS = path.join(DIR, "escenarios");
const GRABACIONES = path.join(DIR, "grabaciones");
const KINE = process.env.RCE_KINE_DIR || path.join(os.homedir(), "Developer", "RCE-KINE");
const SIM_PATH = path.join(KINE, "build", "sim", "sim_srv.js");
const V2 = path.join(KINE, "v2");
const ZONA = "America/Santiago";

// .gs que el simulador de Diego no carga y que este oráculo necesita. infra_lock.gs e infra_log.gs reemplazan los
// dobles del simulador (conLock sin candado y auditar con columnas inventadas) por los reales.
const EXTRA_GS = ["infra_lock.gs", "infra_log.gs", "svc_movil.gs", "webapp.gs"];
// Diego 0b22283 (7.31): svc_movil.gs llama a pau_esRolPautas (svc_pautas.gs) y a movilReasignar_/movilListaReasignados_
// (svc_movil_unir.gs), y mira rceSoloLectura (svc_solo_lectura.gs, el interruptor del día del corte: apagado, no cambia
// nada). 499358a no los trae: se cargan solo si existen, así el oráculo del celular no cambia con 499358a.
// svc_movil_auditoria.gs (9-dic-2026): auditoriaLeer (tanda 2 del porte). Tampoco cambia los escenarios que no la usan.
const EXTRA_GS_SI_EXISTE = ["svc_pautas.gs", "svc_movil_unir.gs", "svc_solo_lectura.gs", "svc_movil_auditoria.gs"];

// Hojas del RCE que siempre se vuelcan al final (además, cualquier otra que haya cambiado).
const HOJAS_RCE = ["KAPTUS_CONTROLES", "KAPTUS_EVENTOS", "CAMAS_ESTADO", "ARCHIVO_PACIENTES", "VENTILADORES",
  "MOVIMIENTOS_VM", "CHECK_EQUIPOS", "AUDIT_LOG"];
const HOJAS_MOVIL = ["MOVIL_EPISODIOS", "MOVIL_CONTROLES", "MOVIL_EVENTOS", "MOVIL_APK", "MOVIL_REFERENCIA",
  "MOVIL_USUARIOS", "MOVIL_AUDITORIA", "MOVIL_PENDIENTES_RCE"];
// Funciones de editor (no HTTP) que un paso puede ejecutar.
const EDITOR = ["mov_abrirRegistroLlaves", "mov_limpiarTodoCONFIRMAR", "mov_limpiarPacienteCONFIRMAR", "mov_reenviarPendientesRce"];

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

/** Partes de una fecha en una zona. */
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
  return String(fmt).replace(/'([^']*)'|yyyy|MM|dd|HH|mm|ss|SSS|EEE|Z/g, (m, lit) => {
    if (lit !== undefined) return lit;
    switch (m) {
      case "yyyy": return p.year; case "MM": return p.month; case "dd": return p.day;
      case "HH": return p.hour; case "mm": return p.minute; case "ss": return p.second; case "SSS": return ms;
      case "EEE": return p.weekday;
      case "Z": { const off = desfaseMin(d.getTime(), tz); const s = off < 0 ? "-" : "+"; const a = Math.abs(off);
        return s + String(Math.floor(a / 60)).padStart(2, "0") + String(a % 60).padStart(2, "0"); }
      default: return m;
    }
  });
}
/** Minutos que la zona está adelantada a UTC en ese instante. */
function desfaseMin(ms, tz) {
  const p = partes(new RealDate(ms), tz);
  const comoUtc = RealDate.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second);
  return Math.round((comoUtc - Math.floor(ms / 1000) * 1000) / 60000);
}
function parseDate(texto, tz, fmt) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?$/.exec(String(texto));
  if (!m || !/^yyyy-MM-dd/.test(String(fmt))) throw new Error("oráculo: parseDate sin soporte para " + fmt + " / " + texto);
  const base = RealDate.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
  let ms = base - desfaseMin(base, tz) * 60000;
  ms = base - desfaseMin(ms, tz) * 60000;
  return new FechaSim(ms);
}

// ─────────────────────────────────────────────────────────────────────────────
// Dobles de Google que el simulador no trae
// ─────────────────────────────────────────────────────────────────────────────
class Rango {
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
  getValue() { return this.getValues()[0][0]; }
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
  setValue(v) { return this.setValues([[v]]); }
}
class Hoja {
  constructor(nombre) { this.nombre = nombre; this.filas = []; this.congeladas = 0; }
  getName() { return this.nombre; }
  getLastRow() {
    let n = this.filas.length;
    while (n > 0 && this.filas[n - 1].every((v) => v === "" || v === undefined || v === null)) n--;
    return n;
  }
  getLastColumn() { return this.filas.reduce((a, f) => Math.max(a, f.length), 0); }
  getRange(fila, col, nf, nc) {
    if (typeof fila === "string") throw new Error("oráculo: getRange en notación A1 no está simulado");
    return new Rango(this, fila, col, nf, nc);
  }
  getDataRange() { return new Rango(this, 1, 1, Math.max(1, this.getLastRow()), Math.max(1, this.getLastColumn())); }
  appendRow(v) { this.filas.length = this.getLastRow(); this.filas.push(v.map((x) => (x === undefined || x === null ? "" : x))); return this; }
  deleteRow(i) { this.filas.splice(i - 1, 1); }
  deleteRows(i, n) { this.filas.splice(i - 1, n); }
  setFrozenRows(n) { this.congeladas = n; }
  getFrozenRows() { return this.congeladas; }
}
let LIBRO = null;
function nuevoLibro() {
  const hojas = new Map();
  return {
    hojas,
    getSheetByName: (n) => hojas.get(n) || null,
    insertSheet: (n) => { if (hojas.has(n)) throw new Error("Ya existe la hoja " + n); const h = new Hoja(n); hojas.set(n, h); return h; },
    deleteSheet: (h) => { hojas.delete(h.nombre); },
    getSheets: () => Array.from(hojas.values()),
  };
}

// Candado: siempre se obtiene, salvo los intentos que el paso declare en "candadoFalla" (contados desde 1 en el paso).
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

function sha256Hex(s) { return crypto.createHash("sha256").update(String(s), "utf8").digest("hex"); }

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

function cargar() {
  delete require.cache[require.resolve(SIM_PATH)];
  const S = require(SIM_PATH);
  SIM = S.SIM;
  CUENTA_ID = 0;
  Math.random = aleatorio(20261210);
  LIBRO = nuevoLibro();
  const U = global.Utilities;
  U.getUuid = () => idSim();
  U.formatDate = (d, tz, f) => formatDate(d, tz, f);
  U.parseDate = (t, tz, f) => parseDate(t, tz, f);
  global.SpreadsheetApp = { getActiveSpreadsheet: () => LIBRO, getActive: () => LIBRO, flush: () => {} };
  global.LockService = { getScriptLock: () => ({
    tryLock: () => intentoCandado(),
    waitLock: () => { if (!intentoCandado()) throw new Error("Lock timeout: another process was holding the lock for too long."); },
    releaseLock: () => {}, hasLock: () => true,
  }) };
  global.ContentService = {
    MimeType: { JSON: "application/json", TEXT: "text/plain" },
    createTextOutput: (s) => ({ _c: String(s), _m: "text/plain", getContent() { return this._c; },
      setMimeType(m) { this._m = m; return this; }, getMimeType() { return this._m; } }),
  };
  global.HtmlService = { createHtmlOutputFromFile: (f) => {
    const o = { _html: f, setTitle: () => o, addMetaTag: () => o, setXFrameOptionsMode: () => o, setSandboxMode: () => o };
    return o;
  }, XFrameOptionsMode: {}, SandboxMode: {} };
  global.UrlFetchApp = { fetch: () => { throw new Error("oráculo: UrlFetchApp no está simulado (el enlace es LOCAL)"); } };
  global.Logger = { log: () => {} };
  const codigo = EXTRA_GS.concat(EXTRA_GS_SI_EXISTE.filter((f) => fs.existsSync(path.join(V2, f))))
    .map((f) => fs.readFileSync(path.join(V2, f), "utf8")).join("\n;\n");
  (0, eval)(codigo);
  global.uid = (p) => (p || "ID") + "_" + idSim();
  return S;
}

// ─────────────────────────────────────────────────────────────────────────────
// Escenarios
// ─────────────────────────────────────────────────────────────────────────────
function leerEscenario(nombre) {
  const e = JSON.parse(fs.readFileSync(path.join(ESCENARIOS, nombre + ".json"), "utf8"));
  if (!e.hereda) return e;
  const b = leerEscenario(e.hereda);
  const r = Object.assign({}, b, e);
  for (const k of ["config", "propiedades", "llaves"]) r[k] = Object.assign({}, b[k] || {}, e[k] || {});
  r.siembra = Object.assign({}, b.siembra || {});
  for (const h of Object.keys(e.siembra || {})) r.siembra[h] = (b.siembra && b.siembra[h] || []).concat(e.siembra[h]);
  r.pasos = (b.pasos || []).concat(e.pasos || []);
  delete r.hereda;
  return r;
}
function nombresEscenarios() {
  return fs.readdirSync(ESCENARIOS).filter((f) => f.endsWith(".json") && !f.startsWith("_")).map((f) => f.slice(0, -5)).sort();
}

/**
 * Sustituye en un cuerpo los marcadores: "@<llave>" (cualquier nombre de `llaves`), "@huella:<llave>" (su SHA-256
 * hex), "@pidCama:N" (el PATIENT_ID que tiene hoy la cama N en el RCE), "@largo:N" (texto de N letras «x»), y
 * {"@repetir": N, "plantilla": {...}} → N copias de la plantilla con "{n}" reemplazado por 0001, 0002…
 */
function sustituir(v, ctx) {
  if (Array.isArray(v)) return v.map((x) => sustituir(x, ctx));
  if (v && typeof v === "object") {
    if (v["@repetir"] !== undefined) {
      const out = [];
      for (let i = 1; i <= v["@repetir"]; i++) {
        out.push(sustituir(JSON.parse(JSON.stringify(v.plantilla).replace(/\{n\}/g, String(i).padStart(4, "0"))), ctx));
      }
      return out;
    }
    const o = {};
    for (const k of Object.keys(v)) o[k] = sustituir(v[k], ctx);
    return o;
  }
  if (typeof v !== "string" || v[0] !== "@") return v;
  let m;
  if ((m = /^@huella:([A-Za-z0-9_]+)$/.exec(v))) return sha256Hex(ctx.llaves[m[1]] || "");
  if ((m = /^@pidCama:(\d+)$/.exec(v))) {
    const c = ctx.S.DB.CAMAS_ESTADO.find((x) => String(x.ID_CAMA) === m[1]) || {};
    return String(c.PATIENT_ID || "");
  }
  if ((m = /^@largo:(\d+)$/.exec(v))) return "x".repeat(+m[1]);
  if ((m = /^@pase:(.+)$/.exec(v))) return (ctx.pases || {})[m[1].trim().toLowerCase()] || "";
  if ((m = /^@([A-Za-z0-9_]+)$/.exec(v)) && ctx.llaves[m[1]] !== undefined) return ctx.llaves[m[1]];
  return v;
}

function hojaMovil(nombre) { return LIBRO.getSheetByName(nombre); }
function filaMovil(nombre, obj, ctx, i) {
  const h = hojaMovil(nombre);
  if (!h) throw new Error("siembra: falta la hoja " + nombre);
  const cab = h.getRange(1, 1, 1, h.getLastColumn()).getValues()[0];
  let o = Object.assign({}, obj);
  if (o.registro) {
    const r = o.registro;
    o = { id: r.id, episodioId: r.episodioId || "", registradoEn: r.registradoEn || "", json: JSON.stringify(r) };
  }
  if (nombre === "MOVIL_USUARIOS" && o.pin !== undefined) {
    o.sal = "salInventada" + (i + 1);
    o.hashPin = global.mov_hashPin(String(o.pin), o.sal);
  }
  if (o.json && typeof o.json === "object") o.json = JSON.stringify(o.json);
  if (o.dato && typeof o.dato === "object") o.dato = JSON.stringify(o.dato);
  h.appendRow(cab.map((c) => (o[c] === undefined ? "" : o[c])));
}
function sembrar(siembra, ctx) {
  const DB = ctx.S.DB;
  for (const hoja of Object.keys(siembra || {})) {
    const filas = siembra[hoja];
    filas.forEach((f, i) => {
      if (hoja.startsWith("MOVIL_")) return filaMovil(hoja, f, ctx, i);
      if (hoja === "CAMAS_ESTADO") {
        const c = DB.CAMAS_ESTADO.find((x) => String(x.ID_CAMA) === String(f.ID_CAMA));
        if (c) Object.assign(c, f); else DB.CAMAS_ESTADO.push(Object.assign({}, f));
        return;
      }
      (DB[hoja] = DB[hoja] || []).push(Object.assign({}, f));
    });
  }
}

function salida(out) {
  if (!out) return { _sinRespuesta: true };
  if (out._html) return { _html: out._html };
  try { return JSON.parse(out.getContent()); } catch (e) { return { _textoNoJson: String(out.getContent()) }; }
}
function post(cuerpo) { return salida(global.doPost({ postData: { contents: cuerpo, type: "text/plain", length: cuerpo.length } })); }
function get(params) {
  const p = {};
  for (const k of Object.keys(params || {})) p[k] = String(params[k]);
  return salida(global.doGet({ parameter: p, parameters: {}, queryString: "" }));
}

function ejecutarPaso(paso, ctx) {
  fijarReloj(paso.reloj);
  CANDADO.intentos = 0;
  CANDADO.fallas = new Set(paso.candadoFalla || []);
  try {
    if (paso.sembrar) { sembrar(paso.sembrar, ctx); return { _sembrado: Object.keys(paso.sembrar) }; }
    if (paso.config) { Object.assign(ctx.S.CONFIG, paso.config); return { _config: paso.config }; }
    if (paso.propiedades) {
      const P = global.PropertiesService.getScriptProperties();
      for (const k of Object.keys(paso.propiedades)) {
        const val = paso.propiedades[k];
        if (val === null) P.deleteProperty(k); else P.setProperty(k, sustituir(val, ctx));
      }
      return { _propiedades: Object.keys(paso.propiedades) };
    }
    if (paso.editor) {
      if (EDITOR.indexOf(paso.editor) === -1) throw new Error("editor no permitido: " + paso.editor);
      for (const k of Object.keys(paso.vars || {})) global[k] = paso.vars[k];
      const r = global[paso.editor]();
      return { _editor: paso.editor, devuelve: r === undefined ? null : r };
    }
    if (paso.postCrudo !== undefined) return post(String(paso.postCrudo));
    if (paso.post !== undefined) {
      const cuerpo = sustituir(paso.post, ctx);
      const r = post(JSON.stringify(cuerpo));
      // Marcador "@pase:<correo>": el último pase que recibió ese correo en un login (tanda 2: pautas y auditoría).
      if (cuerpo && cuerpo.accion === "login" && r && typeof r.pase === "string") {
        (ctx.pases = ctx.pases || {})[String(r.correo || "").trim().toLowerCase()] = r.pase;
      }
      return r;
    }
    if (paso.get !== undefined) return get(sustituir(paso.get, ctx));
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
function volcarHojaRce(DB, hoja, avisos) {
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
function volcarHojaMovil(nombre, pinesConocidos) {
  const h = hojaMovil(nombre);
  if (!h) return null;
  const n = h.getLastRow();
  if (n < 1) return [];
  const nc = h.getLastColumn();
  const v = h.getRange(1, 1, n, nc).getValues();
  const cab = v[0];
  return v.slice(1).map((f) => {
    const o = {};
    cab.forEach((c, i) => { o[c] = valorCelda(f[i]); });
    if (nombre === "MOVIL_USUARIOS") {
      if (o.hashPin) {
        const pin = pinesConocidos.find((p) => global.mov_hashPin(p, o.sal) === o.hashPin);
        o.hashPin = pin !== undefined ? "«hash:" + pin + "»" : "«hash»";
      }
      if (o.sal) o.sal = "«sal»";
    }
    return o;
  });
}
function pinesDe(esc) {
  const s = new Set();
  ((esc.siembra || {}).MOVIL_USUARIOS || []).forEach((u) => { if (u.pin !== undefined) s.add(String(u.pin)); });
  (esc.pasos || []).forEach((p) => { const c = p.post || {}; ["pin", "pinNuevo", "pinActual"].forEach((k) => { if (typeof c[k] === "string") s.add(c[k]); }); });
  return Array.from(s);
}

function vistaRce(S) {
  const pids = [];
  const agrega = (p) => { p = String(p || ""); if (p && pids.indexOf(p) === -1) pids.push(p); };
  (S.DB.CAMAS_ESTADO || []).forEach((c) => { if (global.esVerdadero(c.OCUPADA)) agrega(c.PATIENT_ID); });
  ["KAPTUS_CONTROLES", "KAPTUS_EVENTOS", "ARCHIVO_PACIENTES"].forEach((h) => (S.DB[h] || []).forEach((f) => agrega(f.PATIENT_ID)));
  const tkAhora = global.turnoLogicoServidor(global.hoyISO(), global._horaAhora()).turnoKey;
  return {
    turnoActual: tkAhora,
    porEpisodio: pids.map((pid) => {
      const tks = [];
      (S.DB.KAPTUS_CONTROLES || []).forEach((f) => { if (String(f.PATIENT_ID) === pid && tks.indexOf(String(f.TURNO_KEY)) === -1) tks.push(String(f.TURNO_KEY)); });
      if (tks.indexOf(tkAhora) === -1) tks.push(tkAhora);
      const delTurno = {};
      tks.sort().forEach((tk) => { delTurno[tk] = global.kaptusControlesDelTurno(pid, tk); });
      return { pid, controles: global.kaptusControlesDeEpisodio(pid), eventos: global.kaptusEventosDeEpisodio(pid), controlesDelTurno: delTurno };
    }),
  };
}

// ─────────────────────────────────────────────────────────────────────────────
// Un escenario de punta a punta
// ─────────────────────────────────────────────────────────────────────────────
function ejecutar(nombre) {
  const esc = leerEscenario(nombre);
  const S = cargar();
  const ctx = { S, llaves: esc.llaves || {} };
  fijarReloj(esc.reloj);
  // Base: las hojas del RCE vacías (salvo los catálogos clínicos del simulador) y las camas libres.
  for (const h of Object.keys(S.DB)) if (h !== "CATALOGOS") S.DB[h] = [];
  S.DB.KAPTUS_EVENTOS = [];
  for (const k of Object.keys(S.CONFIG)) delete S.CONFIG[k];
  Object.assign(S.CONFIG, { NUM_CAMAS: "12" }, esc.config || {});
  const nCamas = esc.camas || parseInt(S.CONFIG.NUM_CAMAS, 10);
  for (let i = 1; i <= nCamas; i++) S.DB.CAMAS_ESTADO.push({ ID_CAMA: String(i), OCUPADA: false });
  const P = global.PropertiesService.getScriptProperties();
  for (const k of Object.keys(esc.propiedades || {})) {
    if (esc.propiedades[k] === null) P.deleteProperty(k); else P.setProperty(k, sustituir(esc.propiedades[k], ctx));
  }
  global.mov_inicializarLibro();
  (esc.sinHojasMovil || []).forEach((n) => { const h = LIBRO.getSheetByName(n); if (h) LIBRO.deleteSheet(h); });
  sembrar(esc.siembra, ctx);
  const propsIni = {};
  P.getKeys().forEach((k) => { propsIni[k] = P.getProperty(k); });
  const dbIni = {};
  for (const h of Object.keys(S.DB)) dbIni[h] = JSON.stringify(S.DB[h]);

  const avisosConsola = [];
  const consola = { log: console.log, warn: console.warn, error: console.error, info: console.info };
  console.log = console.warn = console.error = console.info = (...a) => { avisosConsola.push(a.map(String).join(" ")); };
  const pasos = [];
  let final;
  try {
    (esc.pasos || []).forEach((p) => {
      const r = { respuesta: ejecutarPaso(p, ctx) };
      if (p.nota) r.nota = p.nota;
      pasos.push(r);
    });
    // Lo que baja al teléfono al final. El GET de lectura va primero: trae correcciones del RCE (efecto lateral).
    CANDADO.fallas = new Set();
    const camas = (S.DB.CAMAS_ESTADO || []).map((c) => parseInt(c.ID_CAMA, 10)).filter((n) => n > 0);
    // Con qué llaves baja (por defecto app y estacion; un escenario que cambia de llave nombra las nuevas).
    const lb = Object.assign({ app: "app", estacion: "estacion" }, esc.llavesBajada || {});
    const llApp = ctx.llaves[lb.app] || "", llEst = ctx.llaves[lb.estacion] || "";
    const bajada = {
      leer: get({ token: llApp, desde: "" }),
      dotacion: get({ token: llApp, recurso: "dotacion" }),
      historias: post(JSON.stringify({ accion: "historias", token: llApp, camas })),
      inventario: post(JSON.stringify({ accion: "inventario", token: llApp })),
      referencia: get({ token: llEst, recurso: "referencia" }),
    };
    const vista = vistaRce(S);
    const avisos = [];
    const hojas = {};
    HOJAS_MOVIL.forEach((h) => { hojas[h] = volcarHojaMovil(h, pinesDe(esc)); });
    // PAUTAS_APLICADAS (svc_pautas.gs) vive en el libro como las MOVIL_*: se vuelca solo si alguna pauta la creó.
    if (hojaMovil("PAUTAS_APLICADAS")) hojas.PAUTAS_APLICADAS = volcarHojaMovil("PAUTAS_APLICADAS", []);
    HOJAS_RCE.forEach((h) => { hojas[h] = volcarHojaRce(S.DB, h, avisos); });
    Object.keys(S.DB).sort().forEach((h) => {
      if (HOJAS_RCE.indexOf(h) !== -1) return;
      if (JSON.stringify(S.DB[h]) !== (dbIni[h] === undefined ? "[]" : dbIni[h])) hojas[h] = volcarHojaRce(S.DB, h, avisos);
    });
    const propiedades = {};
    const claves = new Set(Object.keys(propsIni).concat(P.getKeys()));
    Array.from(claves).sort().forEach((k) => { const v = P.getProperty(k); if (v !== propsIni[k]) propiedades[k] = v; });
    final = { hojas, propiedades, vistaRce: vista, bajada };
    if (avisos.length) final.avisosEsquema = avisos;
  } finally {
    Object.assign(console, consola);
    Math.random = RANDOM_REAL;
  }
  const g = { oraculo: { repo: "RCE-KINE", commit: commitKine() }, escenario: esc.nombre || nombre, reloj: esc.reloj || null, pasos, final };
  return enmascarar(g);
}

function enmascarar(g) {
  const s = JSON.stringify(g)
    .replace(/IDSIM\d{4,}Z/g, "«id»")
    .replace(/\bAUD_\d{10,}_[0-9A-Z]*/g, "«id»");
  return JSON.parse(s);
}

let _commit = null;
function commitKine() {
  if (_commit) return _commit;
  try { _commit = execFileSync("git", ["-C", KINE, "rev-parse", "HEAD"], { encoding: "utf8" }).trim(); } catch (e) { _commit = "desconocido"; }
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
  if (r._html) return "HTML " + r._html;
  if (r._sembrado) return "sembrado: " + r._sembrado.join(", ");
  if (r._config) return "CONFIG " + JSON.stringify(r._config);
  if (r._propiedades) return "propiedades: " + r._propiedades.join(", ");
  if (r._editor) return "editor " + r._editor + " → " + JSON.stringify(r.devuelve).slice(0, 160);
  if (r._excepcion) return "EXCEPCIÓN " + r._excepcion;
  if (r.ok === false) return "ok:false " + r.error + (r.detalle ? " (" + String(r.detalle).slice(0, 80) + ")" : "") + (r.llaves ? " " + JSON.stringify(r.llaves) : "");
  const partes = ["ok"];
  for (const k of Object.keys(r)) {
    if (k === "ok") continue;
    const v = r[k];
    if (Array.isArray(v)) partes.push(k + ":" + v.length);
    else if (v && typeof v === "object") partes.push(k + ":" + JSON.stringify(v).slice(0, 140));
    else partes.push(k + "=" + String(v).slice(0, 60));
  }
  return partes.join(" ");
}

function ver(nombre) {
  const g = JSON.parse(fs.readFileSync(path.join(GRABACIONES, nombre + ".json"), "utf8"));
  const esc = leerEscenario(nombre);
  escribir("Escenario " + g.escenario + " · RCE-KINE " + g.oraculo.commit.slice(0, 10) + "\n" + (esc.descripcion || ""));
  g.pasos.forEach((p, i) => {
    const e = esc.pasos[i] || {};
    const que = e.post ? "POST " + (e.post.accion || "?") : e.postCrudo !== undefined ? "POST (crudo)" : e.get ? "GET " + JSON.stringify(e.get) : e.editor ? "EDITOR" : e.sembrar ? "SIEMBRA" : e.config ? "CONFIG" : e.propiedades ? "PROPIEDADES" : "?";
    escribir(String(i + 1).padStart(2) + ". " + (e.reloj ? "[" + (e.reloj.fecha || "") + " " + (e.reloj.hora || "") + "] " : "") + que +
      (e.candadoFalla ? " (candado falla " + e.candadoFalla.join(",") + ")" : "") + (p.nota ? " — " + p.nota : ""));
    escribir("      → " + resumenRespuesta(p.respuesta));
    const r = p.respuesta || {};
    if (Array.isArray(r.rechazados) && r.rechazados.length) escribir("        rechazados: " + JSON.stringify(r.rechazados));
    if (r.rce && typeof r.rce === "object") escribir("        rce: " + JSON.stringify(r.rce));
  });
  escribir("Final · filas por hoja: " + Object.keys(g.final.hojas).map((h) => h + "=" + (g.final.hojas[h] === null ? "∅" : g.final.hojas[h].length)).join(" "));
  escribir("Final · propiedades cambiadas: " + (Object.keys(g.final.propiedades).join(", ") || "ninguna"));
  escribir("Final · bajada: " + Object.keys(g.final.bajada).map((k) => k + " " + resumenRespuesta(g.final.bajada[k])).join(" | "));
  if (g.final.avisosEsquema) escribir("Avisos: " + g.final.avisosEsquema.join(" | "));
}

function main() {
  const [modo, ...resto] = process.argv.slice(2);
  if (!fs.existsSync(SIM_PATH)) { escribir("No encuentro " + SIM_PATH + " (RCE_KINE_DIR)."); process.exit(2); }
  if (modo === "ver") {
    if (!resto[0]) { escribir("Uso: movil-oraculo.cjs ver <nombre>"); process.exit(2); }
    return ver(resto[0]);
  }
  if (modo !== "grabar" && modo !== "comprobar") {
    escribir("Uso: node scripts/movil-oraculo.cjs grabar|comprobar [nombre…] · ver <nombre>");
    process.exit(2);
  }
  const nombres = resto.length ? resto : nombresEscenarios();
  if (!fs.existsSync(GRABACIONES)) fs.mkdirSync(GRABACIONES, { recursive: true });
  let fallas = 0, pasos = 0;
  for (const n of nombres) {
    const g = ejecutar(n);
    pasos += g.pasos.length;
    const t = texto(g);
    const archivo = path.join(GRABACIONES, n + ".json");
    if (modo === "grabar") {
      fs.writeFileSync(archivo, t);
      escribir("grabado  " + n + " (" + g.pasos.length + " pasos)");
      continue;
    }
    if (!fs.existsSync(archivo)) { fallas++; escribir("FALTA    " + n + ": no hay grabación guardada"); continue; }
    const guardado = fs.readFileSync(archivo, "utf8");
    if (guardado === t) { escribir("igual    " + n + " (" + g.pasos.length + " pasos)"); continue; }
    const a = JSON.parse(guardado);
    // El commit de RCE-KINE se anota pero no cuenta: lo que importa es que el comportamiento siga igual.
    const sinCommit = (x) => Object.assign({}, x, { oraculo: { repo: x.oraculo.repo } });
    const d = primeraDiferencia(sinCommit(a), sinCommit(JSON.parse(t)));
    if (!d) { escribir("igual    " + n + " (mismo comportamiento; RCE-KINE pasó de " + String(a.oraculo.commit).slice(0, 10) + " a " + g.oraculo.commit.slice(0, 10) + ")"); continue; }
    fallas++;
    escribir("DIFIERE  " + n + " · " + d.slice(0, 600));
  }
  escribir((modo === "grabar" ? "Grabados " : "Comprobados ") + nombres.length + " escenarios, " + pasos + " pasos" + (fallas ? " · " + fallas + " con diferencias" : ""));
  if (fallas) process.exit(1);
}

// Se puede cargar como módulo (scripts/meta7-guion.cjs reutiliza el cargador y el volcado); como programa, corre main.
if (require.main === module) main();
else module.exports = { cargar, fijarReloj, sembrar, sustituir, post, get, ejecutarPaso, vistaRce, volcarHojaRce,
  volcarHojaMovil, pinesDe, enmascarar, texto, primeraDiferencia, resumenRespuesta, commitKine, esquema, valorCelda,
  libro: () => LIBRO, CANDADO, HOJAS_MOVIL, HOJAS_RCE, KINE, V2, SIM_PATH, RANDOM_REAL };
