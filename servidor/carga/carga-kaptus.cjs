#!/usr/bin/env node
/**
 * Prueba de carga de Kaptus (celular, `/movil/exec`) y del RCE de escritorio (`/rce/`), con N personas a la vez.
 * Nace de `carga.cjs` (rama feature/mudanza-etapa-1-carga, que prueba el contrato de TENS).
 *
 * Cada persona entra UNA vez con su cuenta de prueba y repite hasta el final:
 *   - celular: baja novedades cada 30 s, como la app (la primera vez, todo); a veces sincroniza una cola VACÍA;
 *   - escritorio: abre `/rce/`, pide el arranque y todas las camas, y las refresca cada `--cicloPc` segundos.
 * NO ESCRIBE DATOS CLÍNICOS. El servidor sí anota lo suyo (sesiones, intentos, bitácora de ingresos).
 * No guarda ni imprime lo que responde el servidor: solo tiempos, códigos HTTP y códigos de error.
 *
 * Se detiene sola si en los últimos 30 s los errores pasan del 5 % o el 95 % tarda más de 5 s.
 * Meta (diseño de la mudanza, etapa 1): el 95 % de las peticiones bajo 1 s y sin errores.
 *
 *   node servidor/carga/carga-kaptus.cjs --url https://HOST --cuentas cuentas.json --celulares 60 --pc 20 --minutos 10
 *
 * `--cuentas`: [{"correo","pin"}] de PRUEBA, una por persona (dos personas pueden compartirla, pero entonces no se
 * prueba el ingreso de verdad). Ese archivo no va al repo. Llave de la app solo si el servidor la pide: CARGA_LLAVE.
 * Sale con 0 si cumple la meta, 2 si no la cumple o se cortó, 1 si no pudo partir.
 */
"use strict";
const fs = require("node:fs");

const VENTANA_MS = 30_000;
const MIN_MUESTRAS = 20;
const MAX_ERRORES = 0.05;
const MAX_P95_MS = 5000;
const META_MS = 1000;
const ESPERA_MS = 30_000; // la misma espera que la app

function argumentos(argv) {
  const a = { url: "", cuentas: "", celulares: 60, pc: 20, minutos: 10, rampa: 120, cicloCelular: 30, cicloPc: 60, salida: "" };
  for (let i = 2; i < argv.length; i += 2) {
    const k = argv[i].replace(/^--/, "");
    if (!(k in a)) throw new Error(`Opción desconocida: ${argv[i]}`);
    if (argv[i + 1] === undefined) throw new Error(`Falta el valor de --${k}`);
    a[k] = typeof a[k] === "number" ? Number(argv[i + 1]) : argv[i + 1];
    if (typeof a[k] === "number" && !(Number.isFinite(a[k]) && a[k] >= 0)) throw new Error(`--${k} debe ser un número`);
  }
  if (!a.url || !a.cuentas) throw new Error("Faltan --url y --cuentas");
  if (a.celulares + a.pc < 1 || !a.minutos || !a.cicloCelular || !a.cicloPc) throw new Error("Personas, minutos y ciclos deben ser mayores que 0");
  a.url = new URL(a.url).origin;
  return a;
}

const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const percentil = (v, p) => (v.length ? v[Math.max(0, Math.ceil((p / 100) * v.length) - 1)] : null);

function resumen(muestras) {
  const ms = muestras.map((m) => m.ms).sort((x, y) => x - y);
  const porError = {};
  for (const m of muestras) if (m.error) porError[m.error] = (porError[m.error] || 0) + 1;
  const errores = muestras.filter((m) => m.error).length;
  return { peticiones: muestras.length, p50: percentil(ms, 50), p95: percentil(ms, 95), max: ms.at(-1) ?? null,
    errores, porError };
}

