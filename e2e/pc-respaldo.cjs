/**
 * El permiso propio del PC de respaldo (MOVIL_PC_RESPALDO): con nadie adentro, la hoja APK de quien ya egresó queda en la carpeta
 * con su RUN. Contra `movil_ensayo`. Datos inventados.
 *
 *   node e2e/pc-respaldo.cjs      (PYTHON_ENSAYO: el python, si no es servidor/.venv/bin/python)
 */
const { spawn, spawnSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require(process.env.PLAYWRIGHT_MODULO ?? "playwright");

const RAIZ = path.join(__dirname, "..");
const PUERTO_APP = Number(process.env.E2E_PORT ?? 4176) + 5;
const PUERTO_DJANGO = Number(process.env.E2E_DJANGO_PORT ?? 8793) + 5;
const APP = `http://127.0.0.1:${PUERTO_APP}/`;
const DJANGO = `http://127.0.0.1:${PUERTO_DJANGO}/movil/exec`;
const UNO = { correo: "kine.uno@ensayo.test", clave: "clave-ensayo-1" }; // administrador en este ensayo
const DOS = { correo: "kine.dos@ensayo.test", clave: "clave-ensayo-2" };
const RUN = "12.345.678-5";
const SALIDA = "dist-e2e-django";
const VITE = path.join(RAIZ, "node_modules", "vite", "bin", "vite.js");
const ENTORNO = { ...process.env, VITE_SERVIDOR_LOCAL: "1", VITE_EXIGIR_CONFIG: "1", VITE_BASE: "/" };

let pasadas = 0;
const prueba = async (nombre, fn) => {
  try { await fn(); pasadas += 1; console.log(`  ok   ${nombre}`); }
  catch (e) { console.log(`  FALLA ${nombre}\n       ${e.message}`); throw e; }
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
const esperar = (url) => hasta(() => fetch(url).then((r) => r.status < 500, () => false), 60000, url);
const post = (cuerpo) => fetch(DJANGO, { method: "POST", headers: { "Content-Type": "text/plain" }, body: JSON.stringify(cuerpo) }).then((r) => r.json());

async function principal() {
  if (await fetch(APP).then(() => true, () => false)) throw new Error(`El puerto ${PUERTO_APP} ya está ocupado: usa otro con E2E_PORT.`);
  if (spawnSync(process.execPath, [VITE, "build", "--outDir", SALIDA, "--emptyOutDir"], { cwd: RAIZ, stdio: ["ignore", "ignore", "inherit"], env: ENTORNO }).status !== 0) throw new Error("vite build falló");
  const django = spawn(process.env.PYTHON_ENSAYO ?? path.join(RAIZ, "servidor", ".venv", "bin", "python"), ["manage.py", "movil_ensayo"], {
    cwd: path.join(RAIZ, "servidor"), stdio: ["ignore", "pipe", "inherit"],
    env: { ...process.env, DEBUG: "1", PYTHONUTF8: "1", MOVIL_SIN_LLAVE: "1", MOVIL_PC_RESPALDO: "1", MOVIL_EXIGIR_SESION: "", MOVIL_PIMIENTA: "pimienta-inventada", MOVIL_PRIMER_PIN: "", PUERTO: String(PUERTO_DJANGO), HOST: "127.0.0.1" }
  });
  let salida = "";
  django.stdout.on("data", (d) => { salida += d; });
  const vista = spawn(process.execPath, [VITE, "preview", "--outDir", SALIDA, "--host", "127.0.0.1", "--port", String(PUERTO_APP), "--strictPort"], { cwd: RAIZ, stdio: "ignore", env: ENTORNO });
  let navegador;
  const errores = [];
  try {
    await esperar(APP);
    await esperar(DJANGO);
    const temporal = await hasta(() => /PIN temporal de kine\.dos@ensayo\.test: (\d{8})/.exec(salida)?.[1], 10000, "el PIN temporal de ensayo");
    assert.deepEqual(await post({ accion: "definirPin", correo: DOS.correo, pinActual: temporal, pinNuevo: DOS.clave }), { ok: true });
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
    const ctx = await navegador.newContext({ viewport: { width: 1280, height: 900 } });
    await ctx.addInitScript(() => { window.showDirectoryPicker = async () => (await navigator.storage.getDirectory()).getDirectoryHandle("hojas-apk", { create: true }); });
    await ctx.route("**/servidor.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ formato: "kaptus-servidor/1", usar: "local", direcciones: { local: DJANGO } }) }));
    const pedidos = [];
    ctx.on("request", (r) => { if (r.url().startsWith(DJANGO) && r.method() === "POST") pedidos.push(JSON.parse(r.postData() || "{}")); });
    const pc = await ctx.newPage();
    pc.setDefaultTimeout(20000);
    pc.on("pageerror", (e) => errores.push(e.message));
    const foto = async (n) => { if (process.env.E2E_FOTOS) await pc.screenshot({ path: path.join(process.env.E2E_FOTOS, `${n}.png`), fullPage: true }); };
    const entrar = async (quien) => {
      await pc.waitForSelector(".acceso-encima #rut");
      await pc.fill("#rut", quien.correo);
      await pc.fill("#pin", quien.clave);
      await pc.click(".acceso button[type=submit]");
      await pc.waitForSelector('.estacion [aria-label="Sesión"]');
    };
    const salir = async () => { await pc.click('button:text-is("Cerrar sesión o cambiar de persona")'); await pc.waitForSelector(".acceso-encima #rut"); };
    const carpeta = () => pc.evaluate(async () => {
      const d = await (await navigator.storage.getDirectory()).getDirectoryHandle("hojas-apk", { create: true });
      const out = [];
      for await (const e of d.values()) if (e.name.endsWith(".html")) out.push(e.name);
      return out;
    }).catch(() => []);
    const subir = async (firma) => {
      const s = (await post({ accion: "login", correo: DOS.correo, pin: DOS.clave })).sesion;
      const en = new Date().toISOString();
      const r = await post({
        accion: "sincronizar", sesion: s, controles: [], eventos: [],
        episodios: [{ id: `ep-egresado#${firma}`, episodioId: "ep-egresado", cama: "UCI-06", registradoEn: en, rutAutor: DOS.correo, activo: false, apkArchivada: null, pidRce: "pid-egresado-ensayo",
          ingresadoEn: "2026-12-01T15:00:00.000Z", egreso: { motivo: "ALTA", en }, viaAerea: { tipo: "NATURAL" }, huellaPersona: null }],
        apk: [{ id: firma, episodioId: "ep-egresado", turno: "DIA", fecha: en.slice(0, 10), hora: "10:00", registradoEn: en, rutAutor: DOS.correo, siglas: "KD", versionPauta: "ensayo",
          marcas: Array.from({ length: 12 }, () => "1"), resultado: "CUMPLE", observacion: "" }]
      });
      assert.equal(r.ok, true, JSON.stringify(r));
    };

    await prueba("un administrador le da el permiso a este PC", async () => {
      await pc.goto(`${APP}#estacion?u=${encodeURIComponent(DJANGO)}&t=ensayo-movil-estacion`);
      await entrar(UNO);
      await pc.click('button:text-is("Elegir carpeta")');
      await pc.waitForSelector("text=Carpeta: hojas-apk");
      await pc.fill("#in-pc-nombre", "PC de ensayo");
      await pc.fill("#in-pc-clave", "errada-inventada");
      await pc.click('button:text-is("Dar permiso a este PC")');
      await pc.waitForSelector("text=La contraseña no es correcta.");
      await pc.fill("#in-pc-clave", UNO.clave);
      await pc.click('button:text-is("Dar permiso a este PC")');
      await pc.waitForSelector("text=Este PC tiene permiso: «PC de ensayo»");
      await foto("permiso-dado");
    });

    await prueba("con nadie adentro, la hoja de quien egresó queda con su RUN, y la estación no se ve", async () => {
      await salir();
      await pc.waitForSelector("text=Este PC sigue guardando las hojas APK.");
      await foto("permiso-sin-nadie");
      await subir("apk-de-noche");
      const antes = pedidos.length;
      await pc.reload();   // como si el PC se hubiera reiniciado; si no, lo baja a los 5 minutos
      await pc.waitForSelector(".acceso-encima #rut");
      await hasta(async () => (await carpeta()).includes(`APK UCI-06 ${RUN}.html`), 30000, "la hoja completa");
      assert.deepEqual(await carpeta(), [`APK UCI-06 ${RUN}.html`]);
      assert.equal(await pc.locator(".estacion").isVisible(), false);
      const suyos = pedidos.slice(antes);
      assert.ok(suyos.every((x) => !x.sesion), "sin sesión");
      // `leer`: el intento de siempre de la app al abrir; sin sesión, el servidor lo rechaza.
      const raras = [...new Set(suyos.map((x) => x.accion))].filter((a) => !["respaldoLeer", "respaldoRun", "leerReferencia", "leer"].includes(a));
      assert.deepEqual(raras, [], "nada más que lo de las hojas");
    });

    await prueba("el RUN no queda en la base del PC", async () => {
      const base = await pc.evaluate(async () => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const filas = await Promise.all([...db.objectStoreNames].map((t) => new Promise((ok) => { const g = db.transaction(t, "readonly").objectStore(t).getAll(); g.onsuccess = () => ok(g.result); })));
        db.close();
        return JSON.stringify(filas);
      });
      assert.ok(base.includes("ep-egresado") && !base.replace(/\./g, "").includes("12345678"));
    });

    await prueba("al quitarlo, el PC deja de poder leer", async () => {
      const permiso = pedidos.findLast((x) => x.accion === "respaldoLeer").permiso;
      await entrar(UNO);
      await pc.click('button[aria-label="Quitar el permiso de PC de ensayo"]');
      await pc.click('button:text-is("Sí, quitar el permiso")');
      await pc.waitForSelector("text=Este PC no tiene permiso");
      assert.equal((await post({ accion: "respaldoLeer", permiso })).error, "PERMISO_INVALIDO");
      await salir();
      assert.equal(await pc.locator("text=Este PC sigue guardando").count(), 0);
      assert.equal(await pc.locator(".estacion").count(), 0);
    });

    await prueba("sin errores de JavaScript en la página", async () => assert.deepEqual(errores, []));
    console.log(`\n${pasadas} pruebas ok: permiso del PC de respaldo.`);
  } finally {
    if (navegador) await navegador.close();
    vista.kill();
    django.kill();
  }
}

principal().catch((e) => { console.error(e); process.exit(1); });
