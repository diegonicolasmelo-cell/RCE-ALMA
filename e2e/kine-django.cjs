/**
 * La app Kaptus (celular) contra Django en este equipo, con datos inventados (mudanza, etapa 4, bloque 5).
 *
 *   npm run e2e:django        (o: E2E_SERVIDOR=django node e2e/flujo.cjs)
 *
 * Hace solo:
 *  1. arma la app en `dist-e2e-django/` con VITE_SERVIDOR_LOCAL=1 (servidor.json acepta http://127.0.0.1; el build
 *     publicado no lo trae) y la sirve con `vite preview`;
 *  2. levanta `servidor/manage.py movil_ensayo` (bases temporales, MOVIL_EXIGIR_SESION=1 para probar lo más estricto);
 *  3. el teléfono abre el enlace de configuración con una dirección que NO responde, y `servidor.json` (servido por la
 *     prueba) lo manda a Django: si la app no lo leyera, nada llegaría al servidor.
 *
 * Requiere Playwright por NODE_PATH (como e2e/tens.cjs) y `servidor/.venv`.
 */
const { spawn, spawnSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const RAIZ = path.join(__dirname, "..");
const PUERTO_APP = Number(process.env.E2E_PORT ?? 4176);
const PUERTO_DJANGO = Number(process.env.E2E_DJANGO_PORT ?? 8792);
const APP = `http://127.0.0.1:${PUERTO_APP}/`;
const DJANGO = `http://127.0.0.1:${PUERTO_DJANGO}/movil/exec`;
const LLAVE = "ensayo-movil";
const KINE = "kine.uno@ensayo.test";
const NO_RESPONDE = "http://127.0.0.1:9/movil/exec"; // la dirección del enlace: si la app la usa, falla
const SALIDA = "dist-e2e-django";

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

async function esperar(url, opciones = {}) {
  for (let i = 0; i < 120; i++) {
    try {
      const r = await fetch(url, opciones);
      if (r.status < 500) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`no respondió ${url}`);
}

const servidorJson = (usar, direcciones) => JSON.stringify({ formato: "kaptus-servidor/1", usar, direcciones });

/** Lo que guardó Django, leído como lo lee un teléfono (con su propia sesión). */
async function leerDjango() {
  const post = (cuerpo) => fetch(DJANGO, { method: "POST", headers: { "Content-Type": "text/plain" }, body: JSON.stringify(cuerpo) }).then((r) => r.json());
  const l = await post({ token: LLAVE, accion: "login", correo: KINE, pin: "1234" });
  assert.equal(l.ok, true, "la prueba entra a Django");
  return fetch(`${DJANGO}?${new URLSearchParams({ token: LLAVE, sesion: l.sesion })}`).then((r) => r.json());
}

async function hasta(fn, ms, que) {
  const fin = Date.now() + ms;
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() > fin) throw new Error(`no pasó a tiempo: ${que}`);
    await new Promise((r) => setTimeout(r, 500));
  }
}

