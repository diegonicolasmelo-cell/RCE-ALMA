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

    await prueba("hoja de pacientes: se rellena, queda guardada al volver a abrir y la hoja lleva la fecha de hoy y todas las camas", async () => {
      const abrir = () => m.click('button.sup-aplicar:has-text("Hoja de pacientes")');
      await abrir();
      const una = m.locator(".he-paciente").first();
      await una.waitFor();
      const camas = await m.locator(".he-paciente").count();
      assert.equal(camas, 18, "la demo tiene la unidad llena");
      await una.getByLabel("Tipo de aislamiento").selectOption("Contacto");
      assert.deepEqual(await una.getByLabel("Tipo de aislamiento").locator("option").allInnerTexts(), ["—", "Gotitas", "Aéreo", "Contacto", "Estándar"]);
      const dx = await una.locator(".he-dx").innerText();
      assert.ok(dx.length > 3, "se ve el diagnóstico");
      await una.getByLabel("KPC").selectOption("N/A");
      await una.getByLabel("CVC").check();
      await una.getByLabel("TENS").fill("Ana");
      const vmi = await una.getByLabel("VMI").isChecked();
      assert.ok(await m.evaluate(() => document.documentElement.scrollWidth) <= 391, "cabe en el celular");
      if (CAPTURAS) { fs.mkdirSync(CAPTURAS, { recursive: true }); await m.screenshot({ path: path.join(CAPTURAS, "pacientes-celular.png") }); }
      await m.waitForTimeout(300);
      await m.reload();
      await abrir();
      await una.waitFor();
      assert.equal(await una.getByLabel("Tipo de aislamiento").inputValue(), "Contacto");
      assert.equal(await una.getByLabel("KPC").inputValue(), "N/A");
      assert.ok(await una.getByLabel("CVC").isChecked());
      assert.equal(await una.getByLabel("TENS").inputValue(), "Ana");
      assert.equal(await una.getByLabel("VMI").isChecked(), vmi);
      await m.setViewportSize({ width: 1280, height: 900 });
      if (CAPTURAS) await m.screenshot({ path: path.join(CAPTURAS, "pacientes-escritorio.png") });
      const casillas = await una.locator(".he-casilla").evaluateAll((es) => es.map((e) => { const c = e.getBoundingClientRect(); return [c.width, c.height, e.scrollWidth - e.clientWidth]; }));
      assert.ok(casillas.every(([w, h, sobra]) => Math.abs(w - casillas[0][0]) <= 1 && h === casillas[0][1] && sobra <= 0), `CVC, CUP y VMI iguales en pantalla: ${JSON.stringify(casillas)}`);
      const camposY = await una.locator(".he-campos input[type=text], .he-campos select, .he-casilla").evaluateAll((es) => es.map((e) => e.getBoundingClientRect().bottom));
      assert.ok(Math.max(...camposY) - Math.min(...camposY) <= 1, "los campos quedan en la misma línea");
      await m.click('button:has-text("Ver e imprimir")');
      const hoja = m.frameLocator(".visor-hoja-marco");
      await hoja.locator("tbody tr").first().waitFor();
      assert.equal(await hoja.locator("tbody tr").count(), camas);
      const d = new Date();
      const hoy = [d.getDate(), d.getMonth() + 1, d.getFullYear()].map((n) => String(n).padStart(2, "0")).join("-");
      assert.equal(await hoja.locator("thead .fecha").innerText(), hoy);
      const primera = await hoja.locator("tbody tr").first().innerText();
      assert.match(primera, /Contacto/);
      assert.ok(primera.includes(dx), "el diagnóstico sale en la hoja");
      assert.equal(await hoja.locator("tbody tr").first().locator("svg.visto").count(), vmi ? 2 : 1, "CVC y VMI marcados");
      const papel = await ctx.newPage();
      await papel.setContent(await m.locator(".visor-hoja-marco").getAttribute("srcdoc"));
      const paginas = async (nombre) => {
        const pdf = await papel.pdf({ preferCSSPageSize: true });
        if (CAPTURAS) fs.writeFileSync(path.join(CAPTURAS, nombre), pdf);
        return (pdf.toString("latin1").match(/\/Type\s*\/Page\b/g) ?? []).length;
      };
      // Medidas en el papel (carta, menos márgenes de 0,3 in): filas iguales, marcas al centro y nada fuera del borde.
      await papel.setViewportSize({ width: 758, height: 998 });
      await papel.emulateMedia({ media: "print" });
      const medir = () => papel.evaluate(() => {
        const caja = (e) => e.getBoundingClientRect();
        const filas = [...document.querySelectorAll("tbody tr")];
        const rango = (v) => Math.max(...v) - Math.min(...v);
        return {
          altos: rango(filas.map((f) => caja(f).height)), alto: caja(filas[0]).height,
          anchos: rango([3, 4, 5].map((i) => caja(filas[0].cells[i]).width)), anchoTensEnf: rango([6, 7].map((i) => caja(filas[0].cells[i]).width)),
          descentro: Math.max(...[...document.querySelectorAll("svg.visto")].map((s) => { const a = caja(s), b = caja(s.closest("td")); return Math.max(Math.abs(a.left + a.right - b.left - b.right), Math.abs(a.top + a.bottom - b.top - b.bottom)) / 2; })),
          sobra: [...document.querySelectorAll("th,td")].filter((c) => c.scrollWidth > c.clientWidth + 1 || c.scrollHeight > c.clientHeight + 1).length,
          derecha: innerWidth - caja(document.querySelector("table")).right, final: caja(document.querySelector("table")).bottom
        };
      });
      const bien = (x, que) => {
        if (CAPTURAS) console.log("      ", que, JSON.stringify(x));
        assert.ok(x.altos <= 1 && x.anchos <= 1 && x.anchoTensEnf <= 1, `${que}: casillas desiguales ${JSON.stringify(x)}`);
        assert.ok(x.descentro <= 1, `${que}: marcas descentradas ${x.descentro}`);
        assert.ok(x.sobra === 0 && x.derecha >= 1 && x.final <= 990, `${que}: algo se sale ${JSON.stringify(x)}`);
      };
      bien(await medir(), "hoja normal");
      assert.equal(await paginas("pacientes.pdf"), 1, "las 18 camas caben en una página");
      await papel.evaluate(() => document.querySelectorAll("tbody tr").forEach((tr) => {
        tr.querySelector(".dx").textContent = "Diagnóstico largo de prueba ".repeat(6).slice(0, 160);
        tr.cells[1].textContent = "Contacto y gotitas, aislamiento de prueba";
        tr.cells[6].textContent = tr.cells[7].textContent = "Nombre Apellido Prueba";
      }));
      bien(await medir(), "textos largos");
      assert.equal(await paginas("pacientes-largo.pdf"), 1, "también con textos largos en todas las camas");
      await papel.close();
      await m.click('.visor-hoja button[aria-label="Cerrar"]');
      await m.click('button[aria-label="Volver"]');
      await m.setViewportSize({ width: 390, height: 844 });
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
