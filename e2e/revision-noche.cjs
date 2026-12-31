/**
 * Revisión de equipos obligatoria del turno noche (docs/prd/PRD_EQUIPOS_TURNO_NOCHE.md), en la demostración.
 *   npm run build && NODE_PATH=... node e2e/revision-noche.cjs
 */
process.env.TZ = require("./zona.cjs").zonaConHora(21);
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const PUERTO = Number(process.env.E2E_PORT ?? 4176);
const URL = `http://localhost:${PUERTO}/`;
const REVISION = ".revision-equipos";
const LISTA = "#btn-revision-lista";
let pasadas = 0;
const prueba = async (nombre, fn) => {
  try { await fn(); pasadas += 1; console.log(`  ok   ${nombre}`); } catch (e) { console.log(`  FALLA ${nombre}\n       ${e.message}`); throw e; }
};

(async () => {
  const servidor = spawn("npx", ["vite", "preview", "--port", String(PUERTO), "--strictPort"], { stdio: "ignore" });
  const errores = [];
  let navegador;
  try {
    for (let i = 0; i < 60 && !(await fetch(URL).then((r) => r.ok, () => false)); i++) await new Promise((r) => setTimeout(r, 250));
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});

    /** Un celular nuevo, con los datos de demostración y las camas 01-06 como mías. `hora`: reloj falso, para cruzar las 20:00. */
    const celular = async (hora, preparar) => {
      const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: "block" });
      // Con el Chrome del computador se ofrece entrar con huella: aquí no se prueba (e2e/huella-django.cjs).
      await ctx.addInitScript(() => { delete window.PublicKeyCredential; });
      const p = await ctx.newPage();
      p.setDefaultTimeout(10_000);
      p.on("pageerror", (e) => errores.push(e.message));
      p.on("console", (m) => m.type() === "error" && errores.push(m.text()));
      if (hora) await p.clock.install({ time: hora });
      if (preparar) await preparar(p);
      await p.goto(URL + "#celular");
      await p.fill("#rut", "diego.melo@demo.upc");
      await p.fill("#pin", "kine");
      await p.click("button[type=submit]");
      await p.click('button:has-text("Ninguna")');
      await p.click('.chip:text-is("Adelante 01–06")');
      await p.click("#btn-ver-camas");
      await p.waitForSelector('article[aria-label="Cama UCI-01"]');
      return p;
    };
    const aCamas = async (p) => { if (await p.locator('button:has-text("‹ Pacientes")').count()) await p.click('button:has-text("‹ Pacientes")'); await p.waitForSelector('article[aria-label="Cama UCI-01"]'); };
    const abrir = async (p, n, boton = "Monitorización") => { await aCamas(p); await p.click(`article[aria-label="Cama UCI-0${n}"] button:has-text("${boton}")`); };
    const grupo = (p, nombre) => p.locator(`${REVISION} [role=group][aria-label="${nombre}"]`);
    const grupos = (p) => p.locator(`${REVISION} [role=group]`).evaluateAll((l) => l.map((x) => x.getAttribute("aria-label")).sort());
    const responder = (p, nombre, boton) => grupo(p, nombre).locator(`.rev-ops button:text-is("${boton}")`).click();
    /** Responde lo que falte: «Coincide», o «No se ve» si no hay fecha anotada. */
    const completar = async (p) => {
      for (const g of await grupos(p)) {
        const ops = grupo(p, g).locator(".rev-ops button");
        if (await ops.evaluateAll((l) => l.some((b) => b.getAttribute("aria-pressed") === "true"))) continue;
        const textos = await ops.allTextContents();
        await responder(p, g, textos.includes("Coincide") ? "Coincide" : textos.includes("No se ve") ? "No se ve" : textos[0]);
      }
      await p.click(LISTA);
      await p.waitForSelector(REVISION, { state: "detached" });
    };
    const tabla = (p, nombre) => p.evaluate(async (t) => {
      for (const { name } of await indexedDB.databases()) {
        const db = await new Promise((ok, no) => { const r = indexedDB.open(name); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
        const filas = db.objectStoreNames.contains(t) ? await new Promise((ok) => { const r = db.transaction(t).objectStore(t).getAll(); r.onsuccess = () => ok(r.result); }) : null;
        db.close();
        if (filas) return filas;
      }
      return [];
    }, nombre);
    const rondas = async (p, ep) => (await tabla(p, "eventos")).filter((e) => e.tipo === "RONDA_EQUIPOS" && e.episodioId === ep);
    const aRonda = async (p, n) => {
      await aCamas(p);
      await p.click('nav[aria-label="Navegación"] button:has-text("Ronda")');
      await p.waitForSelector(".ronda-cel");
      if (n) {
        await p.click(`button[aria-label="Sala · Cama ${n}"]`);
        await p.click(`[role=dialog][aria-label="Equipo · Cama ${n}"] button:has-text("iltros y hallazgos")`);
        await p.waitForSelector(REVISION);
      }
    };
    const hace = (p, dias) => p.evaluate((n) => { const d = new Date(); d.setDate(d.getDate() - n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }, dias);
    const avisos = async (p) => { await p.click('button.bt-cab[aria-label^="Avisos"]'); const t = await p.textContent('[role=dialog][aria-label="Avisos"]'); await p.click(".velo-inicio", { position: { x: 20, y: 20 } }); return t; };

    console.log("Revisión desde la Ronda, de noche");
    const cel = await celular();
    assert.equal(await cel.evaluate(() => new Date().getHours()), 21, "el navegador está de noche");

    const sinVentilador = (ep, p = cel) => p.evaluate(async (id) => {
        for (const { name } of await indexedDB.databases()) {
          const db = await new Promise((ok) => { const r = indexedDB.open(name); r.onsuccess = () => ok(r.result); });
          if (db.objectStoreNames.contains("episodios")) await new Promise((ok) => {
            const tx = db.transaction("episodios", "readwrite"), s = tx.objectStore("episodios"), r = s.get(id);
            r.onsuccess = () => s.put({ ...r.result, equipos: [] });
            tx.oncomplete = ok;
          });
          db.close();
        }
      }, ep);
    await prueba("el botón final se activa solo al responder todo, y la fecha se ve como 30-12-2026", async () => {
      await aRonda(cel, 2);
      assert.deepEqual(await grupos(cel), ["Filtro HEPA", "Filtro HME", "TrachCare", "Ventilador en sala"]);
      assert.match(await grupo(cel, "TrachCare").textContent(), /Fecha de inicio: \d{2}-\d{2}-\d{4}/);
      assert.ok(await cel.locator(LISTA).isDisabled());
      for (const g of ["Ventilador en sala", "TrachCare", "Filtro HEPA"]) await responder(cel, g, "Coincide");
      await responder(cel, "Filtro HME", "Otra fecha");
      assert.ok(await cel.locator(LISTA).isDisabled(), "«Otra fecha» sin fecha no alcanza");
      const vieja = await hace(cel, 4);
      await cel.fill('input[aria-label="Fecha de inicio del Filtro HME"]', vieja);
      assert.match(await grupo(cel, "Filtro HME").textContent(), new RegExp(vieja.split("-").reverse().join("-")));
      assert.ok(await cel.locator(LISTA).isEnabled());
      if (process.env.FOTO) await cel.screenshot({ path: process.env.FOTO + "-ronda.png" });
    });
    await prueba("dos toques seguidos guardan una sola revisión, completa, y el filtro vencido queda avisando", async () => {
      await cel.locator(LISTA).evaluate((b) => { b.click(); b.click(); });
      await cel.waitForSelector('[role=dialog][aria-label="Ronda · Cama 2"]', { state: "detached" });
      await cel.click('[aria-label="Volver a la ronda"]');
      const rs = await rondas(cel, "ep-02");
      assert.deepEqual(rs.map((r) => r.completa), [true]);
      assert.match(await avisos(cel), /Cama 2 · Ronda[\s\S]*Filtro HME vencido/);
      await cel.click('nav[aria-label="Navegación"] button:has-text("Pacientes")');
    });
    await prueba("sin ventilador anotado se puede responder igual", async () => {
      await sinVentilador("ep-05");
      await cel.reload();
      await cel.waitForSelector('article[aria-label="Cama UCI-01"]');
      await aRonda(cel, 5);
      await responder(cel, "Ventilador en sala", "Sin ventilador en sala");
      assert.ok(await cel.locator(LISTA).isEnabled());
      await cel.click('[aria-label="Volver a la ronda"]');
      await cel.click('nav[aria-label="Navegación"] button:has-text("Pacientes")');
    });

    console.log("Antes del control");
    await prueba("abrir el control pide la revisión y no deja guardar; Eventos, PVE y el código de paro abren igual", async () => {
      await abrir(cel, 4);
      await cel.waitForSelector(REVISION);
      assert.equal(await cel.locator("#btn-guardar-control, .hoja-simple").count(), 0);
      if (process.env.FOTO) await cel.screenshot({ path: process.env.FOTO + "-control.png" });
      await abrir(cel, 4, "Eventos");
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Eventos · Cama 4")');
      assert.equal(await cel.locator(REVISION).count(), 0);
      await aCamas(cel);
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Evaluar PVE diaria")');
      await cel.waitForSelector('section[aria-label="Checklist"]');
      assert.equal(await cel.locator(REVISION).count(), 0);
      await aCamas(cel);
      // En otro celular: el código de paro queda abierto hasta cerrarlo.
      const p = await celular();
      await abrir(p, 4);
      await p.waitForSelector(REVISION);
      await aCamas(p);
      await p.click('nav[aria-label="Navegación"] button.mas');
      await p.click('.tile:has-text("Código PCR")');
      await p.waitForFunction(() => /PCR/.test(document.body.innerText) && !document.querySelector("nav[aria-label='Navegación'], .revision-equipos"));
      await p.context().close();
    });
    await prueba("el atajo de un toque de la Ronda no evita la revisión", async () => {
      await aRonda(cel);
      await cel.click('button[aria-label="Confirmar que sigue igual · Cama 4"]');
      await cel.waitForSelector('button[aria-label^="Cama 4 confirmada"]');
      await cel.click('nav[aria-label="Navegación"] button:has-text("Pacientes")');
      await abrir(cel, 4);
      await cel.waitForSelector(REVISION);
    });
    await prueba("«No se ve» deja entrar al control y avisa en la campana; el segundo control ya no la pide", async () => {
      await responder(cel, "Filtro HME", "No se ve");
      await completar(cel);
      await cel.waitForSelector(".hoja-simple");
      await aCamas(cel);
      assert.match(await avisos(cel), /Cama 4 · Ronda[\s\S]*Filtro HME: no se ve la fecha/);
      await abrir(cel, 4);
      await cel.waitForSelector(".hoja-simple");
      assert.equal(await cel.locator(REVISION).count(), 0);
    });
    await prueba("la revisión hecha en la Ronda vale para el control", async () => {
      await abrir(cel, 2);
      await cel.waitForSelector(".hoja-simple");
      assert.equal(await cel.locator(REVISION).count(), 0);
    });
    await prueba("de noche, «Cambiado hoy» en la campana anota la fecha del día siguiente, la de la etiqueta", async () => {
      await aCamas(cel);
      await cel.click('button.bt-cab[aria-label^="Avisos"]');
      const av = cel.locator('.aviso-con-cambio:has-text("Cama 4 · Ronda"):has-text("no se ve la fecha")');
      await av.locator(".fila-aviso").click();
      await av.locator('button:has-text("Cambiado hoy")').click();
      await cel.waitForSelector('.toast-app:has-text("cambio de filtro HME registrado")');
      await cel.click(".velo-inicio", { position: { x: 20, y: 20 } });
      const ult = (await tabla(cel, "eventos")).filter((e) => e.tipo === "CAMBIO_HMEF" && e.episodioId === "ep-04").sort((a, b) => a.registradoEn.localeCompare(b.registradoEn)).pop();
      assert.equal(ult.fechaEtiqueta, await hace(cel, -1));
    });
    await prueba("con vía aérea natural solo se pide el ventilador", async () => {
      await abrir(cel, 5);
      await cel.waitForSelector(REVISION);
      assert.deepEqual(await grupos(cel), ["Ventilador en sala"]);
    });
    await prueba("conectado a un ventilador no se ofrece «Sin ventilador en sala»: hay que anotarlo", async () => {
      await sinVentilador("ep-01");
      await cel.reload();
      await cel.waitForSelector('article[aria-label="Cama UCI-01"]');
      await abrir(cel, 1);
      await cel.waitForSelector(REVISION);
      assert.equal(await grupo(cel, "Ventilador en sala").locator(".rev-ops button").count(), 0);
      assert.match(await grupo(cel, "Ventilador en sala").textContent(), /Anota el ventilador/);
    });
    await prueba("si el celular no tiene los equipos, ofrece los que el RCE tiene en la cama y con ellos pide el HEPA", async () => {
      let cambiado = false;
      // El inventario de demostración, con el Servo U puesto en la cama 1.
      const p = await celular(null, (q) => q.route("**/assets/*.js", async (ruta) => {
        const res = await ruta.fetch();
        const js = (await res.text()).replace(/([\w$]+\("Servo U","VM"\))/, (x) => { cambiado = true; return `{...${x},ubicacion:"CAMA",cama:1,enUso:!0}`; });
        await ruta.fulfill({ response: res, body: js });
      }));
      await sinVentilador("ep-01", p);
      await p.reload();
      await p.waitForSelector('article[aria-label="Cama UCI-01"]');
      assert.ok(cambiado, "el inventario de demostración cambió de forma: ajustar esta prueba");
      // Sin ningún equipo anotado (el humidificador también sale).
      await abrir(p, 1);
      await p.click(`${REVISION} button:has-text("Usar lo del RCE: Servo U")`);
      await grupo(p, "Filtro HEPA").waitFor();
      await completar(p);
      await p.waitForSelector(".hoja-simple");
      await p.context().close();
    });
    await prueba("con la revisión hecha, al recargar nunca se asoma", async () => {
      await cel.addInitScript(() => { new MutationObserver(() => { if (document.querySelector(".revision-equipos")) window.seAsomo = true; }).observe(document, { childList: true, subtree: true }); });
      await cel.reload();
      await cel.waitForSelector('article[aria-label="Cama UCI-01"]');
      await abrir(cel, 4);
      await cel.waitForSelector(".hoja-simple");
      assert.equal(await cel.evaluate(() => window.seAsomo ?? false), false);
    });
    await prueba("si dan las 20:00 con un control abierto, aparece la revisión y lo escrito sigue ahí", async () => {
      const d = new Date(); d.setHours(19, 59, 0, 0);
      const p = await celular(d);
      await abrir(p, 3);
      await p.waitForSelector(".hoja-simple");
      await p.fill("#in-fc", "91");
      await p.clock.runFor(90_000);
      await p.waitForSelector(REVISION);
      await completar(p);
      await p.waitForSelector(".hoja-simple");
      assert.equal(await p.inputValue("#in-fc"), "91");
      await p.context().close();
    });

    await prueba("sin errores en la consola", async () => assert.deepEqual(errores, []));
    console.log(`\n${pasadas} pruebas de la revisión nocturna pasaron.`);
  } catch (e) {
    console.error("\nFalló la prueba de la revisión nocturna.", e.message);
    process.exitCode = 1;
  } finally {
    await navegador?.close();
    servidor.kill();
  }
})();