module.exports = async function principal() {
  console.log("Armando la app para la prueba (VITE_SERVIDOR_LOCAL=1, carpeta aparte)…");
  // Otro `vite preview` en el puerto serviría OTRA app y la prueba pasaría sin probar esta.
  if (await fetch(APP).then(() => true, () => false)) throw new Error(`El puerto ${PUERTO_APP} ya está ocupado: usa otro con E2E_PORT.`);
  const armado = spawnSync("npx", ["vite", "build", "--outDir", SALIDA, "--emptyOutDir"], {
    cwd: RAIZ, stdio: "inherit", env: { ...process.env, VITE_SERVIDOR_LOCAL: "1", VITE_EXIGIR_CONFIG: "1", VITE_BASE: "/" }
  });
  if (armado.status !== 0) throw new Error("vite build falló");

  const python = path.join(RAIZ, "servidor", ".venv", "bin", "python");
  const django = spawn(python, ["manage.py", "movil_ensayo"], {
    cwd: path.join(RAIZ, "servidor"), stdio: ["ignore", "inherit", "inherit"],
    env: { ...process.env, DEBUG: "1", MOVIL_EXIGIR_SESION: "1", PUERTO: String(PUERTO_DJANGO), HOST: "127.0.0.1", TZ: "America/Santiago" }
  });
  const vista = spawn("npx", ["vite", "preview", "--outDir", SALIDA, "--host", "127.0.0.1", "--port", String(PUERTO_APP), "--strictPort"], { cwd: RAIZ, stdio: "ignore" });
  let navegador;
  const errores = [];
  try {
    await esperar(APP);
    await esperar(DJANGO);
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
    const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 } });
    const cel = await ctx.newPage();
    cel.on("pageerror", (e) => errores.push("pageerror: " + e.message));

    // servidor.json lo sirve la prueba (el publicado dice «enlace»); `archivo` se cambia entre pasos.
    let archivo = servidorJson("local", { local: DJANGO });
    await ctx.route("**/servidor.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: archivo }));
    // Lo que llega a /movil/exec, y una sola respuesta OCUPADO_REINTENTAR al primer sincronizar con datos.
    const pedidos = [];
    let ocupadoPendiente = false;
    let ocupadoDado = 0;
    let sinRed = false;
    await ctx.route(/\/movil\/exec/, async (r) => {
      const req = r.request();
      const cuerpo = req.method() === "POST" ? JSON.parse(req.postData() || "{}") : Object.fromEntries(new URL(req.url()).searchParams);
      pedidos.push({ url: req.url(), metodo: req.method(), cuerpo, cortado: sinRed });
      if (sinRed) return r.abort("internetdisconnected");
      const conDatos = cuerpo.accion === "sincronizar" && (cuerpo.episodios || []).length > 0;
      if (conDatos && ocupadoPendiente) {
        ocupadoPendiente = false;
        ocupadoDado += 1;
        return r.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify({ ok: false, error: "OCUPADO_REINTENTAR" }) });
      }
      return r.continue();
    });

    console.log("Celular contra Django");
    await cel.goto(`${APP}#config?u=${encodeURIComponent(NO_RESPONDE)}&a=${encodeURIComponent(LLAVE)}`);
    await cel.waitForSelector("#rut");

    await prueba("servidor.json manda al teléfono a Django aunque el enlace diga otra dirección", async () => {
      const guardado = await cel.evaluate(() => localStorage.getItem("kaptus:servidor"));
      assert.deepEqual(JSON.parse(guardado), { tipo: "direccion", nombre: "local", url: DJANGO });
      assert.ok(pedidos.length >= 1, "la dotación se pidió a Django");
      assert.ok(pedidos.every((p) => p.url.startsWith(DJANGO)), "nada fue a otra dirección");
    });

    await prueba("con la sesión exigida y sin dotación guardada, entra con el correo y la contraseña", async () => {
      await cel.fill("#rut", KINE);
      await cel.fill("#pin", "1234");
      await cel.click("button[type=submit]");
      await cel.waitForSelector("text=¿Cuáles son tus camas hoy?", { timeout: 15000 });
      const login = pedidos.find((p) => p.cuerpo.accion === "login");
      assert.ok(login && login.cuerpo.sesion === undefined, "el login no manda sesión");
      const dot = pedidos.filter((p) => p.cuerpo.recurso === "dotacion" || p.cuerpo.accion === "dotacion");
      assert.ok(dot.at(-1).cuerpo.sesion && /^[0-9a-f]{64}$/.test(dot.at(-1).cuerpo.sesion), "la dotación se pide de nuevo con la sesión");
    });

    await prueba("guarda la sesión del login y la manda en lo que sigue (lectura, sincronizar)", async () => {
      await cel.click('.chip:text-is("Adelante 01–06")');
      await cel.click("#btn-ver-camas");
      await cel.waitForSelector('article[aria-label^="Cama"]');
      const guardada = await cel.evaluate(async () => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok, mal) => { req.onsuccess = () => ok(req.result); req.onerror = () => mal(req.error); });
        const tx = db.transaction("meta", "readonly");
        const g = tx.objectStore("meta").get("sesionServidor");
        return new Promise((ok) => { g.onsuccess = () => ok(g.result?.valor ?? null); });
      });
      assert.equal(guardada?.emite, true);
      assert.equal(guardada?.sesion?.correo, KINE);
      // Antes del login el ciclo ya lee (sin sesión: con la exigida, Django responde SESION_INVALIDA y no se pierde
      // nada). Desde el login, toda lectura lleva la sesión.
      const desde = pedidos.findIndex((p) => p.cuerpo.accion === "login");
      const lecturas = () => pedidos.slice(desde).filter((p) => p.cuerpo.accion === "leer");
      await hasta(() => lecturas().length > 0, 40000, "una lectura incremental después del login");
      assert.ok(lecturas().every((p) => p.cuerpo.sesion === guardada.sesion.token), "toda lectura lleva la sesión");
    });

    await prueba("un ingreso hecho en el teléfono llega a Django aunque el primer envío reciba OCUPADO_REINTENTAR", async () => {
      ocupadoPendiente = true;
      await cel.click('button[aria-label="Ingresar Cama 2"]');
      const f = 'form[aria-label="Ingreso Cama 2"]';
      await cel.waitForSelector(f);
      await cel.locator('[aria-label="Sexo"] button:text-is("Mujer")').click();
      await cel.fill("#ir-talla", "160");
      // Vía natural: con TET pediría el ventilador, y la sala de ensayo no tiene equipos.
      await cel.locator('[aria-label="Vía aérea"] button:text-is("Natural")').click();
      await cel.fill("#ir-edad", "52");
      await cel.selectOption("#ir-cat", "Enfermedades respiratorias");
      await cel.fill("#ir-cod", "CP-E2E-1"); // 13-dic-2026: sin RUT, el ingreso pide un código o ficha
      await cel.click(`${f} button[type=submit]`);
      // De noche, antes del control va la revisión de equipos.
      await cel.waitForSelector('.ctl-cabeza h1:text-matches("^(Control|Equipos) · Cama 2$")', { timeout: 15000 }).catch(async (e) => {
        throw new Error(`${e.message}\nPantalla: ${(await cel.textContent("body")).slice(0, 800)}`);
      });
      await hasta(() => ocupadoDado === 1, 40000, "el servidor respondió OCUPADO_REINTENTAR una vez");
      // El registro no se descarta: sigue en la cola y sube en un reintento (espera creciente).
      const enCola = await cel.evaluate(async () => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const g = db.transaction("cola", "readonly").objectStore("cola").getAll();
        return new Promise((ok) => { g.onsuccess = () => ok(g.result.map((e) => ({ tipo: e.tipo, estado: e.estado, ultimoError: e.ultimoError }))); });
      });
      assert.ok(enCola.some((e) => e.tipo === "episodio" && e.estado === "pendiente"), "el episodio sigue pendiente en la cola: " + JSON.stringify(enCola));
      const subido = await hasta(async () => {
        const d = await leerDjango();
        return d.ok && d.episodios.length > 0 ? d : null;
      }, 90000, "el episodio llega a Django");
      assert.ok(subido.episodios.every((e) => !("nombre" in e) && !("rut" in e)), "sin identidad en la nube");
      const sinc = pedidos.filter((p) => p.cuerpo.accion === "sincronizar");
      assert.ok(sinc.length >= 2 && sinc.every((p) => /^[0-9a-f]{64}$/.test(p.cuerpo.sesion)), "cada sincronizar lleva la sesión");
    });

    await prueba("un alta dada sin señal queda guardada y, al volver la red, sale sola al RCE con su paciente", async () => {
      const PID = "pid-inventado-e2e";
      const deLaCola = () => cel.evaluate(async () => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const g = db.transaction("cola", "readonly").objectStore("cola").getAll();
        return new Promise((ok) => { g.onsuccess = () => ok(g.result.map((e) => e.alta ?? null)); });
      });
      // El enlace con el RCE está apagado en este ensayo: se vincula a mano al paciente de la cama 2.
      await cel.evaluate(async (pid) => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const t = db.transaction("episodios", "readwrite").objectStore("episodios");
        const eps = await new Promise((ok) => { const g = t.getAll(); g.onsuccess = () => ok(g.result); });
        await new Promise((ok) => { const g = t.put({ ...eps.find((e) => e.activo && e.cama === "UCI-02"), pidRce: pid }); g.onsuccess = ok; });
        const m = db.transaction("meta", "readwrite").objectStore("meta");
        await new Promise((ok) => { const g = m.put({ clave: "altaNoEnviada:" + eps.find((e) => e.activo && e.cama === "UCI-02").id, valor: new Date().toISOString() }); g.onsuccess = ok; });
      }, PID);
      await cel.reload();
      await cel.waitForSelector('article[aria-label="Cama UCI-02"] button:has-text("Eventos")', { timeout: 15000 });
      // Un alta anterior que no se mandó lo dice en la tarjeta, hasta que alguien confirma que sigue en la cama.
      const aviso = cel.locator('article[aria-label="Cama UCI-02"] >> text=no se envió al RCE');
      await aviso.waitFor({ timeout: 15000 });
      await cel.click('article[aria-label="Cama UCI-02"] button:has-text("Sigue en la cama")');
      await aviso.waitFor({ state: "detached", timeout: 15000 });
      await cel.click('article[aria-label="Cama UCI-02"] button:has-text("Eventos")');
      await cel.click('button:has-text("Dar de alta (egreso)")');
      const desde = pedidos.length;
      sinRed = true;
      await cel.locator('select:has(option[value="Medicina"])').selectOption("Medicina");
      await cel.click('button:has-text("Confirmar egreso")');
      await cel.waitForSelector("text=se envía sola cuando vuelva la señal", { timeout: 15000 });
      assert.deepEqual((await deLaCola()).filter(Boolean), [{ pid: PID, autor: KINE }], "el alta espera en la cola");
      sinRed = false;
      const egresos = () => pedidos.slice(desde).filter((p) => !p.cortado && p.cuerpo.accion === "sincronizar")
        .flatMap((p) => p.cuerpo.paraRce || []).filter((i) => i.evento === "EGRESO");
      await hasta(() => egresos().length > 0, 90000, "el egreso sale al volver la red");
      await hasta(async () => (await deLaCola()).length === 0, 40000, "la cola queda vacía");
      assert.deepEqual(egresos().map((i) => [i.pid, i.cama, i.autor, i.datos.destino]), [[PID, 2, KINE, "Medicina"]], "una sola vez y con su paciente");
    });

    await prueba("un servidor.json alterado (otro dominio) se ignora: sigue con la última dirección buena", async () => {
      archivo = servidorJson("malo", { malo: "https://atacante.example/movil/exec" });
      const antes = pedidos.length;
      await cel.reload();
      await cel.waitForSelector('article[aria-label^="Cama"], #rut', { timeout: 15000 });
      await hasta(() => pedidos.length > antes, 40000, "la app vuelve a hablar con el servidor");
      assert.equal(JSON.parse(await cel.evaluate(() => localStorage.getItem("kaptus:servidor"))).url, DJANGO);
      assert.ok(pedidos.every((p) => p.url.startsWith(DJANGO)), "ningún pedido salió hacia otro dominio");
    });

    await prueba("sin errores de JavaScript en la página", async () => {
      assert.deepEqual(errores, []);
    });
    console.log(`\n${pasadas} pruebas ok contra Django.`);
  } finally {
    if (navegador) await navegador.close();
    vista.kill("SIGTERM");
    django.kill("SIGTERM");
  }
};

if (require.main === module) {
  module.exports().catch((e) => {
    console.error(e);
    process.exit(1);
  });
}
