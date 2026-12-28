/**
 * Egreso deshecho en el RCE (27-dic-2026), con DOS teléfonos y una nube compartida: el paciente vuelve en los dos con sus
 * controles; si el alta se dio en el celular, se pregunta antes de traerlo. La app corre de verdad en un navegador; el
 * servidor es de mentira y vive en esta prueba (datos inventados).
 *
 *   NODE_PATH=<node_modules con playwright> node e2e/egreso-deshecho.cjs
 */
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const RAIZ = path.join(__dirname, "..");
const PUERTO = Number(process.env.E2E_PORT ?? 4181);
const APP = `http://127.0.0.1:${PUERTO}/`;
const EXEC = "http://127.0.0.1:9/movil/exec"; // nadie escucha ahí: todo lo responde la prueba
const SALIDA = fs.mkdtempSync(path.join(os.tmpdir(), "e2e-egreso-")); // fuera del proyecto; se borra al terminar
const KINE = "kine.uno@ensayo.test";
const PID = "pid-uno-inventado";
const NOMBRE = "Paciente Uno Inventado";

/** Los datos de partida salen del mismo código de la app, para que la nube los traiga como los guarda. */
function semilla() {
  const { outputFiles } = require("esbuild").buildSync({
    stdin: { contents: 'export * from "./src/core/fixtures"; export { filaDeEpisodio, filaDeControl } from "./src/datos/nube"; export { ALTA_DESDE_RCE } from "./src/core/para-rce";', resolveDir: RAIZ, loader: "ts" },
    bundle: true, write: false, format: "cjs", platform: "node", alias: { "@core": path.join(RAIZ, "src/core") }
  });
  const m = { exports: {} };
  new Function("module", "exports", "require", outputFiles[0].text)(m, m.exports, require);
  return m.exports;
}

let pasadas = 0;
const prueba = async (nombre, fn) => {
  try { await fn(); pasadas += 1; console.log(`  ok   ${nombre}`); } catch (e) { console.log(`  FALLA ${nombre}`); throw e; }
};

