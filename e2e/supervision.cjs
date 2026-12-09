/**
 * Perfil Supervisión · Enfermería (pautas IAAS) de punta a punta, en el modo demo.
 *
 *   npm run build && NODE_PATH=$(npm root -g) node e2e/supervision.cjs
 *
 * Deja capturas en e2e/capturas/ (si se pasa CAPTURAS=1) para comparar la hoja
 * impresa con la página del PCIAAS v0.6.
 */
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const PUERTO = Number(process.env.E2E_PORT ?? 4175);
const URL = `http://localhost:${PUERTO}/`;
const CAPTURAS = process.env.CAPTURAS ? path.resolve(process.env.CAPTURAS) : null;
let pasadas = 0;
const prueba = async (nombre, fn) => {
  try { await fn(); pasadas += 1; console.log(`  ok   ${nombre}`); }
  catch (e) { console.log(`  FALLA ${nombre}\n       ${e.message}`); throw e; }
};

(async () => {
  const servidor = spawn("npx", ["vite", "preview", "--port", String(PUERTO), "--strictPort"], { stdio: "ignore" });
  const errores = [];
  let nav;
  try {
    for (let i = 0; i < 60; i++) { try { if ((await fetch(URL)).ok) break; } catch {} await new Promise((r) => setTimeout(r, 250)); }
    nav = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 } });
    const m = await ctx.newPage();
    m.on("pageerror", (e) => errores.push("pageerror: " + e.message));
    m.on("console", (x) => x.type() === "error" && errores.push("console: " + x.text()));

    await prueba("la misma pantalla de ingreso: «jefatura» cae en su tablero, no en las camas", async () => {
      await m.goto(URL + "#celular");
      await m.fill("#rut", "jefatura");
      await m.fill("#pin", "kine");
      await m.click("button[type=submit]");
      await m.waitForSelector("text=Aplicar pauta");
      assert.equal(await m.locator("text=¿Cuáles son tus camas hoy?").count(), 0);
    });

    await prueba("«Registro de pacientes»: abre las camas en solo lectura (sin escalas, sin «Hoy soy», sin escribir historia) y «Pautas» devuelve al tablero", async () => {
      await m.click('button:has-text("Registro de pacientes")');
      await m.waitForSelector("text=Camas de la unidad");
      assert.ok(await m.locator(".tarjeta-medico").count() > 0, "se ven las camas ocupadas");
      assert.ok(await m.locator('button:has-text("Hoja de registro")').count() > 0, "cada cama abre su hoja de registro");
      assert.equal(await m.locator('button:has-text("Escalas")').count(), 0, "Supervisión no registra escalas");
      assert.equal(await m.locator("text=Hoy soy").count(), 0, "no es residente");
      assert.equal(await m.locator(".barra-inf").count(), 0, "sin barra para registrar");
      await m.locator('button[aria-label^="Historia clínica"]').first().click();
      await m.waitForSelector(".historia-medica");
      assert.equal(await m.locator(".historia-medica textarea").count(), 0, "la historia se lee, no se escribe");
      await m.goBack();
      await m.waitForSelector(".historia-medica", { state: "detached" });
      await m.click('button.sup-volver:has-text("Pautas")');
      await m.waitForSelector("text=Aplicar pauta");
    });

    await prueba("aplicar la pauta 26 (aspiración): obliga a responder todo y «Guardar y otro» deja la pauta en blanco", async () => {
      await m.click("button.sup-aplicar");
      await m.click('button.sup-pauta:has-text("aspiración")');
      await m.waitForSelector("text=pág. 26");
      await m.click('button:has-text("Guardar y otro")');
      await m.waitForSelector("[role=alert] >> text=Falta");
      await m.fill("#sup-sup", "A.B.C.");
      const cama = await m.locator("#sup-cama option").nth(1).getAttribute("value");
      assert.ok(cama, "hay camas ocupadas en la demo");
      await m.selectOption("#sup-cama", cama);
      await m.click('.sup-grupo-btn button:has-text("Kinesiología")');
      for (let i = 1; i <= 7; i++) await m.click(`[aria-label="Requisito ${i}"] button:has-text("${i === 4 ? "No" : "Sí"}")`);
      await m.waitForSelector(".sup-cumple.no");
      await m.click('button:has-text("Guardar y otro")');
      await m.waitForFunction(() => document.querySelector("#sup-sup")?.value === "");
      assert.equal(await m.inputValue("#sup-cama"), cama, "la cama se mantiene para el siguiente");
      await m.fill("#sup-sup", "D.E.");
      await m.click('.sup-grupo-btn button:has-text("Enfermería")');
      for (let i = 1; i <= 7; i++) await m.click(`[aria-label="Requisito ${i}"] button:has-text("Sí")`);
      await m.waitForSelector(".sup-cumple.si");
      await m.click('.sup-guardar button:text-is("Guardar")');
      await m.waitForSelector("text=Lo último aplicado");
    });

    await prueba("tablero: 2 aplicadas, 1 cumple = 50 %, y el requisito 4 encabeza lo que falla", async () => {
      await m.click('.sup-nav-inf button:has-text("Tablero")');
      await m.waitForSelector("text=Requisitos que más fallan");
      const pct = await m.locator(".sup-cifras.grandes .sup-acento").innerText();
      assert.equal(pct.trim(), "50 %");
      const falla = await m.locator(".sup-falla").first().innerText();
      assert.match(falla, /1 de 2[\s\S]*Introduce la sonda/);
    });

    await prueba("el tablero cabe en el celular y se ordena en dos columnas en el escritorio", async () => {
      const ancho = await m.evaluate(() => document.documentElement.scrollWidth);
      assert.ok(ancho <= 391, `mide ${ancho}px`);
      if (CAPTURAS) { fs.mkdirSync(CAPTURAS, { recursive: true }); await m.screenshot({ path: path.join(CAPTURAS, "tablero-celular.png"), fullPage: true }); }
      await m.setViewportSize({ width: 1280, height: 900 });
      const [a, b] = await m.locator(".sup-columnas > *").evaluateAll((es) => es.map((e) => e.getBoundingClientRect().top));
      assert.equal(a, b, "«Por pauta» y la columna de fallas quedan lado a lado");
      if (CAPTURAS) await m.screenshot({ path: path.join(CAPTURAS, "tablero-escritorio.png"), fullPage: true });
    });

    await prueba("la hoja impresa: el papel de la pág. 26 con las X en su casilla y el resumen (a, b, c)", async () => {
      await m.click('button:has-text("Hojas del mes")');
      await m.waitForSelector(".hoja-papel");
      await m.waitForFunction(() => [...document.querySelectorAll(".hoja-papel img")].every((i) => i.complete && i.naturalWidth > 0));
      assert.equal(await m.locator(".hoja-papel").count(), 1, "las dos observaciones caben en una hoja");
      const txt = await m.locator(".hoja-papel").innerText();
      assert.match(txt, /UCI Adulto/);
      assert.match(txt, /A\.B\.C\./);
      assert.match(txt, /D\.E\./);
      await m.emulateMedia({ media: "print" });
      const caja = await m.locator(".hoja-papel").boundingBox();
      assert.ok(Math.abs(caja.width / caja.height - 612 / 792) < 0.01, `proporción ${caja.width}/${caja.height}`);
      if (CAPTURAS) {
        await m.locator(".hoja-papel").screenshot({ path: path.join(CAPTURAS, "hoja-p26.png") });
        await m.pdf({ path: path.join(CAPTURAS, "hoja-p26.pdf"), format: "Letter", printBackground: true, margin: { top: 0, right: 0, bottom: 0, left: 0 } });
      }
      await m.emulateMedia({ media: "screen" });
    });

    await prueba("sin errores en la consola", async () => assert.deepEqual(errores, []));
    console.log(`\n${pasadas} pruebas de Supervisión pasaron.`);
  } finally {
    await nav?.close();
    servidor.kill();
  }
})().catch(() => process.exit(1));
