#!/usr/bin/env node
/**
 * Guion de la meta 7 (bloque 6 de la etapa 4): «la prueba final es kaptus actual y que registre en RCE, idem a la
 * funcion actual». Un turno con la app Kaptus (entrar, tomar camas, controles, eventos, ingreso, traslado, egreso,
 * historia) y la pantalla del RCE mirando, todo en UNA planilla, contra los dos lados:
 *
 *   (a) el Apps Script de Diego ejecutado aquí en Node (los .gs reales de ~/Developer/RCE-KINE, commit congelado,
 *       con el mismo mecanismo que scripts/movil-oraculo.cjs y scripts/rce-oraculo.cjs; nada en la nube);
 *   (b) Django local (manage.py meta7_turno: bases SQLite temporales, datos inventados, se niega sin DEBUG).
 *
 * Compara lo guardado (hojas y propiedades), lo que muestra el RCE (respuestas de /rce/api y la vista de Kaptus del
 * RCE) y lo que baja al teléfono (respuestas de /movil/exec y la bajada final), y lista las diferencias: las
 * deliberadas (servidor/paridad/meta7/diferencias.json, con su sección de servidor/LEEME.md) aparte de las fallas.
 *
 *   node scripts/meta7-guion.cjs                corre (a), comprueba que da lo grabado, corre (b) y compara
 *   node scripts/meta7-guion.cjs grabar         regenera servidor/paridad/meta7/grabaciones/turno.json desde (a)
 *   node scripts/meta7-guion.cjs comprobar      (a) contra la grabación (sirve para ver si Diego cambió algo)
 *   node scripts/meta7-guion.cjs django         (b) contra la grabación (no necesita el repo de Diego)
 *   node scripts/meta7-guion.cjs ver            resumen legible de la grabación, paso por paso
 *
 * Todo dato es inventado (@inventado.test, RUT inventados, llaves «…-inventada-m7»).
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { spawnSync } = require("node:child_process");

const RAIZ = path.join(__dirname, "..");
const DIR = path.join(RAIZ, "servidor", "paridad", "meta7");
const ESCENARIO = "turno";
const PYTHON = process.env.PYTHON || path.join(RAIZ, "servidor", ".venv", "bin", "python");

let M = null;   // scripts/movil-oraculo.cjs como módulo (se carga solo si hace falta el lado Apps Script)
function oraculo() {
  if (!M) M = require("./movil-oraculo.cjs");
  return M;
}

// Lo que la pantalla necesita además de lo que carga el oráculo del celular (mismo criterio que rce-oraculo.cjs).
const GS_PANTALLA = ["infra_auth.gs", "svc_plantillas.gs", "svc_notificaciones.gs", "svc_docs.gs"];
const FUNCIONES_PANTALLA = { "mantenimiento.gs": ["_cierreDatosAnio", "avisoCierreAnio"], "svc_gsa.gs": ["gsaDeEpisodio"] };

function extraerFuncion(fuente, nombre) {
  const i = fuente.indexOf("function " + nombre + "(");
  if (i === -1) throw new Error("meta7: no encuentro " + nombre);
  let j = fuente.indexOf("{", i), prof = 0;
  for (; j < fuente.length; j++) {
    if (fuente[j] === "{") prof++;
    else if (fuente[j] === "}" && --prof === 0) return fuente.slice(i, j + 1);
  }
  throw new Error("meta7: llaves sin cerrar en " + nombre);
}

let TOKENS = {};
function tokeninfo(url) {
  const m = /[?&]id_token=([^&]*)/.exec(String(url));
  const c = TOKENS[m ? decodeURIComponent(m[1]) : ""];
  if (!c) return { getResponseCode: () => 400, getContentText: () => '{"error":"invalid_token"}' };
  const cuerpo = { aud: c.aud, email: c.email, email_verified: c.verificado === false ? "false" : "true",
    exp: String(Math.floor(Date.now() / 1000) + 60 * (c.expMin === undefined ? 60 : c.expMin)), name: c.name || "" };
  return { getResponseCode: () => 200, getContentText: () => JSON.stringify(cuerpo) };
}

/** El simulador de Diego con las puertas del celular (svc_movil.gs, webapp.gs) y la pantalla (api.gs) a la vez,
 *  sobre las mismas hojas. */