module.exports = async function principal() {
  const { unEpisodio, unControl, filaDeEpisodio, filaDeControl, ALTA_DESDE_RCE } = semilla();
  const armado = spawnSync("npx", ["vite", "build", "--outDir", SALIDA, "--emptyOutDir"], {
    cwd: RAIZ, stdio: ["ignore", "ignore", "inherit"], env: { ...process.env, VITE_SERVIDOR_LOCAL: "1", VITE_EXIGIR_CONFIG: "1", VITE_BASE: "/" }
  });
  if (armado.status !== 0) throw new Error("vite build falló");
  const vista = spawn(process.execPath, [path.join(RAIZ, "node_modules/vite/bin/vite.js"), "preview", "--outDir", SALIDA, "--host", "127.0.0.1", "--port", String(PUERTO), "--strictPort"], { cwd: RAIZ, stdio: "ignore" });
  let navegador;
  const errores = [];
  try {
    for (let i = 0; ; i++) {
      try { if ((await fetch(APP)).ok) break; } catch {}
      if (i > 80) throw new Error("la app no respondió");
      await new Promise((r) => setTimeout(r, 250));
    }
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
    const hace = (min) => new Date(Date.now() - min * 60000);

    /** Una nube con el paciente ya dado de alta hace 10 minutos (`destino` dice dónde se dio) y `n` teléfonos. */
    const montar = async (destino, n) => {
      const ep = unEpisodio({ id: "ep-inventado", cama: "UCI-01", pidRce: PID, ingresadoEn: hace(600).toISOString(), rutTitular: KINE });
      const nube = {
        episodios: [filaDeEpisodio(ep, 1, hace(500)).payload, filaDeEpisodio({ ...ep, activo: false, egreso: { motivo: "ALTA", en: hace(10).toISOString(), destino } }, 2, hace(10)).payload],
        controles: [filaDeControl(unControl({ id: "ctl-inventado", episodioId: ep.id, registradoEn: hace(60).toISOString() })).payload], eventos: [], apk: []
      };
      const rce = { enCama: false };
      const atender = (c) => {
        switch (c.accion) {
          case "login": return { ok: true, correo: KINE };
          case "historias": return {
            ok: true, historias: [], pacientes: rce.enCama ? [{ cama: 1, nombre: NOMBRE, edad: 60 }] : [],
            censo: c.camas.map((k) => (k === 1 && rce.enCama ? { cama: 1, ocupada: true, pid: PID, va: "TOT" } : { cama: k, ocupada: false }))
          };
          case "leer": case "dotacion": return { ok: false, error: "ACCION_DESCONOCIDA" };
          case "sincronizar":
            for (const k of ["episodios", "controles", "eventos", "apk"]) for (const f of c[k] ?? []) if (!nube[k].some((x) => x.id === f.id)) nube[k].push(f);
            return { ok: true, servidorEn: new Date().toISOString() };
          default: return { ok: true, equipos: [], firma: "KU1", turno: "" };
        }
      };
      const telefonos = [];
      for (let i = 0; i < n; i++) {
        const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 } });
        const p = await ctx.newPage();
        p.setDefaultTimeout(15000);
        p.on("pageerror", (e) => errores.push(e.message));
        const red = { caida: false };
        await ctx.route("**/servidor.json", (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify({ formato: "kaptus-servidor/1", usar: "enlace", direcciones: {} }) }));
        await ctx.route(/\/movil\/exec/, (r) => {
          const q = r.request();
          const cuerpo = q.method() === "POST" ? JSON.parse(q.postData() || "{}") : null;
          if (red.caida && cuerpo?.accion !== "historias") return r.abort();
          const resp = cuerpo ? atender(cuerpo) : q.url().includes("recurso=dotacion")
            ? { ok: true, dotacion: [{ correo: KINE, nombre: "Kine Uno Ensayo", turno: "T1", rol: "KINE_CLINICO" }] }
            : { ok: true, ...nube, servidorEn: new Date().toISOString(), epoca: "", borrados: [] };
          return r.fulfill({ contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify(resp) });
        });
        await p.goto(`${APP}#config?u=${encodeURIComponent(EXEC)}&a=ensayo`);
        await p.fill("#rut", KINE);
        await p.fill("#pin", "1234");
        await p.click("button[type=submit]");
        await p.click('.chip:text-is("Adelante 01–06")');
        await p.click("#btn-ver-camas");
        await p.locator('article[aria-label="Cama UCI-01"]', { hasText: "Sin ingreso" }).waitFor();
        /** Lo que pasa solo cada 3 minutos, o al volver a la app. */
        const refrescar = () => p.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
        const hasta = async (loc) => { for (let k = 0; k < 24; k++) { if (await loc.count()) return; await refrescar(); await p.waitForTimeout(500); } throw new Error("no apareció: " + loc); };
        telefonos.push({ p, red, hasta, libre: p.getByRole("button", { name: "Ingresar Cama 1", exact: true }), boton: p.getByRole("button", { name: "Sigue en la unidad · Cama 1" }), pregunta: p.getByRole("group", { name: "Confirmar vuelta · Cama 1" }) });
      }
      const vigente = () => [...nube.episodios].sort((a, b) => a.registradoEn.localeCompare(b.registradoEn)).at(-1);
      /** La vuelta se sube en el ciclo siguiente. */
      const subida = async (t) => { for (let k = 0; k < 40 && !vigente().activo; k++) { await t.p.evaluate(() => document.dispatchEvent(new Event("visibilitychange"))); await t.p.waitForTimeout(250); } };
      return { nube, rce, telefonos, vigente, subida };
    };
    const vuelve = async (t) => { for (let k = 0; k < 24 && (await t.libre.count()); k++) { await t.p.evaluate(() => document.dispatchEvent(new Event("visibilitychange"))); await t.p.waitForTimeout(500); } assert.equal(await t.libre.count(), 0, "la cama sigue libre"); await t.p.getByText(NOMBRE).first().waitFor(); };

    await prueba("egreso del RCE deshecho: vuelve solo en los dos teléfonos, el mismo episodio y con su control", async () => {
      const { nube, rce, telefonos, vigente, subida } = await montar(ALTA_DESDE_RCE, 2);
      rce.enCama = true;
      await vuelve(telefonos[0]);
      await subida(telefonos[0]);
      await vuelve(telefonos[1]);
      assert.deepEqual([...new Set(nube.episodios.map((e) => e.episodioId))], ["ep-inventado"], "no se crea otro episodio");
      assert.equal(vigente().activo, true);
      assert.equal(vigente().egreso, undefined);
      assert.equal(nube.controles.length, 1);
      for (const t of telefonos) await t.p.context().close();
    });

    const { rce, telefonos: [t], vigente, nube, subida } = await montar("Domicilio", 1);
    await prueba("alta dada en el celular: no vuelve sola; se pregunta con el nombre y «Cancelar» no cambia nada", async () => {
      rce.enCama = true;
      await t.hasta(t.boton);
      await t.boton.click();
      await t.pregunta.getByText(NOMBRE).waitFor();
      if (process.env.CAPTURA) await t.pregunta.locator("xpath=..").screenshot({ path: process.env.CAPTURA });
      await t.pregunta.getByRole("button", { name: "Cancelar" }).click();
      await t.boton.waitFor();
      assert.equal(vigente().activo, false);
      assert.equal(nube.episodios.length, 2);
    });
    await prueba("sin conexión lo dice y no reabre", async () => {
      t.red.caida = true;
      await t.boton.click();
      await t.pregunta.getByRole("button", { name: "Sí, traer de vuelta" }).click();
      await t.p.getByText("falló la conexión con el servidor").waitFor();
      assert.equal(await t.libre.count(), 1);
      t.red.caida = false;
    });
    await prueba("«Sí, traer de vuelta»: vuelve el mismo episodio y se avisa", async () => {
      await t.boton.click();
      await t.pregunta.getByRole("button", { name: "Sí, traer de vuelta" }).click();
      await t.p.getByText("volvió a la app con sus registros").waitFor();
      await vuelve(t);
      await subida(t);
      assert.deepEqual([vigente().episodioId, vigente().activo], ["ep-inventado", true]);
    });
    assert.deepEqual(errores, []);
    console.log(`\n${pasadas} pruebas pasaron.`);
  } finally {
    await navegador?.close();
    vista.kill();
    fs.rmSync(SALIDA, { recursive: true, force: true });
  }
};

if (require.main === module) module.exports().catch((e) => { console.error(e); process.exit(1); });
