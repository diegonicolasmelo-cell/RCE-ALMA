/*
 * Gancho del puente de guardias (bloque 4b de la etapa 4). Se carga con `node -r` ANTES de cada guardia de navegador
 * de Diego (`~/Developer/RCE-KINE/build/checks/*.js`) para que corra SIN editar su archivo:
 *
 * 1. `require('playwright-core')` (o `playwright`) devuelve el Playwright de NODE_PATH, envuelto.
 * 2. `chromium.launch({executablePath:'/opt/pw-browsers/chromium'})`: si esa ruta no existe en este equipo se usa el
 *    Chromium de Playwright (la ruta de Diego es la de su contenedor).
 * 3. Con PUENTE_BASE (modo «django»): cada página nace con la sesión de pantalla de la kinesióloga de ensayo (cookie
 *    `rce_sesion` + `csrftoken`, abiertas una sola vez por guardia con POST /rce/ingreso) y `page.goto('file://…/v2/
 *    index.html')` va a `PUENTE_BASE/rce/` (la copia congelada servida por Django, con adaptador, filtro y CSP).
 *    Después de cargar espera a que la red quede quieta: el arranque de Diego ahora pide a Django por la red, no a
 *    su `google.script.run` simulado (que la guardia instala, pero el adaptador ya no lo llama).
 * 4. Sin PUENTE_BASE (modo «file»): solo el punto 2. Sirve de línea de base: lo que falla así falla también con Diego.
 *
 * Variables: PUENTE_BASE, PUENTE_INDEX (ruta absoluta del v2/index.html de Diego que se reemplaza), PUENTE_CORREO,
 * PUENTE_PIN, PUENTE_SIN_CSP=1 (diagnóstico: bypassCSP en cada contexto), PUENTE_ESPIA=0 (sin espía en paralelo),
 * PUENTE_ESPEJO=1 (vuelta espejo).
 */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const Module = require("node:module");

const BASE = process.env.PUENTE_BASE || "";
const INDEX = process.env.PUENTE_INDEX ? path.resolve(process.env.PUENTE_INDEX) : "";
const SIN_CSP = process.env.PUENTE_SIN_CSP === "1";

