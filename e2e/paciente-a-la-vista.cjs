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
const RUT = "21.555.666-2"; // inventado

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
    const hora = (h) => { const d = new Date(Date.now() - h * 3600000), p = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
    const P1 = { pid: "pid-uno-inventado", nombre: "Paciente Uno Inventado", ingreso: hora(20), historia: "Historia de P1." };
    const P2 = { pid: "pid-dos-inventado", nombre: "Paciente Dos Inventado", ingreso: hora(1), historia: "Historia de P2." };
    /** Un teléfono recién configurado contra un RCE de mentira; `rce.enCama` es quién ocupa la cama 1 (null = libre). */
    const montar = async (inicial) => {
    const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 } });
    const cel = await ctx.newPage();
    cel.setDefaultTimeout(15000);
    cel.on("pageerror", (e) => errores.push(e.message));

    const rce = { enCama: inicial, caido: false };
    const historias = [], ingresos = [];
    const atender = (c) => {
      switch (c.accion) {
        case "login": return { ok: true, correo: KINE };
        case "historias": {
          const p = rce.enCama;
          return {
            ok: true, historias: p ? [{ cama: 1, texto: p.historia, firma: "KU1", fecha: p.ingreso.slice(0, 10), pendientes: [], plan: "" }] : [],
            pacientes: p ? [{ cama: 1, nombre: p.nombre, edad: 60 }] : [],
            censo: c.camas.map((n) => (n === 1 && p ? { cama: 1, ocupada: true, pid: p.pid, ingreso: p.ingreso, va: "Natural", vaDesde: p.ingreso, sexo: "F", talla: 160, edad: 60, ...(p.faltaRut ? { faltaRut: true } : {}) } : { cama: n, ocupada: false }))
          };
        }
        case "guardarHistoria":
          historias.push(c);
          if (!c.pid) return { ok: false, error: "SIN_VINCULO" };
          if (c.pid !== rce.enCama?.pid) return { ok: false, error: "RCE_OTRO_PACIENTE_EN_CAMA" };
          rce.enCama.historia = c.texto;
          return { ok: true, cama: c.cama, texto: c.texto, firma: "KU1", fecha: hora(0).slice(0, 10) };
        case "ingresoRce":
          ingresos.push(c.datos);
          if (rce.caido) return { ok: false, error: "RCE_SIN_RESPUESTA" };
          if (!rce.enCama) {
            rce.enCama = { pid: "pid-nuevo-inventado", nombre: "Sin nombre · cama 1", ingreso: c.datos.ts, historia: "", faltaRut: !c.datos.rut };
            return { ok: true, estado: "ingresado", pid: rce.enCama.pid, paciente: { cama: 1, nombre: rce.enCama.nombre }, avisos: [] };
          }
          if (c.datos.pid === rce.enCama.pid && c.datos.rut) rce.enCama.faltaRut = false;
          return (c.datos.pid || c.datos.pidVisto) !== rce.enCama?.pid ? { ok: false, error: "RCE_OTRO_PACIENTE_EN_CAMA" } : { ok: true, estado: "completado", pid: rce.enCama.pid, paciente: { cama: c.datos.cama, nombre: "" }, avisos: [] };
        // Como Django sin la sesión exigida: las lecturas van por GET.
        case "leer": case "dotacion": return { ok: false, error: "ACCION_DESCONOCIDA" };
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
    for (let i = 0; i < 20 && inicial && !(await cel.locator(`text=${inicial.nombre}`).count()); i++) { await refrescar(); await cel.waitForTimeout(500); }
    const ir = (vista) => cel.getByRole("button", { name: new RegExp(`^${vista}`) }).first().click();
    const voltear = async () => { if (!(await tarjeta.getAttribute("class")).includes("vuelta")) await tarjeta.click({ position: { x: 20, y: 12 } }); };
    /** Un ingreso hecho en el teléfono sobre la cama 1, que aquí se ve libre. */
    const ingresar = async (codigo) => {
      await cel.click('button[aria-label="Ingresar Cama 1"]');
      await cel.locator('[aria-label="Sexo"] button:text-is("Mujer")').click();
      await cel.fill("#ir-talla", "160");
      await cel.locator('[aria-label="Vía aérea"] button:text-is("Natural")').click();
      await cel.fill("#ir-edad", "52");
      await cel.selectOption("#ir-cat", "Enfermedades respiratorias");
      await cel.click('form[aria-label="Ingreso Cama 1"] button[type=submit]');
      await cel.getByRole("alert").filter({ hasText: "Falta el RUT" }).waitFor();
      await cel.fill("#ir-cod", "NN");
      await cel.click('form[aria-label="Ingreso Cama 1"] button[type=submit]');
      await cel.getByRole("alert").filter({ hasText: "tiene que llevar números" }).waitFor();
      if (codigo) await cel.fill("#ir-cod", codigo);
      else { await cel.fill("#ir-cod", ""); await cel.fill("#ir-rut", RUT); }
      await cel.click('form[aria-label="Ingreso Cama 1"] button[type=submit]');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 1")');
      for (let i = 0; i < 30 && !ingresos.length; i++) await cel.waitForTimeout(100);
      assert.equal(ingresos.at(-1)?.pidVisto, "libre");
      await cel.waitForTimeout(300);
      await cel.click('button:has-text("‹ Pacientes")');
    };
    return { ctx, cel, rce, historias, ingresos, refrescar, tarjeta, editor, abrirEditor, guardar, ir, voltear, ingresar };
    };

    let { ctx, cel, rce, historias, ingresos, refrescar, tarjeta, editor, abrirEditor, guardar } = await montar(P1);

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
      rce.enCama = P2;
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
      rce.enCama = P1; P1.pid = "pid-tres-inventado";
      await refrescar();
      await cel.waitForTimeout(800);
      await cel.click('form[aria-label^="Completar en el RCE"] button[type=submit]');
      await cel.getByRole("alert").filter({ hasText: "En esa cama ahora hay otro paciente" }).waitFor();
      assert.equal(ingresos.at(-1).pidVisto, P2.pid);
      assert.equal(await cel.inputValue("#cr-cod"), "CP-INV-2");
    });

    // Revisión del PR #112: en el teléfono la cama es de otro y en el RCE nadie egresó al anterior.
    for (const [caso, horas] of [["hace 5 días", 120], ["hace 10 horas", 10]]) {
      const VIEJO = { pid: "pid-viejo-inventado", nombre: "Paciente Viejo Inventado", ingreso: hora(horas), historia: "Historia del viejo." };
      await ctx.close();
      const t = await montar(null);
      ({ ctx, cel, rce, historias, ingresos } = t);
      await prueba(`el RCE tiene a otro (ingresó ${caso}): Entrega no muestra ni deja editar su historia, y pregunta`, async () => {
        rce.enCama = VIEJO;
        await t.ingresar();
        await t.ir("Entrega");
        await t.tarjeta.waitFor(); await t.voltear();
        const pregunta = t.tarjeta.getByRole("group", { name: /¿Es el mismo paciente\?/ });
        await pregunta.waitFor();
        assert.match(await pregunta.innerText(), /Paciente Viejo Inventado/);
        if (process.env.CAPTURA) await cel.screenshot({ path: `${process.env.CAPTURA}.duda.png` });
        assert.equal(await cel.locator("text=Historia del viejo.").count(), 0);
        assert.equal(await t.tarjeta.getByRole("button", { name: /Editar historia|Escribir o dictar/ }).count(), 0);
        assert.equal(await t.tarjeta.locator(".ent-paciente").count(), 0, "el nombre del otro no encabeza la tarjeta");
      });
      await prueba(`(${caso}) «Completar en el RCE» muestra a quién tiene y no deja escribir sin confirmar`, async () => {
        await t.ir("Pacientes");
        await cel.locator(".btn-completar-rce").first().click();
        const f = cel.locator('form[aria-label^="Completar en el RCE"]');
        assert.match(await f.innerText(), /Paciente Viejo Inventado/);
        assert.equal(await cel.locator("#cr-nom").count(), 0);
        assert.equal(await f.locator("button[type=submit]").count(), 0);
        if (process.env.CAPTURA) await cel.screenshot({ path: `${process.env.CAPTURA}.completar.png` });
        await f.getByRole("button", { name: "No", exact: true }).click();
        await f.locator("text=dale el alta en el RCE").waitFor();
        await f.getByRole("button", { name: "Cerrar" }).click();
        assert.equal(ingresos.length, 1, "solo el ingreso rechazado");
        // El «No» no se convierte en una unión en las pasadas siguientes, y la respuesta se recuerda.
        for (let i = 0; i < 3; i++) { await t.refrescar(); await cel.waitForTimeout(300); }
        const tarjeta = cel.locator('article[aria-label="Cama UCI-01"]');
        await tarjeta.locator("text=Son pacientes distintos: no se unen").waitFor();
        assert.equal(await tarjeta.locator("text=Paciente Viejo Inventado").count(), 0, "el nombre del otro no aparece en la tarjeta");
        await t.ir("Entrega"); await t.tarjeta.waitFor(); await t.voltear();
        assert.equal(await cel.locator("text=Historia del viejo.").count(), 0);
        await t.tarjeta.getByRole("button", { name: "Cambiar la respuesta" }).click();
        await t.tarjeta.getByRole("button", { name: "Sí, es el mismo" }).waitFor();
      });
      await prueba(`(${caso}) si el kine confirma que es el mismo, queda vinculado y la historia se edita`, async () => {
        await t.ir("Entrega");
        await t.tarjeta.waitFor(); await t.voltear();
        await t.tarjeta.getByRole("button", { name: "Sí, es el mismo" }).click();
        await cel.locator("blockquote", { hasText: "Historia del viejo." }).waitFor({ state: "attached" });
        await t.abrirEditor();
        await t.editor.fill("Confirmada (inventado).");
        await t.guardar();
        await t.editor.waitFor({ state: "detached" });
        assert.deepEqual(historias.map((h) => h.pid), [VIEJO.pid]);
      });
    }

    await ctx.close();
    const s = await montar(null);
    ({ ctx, cel, rce, historias, ingresos } = s);
    await prueba("el ingreso no llegó al RCE: Entrega lo dice antes de dictar y remite a Pacientes", async () => {
      rce.caido = true;
      await s.ingresar();
      await s.ir("Entrega");
      await s.tarjeta.waitFor(); await s.voltear();
      await s.tarjeta.locator("text=El RCE todavía no tiene a este paciente").waitFor();
      assert.equal(await s.tarjeta.getByRole("button", { name: /Escribir o dictar/ }).count(), 0);
      await s.ir("Pacientes");
      assert.equal(await cel.locator(".btn-completar-rce").count(), 1, "el botón al que remite está ahí");
    });

    const enDisco = () => cel.evaluate(async () => {
      const req = indexedDB.open("upc-pulse");
      const db = await new Promise((si) => { req.onsuccess = () => si(req.result); });
      const g = db.transaction("meta", "readonly").objectStore("meta").getAll();
      return new Promise((si) => { g.onsuccess = () => si(g.result.filter((m) => m.clave.startsWith("ingresoRcePendiente:"))); });
    });
    const deLaCama = () => cel.locator('article[aria-label="Cama UCI-01"]');
    await prueba("el RUT de ese ingreso espera en el celular, sale solo cuando el RCE vuelve y se borra", async () => {
      await deLaCama().locator("text=espera en este celular").waitFor();
      assert.deepEqual((await enDisco()).map((m) => m.valor.rut), [RUT]);
      rce.caido = false;
      await ctx.setOffline(true); await cel.waitForTimeout(500); await ctx.setOffline(false);
      await deLaCama().locator("text=espera en este celular").waitFor({ state: "detached" });
      assert.equal(ingresos.at(-1).rut, RUT);
      assert.deepEqual(await enDisco(), []);
      assert.equal(await deLaCama().locator("text=Falta RUT").count(), 0);
    });

    await ctx.close();
    const nn = await montar(null);
    ({ ctx, cel, rce, historias, ingresos } = nn);
    await prueba("un NN entra con su código, la tarjeta dice «Falta RUT» y se va al completarlo", async () => {
      await nn.ingresar("CP-4821");
      assert.equal(ingresos.at(-1).codHospital, "CP-4821");
      await nn.refrescar();
      await deLaCama().locator("text=Falta RUT").waitFor();
      if (process.env.CAPTURA) await deLaCama().screenshot({ path: `${process.env.CAPTURA}.falta-rut.png` });
      await deLaCama().locator(".btn-completar-rce").click();
      await cel.fill("#cr-rut", RUT);
      await cel.click('form[aria-label^="Completar en el RCE"] button[type=submit]');
      await deLaCama().locator("text=Falta RUT").waitFor({ state: "detached" });
      assert.equal(ingresos.at(-1).pid, "pid-nuevo-inventado");
      await nn.refrescar(); await cel.waitForTimeout(500);
      assert.equal(await deLaCama().locator("text=Falta RUT").count(), 0);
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
