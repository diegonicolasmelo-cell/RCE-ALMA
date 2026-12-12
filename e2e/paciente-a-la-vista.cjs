/**
 * El celular muestra a P1 en la cama 1 cuando el RCE ya tiene a P2 (12-dic-2026): la historia escrita para P1 no puede
 * quedar en P2 ni perderse. La app corre de verdad en un navegador; el servidor es de mentira y vive en esta prueba
 * (datos inventados), con la regla de Django: sin `pid` → SIN_VINCULO, con el de otro → OTRO_PACIENTE_EN_CAMA.
 *
 *   NODE_PATH=<node_modules con playwright> node e2e/paciente-a-la-vista.cjs
 */
const { spawn, spawnSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const RAIZ = path.join(__dirname, "..");
const PUERTO = Number(process.env.E2E_PORT ?? 4178);
const APP = `http://127.0.0.1:${PUERTO}/`;
const EXEC = "http://127.0.0.1:9/movil/exec"; // nadie escucha ahí: todo lo responde la prueba
const SALIDA = "dist-e2e-django";
const KINE = "kine.uno@ensayo.test";

let pasadas = 0;
const prueba = async (nombre, fn) => {
  try { await fn(); pasadas += 1; console.log(`  ok   ${nombre}`); } catch (e) { console.log(`  FALLA ${nombre}`); throw e; }
};

module.exports = async function principal() {
  const armado = spawnSync("npx", ["vite", "build", "--outDir", SALIDA, "--emptyOutDir"], {
    cwd: RAIZ, stdio: "inherit", env: { ...process.env, VITE_SERVIDOR_LOCAL: "1", VITE_EXIGIR_CONFIG: "1", VITE_BASE: "/" }
  });
  if (armado.status !== 0) throw new Error("vite build falló");
  const vista = spawn("npx", ["vite", "preview", "--outDir", SALIDA, "--host", "127.0.0.1", "--port", String(PUERTO), "--strictPort"], { cwd: RAIZ, stdio: "ignore" });
  let navegador;
  const errores = [];
  try {
    for (let i = 0; ; i++) {
      try { if ((await fetch(APP)).ok) break; } catch {}
      if (i > 80) throw new Error("la app no respondió");
      await new Promise((r) => setTimeout(r, 250));
    }
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
    const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 } });
    const cel = await ctx.newPage();
    cel.setDefaultTimeout(15000);
    cel.on("pageerror", (e) => errores.push(e.message));

    const hora = (h) => { const d = new Date(Date.now() - h * 3600000), p = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
    const P1 = { pid: "pid-uno-inventado", nombre: "Paciente Uno Inventado", ingreso: hora(20), historia: "Historia de P1." };
    const P2 = { pid: "pid-dos-inventado", nombre: "Paciente Dos Inventado", ingreso: hora(1), historia: "Historia de P2." };
    let enCama = P1;
    const historias = [], ingresos = [];
    const atender = (c) => {
      switch (c.accion) {
        case "login": return { ok: true, correo: KINE };
        case "historias": return {
          ok: true, historias: [{ cama: 1, texto: enCama.historia, firma: "KU1", fecha: enCama.ingreso.slice(0, 10), pendientes: [], plan: "" }],
          pacientes: [{ cama: 1, nombre: enCama.nombre, edad: 60 }],
          censo: c.camas.map((n) => (n === 1 ? { cama: 1, ocupada: true, pid: enCama.pid, ingreso: enCama.ingreso, va: "Natural", vaDesde: enCama.ingreso, sexo: "F", talla: 160, edad: 60 } : { cama: n, ocupada: false }))
        };
        case "guardarHistoria":
          historias.push(c);
          if (!c.pid) return { ok: false, error: "SIN_VINCULO" };
          if (c.pid !== enCama.pid) return { ok: false, error: "RCE_OTRO_PACIENTE_EN_CAMA" };
          enCama.historia = c.texto;
          return { ok: true, cama: c.cama, texto: c.texto, firma: "KU1", fecha: hora(0).slice(0, 10) };
        case "ingresoRce":
          ingresos.push(c.datos);
          return c.datos.pid && c.datos.pid !== enCama.pid ? { ok: false, error: "RCE_OTRO_PACIENTE_EN_CAMA" } : { ok: true, estado: "completado", pid: enCama.pid, paciente: { cama: c.datos.cama, nombre: "" }, avisos: [] };
        case "sincronizar": return { ok: true, servidorEn: new Date().toISOString() };
        default: return { ok: true, equipos: [], firma: "KU1", turno: "" };
      }
    };
    const dotacion = [{ correo: KINE, nombre: "Kine Uno Ensayo", turno: "T1", rol: "KINE_CLINICO" }];
    await ctx.route("**/servidor.json", (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify({ formato: "kaptus-servidor/1", usar: "enlace", direcciones: {} }) }));
    await ctx.route(/\/movil\/exec/, (r) => {
      const q = r.request();
      const cuerpo = q.method() === "POST" ? JSON.parse(q.postData() || "{}") : null;
      const resp = cuerpo ? atender(cuerpo) : q.url().includes("recurso=dotacion") ? { ok: true, dotacion } : { ok: true, episodios: [], controles: [], eventos: [], apk: [], servidorEn: new Date().toISOString(), epoca: "", borrados: [] };
      return r.fulfill({ contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify(resp) });
    });
    /** Lo que pasa solo cada 3 minutos, o al volver a la app. */
    const refrescar = () => cel.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    const tarjeta = cel.locator('.ent-tarjeta[aria-label^="Cama 1:"]');
    const editor = cel.locator("#hist-1");
    const abrirEditor = async () => {
      if (!(await tarjeta.getAttribute("class")).includes("vuelta")) await tarjeta.click({ position: { x: 20, y: 12 } });
      await tarjeta.getByRole("button", { name: /Editar historia|Escribir o dictar/ }).click();
    };
    const guardar = () => cel.locator(".ent-editor-pie button.primary").click();

    await cel.goto(`${APP}#config?u=${encodeURIComponent(EXEC)}&a=ensayo`);
    await cel.fill("#rut", KINE);
    await cel.fill("#pin", "1234");
    await cel.click("button[type=submit]");
    await cel.click('.chip:text-is("Adelante 01–06")');
    await cel.click("#btn-ver-camas");
    await cel.waitForSelector('article[aria-label^="Cama"]');
    for (let i = 0; i < 20 && !(await cel.locator("text=Paciente Uno Inventado").count()); i++) { await refrescar(); await cel.waitForTimeout(500); }

    await prueba("con P1 en la cama, su historia se guarda con su pid", async () => {
      await cel.getByRole("button", { name: /^Entrega/ }).first().click();
      await tarjeta.waitFor();
      await abrirEditor();
      await editor.fill("P1 evoluciona bien.");
      await guardar();
      await editor.waitFor({ state: "detached" });
      assert.deepEqual(historias.map((h) => h.pid), [P1.pid]);
    });

    await prueba("P1 egresa e ingresa P2 con el editor abierto: se avisa, no se guarda y el texto sigue", async () => {
      await abrirEditor();
      await editor.fill("Dictado para P1 (inventado).");
      enCama = P2;
      await guardar();
      await cel.getByRole("alert").filter({ hasText: "En esa cama ahora hay otro paciente" }).waitFor();
      assert.equal(historias.at(-1).pid, P1.pid, "viaja el paciente con que se abrió el editor");
      assert.equal(await editor.inputValue(), "Dictado para P1 (inventado).");
      assert.equal(P2.historia, "Historia de P2.");
    });

    await prueba("llega el censo nuevo y la tarjeta de P1 se va: el texto no se pierde ni pasa a P2", async () => {
      await refrescar();
      const aviso = cel.getByRole("alert", { name: /Texto sin guardar/ });
      await aviso.waitFor();
      assert.equal(await aviso.locator("textarea").inputValue(), "Dictado para P1 (inventado).");
      if (process.env.CAPTURA) await cel.screenshot({ path: process.env.CAPTURA });
      await aviso.getByRole("button", { name: "Descartar el texto" }).click();
      await aviso.waitFor({ state: "detached" });
    });

    await prueba("la tarjeta nueva abre con la historia de P2 (no la de P1) y se guarda con el pid de P2", async () => {
      await refrescar(); // la primera pasada da de alta a P1; la siguiente crea la tarjeta de P2
      await cel.locator("blockquote", { hasText: "Historia de P2." }).waitFor({ state: "attached" });
      await abrirEditor();
      assert.equal(await editor.inputValue(), "Historia de P2.");
      await editor.fill("P2 ingresa hoy (inventado).");
      await guardar();
      await editor.waitFor({ state: "detached" });
      assert.equal(historias.at(-1).pid, P2.pid);
      assert.equal(P2.historia, "P2 ingresa hoy (inventado).");
    });

    await prueba("«Completar en el RCE» lleva el paciente con que se abrió, aunque la cama cambie mientras se escribe", async () => {
      await cel.getByRole("button", { name: /^Pacientes/ }).first().click();
      await cel.locator(".btn-completar-rce").first().click();
      await cel.fill("#cr-cod", "CP-INV-2");
      enCama = P1; P1.pid = "pid-tres-inventado";
      await refrescar();
      await cel.waitForTimeout(800);
      await cel.click('form[aria-label^="Completar en el RCE"] button[type=submit]');
      await cel.getByRole("alert").filter({ hasText: "En esa cama ahora hay otro paciente" }).waitFor();
      assert.equal(ingresos.at(-1).pidVisto, P2.pid);
      assert.equal(await cel.inputValue("#cr-cod"), "CP-INV-2");
    });

    await prueba("sin errores de JavaScript en la página", async () => assert.deepEqual(errores, []));
    console.log(`\n${pasadas} pruebas ok.`);
  } catch (e) {
    if (navegador && process.env.CAPTURA) await navegador.contexts()[0]?.pages()[0]?.screenshot({ path: process.env.CAPTURA + ".falla.png" }).catch(() => {});
    throw e;
  } finally {
    if (navegador) await navegador.close();
    vista.kill("SIGTERM");
  }
};

if (require.main === module) module.exports().catch((e) => { console.error(e); process.exit(1); });