/** 'file:///…/v2/index.html?x#y' → BASE + '/rce/?x#y' si es el index de Diego; si no, igual. */
function traducir(url, base = BASE, index = INDEX) {
  if (!base || !index || typeof url !== "string" || !url.startsWith("file://")) return url;
  const m = /^file:\/\/([^?#]*)([?#].*)?$/.exec(url);
  if (!m) return url;
  let ruta;
  try { ruta = path.resolve(decodeURIComponent(m[1])); } catch (_) { return url; }
  if (ruta !== index) return url;
  return base.replace(/\/$/, "") + "/rce/" + (m[2] || "");
}

/** Quita executablePath si no existe en este equipo (la de Diego es la de su contenedor). */
function opcionesLanzar(opts) {
  const o = Object.assign({}, opts || {});
  if (o.executablePath && !fs.existsSync(o.executablePath)) delete o.executablePath;
  if (process.env.PUENTE_CHROMIUM) o.executablePath = process.env.PUENTE_CHROMIUM;
  return o;
}

let galletas = null;
async function abrirSesion() {
  if (galletas) return galletas;
  const correo = process.env.PUENTE_CORREO, pin = process.env.PUENTE_PIN;
  const r1 = await fetch(BASE + "/rce/");
  const html = await r1.text();
  const csrfCookie = /csrftoken=([^;]+)/.exec(r1.headers.get("set-cookie") || "");
  const cfg = /<script[^>]*id="rce-adaptador-cfg"[^>]*>([\s\S]*?)<\/script>/.exec(html);
  if (!csrfCookie || !cfg) throw new Error("puente: /rce/ no trae csrftoken o la configuración del adaptador (¿falta la copia de Diego?)");
  const csrf = JSON.parse(cfg[1]).csrf;
  const r2 = await fetch(BASE + "/rce/ingreso", {
    method: "POST",
    headers: { "Content-Type": "text/plain;charset=utf-8", "X-CSRFToken": csrf, Cookie: "csrftoken=" + csrfCookie[1] },
    body: JSON.stringify({ correo, pin }),
  });
  const j = await r2.json();
  const sesion = /rce_sesion=([^;]+)/.exec(r2.headers.get("set-cookie") || "");
  if (!j.ok || !sesion) throw new Error("puente: no se pudo abrir la sesión de ensayo: " + JSON.stringify(j));
  const url = BASE + "/rce/";
  galletas = [
    { name: "csrftoken", value: csrfCookie[1], url },
    { name: "rce_sesion", value: sesion[1], url, httpOnly: true, sameSite: "Strict" },
  ];
  return galletas;
}

/** Nombres de los campos del sobre (sin valores). */
function camposDe(d) {
  return d && typeof d === "object" && !Array.isArray(d) ? Object.keys(d).sort().join(",") : (Array.isArray(d) ? "lista(" + d.length + ")" : "");
}

/** Forma de una respuesta sin sus valores: `lista(n)`, `{clave:forma,…}` (un nivel más), `valor` o `nulo`. */
function forma(v, hondo = 0) {
  if (v === null || v === undefined) return "nulo";
  if (Array.isArray(v)) return "lista(" + v.length + ")";
  if (typeof v === "object") {
    const ks = Object.keys(v);
    if (hondo >= 1) return "{" + ks.length + " claves}";
    return "{" + ks.slice(0, 12).map((k) => k + ":" + forma(v[k], hondo + 1)).join(",") + (ks.length > 12 ? ",…" : "") + "}";
  }
  return typeof v === "boolean" ? String(v) : "valor";
}

function envolverPagina(pag) {
  if (!BASE || pag.__puente) return pag;
  pag.__puente = true;
  // Cada respuesta de /rce/api que no es ok queda anotada (sin datos: solo acción, código y mensaje).
  // Espía (traza): CADA POST /rce/api deja una línea `[espia] ACCION campos=[…] → ok forma` o `→ CÓDIGO`, con los
  // NOMBRES de los campos enviados y la FORMA de la respuesta (claves y largos), nunca los valores: sin contenido clínico.
  // Las que la guardia no alcanzó a ver contestadas (cerró la página antes) quedan como «sin respuesta al cerrar».
  const pendientes = new Set();
  pag.on("request", (req) => { if (/\/rce\/api$/.test(req.url()) && req.method() === "POST") pendientes.add(req); });
  pag.on("close", () => {
    for (const req of pendientes) {
      try { const sobre = JSON.parse(req.postData() || "{}"); process.stderr.write(`[espia] ${sobre.accion} campos=[${camposDe(sobre.datos)}] → sin respuesta al cerrar la página\n`); } catch (_) { /* nada */ }
    }
  });
  pag.on("response", async (resp) => {
    if (!/\/rce\/api$/.test(resp.url())) return;
    pendientes.delete(resp.request());
    try {
      const sobre = JSON.parse(resp.request().postData() || "{}");
      const accion = sobre.accion;
      const j = await resp.json();
      process.stderr.write(`[espia] ${accion} campos=[${camposDe(sobre.datos)}] → ${j && j.ok ? "ok " + forma(j.data) : (j && j.codigo) || "?"}\n`);
      if (j && j.ok === false) {
        process.stderr.write(`[puente] /rce/api ${accion} → ${j.codigo || "?"}: ${String(j.error || "").slice(0, 160)}\n`);
      }
    } catch (_) { /* respuesta sin cuerpo JSON */ }
  });
  const irOriginal = pag.goto.bind(pag);
  pag.goto = async (url, opciones) => {
    const nueva = traducir(url);
    if (nueva !== url) process.stderr.write("[puente] pantalla servida por Django: " + nueva + "\n");
    const r = await irOriginal(nueva, opciones);
    if (nueva !== url) await pag.waitForLoadState("networkidle", { timeout: 15000 }).catch(() => {});
    return r;
  };
  return pag;
}

/* Modo espejo (PUENTE_ESPEJO=1, diagnóstico de la segunda vuelta): la página sigue siendo la de Django (adaptador,
 * filtro, CSP, sesión), pero cada POST /rce/api lo contesta el google.script.run simulado que instaló la guardia, con
 * lo que el adaptador ya armó (patientId agregado, caracteres restaurados). Así se separa «faltaban los datos o el
 * espía del servidor simulado» de «la página servida por Django se porta distinto». */
function espejoEnPagina() {
  const original = window.fetch;
  window.fetch = function (url, opciones) {
    const g = window.google && window.google.script && window.google.script.run;
    if (!g || !/\/rce\/api$/.test(String(url)) || !opciones || opciones.method !== "POST") return original.apply(this, arguments);
    const sobre = JSON.parse(opciones.body || "{}");
    return new Promise((res) => {
      const responder = (v) => res(new Response(JSON.stringify(v === undefined ? null : v), { status: 200, headers: { "Content-Type": "application/json" } }));
      try {
        window.google.script.run.withSuccessHandler(responder)
          .withFailureHandler((e) => responder({ ok: false, error: (e && e.message) || String(e) }))
          .api(sobre.accion, sobre.datos, sobre.token);
      } catch (e) { responder({ ok: false, error: String((e && e.message) || e) }); }
    });
  };
}

/* Espía en paralelo (por defecto en modo «django»; PUENTE_ESPIA=0 lo apaga): cada POST /rce/api sigue yendo a Django
 * y su respuesta es la que ve la pantalla, pero el mismo sobre (acción y datos que armó el adaptador) también se le
 * pasa, en el mismo instante y con manejadores vacíos, al google.script.run simulado que instaló la guardia. Así las
 * guardias que miran su propio espía (`window._ll`, `_calls`…) ven lo que de verdad se mandó a Django, sin que su
 * servidor simulado conteste nada a la pantalla. */
function espiaEnPagina() {
  const original = window.fetch;
  window.fetch = function (url, opciones) {
    try {
      if (/\/rce\/api$/.test(String(url)) && opciones && opciones.method === "POST") {
        const g = window.google && window.google.script && window.google.script.run;
        if (g) {
          const sobre = JSON.parse(opciones.body || "{}");
          const nada = function () {};
          let r = g;
          if (typeof r.withSuccessHandler === "function") r = r.withSuccessHandler(nada);
          if (r && typeof r.withFailureHandler === "function") r = r.withFailureHandler(nada);
          if (r && typeof r.api === "function") r.api(sobre.accion, sobre.datos, sobre.token);
        }
      }
    } catch (_) { /* el espía nunca rompe la petición real */ }
    return original.apply(this, arguments);
  };
}

async function prepararContexto(ctx) {
  if (!BASE) return ctx;
  if (process.env.PUENTE_ESPEJO === "1") await ctx.addInitScript(espejoEnPagina);
  else if (process.env.PUENTE_ESPIA !== "0") await ctx.addInitScript(espiaEnPagina);
  await ctx.addCookies(await abrirSesion());
  const nuevaOriginal = ctx.newPage.bind(ctx);
  ctx.newPage = async () => envolverPagina(await nuevaOriginal());
  return ctx;
}

function envolverNavegador(nav) {
  const contextoOriginal = nav.newContext.bind(nav);
  const opcionesContexto = (o) => Object.assign({}, o || {}, SIN_CSP ? { bypassCSP: true } : {});
  nav.newContext = async (o) => prepararContexto(await contextoOriginal(opcionesContexto(o)));
  nav.newPage = async (o) => {
    // Como browser.newPage de Playwright: un contexto propio que se cierra con la página.
    const ctx = await nav.newContext(o);
    const pag = await ctx.newPage();
    const cerrar = pag.close.bind(pag);
    pag.close = async (x) => { await cerrar(x); await ctx.close().catch(() => {}); };
    return pag;
  };
  return nav;
}

function envolverPlaywright(pw) {
  const chromium = Object.create(pw.chromium);
  chromium.launch = async (opts) => envolverNavegador(await pw.chromium.launch(opcionesLanzar(opts)));
  return Object.assign(Object.create(pw), { chromium });
}

let pwEnvuelto = null;
const cargarOriginal = Module._load;
function playwrightPropio() {
  if (pwEnvuelto) return pwEnvuelto;
  // Se resuelve desde este archivo (NODE_PATH), no desde la guardia (Diego trae otra versión sin su Chromium).
  const req = (nombre) => cargarOriginal.call(Module, Module.createRequire(__filename).resolve(nombre), module, false);
  let pw;
  try { pw = req("playwright"); } catch (_) { pw = req("playwright-core"); }
  pwEnvuelto = envolverPlaywright(pw);
  return pwEnvuelto;
}

if (require.main !== module && !process.env.PUENTE_SOLO_FUNCIONES) {
  Module._load = function (pedido) {
    if (pedido === "playwright-core" || pedido === "playwright") return playwrightPropio();
    return cargarOriginal.apply(this, arguments);
  };
}

module.exports = { traducir, opcionesLanzar, espiaEnPagina, camposDe, forma };