function cargarCombinado() {
  const O = oraculo();
  const S = O.cargar();
  const V2 = O.V2;
  global.ERR = vm.runInNewContext(fs.readFileSync(path.join(V2, "infra_respuesta.gs"), "utf8") + "\n;ERR", {});
  const codigo = GS_PANTALLA.map((f) => fs.readFileSync(path.join(V2, f), "utf8"));
  for (const archivo of Object.keys(FUNCIONES_PANTALLA)) {
    const fuente = fs.readFileSync(path.join(V2, archivo), "utf8");
    FUNCIONES_PANTALLA[archivo].forEach((n) => codigo.push(extraerFuncion(fuente, n)));
  }
  (0, eval)(codigo.join("\n;\n"));
  global.uid = (p) => (p || "ID") + "_" + global.Utilities.getUuid();
  global.UrlFetchApp = { fetch: (url) => tokeninfo(url) };
  global.Utilities.base64EncodeWebSafe = (b) => Buffer.from(Array.isArray(b) ? b.map((x) => x & 255) : Buffer.from(String(b)))
    .toString("base64").replace(/\+/g, "-").replace(/\//g, "_");
  global.COL = {};
  const E = O.esquema();
  Object.keys(E).forEach((h) => { const m = {}; E[h].cols.forEach((c, i) => { m[c[0]] = i + 1; }); global.COL[h] = m; });
  // Como en Apps Script (y en rce-oraculo.cjs): cada lectura arma objetos nuevos desde la hoja.
  const leerTodos = global.repoLeerTodos, leerFiltrado = global.repoLeerFiltrado;
  global.repoLeerTodos = (...a) => leerTodos(...a).map((r) => Object.assign({}, r));
  global.repoLeerFiltrado = (...a) => leerFiltrado(...a).map((r) => Object.assign({}, r));
  return S;
}

function leerEscenario() {
  return JSON.parse(fs.readFileSync(path.join(DIR, "escenarios", ESCENARIO + ".json"), "utf8"));
}

/** Prepara la planilla del escenario (como `ejecutar` del oráculo del celular). Devuelve el contexto. */
function prepararAppsScript(esc) {
  const O = oraculo();
  const S = cargarCombinado();
  TOKENS = esc.tokens || {};
  const ctx = { S, llaves: esc.llaves || {} };
  O.fijarReloj(esc.reloj);
  for (const h of Object.keys(S.DB)) if (h !== "CATALOGOS") S.DB[h] = [];
  S.DB.KAPTUS_EVENTOS = [];
  for (const k of Object.keys(S.CONFIG)) delete S.CONFIG[k];
  Object.assign(S.CONFIG, { NUM_CAMAS: "12" }, esc.config || {});
  const nCamas = esc.camas || parseInt(S.CONFIG.NUM_CAMAS, 10);
  for (let i = 1; i <= nCamas; i++) S.DB.CAMAS_ESTADO.push({ ID_CAMA: String(i), OCUPADA: false });
  const P = global.PropertiesService.getScriptProperties();
  for (const k of Object.keys(esc.propiedades || {})) {
    if (esc.propiedades[k] === null) P.deleteProperty(k); else P.setProperty(k, O.sustituir(esc.propiedades[k], ctx));
  }
  global.mov_inicializarLibro();
  O.sembrar(esc.siembra, ctx);
  ctx.propsIni = {};
  P.getKeys().forEach((k) => { ctx.propsIni[k] = P.getProperty(k); });
  ctx.dbIni = {};
  for (const h of Object.keys(S.DB)) ctx.dbIni[h] = JSON.stringify(S.DB[h]);
  return ctx;
}

/** Un paso: `api` va a la pantalla (api.gs); lo demás, a la puerta del celular (doPost/doGet). */
function pasoAppsScript(paso, ctx) {
  const O = oraculo();
  if (paso.api === undefined) return O.ejecutarPaso(paso, ctx);
  O.fijarReloj(paso.reloj);
  O.CANDADO.intentos = 0;
  O.CANDADO.fallas = new Set(paso.candadoFalla || []);
  try {
    global._ventPorCamaMemo = null;   // cada petición es un proceso nuevo (rce-oraculo.cjs)
    ctx.S.DB.CONFIG = Object.keys(ctx.S.CONFIG).map((k) => ({ CLAVE: k, VALOR: ctx.S.CONFIG[k] }));
    const datos = O.sustituir(paso.datos === undefined ? {} : paso.datos, ctx);
    const r = global.api(paso.api, datos, paso.token === undefined ? null : paso.token);
    return r === undefined ? { _sinRespuesta: true } : JSON.parse(JSON.stringify(r));
  } catch (e) {
    return { _excepcion: String(e && e.message || e) };
  } finally {
    O.CANDADO.fallas = new Set();
  }
}

/** Lo que queda al final: la bajada del teléfono, la vista de Kaptus del RCE, las hojas y las propiedades. */
function finalAppsScript(esc, ctx) {
  const O = oraculo();
  const S = ctx.S;
  O.CANDADO.fallas = new Set();
  const camas = (S.DB.CAMAS_ESTADO || []).map((c) => parseInt(c.ID_CAMA, 10)).filter((n) => n > 0);
  const llApp = ctx.llaves.app || "", llEst = ctx.llaves.estacion || "";
  const bajada = {
    leer: O.get({ token: llApp, desde: "" }),
    dotacion: O.get({ token: llApp, recurso: "dotacion" }),
    historias: O.post(JSON.stringify({ accion: "historias", token: llApp, camas })),
    inventario: O.post(JSON.stringify({ accion: "inventario", token: llApp })),
    referencia: O.get({ token: llEst, recurso: "referencia" }),
  };
  const vista = O.vistaRce(S);
  const avisos = [];
  const hojas = {};
  O.HOJAS_MOVIL.forEach((h) => { hojas[h] = O.volcarHojaMovil(h, O.pinesDe(esc)); });
  O.HOJAS_RCE.forEach((h) => { hojas[h] = O.volcarHojaRce(S.DB, h, avisos); });
  Object.keys(S.DB).sort().forEach((h) => {
    if (O.HOJAS_RCE.indexOf(h) !== -1) return;
    if (JSON.stringify(S.DB[h]) !== (ctx.dbIni[h] === undefined ? "[]" : ctx.dbIni[h])) hojas[h] = O.volcarHojaRce(S.DB, h, avisos);
  });
  const P = global.PropertiesService.getScriptProperties();
  const propiedades = {};
  Array.from(new Set(Object.keys(ctx.propsIni).concat(P.getKeys()))).sort().forEach((k) => {
    const v = P.getProperty(k);
    if (v !== ctx.propsIni[k]) propiedades[k] = v;
  });
  const final = { hojas, propiedades, vistaRce: vista, bajada };
  if (avisos.length) final.avisosEsquema = avisos;
  return final;
}

/** Corre el turno entero contra el Apps Script de Diego. */
function correrAppsScript() {
  const O = oraculo();
  const esc = leerEscenario();
  const ctx = prepararAppsScript(esc);
  const consola = { log: console.log, warn: console.warn, error: console.error, info: console.info };
  const avisosConsola = [];
  console.log = console.warn = console.error = console.info = (...a) => { avisosConsola.push(a.map(String).join(" ")); };
  const pasos = [];
  let final;
  try {
    (esc.pasos || []).forEach((p) => {
      const r = { lado: p.api !== undefined ? "rce" : "telefono", respuesta: pasoAppsScript(p, ctx) };
      if (p.nota) r.nota = p.nota;
      pasos.push(r);
    });
    final = finalAppsScript(esc, ctx);
  } finally {
    Object.assign(console, consola);
    Math.random = O.RANDOM_REAL;
  }
  return O.enmascarar({ oraculo: { repo: "RCE-KINE", commit: O.commitKine() }, escenario: esc.nombre, reloj: esc.reloj,
    pasos, final });
}

// ─────────────────────────────────────────────────────────────────────────────
// Modos
// ─────────────────────────────────────────────────────────────────────────────
const GRABACION = path.join(DIR, "grabaciones", ESCENARIO + ".json");
function escribir(m) { process.stdout.write(m + "\n"); }

function exigirRepoDiego() {
  if (!fs.existsSync(oraculo().SIM_PATH)) {
    escribir("No encuentro el simulador de Diego (" + oraculo().SIM_PATH + "). Pon RCE_KINE_DIR o corre solo `django`.");
    process.exit(2);
  }
}

function grabar() {
  exigirRepoDiego();
  const g = correrAppsScript();
  fs.writeFileSync(GRABACION, oraculo().texto(g));
  escribir("grabado  " + path.relative(RAIZ, GRABACION) + " (" + g.pasos.length + " pasos, RCE-KINE " + g.oraculo.commit.slice(0, 10) + ")");
}

function comprobar() {
  exigirRepoDiego();
  const O = oraculo();
  const g = correrAppsScript();
  if (!fs.existsSync(GRABACION)) { escribir("FALTA la grabación: corre `grabar`."); return false; }
  const guardado = fs.readFileSync(GRABACION, "utf8");
  if (guardado === O.texto(g)) { escribir("(a) Apps Script: igual a la grabación (" + g.pasos.length + " pasos)"); return true; }
  const sinCommit = (x) => Object.assign({}, x, { oraculo: { repo: x.oraculo.repo } });
  const d = O.primeraDiferencia(sinCommit(JSON.parse(guardado)), sinCommit(JSON.parse(O.texto(g))));
  if (!d) { escribir("(a) Apps Script: mismo comportamiento (cambió solo el commit de RCE-KINE)"); return true; }
  escribir("(a) Apps Script: DIFIERE de la grabación · " + d.slice(0, 600));
  return false;
}

function django() {
  if (!fs.existsSync(PYTHON)) { escribir("No encuentro " + PYTHON + " (crea servidor/.venv o pon PYTHON)."); return false; }
  const r = spawnSync(PYTHON, ["manage.py", "meta7_turno"], { cwd: path.join(RAIZ, "servidor"), stdio: "inherit",
    env: Object.assign({}, process.env, { DEBUG: "true", TZ: "America/Santiago" }) });
  return r.status === 0;
}

function ver() {
  const O = oraculo();
  const g = JSON.parse(fs.readFileSync(GRABACION, "utf8"));
  const esc = leerEscenario();
  escribir("Meta 7 · " + g.escenario + " · RCE-KINE " + g.oraculo.commit.slice(0, 10) + "\n" + esc.descripcion);
  g.pasos.forEach((p, i) => {
    const e = esc.pasos[i] || {};
    const que = e.api ? "RCE " + e.api : e.post ? "TELÉFONO POST " + (e.post.accion || "?") : e.get ? "TELÉFONO GET " + JSON.stringify(e.get) : "?";
    escribir(String(i).padStart(2) + ". " + (e.reloj ? "[" + (e.reloj.hora || "") + "] " : "") + que + (p.nota ? " — " + p.nota : ""));
    escribir("      → " + O.resumenRespuesta(p.respuesta));
  });
  escribir("Final · filas por hoja: " + Object.keys(g.final.hojas).map((h) => h + "=" + (g.final.hojas[h] === null ? "∅" : g.final.hojas[h].length)).join(" "));
}

function main() {
  const modo = process.argv[2] || "todo";
  if (modo === "grabar") return grabar();
  if (modo === "ver") return ver();
  if (modo === "comprobar") { if (!comprobar()) process.exit(1); return; }
  if (modo === "django") { if (!django()) process.exit(1); return; }
  if (modo === "todo") {
    const a = comprobar();
    const b = django();
    escribir(a && b ? "META 7: (a) y (b) dan lo mismo, salvo las diferencias declaradas." : "META 7: HAY DIFERENCIAS (ver arriba).");
    if (!(a && b)) process.exit(1);
    return;
  }
  escribir("Uso: node scripts/meta7-guion.cjs [todo|grabar|comprobar|django|ver]");
  process.exit(2);
}

if (require.main === module) main();
else module.exports = { leerEscenario, prepararAppsScript, pasoAppsScript, finalAppsScript, correrAppsScript, cargarCombinado };