async function main() {
  const a = argumentos(process.argv);
  const cuentas = JSON.parse(fs.readFileSync(a.cuentas, "utf8"));
  if (!Array.isArray(cuentas) || !cuentas.length) throw new Error("--cuentas no trae cuentas");
  const personas = a.celulares + a.pc;
  if (cuentas.length < personas) process.stderr.write(`[carga] AVISO: ${cuentas.length} cuentas para ${personas} personas; algunas la comparten.\n`);
  const llave = process.env.CARGA_LLAVE ? { token: process.env.CARGA_LLAVE } : {};

  const inicio = Date.now();
  const fin = inicio + a.rampa * 1000 + a.minutos * 60_000;
  const muestras = [];
  let detener = null;
  let dentro = 0;
  const sigue = () => !detener && Date.now() < fin;

  async function pedir(tipo, ruta, opciones, esJson = true) {
    const m = { t: Date.now() - inicio, tipo, ms: 0, error: null };
    const t0 = performance.now();
    let json = null, cookies = [];
    try {
      const r = await fetch(a.url + ruta, { ...opciones, redirect: "error", signal: AbortSignal.timeout(ESPERA_MS) });
      const texto = await r.text();
      cookies = r.headers.getSetCookie().map((c) => c.split(";")[0]);
      if (r.status !== 200) m.error = `HTTP_${r.status}`;
      else if (esJson) {
        try { json = JSON.parse(texto); } catch { m.error = "NO_JSON"; }
        if (json && json.ok !== true) m.error = String(json.codigo || json.error || "SIN_OK").slice(0, 40);
      } else json = texto;
    } catch (e) {
      m.error = e && e.name === "TimeoutError" ? "TIEMPO" : "RED";
    }
    m.ms = Math.round(performance.now() - t0);
    m.t = Date.now() - inicio;
    muestras.push(m);
    return m.error ? null : { json, cookies };
  }

  const enviar = (tipo, ruta, cuerpo, extra = {}) =>
    pedir(tipo, ruta, { method: "POST", headers: { "Content-Type": "text/plain;charset=utf-8", ...extra }, body: JSON.stringify(cuerpo) });

  async function celular(cuenta) {
    const movil = (tipo, cuerpo) => enviar(tipo, "/movil/exec", { ...llave, ...cuerpo });
    const e = await movil("celular: entrar", { accion: "login", correo: cuenta.correo, pin: cuenta.pin });
    if (!e) return;
    dentro++;
    const sesion = e.json.sesion;
    let desde = null;
    while (sigue()) {
      const r = await movil(desde ? "celular: novedades" : "celular: primera bajada", { accion: "leer", sesion, ...(desde ? { desde } : {}) });
      if (r) desde = r.json.servidorEn || desde;
      if (Math.random() < 0.3 && sigue()) {
        await movil("celular: sincronizar (vacío)", { accion: "sincronizar", sesion, rutAutor: cuenta.correo, episodios: [], controles: [], eventos: [], apk: [], paraRce: [] });
      }
      await dormir(a.cicloCelular * 1000 * (0.85 + 0.3 * Math.random()));
    }
    await movil("celular: salir", { accion: "cerrarSesion", sesion });
  }

  async function escritorio(cuenta) {
    const tarro = new Map();
    const guardar = (r) => { for (const c of r ? r.cookies : []) tarro.set(c.slice(0, c.indexOf("=")), c.slice(c.indexOf("=") + 1)); };
    const cabeceras = () => ({ Cookie: [...tarro].map(([k, v]) => `${k}=${v}`).join("; "), "X-CSRFToken": tarro.get("csrftoken") || "",
      Origin: a.url, Referer: `${a.url}/rce/`, "X-RCE-Uso": "1", "X-RCE-Persona": encodeURIComponent(cuenta.correo) });
    const pagina = await pedir("pc: abrir página", "/rce/", {}, false);
    if (!pagina) return;
    guardar(pagina);
    const e = await enviar("pc: entrar", "/rce/ingreso", { correo: cuenta.correo, pin: cuenta.pin }, cabeceras());
    if (!e) return;
    dentro++;
    guardar(e);
    const api = (accion) => enviar(`pc: ${accion}`, "/rce/api", { accion, datos: {} }, cabeceras());
    await api("GET_BOOT");
    while (sigue()) {
      await api("GET_TODAS_CAMAS");
      await dormir(a.cicloPc * 1000 * (0.85 + 0.3 * Math.random()));
    }
    await enviar("pc: salir", "/rce/salir", {}, cabeceras());
  }

  const vigia = setInterval(() => {
    const ahora = Date.now() - inicio;
    const v = muestras.filter((m) => m.t >= ahora - VENTANA_MS);
    if (detener || v.length < MIN_MUESTRAS) return;
    const r = resumen(v);
    if (r.errores / v.length > MAX_ERRORES) detener = `más del 5 % de errores en 30 s (${JSON.stringify(r.porError)})`;
    else if (r.p95 > MAX_P95_MS) detener = `el 95 % tardó hasta ${r.p95} ms en 30 s`;
    if (detener) process.stderr.write(`[carga] CORTE AUTOMÁTICO: ${detener}\n`);
  }, 2000);
  const avance = setInterval(() => {
    const r = resumen(muestras);
    process.stderr.write(`[carga] ${Math.round((Date.now() - inicio) / 1000)} s · ${dentro}/${personas} dentro · ${r.peticiones} peticiones · p95 ${r.p95} ms · errores ${r.errores}\n`);
  }, 15_000);
  process.once("SIGINT", () => { detener = "detenida a mano"; });

  await Promise.all(Array.from({ length: personas }, async (_, n) => {
    await dormir((a.rampa * 1000 * n) / personas);
    if (!sigue()) return;
    // Los PC se reparten entre los celulares: entran mezclados, como en un cambio de turno.
    const esPc = Math.floor(((n + 1) * a.pc) / personas) > Math.floor((n * a.pc) / personas);
    await (esPc ? escritorio : celular)(cuentas[n % cuentas.length]);
  }));
  clearInterval(vigia);
  clearInterval(avance);

  const total = resumen(muestras);
  const porTipo = {};
  for (const t of [...new Set(muestras.map((m) => m.tipo))].sort()) porTipo[t] = resumen(muestras.filter((m) => m.tipo === t));
  const cumple = !detener && dentro === personas && total.errores === 0 && total.p95 < META_MS;
  const informe = { url: a.url, inicio: new Date(inicio).toISOString(), celulares: a.celulares, pc: a.pc, entraron: dentro,
    minutos: a.minutos, rampaSegundos: a.rampa, corte: detener, cumpleMeta: cumple, total, porTipo };
  if (a.salida) fs.writeFileSync(a.salida, JSON.stringify(informe, null, 2));
  process.stdout.write(JSON.stringify(informe, null, 2) + "\n");
  process.exitCode = cumple ? 0 : 2;
}

main().catch((e) => { process.stderr.write(`[carga] ${e.message}\n`); process.exitCode = 1; });
