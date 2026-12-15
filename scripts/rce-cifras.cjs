#!/usr/bin/env node
/**
 * Lado Google de la comparación de cifras (REM 28, tablero de indicadores y estadísticas) mes a mes.
 *
 *   RCE_KINE_DIR=~/Developer/rce-kine-7-32 node scripts/rce-cifras.cjs <carpeta rce-exportacion/1> \
 *       --desde 2026-10 --hasta 2027-01 [--fuente PARALELO|CELULAR|EVOLUCION] --salida archivo.json
 *
 * Carga la exportación en las hojas en memoria del simulador de Diego (con la carga de scripts/rce-oraculo.cjs: los .gs
 * REALES de RCE_KINE_DIR), y por cada mes, con el reloj el día 1 del mes siguiente a las 12:00, corre `generarREM`
 * (las casillas que escribe en la hoja REM_28, con el libro de mentira del oráculo, y su fila de ESTADISTICAS_REM),
 * `calcularIndicadores` y `obtenerStats` del mes; al final, indicadores y estadísticas del rango entero. Llama a las
 * funciones directo, sin `api()` (sin sesión ni coordinación: no cambian cifras), como el lado Django
 * (`manage.py rce_cifras`).
 *
 * La salida trae SOLO números: se descartan `detalle`, `diferencias`, `avisos`, textos y listas de pacientes; las claves
 * que vienen de los datos (motivos, procedimientos) van como huella `h:…` con la sal de RCE_CIFRAS_SAL; y antes de
 * escribir se AFIRMA que no queda ningún texto (misma regla que servidor/rce/cifras/salida.py). Es lo que permite
 * correrlo sobre la copia real (etapa B). El archivo de salida va fuera del repositorio si los datos son reales.
 */
"use strict";

process.env.TZ = "America/Santiago";

const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const O = require("./rce-oraculo.cjs");

const CIFRAS = path.join(O.RAIZ, "servidor", "paridad", "rce", "cifras");
const ESQUEMAS = ["esquema_rce.json", "esquema_extra.json"].map((f) => path.join(O.RAIZ, "servidor", "rce", "esquema", f));
const HOJAS_IGNORADAS = new Set(["REM_28", "_llaves_para_rce", "MOVIL_PENDIENTES_RCE"]);
// Columnas que no se cargan (el traslado tampoco las copia): sales y huellas de PIN.
const EXCLUIDAS = { KINESIOLOGOS: ["PIN_SAL", "PIN_HUELLA"], MOVIL_USUARIOS: ["sal", "hashPin"] };
// Solo estas propiedades del script son datos (rce/esquema/__init__.py: PROPIEDADES_EXACTAS y _PREFIJOS).
const PROP_EXACTAS = new Set(["MOVIL_EPISODIOS_BORRADOS", "MOVIL_DATOS_EPOCA", "MOVIL_RCE_CORR_DESDE", "MOVIL_REASIGNADOS"]);
const PROP_PREFIJOS = ["ASIG_TURNO_"];
const FUENTES = ["PARALELO", "CELULAR", "EVOLUCION"];
const SAL_FIJA = "rce-cifras-inventado";
const COLUMNAS_FILA_REM = ["INGRESOS", "DIAS_CAMA", "TURNOS_VM", "TURNOS_KTM", "TURNOS_KTMC", "SUM_KTR", "KTR_PROM", "DIAG_JSON"];

// ─────────────────────────────────────────────────────────────────────────────
// Saneado: solo cifras (servidor/rce/cifras/salida.py hace lo mismo)
// ─────────────────────────────────────────────────────────────────────────────
const NUMERO_CORTO = /^\d{1,4}$/, HASH = /^h:[0-9a-f]{12}$/, MES = /^\d{4}-\d{2}$/, RANGO = /^\d{4}-\d{2}\.\.\d{4}-\d{2}$/;
const CASILLA = /^\d{1,3},\d{1,3}$/;
const BLOQUES = ["rem28", "rem", "estadisticasRem", "indicadores", "stats"];
const SIN = Symbol("sin");

function reglas() { return JSON.parse(fs.readFileSync(path.join(CIFRAS, "claves.json"), "utf8")); }
function sal() { return process.env.RCE_CIFRAS_SAL || SAL_FIJA; }
function huella(clave, s) { return "h:" + crypto.createHash("sha256").update(s + "\u0000" + clave, "utf8").digest("hex").slice(0, 12); }

