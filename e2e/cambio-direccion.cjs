/**
 * «Kaptus cambió de dirección»: la app corre como si estuviera en la página de GitHub (se simula; nada sale a internet).
 *   VITE_BASE=/RCE-ALMA/ npm run build && NODE_PATH=... node e2e/cambio-direccion.cjs
 */
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const PUERTO = Number(process.env.E2E_PORT ?? 4191);
const LOCAL = `http://localhost:${PUERTO}`;
const SITIO = "https://diegonicolasmelo-cell.github.io";
const NUEVA = "https://kaptus.kaironda.com/app/";
let pasadas = 0;
const prueba = async (nombre, fn) => {
  try { await fn(); pasadas += 1; console.log(`  ok   ${nombre}`); } catch (e) { console.log(`  FALLA ${nombre}\n       ${e.message}`); throw e; }
};

(async () => {
  const servidor = spawn("npx", ["vite", "preview", "--port", String(PUERTO), "--strictPort"], { stdio: "ignore", env: { ...process.env, VITE_BASE: "/RCE-ALMA/" } });
  let nav;
  try {
    for (let i = 0; ; i++) {
      try { if ((await fetch(`${LOCAL}/RCE-ALMA/`)).ok) break; } catch {}
      if (i > 80) throw new Error("la app no respondió");
      await new Promise((r) => setTimeout(r, 250));
    }
    nav = await chromium.launch();
    const ctx = await nav.newContext({ viewport: { width: 390, height: 780 }, deviceScaleFactor: 2, serviceWorkers: "block" });
    const fuera = [];
    await ctx.route("**/*", async (r) => {
      const u = new URL(r.request().url());
      if (u.origin === SITIO || u.origin === LOCAL) {
        const x = await fetch(LOCAL + u.pathname + u.search);
        return r.fulfill({ status: x.status, contentType: x.headers.get("content-type") ?? "text/plain", body: Buffer.from(await x.arrayBuffer()) });
      }
      if (u.protocol.startsWith("http")) { fuera.push(u.href); return r.abort(); }
      return r.continue();
    });
    // Sin señal: solo lo que la app mira para saberlo.
    await ctx.addInitScript(() => { if (sessionStorage.getItem("sin-senal")) Object.defineProperty(navigator, "onLine", { get: () => false }); });
    const p = await ctx.newPage();
    p.setDefaultTimeout(15000);
    const errores = [];
    p.on("pageerror", (e) => errores.push(e.message));
    const foto = async (n) => { if (process.env.CAPTURA) { await p.waitForTimeout(500); await p.screenshot({ path: `${process.env.CAPTURA}-${n}.png` }); } };
    const aviso = p.locator('[role=alertdialog]:has-text("Kaptus cambió de dirección")');
    const base = (fn, arg) => p.evaluate(async ([cuerpo, a]) => {
      const db = await new Promise((si, no) => { const q = indexedDB.open("upc-pulse"); q.onsuccess = () => si(q.result); q.onerror = () => no(q.error); });
      const tx = db.transaction("cola", "readwrite"), cola = tx.objectStore("cola");
      new Function("cola", "a", cuerpo)(cola, a);
      await new Promise((si) => { tx.oncomplete = si; }); db.close();
    }, [fn, arg]);
    const fila = (autor) => ({ tipo: "control", registroId: "inventado", payload: { rutAutor: autor }, intentos: 0, creadoEn: 1, proximoIntento: 4e12, ultimoError: null, estado: "pendiente" });

    await prueba("fuera de la página de GitHub no aparece", async () => {
      await p.goto(`${LOCAL}/RCE-ALMA/`);
      await p.waitForSelector("#rut");
      await p.waitForTimeout(600);
      assert.equal(await aviso.count(), 0);
    });
    await prueba("antes de entrar, con todo subido, ofrece el Kaptus nuevo; «Ahora no» deja entrar", async () => {
      await p.goto(`${SITIO}/RCE-ALMA/`);
      await aviso.locator("text=Todo está subido").waitFor();
      assert.equal(await aviso.locator("#btn-kaptus-nuevo").getAttribute("href"), NUEVA);
      await foto("listo");
      await aviso.locator('button:text-is("Ahora no")').click();
      await p.fill("#rut", "diego.melo@demo.upc");
      await p.fill("#pin", "kine");
      await p.click("button[type=submit]");
      const chip = p.locator('.chip:text-is("Atrás 13–18")');
      await chip.click();
      await p.click("#btn-ver-camas");
      await p.waitForSelector('article[aria-label^="Cama"]');
      assert.equal(await aviso.count(), 0);
    });
    await prueba("sin señal y con algo propio por subir no ofrece cambiarse, y deja seguir registrando", async () => {
      await p.evaluate(() => sessionStorage.setItem("sin-senal", "1"));
      await base("a.forEach((x) => cola.add(x))", [fila("diego.melo@demo.upc"), fila("diego.melo@demo.upc")]);
      await p.reload();
      await aviso.locator("text=/Sin señal: \\d+ registros? tuyos? por subir/").waitFor();
      assert.equal(await aviso.locator("#btn-kaptus-nuevo").count(), 0);
      await foto("sin-senal");
      await aviso.locator('button:text-is("Seguir registrando aquí")').click();
      await p.locator('article[aria-label^="Cama"] button:has-text("Eventos")').first().click();
      await p.locator('button:has-text("‹ Pacientes")').waitFor();
      assert.equal(await aviso.count(), 0, "nunca encima de un registro");
    });
    await prueba("con algo de otra persona avisa que no se borre el antiguo", async () => {
      await base("cola.clear(); cola.add(a)", fila("otra.persona@demo.upc"));
      await p.goto(`${SITIO}/RCE-ALMA/`);
      await aviso.locator("text=1 registro de otra persona sigue en este celular").waitFor();
      await aviso.locator("text=No borres este Kaptus todavía").waitFor();
      assert.equal(await aviso.locator("#btn-kaptus-nuevo").count(), 1);
      await foto("otros");
    });
    await prueba("sin errores en la página y nada salió a internet", async () => {
      assert.deepEqual(errores, []);
      assert.deepEqual(fuera.filter((u) => u.includes("kaironda")), []);
    });
    console.log(`\n${pasadas} pruebas del cambio de dirección pasaron.`);
  } catch (e) {
    process.exitCode = 1;
    if (process.env.CAPTURA) await nav?.contexts()[0]?.pages()[0]?.screenshot({ path: `${process.env.CAPTURA}-falla.png` }).catch(() => {});
  } finally { await nav?.close(); servidor.kill(); }
})();
