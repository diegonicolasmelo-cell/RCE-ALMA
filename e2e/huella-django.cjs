/**
 * Entrar con huella o Face ID verificado por el servidor (MOVIL_HUELLA). Datos inventados; el lector es el autenticador
 * virtual de Chromium, que firma de verdad.
 *
 *   npm run e2e:django        (corre al final)
 *
 * La app se abre en http://localhost: WebAuthn no acepta 127.0.0.1. Primero con la función apagada (nada cambia a la vista) y
 * después encendida: activar, entrar, cancelar, sin señal, cambio de turno, tablet, otra persona, quitar y clave cambiada.
 */
const { spawn, spawnSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const RAIZ = path.join(__dirname, "..");
const PUERTO_APP = Number(process.env.E2E_PORT ?? 4176) + 3;
const PUERTO_DJANGO = Number(process.env.E2E_DJANGO_PORT ?? 8793) + 2;
const APP = `http://localhost:${PUERTO_APP}/`;
const DJANGO = `http://127.0.0.1:${PUERTO_DJANGO}/movil/exec`;
const UNO = { correo: "kine.uno@ensayo.test", clave: "clave-ensayo-1" };
const DOS = { correo: "kine.dos@ensayo.test", clave: "clave-ensayo-2" };
const SALIDA = "dist-e2e-django";
const ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36";
const TABLET = "Mozilla/5.0 (Linux; Android 16; Tab) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36";
const OFERTA = "text=¿Entrar con tu huella en cada turno?";
const ADENTRO = "text=¿Cuáles son tus camas hoy?";
const BOTON = 'button:has-text("Entrar con huella ·")';

let pasadas = 0;
const prueba = async (nombre, fn) => {
  try {
    await fn();
    pasadas += 1;
    console.log(`  ok   ${nombre}`);
  } catch (e) {
    console.log(`  FALLA ${nombre}\n       ${String(e.message).split("\n").slice(0, 40).join("\n       ")}`);
    throw e;
  }
};
async function hasta(fn, ms, que) {
  const fin = Date.now() + ms;
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() > fin) throw new Error(`no pasó a tiempo: ${que}`);
    await new Promise((r) => setTimeout(r, 250));
  }
}
const esperar = (url) => hasta(() => fetch(url).then((r) => r.status < 500, () => false), 30000, url);
const post = (cuerpo) => fetch(DJANGO, { method: "POST", headers: { "Content-Type": "text/plain" }, body: JSON.stringify(cuerpo) }).then((r) => r.json());