function sanear(valor, r, s) {
  const permitidas = new Set(r.permitidas), descartar = new Set(r.descartar), enumeraciones = r.enumeraciones;
  const ir = (v, clave) => {
    if (v === null || v === undefined) return null;
    if (typeof v === "boolean") return v ? 1 : 0;
    if (typeof v === "number") return Number.isFinite(v) ? v : null;
    if (typeof v === "string") {
      if (Object.prototype.hasOwnProperty.call(enumeraciones, clave) && enumeraciones[clave].includes(v)) return { [v]: 1 };
      return SIN;
    }
    if (v instanceof Date) return SIN;
    if (typeof v !== "object") return SIN;
    const esLista = Array.isArray(v);
    const out = {};
    for (const k0 of Object.keys(v)) {
      const k = String(k0);
      if (descartar.has(k)) continue;
      const y = ir(v[k0], k);
      if (y === SIN) continue;
      const claro = esLista || permitidas.has(k) || NUMERO_CORTO.test(k) || CASILLA.test(k) || MES.test(k);
      out[claro ? k : huella(k, s)] = y;
    }
    return out;
  };
  return ir(valor, null);
}

function afirmarSoloCifras(meses, r) {
  const permitidas = new Set(r.permitidas);
  const enumerados = new Set([].concat(...Object.values(r.enumeraciones)));
  const valida = (k) => permitidas.has(k) || enumerados.has(k) || BLOQUES.includes(k) || NUMERO_CORTO.test(k) || HASH.test(k)
    || MES.test(k) || RANGO.test(k) || CASILLA.test(k);
  const ir = (v, ruta) => {
    if (v !== null && typeof v === "object" && !Array.isArray(v)) {
      for (const k of Object.keys(v)) {
        if (!valida(k)) throw new Error("salida con una clave no permitida en " + (ruta || "la raíz") + ": no se escribe");
        ir(v[k], ruta ? ruta + "." + k : k);
      }
      return;
    }
    if (v === null || (typeof v === "number" && Number.isFinite(v))) return;
    throw new Error("salida con un valor que no es una cifra en " + ruta + ": no se escribe");
  };
  ir(meses, "");
}

// ─────────────────────────────────────────────────────────────────────────────
// Exportación → hojas en memoria
// ─────────────────────────────────────────────────────────────────────────────
function esquemaRce() {
  const hojas = {};
  for (const f of ESQUEMAS) Object.assign(hojas, JSON.parse(fs.readFileSync(f, "utf8")).hojas);
  return hojas;
}

// JSON.parse de Node puede citar un trozo del texto en su error: con datos reales, el mensaje no debe traer contenido.
function leerJson(ruta) {
  let texto;
  try { texto = fs.readFileSync(ruta, "utf8"); } catch (e) { throw new Error("no se pudo leer " + path.basename(ruta)); }
  try { return JSON.parse(texto); } catch (e) { throw new Error(path.basename(ruta) + " no es JSON válido"); }
}

const SAL_VALIDA = /^[0-9a-f]{32,}$/;
/** Con datos que no son el juego inventado, la sal tiene que ser propia (como manage.py rce_cifras). */
function exigirSal(origen) {
  if (String(origen || "").includes("INVENTADO")) return;
  if (!SAL_VALIDA.test(process.env.RCE_CIFRAS_SAL || "")) {
    throw new Error("Esta exportación no es el juego inventado: hace falta RCE_CIFRAS_SAL (al menos 32 caracteres "
      + "hexadecimales, la misma en los dos lados). No se hizo nada.");
  }
}

function leerExportacion(carpeta) {
  const man = leerJson(path.join(carpeta, "manifiesto.json"));
  exigirSal(man.origen);
  if (man.formato !== "rce-exportacion/1") throw new Error("la carpeta no es una exportación rce-exportacion/1");
  const esq = esquemaRce();
  const hojas = {};
  for (const nombre of Object.keys(man.hojas)) {
    if (HOJAS_IGNORADAS.has(nombre) || !esq[nombre] || /^MOVIL_/.test(nombre)) continue;
    const doc = leerJson(path.join(carpeta, man.hojas[nombre].archivo));
    const valores = doc.valores || [];
    const nEnc = esq[nombre].filas_encabezado;
    const cab = (valores[nEnc === 1 ? 0 : 1] || []).map((c) => String(c === null || c === undefined ? "" : c));
    const fuera = new Set(EXCLUIDAS[nombre] || []);
    const cols = esq[nombre].columnas.map((c) => c[0]);
    const filas = [];
    for (const fila of valores.slice(nEnc)) {
      if (!fila || fila.every((v) => v === "" || v === null || v === undefined)) continue;
      // Como repoLeerTodos en Apps Script: todas las columnas, vacías como "".
      const o = {};
      cols.forEach((c) => { if (!fuera.has(c)) o[c] = ""; });
      cab.forEach((c, i) => {
        if (!c || fuera.has(c)) return;
        const v = fila[i];
        o[c] = v === null || v === undefined ? "" : v;
      });
      filas.push(o);
    }
    hojas[nombre] = filas;
  }
  let propiedades = {};
  const fp = path.join(carpeta, "PROPIEDADES.json");
  if (fs.existsSync(fp)) propiedades = leerJson(fp).propiedades || {};
  const datos = {};
  Object.keys(propiedades).forEach((k) => {
    if (PROP_EXACTAS.has(k) || PROP_PREFIJOS.some((p) => k.startsWith(p))) datos[k] = String(propiedades[k]);
  });
  return { hojas, propiedades: datos };
}

