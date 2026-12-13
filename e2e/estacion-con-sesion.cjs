/**
 * El PC de estación (`#estacion`) contra Django con MOVIL_SIN_LLAVE: pide correo y contraseña, y con eso recibe, sube y
 * guarda el respaldo de las hojas APK. PC y celular a la vez, contra `movil_ensayo`. Datos inventados.
 *
 *   npm run e2e:django        (corre kine-django.cjs, ingreso-sin-enlace.cjs y después esta)
 *
 * La carpeta del respaldo es la privada del navegador (OPFS): es una carpeta de verdad, sin el cuadro de elegirla.
 */
const { spawn, spawnSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const RAIZ = path.join(__dirname, "..");
const PUERTO_APP = Number(process.env.E2E_PORT ?? 4176) + 2;
const PUERTO_DJANGO = Number(process.env.E2E_DJANGO_PORT ?? 8793) + 1;
const APP = `http://127.0.0.1:${PUERTO_APP}/`;
const DJANGO = `http://127.0.0.1:${PUERTO_DJANGO}/movil/exec`;
const GOOGLE = "http://127.0.0.1:9/movil-google"; // hace de Apps Script
const LLAVE_ESTACION = "ensayo-movil-estacion"; // la de `movil_ensayo`
const UNIDAD = "contrasena-de-unidad-inventada";
const UNO = { correo: "kine.uno@ensayo.test", clave: "clave-ensayo-1", nombre: "Uno" };
const DOS = { correo: "kine.dos@ensayo.test", clave: "clave-ensayo-2", nombre: "Dos" };
const SALIDA = "dist-e2e-django";
const ENCIMA = ".acceso-encima";
const SALIR = 'button:text-is("Cerrar sesión o cambiar de persona")';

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
const servidorJson = (usar) => JSON.stringify({ formato: "kaptus-servidor/1", usar, direcciones: { local: DJANGO } });
const post = (cuerpo) => fetch(DJANGO, { method: "POST", headers: { "Content-Type": "text/plain" }, body: JSON.stringify(cuerpo) }).then((r) => r.json());

/** Corre en la página: lee o escribe la base del equipo. */
const tabla = (p, nombre) => p.evaluate(async (t) => {
  const req = indexedDB.open("upc-pulse");
  const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
  const g = db.transaction(t, "readonly").objectStore(t).getAll();
  const filas = await new Promise((ok) => { g.onsuccess = () => ok(g.result); });
  db.close();
  return JSON.parse(JSON.stringify(filas));
}, nombre);
/** Como si la app lo hubiera anotado: queda en la base y en la cola. */
const anotar = (p, tipo, filas) => p.evaluate(async ({ tipo, filas }) => {
  const store = { control: "controles", apk: "apk" }[tipo];
  const req = indexedDB.open("upc-pulse");
  const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
  const tx = db.transaction([store, "cola"], "readwrite");
  for (const f of filas) {
    tx.objectStore(store).put(f);
    tx.objectStore("cola").add({ tipo, registroId: f.id, payload: f, intentos: 0, creadoEn: Date.now(), proximoIntento: 0, ultimoError: null, estado: "pendiente" });
  }
  await new Promise((ok) => { tx.oncomplete = ok; });
  db.close();
}, { tipo, filas });

async function principal() {
  if (await fetch(APP).then(() => true, () => false)) throw new Error(`El puerto ${PUERTO_APP} ya está ocupado: usa otro con E2E_PORT.`);
  const armado = spawnSync("npx", ["vite", "build", "--outDir", SALIDA, "--emptyOutDir"], {
    cwd: RAIZ, stdio: ["ignore", "ignore", "inherit"], env: { ...process.env, VITE_SERVIDOR_LOCAL: "1", VITE_EXIGIR_CONFIG: "1", VITE_BASE: "/" }
  });
  if (armado.status !== 0) throw new Error("vite build falló");
  const django = spawn(path.join(RAIZ, "servidor", ".venv", "bin", "python"), ["manage.py", "movil_ensayo"], {
    cwd: path.join(RAIZ, "servidor"), stdio: ["ignore", "pipe", "inherit"],
    env: { ...process.env, DEBUG: "1", MOVIL_SIN_LLAVE: "1", MOVIL_EXIGIR_SESION: "", MOVIL_PIMIENTA: "pimienta-inventada", MOVIL_PRIMER_PIN: "", PUERTO: String(PUERTO_DJANGO), HOST: "127.0.0.1", TZ: "America/Santiago" }
  });
  let salida = "";
  django.stdout.on("data", (d) => { salida += d; });
  const vista = spawn("npx", ["vite", "preview", "--outDir", SALIDA, "--host", "127.0.0.1", "--port", String(PUERTO_APP), "--strictPort"], { cwd: RAIZ, stdio: "ignore" });
  let navegador;
  const errores = [];
  try {
    await esperar(APP);
    await esperar(DJANGO);
    const temporal = await hasta(() => /PIN temporal de kine\.dos@ensayo\.test: (\d{8})/.exec(salida)?.[1], 10000, "el PIN temporal de ensayo");
    assert.deepEqual(await post({ accion: "definirPin", correo: DOS.correo, pinActual: temporal, pinNuevo: DOS.clave }), { ok: true });
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});

    let archivo = servidorJson("enlace");
    const equipo = async (viewport) => {
      const ctx = await navegador.newContext({ viewport });
      const pedidos = [];
      await ctx.addInitScript(() => {
        const real = Date.now.bind(Date);
        window.__desfase = 0;
        Date.now = () => real() + window.__desfase;
        window.showDirectoryPicker = async () => (await navigator.storage.getDirectory()).getDirectoryHandle("hojas-apk", { create: true });
      });
      await ctx.route("**/servidor.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: archivo }));
      await ctx.route(/\/movil(\/exec|-google)/, (r) => {
        const req = r.request();
        const cuerpo = req.method() === "POST" ? JSON.parse(req.postData() || "{}") : Object.fromEntries(new URL(req.url()).searchParams);
        pedidos.push({ url: req.url(), metodo: req.method(), cuerpo });
        if (!req.url().startsWith(GOOGLE)) return r.continue();
        const ok = cuerpo.recurso === "dotacion" ? { dotacion: [{ correo: UNO.correo, nombre: "Kine Uno Ensayo", turno: "T1", rol: "KINE_CLINICO" }] }
          : cuerpo.recurso === "referencia" ? { referencias: [] }
          : { episodios: [], controles: [], eventos: [], apk: [], servidorEn: new Date().toISOString() };
        return r.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify({ ok: true, ...ok }) });
      });
      const p = await ctx.newPage();
      p.on("pageerror", (e) => errores.push("pageerror: " + e.message));
      return { ctx, p, pedidos };
    };
    /** Como volver a la app: relee servidor.json y corre un ciclo. */
    const volver = (p) => p.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    const abrir = async (p, hash) => { await p.goto("about:blank"); await p.goto(APP + hash); };
    const entrar = async (p, quien) => {
      await p.fill("#rut", quien.correo);
      await p.fill("#pin", quien.clave);
      await p.click(".acceso button[type=submit]");
    };
    const abierta = (p, quien) => p.waitForSelector(`.estacion [aria-label="Sesión"]:has-text("${quien.nombre}")`, { timeout: 15000 });
    const foto = async (p, n) => { if (process.env.E2E_FOTOS) await p.screenshot({ path: path.join(process.env.E2E_FOTOS, `${n}.png`) }); };

    console.log("PC nuevo, sin enlace");
    const { ctx: ctxPc, p: pc, pedidos } = await equipo({ width: 1280, height: 900 });

    await prueba("servidor.json en «enlace»: pide conectar, como siempre; al pasar a Django pide entrar y no muestra la estación", async () => {
      await abrir(pc, "#estacion");
      await pc.waitForSelector("text=Falta conectar este celular a la unidad");
      assert.deepEqual(pedidos, []);
      archivo = servidorJson("local");
      await volver(pc);
      await pc.waitForSelector(`${ENCIMA} #rut`, { timeout: 15000 });
      assert.equal(await pc.locator(".estacion").count(), 0);
      await foto(pc, "pc-ingreso");
    });

    await prueba("entra sin llave de estación: recibe datos y dice qué no puede hacer", async () => {
      await entrar(pc, UNO);
      await abierta(pc, UNO);
      const t = await pc.textContent(".estacion");
      assert.ok(t.includes("Sin llave de estación") && t.includes("no guarda la copia de las hojas APK") && t.includes("Conectado al servidor de Kaptus"), t);
      assert.equal(await pc.locator('button:has-text("Crear llave de estación")').count(), 0);
      await hasta(async () => (await pc.textContent(".estacion")).includes("En línea") && pedidos.some((x) => x.cuerpo.accion === "leer" && x.cuerpo.sesion), 15000, "una lectura con sesión");
      await hasta(async () => !(await pc.textContent(".estacion")).includes("No sube desde"), 5000, "sin el aviso de la sesión anterior");
      await foto(pc, "pc-sin-llave");
    });

    await prueba("el enlace con la llave de estación la deja en este PC y la borra de la barra; la sesión sigue", async () => {
      await abrir(pc, `#estacion?t=${LLAVE_ESTACION}`);
      await abierta(pc, UNO);
      assert.ok(!pc.url().includes(LLAVE_ESTACION), pc.url());
      assert.ok((await pc.textContent(".estacion")).includes("Con llave de estación"));
    });

    await prueba("cerrada la sesión por el servidor, pide entrar encima, no deja ver la estación y conserva lo escrito aunque entre otra persona", async () => {
      await pc.fill("#in-contrasena", UNIDAD);
      const nueva = "clave-ensayo-4";
      assert.deepEqual(await post({ accion: "definirPin", correo: UNO.correo, pinActual: UNO.clave, pinNuevo: nueva }), { ok: true });
      UNO.clave = nueva;
      await volver(pc);
      await pc.waitForSelector('[role=dialog][aria-label="Vuelve a entrar"] #rut', { timeout: 45000 });
      assert.equal(await pc.locator(".estacion").isVisible(), false);
      assert.equal(await pc.inputValue("#rut"), "", "no deja escrito el correo de quien estaba");
      await foto(pc, "pc-vuelve-a-entrar");
      // Una contraseña errada no abre nada.
      await entrar(pc, { ...DOS, clave: "errada-inventada" });
      await pc.waitForSelector("[role=alert]");
      assert.equal(await pc.locator(".estacion").isVisible(), false);
      await entrar(pc, DOS);
      await abierta(pc, DOS);
      assert.equal(await pc.locator(ENCIMA).count(), 0);
      assert.equal(await pc.inputValue("#in-contrasena"), UNIDAD);
      await pc.check('label:has-text("Es el primer PC") input');
      await pc.click('button:text-is("Instalar en este equipo")');
      await pc.waitForSelector("text=Instalada en este equipo", { timeout: 20000 });
      await pc.click('button:text-is("Elegir carpeta")');
      await pc.waitForSelector("text=Carpeta: hojas-apk");
    });

    console.log("PC y celular a la vez");
    const { p: cel } = await equipo({ width: 390, height: 844 });
    let episodioId;
    const apk = (id, hora) => ({
      id, episodioId, turno: "DIA", fecha: hora.slice(0, 10), hora: "10:00", registradoEn: hora, rutAutor: DOS.correo, siglas: "KD", versionPauta: "ensayo",
      marcas: Array.from({ length: 12 }, () => "1"), resultado: "CUMPLE", observacion: ""
    });

    await prueba("lo que anota el celular aparece en el PC", async () => {
      await abrir(cel, "");
      await cel.waitForSelector("#rut");
      await entrar(cel, DOS);
      await cel.waitForSelector("text=¿Cuáles son tus camas hoy?", { timeout: 15000 });
      await cel.click('.chip:text-is("Adelante 01–06")');
      await cel.click("#btn-ver-camas");
      await cel.click('button[aria-label="Ingresar Cama 2"]');
      const f = 'form[aria-label="Ingreso Cama 2"]';
      await cel.waitForSelector(f);
      await cel.locator('[aria-label="Sexo"] button:text-is("Mujer")').click();
      await cel.fill("#ir-talla", "160");
      await cel.fill("#ir-edad", "52");
      await cel.locator('[aria-label="Vía aérea"] button:text-is("Natural")').click();
      await cel.selectOption("#ir-cat", "Enfermedades respiratorias");
      await cel.click(`${f} button[type=submit]`);
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")', { timeout: 15000 });
      const ep = await hasta(async () => {
        await volver(cel);
        await volver(pc);
        return (await tabla(pc, "episodios")).find((e) => e.cama === "UCI-02");
      }, 60000, "el ingreso del celular llega al PC");
      episodioId = ep.id;
    });

    const carpeta = () => pc.evaluate(async () => {
      const d = await (await navigator.storage.getDirectory()).getDirectoryHandle("hojas-apk", { create: true });
      const out = [];
      // Mientras escribe, Chrome deja además un archivo temporal que aparece y desaparece, y la hoja parte vacía.
      for await (const e of d.values()) {
        const html = e.name.endsWith(".html") ? await e.getFile().then((f) => f.text(), () => "") : "";
        if (html) out.push({ nombre: e.name, html });
      }
      return out;
    });

    await prueba("el respaldo: la APK firmada en el celular queda en la carpeta del PC con el RUN, y el celular se entera", async () => {
      // La identidad cifrada la deja la clave instalada en el PC; aquí se sube como lo haría la estación.
      const dato = await pc.evaluate(async () => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const g = db.transaction("meta", "readonly").objectStore("meta").get("claveUnidad");
        const clave = (await new Promise((ok) => { g.onsuccess = () => ok(g.result); })).valor;
        db.close();
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const texto = new TextEncoder().encode(JSON.stringify({ nombre: "Paciente Inventada", rut: "11111111-1", ficha: null }).padEnd(256, " "));
        const b64 = (b) => btoa(String.fromCharCode(...new Uint8Array(b)));
        return `v1.${b64(iv)}.${b64(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, clave, texto))}`;
      });
      assert.equal((await post({ accion: "guardarReferencia", token: LLAVE_ESTACION, referencias: [{ episodioId, registradoEn: new Date().toISOString(), dato }] })).ok, true);
      await anotar(cel, "apk", [apk("apk-inventada-1", new Date().toISOString())]);
      const hojas = await hasta(async () => {
        await volver(cel);
        await volver(pc);
        const h = await carpeta();
        return h.length ? h : null;
      }, 90000, "la hoja APK en la carpeta");
      assert.equal(hojas.length, 1);
      assert.ok(hojas[0].nombre.includes("UCI-02") && hojas[0].html.includes("11.111.111-1"), hojas[0].nombre);
      await hasta(async () => {
        await volver(pc);
        await volver(cel);
        return (await tabla(cel, "episodios")).find((e) => e.id === episodioId)?.apkArchivada === "apk-inventada-1";
      }, 60000, "la constancia del PC llega al celular");
      const s = (await post({ accion: "login", correo: UNO.correo, pin: UNO.clave })).sesion;
      const version = (await post({ accion: "leer", sesion: s })).episodios.filter((e) => e.episodioId === episodioId && e.apkArchivada).at(-1);
      assert.equal(version.rutAutor, DOS.correo, "la constancia queda a nombre de quien tiene la sesión del PC");
      await foto(pc, "pc-con-llave");
    });

    await prueba("cada cosa sube con la sesión de quien la firma: lo de otra persona espera, se avisa y sube al cambiar de persona", async () => {
      const base = { episodioId, registradoEn: new Date().toISOString() };
      await anotar(pc, "apk", [{ ...apk("apk-de-uno", new Date().toISOString()), ...base, rutAutor: UNO.correo }]);
      await pc.reload(); // la pantalla no se entera de lo escrito por fuera de la app
      await abierta(pc, DOS);
      await pc.waitForSelector("text=Hay 1 por subir que esta sesión no puede enviar", { timeout: 45000 });
      await pc.click(SALIR);
      await pc.waitForSelector(`${ENCIMA} #rut`);
      assert.equal(await pc.locator(".estacion").count(), 0, "al salir no queda nada debajo");
      assert.equal(await pc.evaluate(async () => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const g = db.transaction("meta", "readonly").objectStore("meta").get("sesionServidor");
        const v = await new Promise((ok) => { g.onsuccess = () => ok(g.result.valor.sesion); });
        db.close();
        return v;
      }), null, "el token de quien salió no queda en el PC");
      await pc.reload();
      await pc.waitForSelector(`${ENCIMA} #rut`);
      assert.equal(await pc.locator(".estacion").count(), 0, "recargar no devuelve la sesión");
      await entrar(pc, UNO);
      await abierta(pc, UNO);
      const s = (await post({ accion: "login", correo: DOS.correo, pin: DOS.clave })).sesion;
      await hasta(async () => (await post({ accion: "leer", sesion: s })).apk.some((a) => a.id === "apk-de-uno" && a.rutAutor === UNO.correo), 20000, "la APK de Uno sube apenas entra");
      await hasta(async () => (await tabla(pc, "cola")).length === 0, 20000, "la cola del PC queda vacía");
    });

    await prueba("al vencer el turno: sin señal no expulsa; con señal pide entrar, y al entrar recibe lo que llegó mientras tanto", async () => {
      const vence = await pc.evaluate(async () => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const g = db.transaction("meta", "readonly").objectStore("meta").get("sesionServidor");
        const v = await new Promise((ok) => { g.onsuccess = () => ok(g.result.valor.sesion.vence); });
        db.close();
        return v;
      });
      await ctxPc.setOffline(true);
      await pc.evaluate((v) => { window.__desfase = Date.parse(v) - Date.now() + 60000; }, vence);
      await volver(pc);
      await pc.waitForTimeout(2500);
      assert.ok(await pc.locator(".estacion").isVisible(), "sin señal sigue abierta");
      assert.equal(await pc.locator(ENCIMA).count(), 0);
      await ctxPc.setOffline(false);
      await pc.waitForSelector('[role=dialog][aria-label="Vuelve a entrar"] #rut', { timeout: 45000 });
      assert.equal(await pc.locator(".estacion").isVisible(), false);
      await anotar(cel, "apk", [apk("apk-inventada-2", new Date().toISOString())]);
      await volver(cel);
      const s = (await post({ accion: "login", correo: UNO.correo, pin: UNO.clave })).sesion;
      await hasta(async () => { await volver(cel); return (await post({ accion: "leer", sesion: s })).apk.some((a) => a.id === "apk-inventada-2"); }, 60000, "la segunda APK llega a Django");
      assert.ok(!(await tabla(pc, "apk")).some((a) => a.id === "apk-inventada-2"), "sin sesión el PC no recibe");
      await pc.evaluate(() => { window.__desfase = 0; });
      await entrar(pc, UNO);
      await abierta(pc, UNO);
      await hasta(async () => (await tabla(pc, "apk")).some((a) => a.id === "apk-inventada-2"), 10000, "el PC se pone al día apenas entra");
    });

    await prueba("la llave de estación solo va en lo de nombres, sin sesión; lo demás, con sesión y sin llave", async () => {
      const aDjango = pedidos.filter((x) => x.url.startsWith(DJANGO));
      assert.equal(aDjango.length, pedidos.length);
      const nombres = (x) => x.cuerpo.recurso === "referencia" || ["guardarReferencia", "purgarReferencia"].includes(x.cuerpo.accion);
      assert.ok(aDjango.some(nombres));
      assert.ok(aDjango.filter(nombres).every((x) => x.cuerpo.token === LLAVE_ESTACION && !("sesion" in x.cuerpo)));
      assert.ok(aDjango.filter((x) => !nombres(x)).every((x) => !("token" in x.cuerpo) && x.metodo === "POST"));
    });

    console.log("PC ya conectado a Apps Script (lo que usa el equipo hoy)");
    const { p: viejo, pedidos: suyos } = await equipo({ width: 1280, height: 900 });
    await prueba("en «enlace» no pide entrar; al pasar a Django pide entrar encima y la llave de estación de Google no viaja", async () => {
      archivo = servidorJson("enlace");
      await abrir(viejo, `#estacion?u=${encodeURIComponent(GOOGLE)}&a=llave-de-google&t=estacion-de-google`);
      await viejo.waitForSelector(".estacion");
      await hasta(() => suyos.length >= 2, 15000, "la dotación y una lectura");
      assert.equal(await viejo.locator(`#rut, ${ENCIMA}, ${SALIR}`).count(), 0);
      assert.ok((await viejo.textContent(".estacion")).includes("Conectado a Apps Script"));
      assert.ok(suyos.every((x) => x.url.startsWith(GOOGLE) && x.metodo === "GET" && x.cuerpo.token === "llave-de-google" && !("sesion" in x.cuerpo)), JSON.stringify(suyos));
      await viejo.fill("#in-contrasena", "a-medio-escribir");
      archivo = servidorJson("local");
      await volver(viejo);
      await viejo.waitForSelector(`${ENCIMA} #rut`, { timeout: 15000 });
      assert.equal(await viejo.locator(".estacion").isVisible(), false);
      await entrar(viejo, UNO);
      await abierta(viejo, UNO);
      assert.equal(await viejo.inputValue("#in-contrasena"), "a-medio-escribir");
      assert.ok((await viejo.textContent(".estacion")).includes("Sin llave de estación"));
      await viejo.click('button:text-is("Instalar en este equipo")');
      await viejo.waitForSelector("text=No se pudo comprobar la contraseña");
      assert.ok(suyos.filter((x) => x.url.startsWith(DJANGO)).every((x) => !("token" in x.cuerpo)));
      archivo = servidorJson("enlace");
      await volver(viejo);
      await viejo.waitForSelector("text=Conectado a Apps Script", { timeout: 15000 });
      assert.equal(await viejo.locator(`${ENCIMA}, ${SALIR}`).count(), 0, "de vuelta en «enlace» es la de siempre");
    });

    await prueba("sin errores de JavaScript en la página", async () => assert.deepEqual(errores, []));
    console.log(`\n${pasadas} pruebas ok: PC de estación con sesión.`);
  } finally {
    if (navegador) await navegador.close();
    vista.kill("SIGTERM");
    django.kill("SIGTERM");
  }
}

principal().catch((e) => {
  console.error(e);
  process.exit(1);
});