async function principal() {
  if (await fetch(APP).then(() => true, () => false)) throw new Error(`El puerto ${PUERTO_APP} ya está ocupado: usa otro con E2E_PORT.`);
  const armado = spawnSync("npx", ["vite", "build", "--outDir", SALIDA, "--emptyOutDir"], {
    cwd: RAIZ, stdio: ["ignore", "ignore", "inherit"], env: { ...process.env, VITE_SERVIDOR_LOCAL: "1", VITE_EXIGIR_CONFIG: "1", VITE_BASE: "/" }
  });
  if (armado.status !== 0) throw new Error("vite build falló");
  let salida = "";
  const levantar = (extra) => {
    const d = spawn(path.join(RAIZ, "servidor", ".venv", "bin", "python"), ["manage.py", "movil_ensayo"], {
      cwd: path.join(RAIZ, "servidor"), stdio: ["ignore", "pipe", "inherit"],
      env: { ...process.env, DEBUG: "1", MOVIL_SIN_LLAVE: "1", MOVIL_EXIGIR_SESION: "", MOVIL_PIMIENTA: "pimienta-inventada", MOVIL_PRIMER_PIN: "", MOVIL_CODIGO_CORREO: "", MOVIL_HUELLA: "", MOVIL_HUELLA_ORIGEN: "", PUERTO: String(PUERTO_DJANGO), HOST: "127.0.0.1", TZ: "America/Santiago", ...extra }
    });
    d.stdout.on("data", (x) => { salida += x; });
    return d;
  };
  let django = levantar({});
  const apagarDjango = async () => {
    // Si la señal cae mientras wsgiref responde, se la traga: se repite.
    await hasta(() => { if (django.exitCode !== null || django.signalCode !== null) return true; django.kill("SIGTERM"); return false; }, 15000, "Django se apaga");
  };
  const vista = spawn("npx", ["vite", "preview", "--outDir", SALIDA, "--host", "localhost", "--port", String(PUERTO_APP), "--strictPort"], { cwd: RAIZ, stdio: "ignore" });
  let navegador;
  const errores = [];
  try {
    await esperar(APP);
    await esperar(DJANGO);
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
    const telefono = async (userAgent = ANDROID) => {
      const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 }, userAgent, hasTouch: true, isMobile: userAgent === ANDROID });
      const pedidos = [];
      await ctx.route("**/servidor.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ formato: "kaptus-servidor/1", usar: "local", direcciones: { local: DJANGO } }) }));
      await ctx.route(/\/movil\/exec/, (r) => {
        const cuerpo = r.request().method() === "POST" ? JSON.parse(r.request().postData() || "{}") : {};
        pedidos.push(cuerpo);
        return r.continue();
      });
      const p = await ctx.newPage();
      p.on("pageerror", (e) => errores.push("pageerror: " + e.message));
      const cdp = await ctx.newCDPSession(p);
      await cdp.send("WebAuthn.enable");
      const { authenticatorId } = await cdp.send("WebAuthn.addVirtualAuthenticator", { options: { protocol: "ctap2", transport: "internal", hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } });
      const llaves = async () => (await cdp.send("WebAuthn.getCredentials", { authenticatorId })).credentials;
      const reconoce = (si) => cdp.send("WebAuthn.setUserVerified", { authenticatorId, isUserVerified: si });
      return { ctx, p, pedidos, llaves, reconoce };
    };
    const acciones = (t) => t.pedidos.map((x) => x.accion);
    const entrarConClave = async (p, u) => {
      await p.waitForSelector("#rut", { timeout: 15000 });
      await p.fill("#rut", u.correo);
      await p.fill("#pin", u.clave);
      await p.click("button[type=submit]");
    };
    const foto = async (p, n) => { if (process.env.E2E_FOTOS) await p.screenshot({ path: path.join(process.env.E2E_FOTOS, `${n}.png`), fullPage: true }); };
    const abrirCuenta = async (p) => { await p.click('button[aria-label^="Mi cuenta"]'); await p.waitForSelector('[role=dialog][aria-label="Mi cuenta"]'); };
    const cerrarSesion = async (p) => {
      if (!(await p.locator('[role=dialog][aria-label="Mi cuenta"]').count())) await abrirCuenta(p);
      await p.click('button:text-is("Cerrar sesión")');
      await p.waitForSelector("#rut", { timeout: 15000 });
    };
    const activar = async (p) => {
      await p.waitForSelector(OFERTA, { timeout: 15000 });
      assert.ok(await p.locator('button:text-is("Activar")').isDisabled(), "sin la casilla no se activa");
      await p.check("input[type=checkbox]");
      await p.click('button:text-is("Activar")');
      await p.waitForSelector(ADENTRO, { timeout: 15000 });
    };

    console.log("Apagada");
    await prueba("entrar es igual que siempre: ofrece la huella de este equipo y «Mi cuenta» no muestra nada nuevo", async () => {
      const t = await telefono();
      await t.p.goto(APP);
      await entrarConClave(t.p, UNO);
      await t.p.waitForSelector("text=¿Entrar con tu huella en este celular?", { timeout: 15000 });
      await t.p.click('button:text-is("Ahora no")');
      await t.p.waitForSelector(ADENTRO);
      await abrirCuenta(t.p);
      await hasta(() => acciones(t).includes("listarHuellas"), 10000, "pregunta si hay huella");
      await t.p.waitForTimeout(500);
      assert.equal(await t.p.locator("text=Entrar con huella o Face ID").count(), 0);
      assert.deepEqual(acciones(t).filter((a) => /huella/i.test(a)), ["listarHuellas"]);
      await t.ctx.close();
    });

    await apagarDjango();
    salida = "";
    django = levantar({ MOVIL_HUELLA: "1", MOVIL_HUELLA_ORIGEN: APP.slice(0, -1) });
    await esperar(DJANGO);
    const temporal = await hasta(() => /PIN temporal de kine\.dos@ensayo\.test: (\d{8})/.exec(salida)?.[1], 10000, "el PIN temporal");
    assert.deepEqual(await post({ accion: "definirPin", correo: DOS.correo, pinActual: temporal, pinNuevo: DOS.clave }), { ok: true });

    console.log("Encendida");
    const cel = await telefono();
    const { p } = cel;
    await prueba("tras la contraseña ofrece activarla; pide la casilla y no vuelve a pedir la clave", async () => {
      await p.goto(APP);
      await p.waitForSelector("#rut");
      assert.equal(await p.locator(BOTON).count(), 0);
      await entrarConClave(p, UNO);
      await p.waitForSelector(OFERTA, { timeout: 15000 });
      await foto(p, "huella-oferta");
      await activar(p);
      assert.equal((await cel.llaves()).length, 1);
    });

    await prueba("cerrar sesión y entrar con la huella: sin escribir nada, con la misma sesión del turno", async () => {
      await cerrarSesion(p);
      await p.waitForSelector(BOTON, { timeout: 15000 });
      assert.ok((await p.textContent(BOTON)).includes("Kine Uno Ensayo"));
      await foto(p, "huella-ingreso");
      const antes = cel.pedidos.length;
      await p.click(BOTON);
      await p.waitForSelector(ADENTRO, { timeout: 15000 });
      const nuevos = cel.pedidos.slice(antes);
      assert.ok(!nuevos.some((x) => x.accion === "login"));
      const pedir = nuevos.find((x) => x.accion === "opcionesIngresoHuella");
      assert.deepEqual(Object.keys(pedir), ["accion"], "al pedir el desafío no va el correo");
      assert.ok(nuevos.some((x) => x.sesion), "después sigue con sesión");
    });

    await prueba("si el teléfono no reconoce a la persona, vuelve al ingreso sin alarma y la contraseña sirve", async () => {
      await cerrarSesion(p);
      await cel.reconoce(false);
      await p.click(BOTON);
      await p.waitForSelector(`${BOTON}:not([disabled])`, { timeout: 70000 });
      assert.equal(await p.locator("[role=alert]").count(), 0);
      await cel.reconoce(true);
      await entrarConClave(p, UNO);
      await p.waitForSelector(ADENTRO, { timeout: 15000 });   // ya la tiene: no se vuelve a ofrecer
      assert.equal((await cel.llaves()).length, 1);
    });

    await prueba("sin señal lo dice", async () => {
      await cerrarSesion(p);
      await cel.ctx.setOffline(true);
      await p.click(BOTON);
      await p.waitForSelector("text=Sin señal: no se puede abrir el turno.", { timeout: 15000 });
      await cel.ctx.setOffline(false);
      await p.click(BOTON);
      await p.waitForSelector(ADENTRO, { timeout: 15000 });
    });

    await prueba("«Mi cuenta» muestra el teléfono; una persona por teléfono", async () => {
      await abrirCuenta(p);
      await p.waitForSelector("text=· este teléfono");
      assert.ok(/Último uso: \d\d-\d\d/.test(await p.textContent('section[aria-label="Entrar con huella o Face ID"]')));
      await p.locator('section[aria-label="Entrar con huella o Face ID"] button').scrollIntoViewIfNeeded();
      await p.waitForTimeout(400);
      await foto(p, "huella-cuenta");
      await cerrarSesion(p);
      await entrarConClave(p, DOS);
      await p.waitForSelector(ADENTRO, { timeout: 15000 });
      await abrirCuenta(p);
      await p.waitForSelector("text=En este teléfono está activada la de Kine Uno Ensayo");
      assert.equal(await p.locator('button:text-is("Activar en este teléfono")').count(), 0);
      await cerrarSesion(p);
      assert.ok((await p.textContent(BOTON)).includes("Kine Uno Ensayo"));
    });

    await prueba("«Ahora no» no vuelve a preguntar, y se puede activar después desde «Mi cuenta» con la contraseña", async () => {
      const t = await telefono();
      await t.p.goto(APP);
      await entrarConClave(t.p, DOS);
      await t.p.waitForSelector(OFERTA, { timeout: 15000 });
      await t.p.click('button:text-is("Ahora no")');
      await t.p.waitForSelector(ADENTRO);
      await cerrarSesion(t.p);
      await entrarConClave(t.p, DOS);
      await t.p.waitForSelector(ADENTRO, { timeout: 15000 });
      await abrirCuenta(t.p);
      await t.p.click('button:text-is("Activar en este teléfono")');
      await t.p.check("input[type=checkbox]");
      await t.p.fill("#clave-huella", "errada-inventada");
      await t.p.click('button:text-is("Activar")');
      await t.p.waitForSelector("text=Contraseña incorrecta.");
      await t.p.fill("#clave-huella", DOS.clave);
      await t.p.click('button:text-is("Activar")');
      await t.p.waitForSelector("text=· este teléfono", { timeout: 15000 });
      // Quitarla: dos toques, y el botón del ingreso desaparece.
      await t.p.click('button:text-is("Quitar")');
      await t.p.click('button:text-is("Sí, quitar")');
      await t.p.waitForSelector('button:text-is("Activar en este teléfono")', { timeout: 15000 });
      await cerrarSesion(t.p);
      await t.p.waitForTimeout(500);
      assert.equal(await t.p.locator(BOTON).count(), 0);
      await t.ctx.close();
    });

    await prueba("el teléfono que ya tenía la llave (la app instalada aparte) la reconoce y no crea otra", async () => {
      await p.evaluate(async () => {   // otra copia de la app en el mismo teléfono: no recuerda nada, pero la llave sigue
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const tx = db.transaction("meta", "readwrite");
        tx.objectStore("meta").delete("huellaServidor");
        await new Promise((ok) => { tx.oncomplete = ok; });
        db.close();
      });
      await p.reload();
      await p.waitForSelector("#rut", { timeout: 15000 });
      assert.equal(await p.locator(BOTON).count(), 0);
      await entrarConClave(p, UNO);
      await activar(p);
      assert.equal((await cel.llaves()).length, 1);
      await cerrarSesion(p);
      await p.click(BOTON);
      await p.waitForSelector(ADENTRO, { timeout: 15000 });
    });

    await prueba("en una tablet y en el PC de estación no se ofrece", async () => {
      const t = await telefono(TABLET);
      await t.p.goto(APP);
      await entrarConClave(t.p, UNO);
      await t.p.waitForSelector(ADENTRO, { timeout: 15000 });
      await t.ctx.close();
      const pc = await telefono("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0.0.0 Safari/537.36");
      await pc.p.goto(`${APP}#estacion`);
      await entrarConClave(pc.p, UNO);
      await pc.p.waitForSelector('.estacion [aria-label="Sesión"]', { timeout: 15000 });
      await pc.ctx.close();
    });

    await prueba("al cambiar la contraseña la huella deja de abrir, y al entrar se ofrece de nuevo", async () => {
      await cerrarSesion(p);
      const nueva = "clave-ensayo-5";
      assert.deepEqual(await post({ accion: "definirPin", correo: UNO.correo, pinActual: UNO.clave, pinNuevo: nueva }), { ok: true });
      UNO.clave = nueva;
      await p.click(BOTON);
      await p.waitForSelector("text=No pudimos confirmar tu identidad. Entra con tu contraseña.", { timeout: 15000 });
      await entrarConClave(p, UNO);
      await activar(p);
    });

    await prueba("cambio de turno con la app abierta: se entra encima con la huella y se sigue donde estaba", async () => {
      await p.click('.chip:text-is("Adelante 01–06")');
      await p.click("#btn-ver-camas");
      await p.click('button[aria-label="Ingresar Cama 2"]');
      await p.selectOption("#ir-cat", "Enfermedades respiratorias");   // los números van con el teclado propio
      django.kill("SIGUSR1");
      const encima = '[role=dialog][aria-label="Vuelve a entrar"]';
      await hasta(async () => { await p.evaluate(() => document.dispatchEvent(new Event("visibilitychange"))); return p.locator(encima).count(); }, 45000, "pide volver a entrar");
      await p.click(`${encima} ${BOTON}`);
      await p.waitForSelector(encima, { state: "detached", timeout: 15000 });
      assert.equal(await p.inputValue("#ir-cat"), "Enfermedades respiratorias");
    });

    assert.deepEqual(errores, []);
    console.log(`\n${pasadas} pruebas de la huella del servidor en verde.`);
  } finally {
    await navegador?.close();
    django.kill("SIGTERM");
    vista.kill("SIGTERM");
    setTimeout(() => django.kill("SIGKILL"), 2000).unref();
  }
}

principal().then(() => process.exit(0), (e) => { console.error(e); process.exit(1); });