// ─────────────────────────────────────────────────────────────────────────────
// Corrida
// ─────────────────────────────────────────────────────────────────────────────
function meses(desde, hasta) {
  let [a, m] = desde.split("-").map(Number);
  const [af, mf] = hasta.split("-").map(Number);
  if (a * 12 + m > af * 12 + mf) throw new Error("--desde es posterior a --hasta");
  const out = [];
  while (a * 12 + m <= af * 12 + mf) { out.push(a + "-" + String(m).padStart(2, "0")); if (m === 12) { a++; m = 1; } else m++; }
  return out;
}
function ultimoDia(mes) { const [a, m] = mes.split("-").map(Number); return mes + "-" + String(new Date(Date.UTC(a, m, 0)).getUTCDate()).padStart(2, "0"); }
function relojDespues(mes) { let [a, m] = mes.split("-").map(Number); if (m === 12) { a++; m = 1; } else m++; return { fecha: a + "-" + String(m).padStart(2, "0") + "-01", hora: "12:00" }; }

function correr(carpeta, desde, hasta, fuente) {
  const r = reglas(), s = sal();
  const exp = leerExportacion(carpeta);
  const S = O.cargar();
  for (const h of Object.keys(S.DB)) if (h !== "CATALOGOS") S.DB[h] = [];
  for (const k of Object.keys(S.CONFIG)) delete S.CONFIG[k];
  // CONFIG: gana la primera aparición de la clave y un valor vacío no cuenta (leerConfig).
  (exp.hojas.CONFIG || []).forEach((f) => {
    const k = String(f.CLAVE || "").trim(), v = f.VALOR === null || f.VALOR === undefined ? "" : String(f.VALOR);
    if (k && v.trim() !== "" && !Object.prototype.hasOwnProperty.call(S.CONFIG, k)) S.CONFIG[k] = v;
  });
  if (fuente) S.CONFIG.FUENTE_REM = fuente;
  const P = global.PropertiesService.getScriptProperties();
  Object.keys(exp.propiedades).forEach((k) => P.setProperty(k, exp.propiedades[k]));
  Object.keys(exp.hojas).forEach((h) => { if (h !== "CONFIG") S.DB[h] = exp.hojas[h]; });
  if (!S.DB.CATALOGOS || !S.DB.CATALOGOS.length) S.DB.CATALOGOS = exp.hojas.CATALOGOS || [];
  const estadisticasIni = JSON.stringify(S.DB.ESTADISTICAS_REM || []);
  const auditIni = JSON.stringify(S.DB.AUDIT_LOG || []);
  const ctx = { email: "cifras@inventado.test", firma: "CIF" };

  const llamar = (fn) => {
    global._ventPorCamaMemo = null;
    if (typeof global._memoReset === "function") global._memoReset();
    S.DB.CONFIG = Object.keys(S.CONFIG).map((k) => ({ CLAVE: k, VALOR: S.CONFIG[k] }));
    const res = JSON.parse(JSON.stringify(fn()));
    if (!res || res.ok !== true) throw new Error("una función de Diego no respondió ok (" + (res && res.codigo) + ")");
    return res.data;
  };

  const consola = { log: console.log, warn: console.warn, error: console.error, info: console.info };
  console.log = console.warn = console.error = console.info = () => {};
  const out = {};
  const lista = meses(desde, hasta);
  try {
    for (const mes of lista) {
      const [anio, mm] = mes.split("-");
      O.fijarReloj(relojDespues(mes));
      const libro = O.libroDeMentira();
      const sheets = global.SpreadsheetApp;
      global.SpreadsheetApp = libro;
      let d, hoja;
      try { d = llamar(() => global.generarREM(anio, mm, ctx)); } finally {
        global.SpreadsheetApp = sheets;
        hoja = O.cifrasREM28(libro);
      }
      const rem28 = {};
      Object.keys(hoja || {}).forEach((fila) => {
        (hoja[fila] || []).forEach((v, i) => { if (typeof v === "number") rem28[fila + "," + (i + 1)] = v; });
      });
      const filaRem = (S.DB.ESTADISTICAS_REM || []).find((f) => String(f.MES) === mes) || {};
      const fr = {};
      COLUMNAS_FILA_REM.forEach((c) => { fr[c] = filaRem[c] === undefined ? null : filaRem[c]; });
      try { fr.DIAG_JSON = typeof fr.DIAG_JSON === "string" ? JSON.parse(fr.DIAG_JSON) : fr.DIAG_JSON; } catch (e) { fr.DIAG_JSON = null; }
      // generarREM deja su fila: se vuelve atrás para que el mes siguiente parta igual que en Django (que no guarda).
      S.DB.ESTADISTICAS_REM = JSON.parse(estadisticasIni);
      S.DB.AUDIT_LOG = JSON.parse(auditIni);
      const sinRem28 = Object.assign({}, d); delete sinRem28.rem28;
      out[mes] = {
        rem28: sanear(rem28, r, s),
        rem: sanear(sinRem28, r, s),
        estadisticasRem: sanear(fr, r, s),
        indicadores: sanear(llamar(() => global.calcularIndicadores(mes + "-01", ultimoDia(mes))), r, s),
        stats: sanear(llamar(() => global.obtenerStats(mes + "-01", ultimoDia(mes))), r, s),
      };
    }
    O.fijarReloj(relojDespues(lista[lista.length - 1]));
    out[lista[0] + ".." + lista[lista.length - 1]] = {
      indicadores: sanear(llamar(() => global.calcularIndicadores(lista[0] + "-01", ultimoDia(lista[lista.length - 1]))), r, s),
      stats: sanear(llamar(() => global.obtenerStats(lista[0] + "-01", ultimoDia(lista[lista.length - 1]))), r, s),
    };
  } finally {
    Object.assign(console, consola);
  }
  afirmarSoloCifras(out, r);
  return out;
}

// JSON estable como el de Python (sort_keys, indent=1): mismas claves ordenadas.
function ordenado(v) {
  if (v === null || typeof v !== "object") return v;
  if (Array.isArray(v)) return v.map(ordenado);
  const o = {};
  Object.keys(v).sort((a, b) => (a < b ? -1 : a > b ? 1 : 0)).forEach((k) => { o[k] = ordenado(v[k]); });
  return o;
}

function main() {
  const args = process.argv.slice(2);
  const opt = { desde: null, hasta: null, fuente: null, salida: null };
  const pos = [];
  for (let i = 0; i < args.length; i++) {
    const m = /^--(desde|hasta|fuente|salida)$/.exec(args[i]);
    if (m) opt[m[1]] = args[++i]; else pos.push(args[i]);
  }
  const uso = "Uso: node scripts/rce-cifras.cjs <carpeta> --desde AAAA-MM --hasta AAAA-MM [--fuente PARALELO|CELULAR|EVOLUCION] --salida archivo.json";
  if (pos.length !== 1 || !/^\d{4}-\d{2}$/.test(opt.desde || "") || !/^\d{4}-\d{2}$/.test(opt.hasta || "") || !opt.salida
    || (opt.fuente && !FUENTES.includes(opt.fuente))) { process.stdout.write(uso + "\n"); process.exit(2); }
  if (!fs.existsSync(O.SIM_PATH)) { process.stdout.write("No encuentro " + O.SIM_PATH + " (RCE_KINE_DIR).\n"); process.exit(2); }
  let meses_;
  try { meses_ = correr(pos[0], opt.desde, opt.hasta, opt.fuente); } catch (e) {
    // Sin la pila ni el mensaje de un error de Diego (podría traer datos): solo los mensajes propios de este script.
    const propio = /^(Esta exportación|no se pudo leer|.* no es JSON válido|la carpeta no es|--desde|una función de Diego|salida con)/;
    process.stdout.write("No se escribió la salida: " + (propio.test(e.message) ? e.message : (e.name || "Error")) + "\n");
    process.exit(1);
  }
  const doc = { formato: "rce-cifras/1",
    meta: { lado: "google", commitKine: O.commitKine(), desde: opt.desde, hasta: opt.hasta,
      fuente: opt.fuente || "la de la exportación", sal: sal() === SAL_FIJA ? "fija" : "propia",
      selloSal: huella("__sal__", sal()) },
    meses: meses_ };
  fs.writeFileSync(opt.salida, JSON.stringify(ordenado(doc), null, 1) + "\n");
  const n = Object.values(meses_).reduce((a, b) => a + Object.keys(b).length, 0);
  process.stdout.write("Escrito " + opt.salida + " (" + Object.keys(meses_).length + " períodos, " + n + " bloques, RCE-KINE "
    + O.commitKine().slice(0, 7) + ")\n");
}

module.exports = { sanear, afirmarSoloCifras, leerExportacion, correr, meses };
if (require.main === module) main();
