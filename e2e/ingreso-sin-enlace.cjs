/**
 * Ingreso sin enlace (MOVIL_SIN_LLAVE): el celular entra a Django solo con correo y contraseña. Datos inventados.
 *
 *   npm run e2e:django        (corre kine-django.cjs y después esta)
 *
 * Arma la app como kine-django.cjs, levanta `movil_ensayo` con MOVIL_SIN_LLAVE=1 y MOVIL_EXIGIR_SESION apagado, y
 * recorre: servidor.json en «enlace» (conectar celular) → Django (login) → primera vez con el PIN temporal → sesión
 * cerrada por el servidor con un control a medio escribir → vuelta a «enlace» → un teléfono ya enlazado con otra llave.
 */
const { spawn, spawnSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const RAIZ = path.join(__dirname, "..");
const PUERTO_APP = Number(process.env.E2E_PORT ?? 4176) + 1;
const PUERTO_DJANGO = Number(process.env.E2E_DJANGO_PORT ?? 8793);
const APP = `http://127.0.0.1:${PUERTO_APP}/`;
const DJANGO = `http://127.0.0.1:${PUERTO_DJANGO}/movil/exec`;
const GOOGLE = "http://127.0.0.1:9/movil-google"; // hace de Apps Script: nada debe llegar aquí sin llave
const UNO = { correo: "kine.uno@ensayo.test", clave: "clave-ensayo-1" };
const DOS = { correo: "kine.dos@ensayo.test", clave: "clave-ensayo-2" };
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

async function principal() {
  // Otro `vite preview` en el puerto serviría OTRA app y la prueba pasaría sin probar esta.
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
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});

    let archivo = servidorJson("enlace");
    const telefono = async () => {
      const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 } });
      const pedidos = [];
      await ctx.route("**/servidor.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: archivo }));
      const censo = []; // lo que el RCE dice de las camas: con algo aquí, la app lo refleja sola (G1)
      await ctx.route(/\/movil(\/exec|-google)/, (r) => {
        const req = r.request();
        const cuerpo = req.method() === "POST" ? JSON.parse(req.postData() || "{}") : Object.fromEntries(new URL(req.url()).searchParams);
        pedidos.push({ url: req.url(), metodo: req.method(), cuerpo });
        if (cuerpo.accion === "historias" && cuerpo.sesion && censo.length)
          return r.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify({ ok: true, historias: [], pacientes: [], censo }) });
        return r.continue();
      });
      const p = await ctx.newPage();
      p.on("pageerror", (e) => errores.push("pageerror: " + e.message));
      return { p, pedidos, censo };
    };
    /** Como volver a la app: relee servidor.json. */
    const volverALaApp = (p) => p.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    const texto = (p) => p.textContent("body");

    console.log("Celular sin enlace");
    const { p: cel, pedidos, censo } = await telefono();

    await prueba("servidor.json en «enlace»: pide conectar el celular, sin hablar con ningún servidor", async () => {
      await cel.goto(APP);
      await cel.waitForSelector("text=Falta conectar este celular a la unidad");
      assert.deepEqual(pedidos, []);
    });

    await prueba("servidor.json pasa a Django: la misma app muestra el ingreso, no la demostración", async () => {
      archivo = servidorJson("local");
      await volverALaApp(cel);
      await cel.waitForSelector("#rut", { timeout: 15000 });
      const t = await texto(cel);
      assert.ok(t.includes("Es mi primera vez") && !t.includes("Modo demostración"), t.slice(0, 400));
    });

    await prueba("correo que no existe, sin contraseña y con contraseña errada: la misma respuesta en pantalla", async () => {
      const vistos = [];
      for (const correo of ["nadie@ensayo.test", DOS.correo, UNO.correo]) {
        await cel.fill("#rut", correo);
        await cel.fill("#pin", "errada-inventada");
        const antes = pedidos.filter((x) => x.cuerpo.accion === "login").length;
        await cel.click("button[type=submit]");
        await hasta(() => pedidos.filter((x) => x.cuerpo.accion === "login").length > antes, 10000, "el login");
        await cel.waitForSelector("button[type=submit]:not([disabled])");
        vistos.push(await cel.textContent("[role=alert]"));
      }
      assert.ok(vistos[0].startsWith("Correo o contraseña incorrectos"), vistos[0]);
      assert.equal(new Set(vistos).size, 1);
    });

    await prueba("«Es mi primera vez»: PIN temporal, contraseña de 8 y entra", async () => {
      await cel.fill("#rut", DOS.correo);
      await cel.click('button:text-is("Es mi primera vez")');
      assert.equal(await cel.inputValue("#pv-correo"), DOS.correo);
      const llenar = async (pin, a, b) => {
        await cel.fill("#pv-temporal", pin);
        await cel.fill("#pv-nueva", a);
        await cel.fill("#pv-repetida", b);
        await cel.click('button:text-is("Guardar contraseña e ingresar")');
      };
      await llenar(temporal, "corta", "corta");
      await cel.waitForSelector("text=La contraseña debe tener al menos 8 caracteres.");
      await llenar(temporal, DOS.clave, "otra-distinta");
      await cel.waitForSelector("text=Las dos contraseñas no coinciden.");
      await llenar(temporal === "00000000" ? "11111111" : "00000000", DOS.clave, DOS.clave);
      await cel.waitForSelector("text=El correo o el PIN temporal no son correctos");
      await llenar(temporal, DOS.clave, DOS.clave);
      await cel.waitForSelector("text=¿Cuáles son tus camas hoy?", { timeout: 15000 });
    });

    await prueba("ninguna petición llevó llave, y la dotación se pidió recién con la sesión", async () => {
      assert.ok(pedidos.every((x) => x.url.startsWith(DJANGO) && !("token" in x.cuerpo)), JSON.stringify(pedidos.map((x) => Object.keys(x.cuerpo))));
      const dot = pedidos.filter((x) => x.cuerpo.accion === "dotacion");
      assert.ok(dot.length >= 1 && dot.every((x) => /^[0-9a-f]{64}$/.test(x.cuerpo.sesion)));
      assert.ok(pedidos.every((x) => x.metodo === "POST"), "ninguna lectura deja la sesión en la URL");
    });

    await prueba("sin sesión, el servidor no entrega nada aunque la app no mande llave", async () => {
      for (const c of ["", "?recurso=dotacion"]) assert.deepEqual(await fetch(DJANGO + c).then((r) => r.json()), { ok: false, error: "SESION_INVALIDA" });
      assert.deepEqual(await post({ accion: "historias", camas: [1] }), { ok: false, error: "SESION_INVALIDA" });
    });

    const pendientes = () => cel.evaluate(async () => {
      const req = indexedDB.open("upc-pulse");
      const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
      const g = db.transaction("cola", "readonly").objectStore("cola").count();
      const n = await new Promise((ok) => { g.onsuccess = () => ok(g.result); });
      db.close();
      return n;
    });

    await prueba("si el servidor cierra la sesión, pide entrar encima y no se pierde lo que se estaba escribiendo", async () => {
      await cel.click('.chip:text-is("Adelante 01–06")');
      await cel.click("#btn-ver-camas");
      await cel.click('button[aria-label="Ingresar Cama 2"]');
      const f = 'form[aria-label="Ingreso Cama 2"]';
      await cel.waitForSelector(f);
      await cel.locator('[aria-label="Sexo"] button:text-is("Mujer")').click();
      await cel.fill("#ir-talla", "160");
      await cel.fill("#ir-edad", "52");
      // Cambiar la contraseña cierra las sesiones de esa persona en el servidor: es un cierre de verdad, no simulado.
      const nueva = "clave-ensayo-3";
      assert.deepEqual(await post({ accion: "definirPin", correo: DOS.correo, pinActual: DOS.clave, pinNuevo: nueva }), { ok: true });
      DOS.clave = nueva;
      await volverALaApp(cel);
      await cel.waitForSelector('[role=dialog][aria-label="Vuelve a entrar"] #rut', { timeout: 45000 });
      assert.equal(await cel.inputValue("#rut"), DOS.correo);
      await cel.fill("#pin", DOS.clave);
      await cel.click('[aria-label="Vuelve a entrar"] button[type=submit]');
      await cel.waitForSelector('[aria-label="Vuelve a entrar"]', { state: "detached", timeout: 15000 });
      assert.equal(await cel.inputValue("#ir-talla"), "160");
      assert.equal(await cel.inputValue("#ir-edad"), "52");
      await cel.locator('[aria-label="Vía aérea"] button:text-is("Natural")').click();
      await cel.selectOption("#ir-cat", "Enfermedades respiratorias");
      await cel.click(`${f} button[type=submit]`);
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")', { timeout: 15000 });
      const s = (await post({ accion: "login", correo: UNO.correo, pin: UNO.clave })).sesion;
      await hasta(async () => (await fetch(`${DJANGO}?sesion=${s}`).then((r) => r.json())).episodios?.length > 0, 60000, "el ingreso llega a Django");
    });

    const deDjango = async () => {
      const sesion = (await post({ accion: "login", correo: UNO.correo, pin: UNO.clave })).sesion;
      return post({ accion: "leer", sesion });
    };
    const encolar = (filas) => cel.evaluate(async (fs) => {
      const req = indexedDB.open("upc-pulse");
      const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
      const tx = db.transaction("cola", "readwrite");
      for (const f of fs) tx.objectStore("cola").add({ tipo: "control", registroId: f.id, payload: f, intentos: 0, creadoEn: Date.now(), proximoIntento: 0, ultimoError: null, estado: "pendiente" });
      await new Promise((ok) => { tx.oncomplete = ok; });
      db.close();
    }, filas);

    await prueba("una cama ocupada en el RCE se refleja sola y sube junto con el registro propio; lo de otra persona espera y se avisa", async () => {
      await hasta(async () => (await pendientes()) === 0, 60000, "la cola se vacía antes de empezar");
      censo.push({ cama: 5, ocupada: true, pid: "pid-inventado", ingreso: "2026-12-11T10:00", va: "TOT", calibre: "7.5", cm: "22", vaDesde: "2026-12-11T10:00", sexo: "F", talla: 160, edad: 50, filtros: { hme: "2026-12-11", tc: "", hepa: "2026-12-11" } });
      const base = { episodioId: "rce-pid-inventado", registradoEn: new Date().toISOString() };
      await encolar([{ ...base, id: "control-de-uno", rutAutor: UNO.correo }, { ...base, id: "control-de-dos", rutAutor: DOS.correo }]);
      await cel.click('button:has-text("‹ Pacientes")');
      await volverALaApp(cel);
      const d = await hasta(async () => {
        await volverALaApp(cel);
        const x = await deDjango();
        return x.controles.some((c) => c.id === "control-de-dos") && x.episodios.some((e) => e.episodioId === "rce-pid-inventado") ? x : null;
      }, 60000, "el episodio reflejado y el control propio llegan a Django");
      const ep = d.episodios.find((e) => e.episodioId === "rce-pid-inventado");
      assert.equal(ep.rutTitular, "");
      assert.equal(ep.rutAutor, DOS.correo);
      assert.ok(!d.controles.some((c) => c.id === "control-de-uno"));
      await cel.waitForSelector("text=Hay 1 registro de otra persona por subir", { timeout: 15000 });
    });

    await prueba("durante un código PCR, un cambio de servidor.json no reemplaza la pantalla", async () => {
      await cel.click('nav[aria-label="Navegación"] button[aria-label="Registrar"]');
      await cel.click('.tile:has-text("Código PCR")');
      await cel.waitForSelector('.cod-cab:has-text("CÓDIGO PCR EN CURSO")');
      archivo = servidorJson("enlace");
      await volverALaApp(cel);
      await hasta(() => cel.evaluate(() => JSON.parse(localStorage.getItem("kaptus:servidor")).tipo === "enlace"), 10000, "la app leyó el archivo");
      await cel.waitForTimeout(500);
      assert.ok(await cel.locator('.cod-cab:has-text("CÓDIGO PCR EN CURSO")').isVisible());
      archivo = servidorJson("local");
      await volverALaApp(cel);
      await hasta(() => cel.evaluate(() => JSON.parse(localStorage.getItem("kaptus:servidor")).tipo === "direccion"), 10000, "la app leyó el archivo");
      // El código terminó: se borra de la base del equipo y se vuelve a abrir la app.
      await cel.evaluate(async () => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const tx = db.transaction("meta", "readwrite");
        tx.objectStore("meta").delete("codigoPcr");
        await new Promise((ok) => { tx.oncomplete = ok; });
        db.close();
      });
      await cel.reload();
      await cel.waitForSelector("#rut", { timeout: 15000 });
    });

    await prueba("servidor.json vuelve a «enlace»: pide conectar, sin demostración ni peticiones sin llave a otro lado", async () => {
      archivo = servidorJson("enlace");
      await volverALaApp(cel);
      await cel.waitForSelector("text=Falta conectar este celular a la unidad", { timeout: 15000 });
      await cel.reload();
      await cel.waitForSelector("text=Falta conectar este celular a la unidad", { timeout: 15000 });
      assert.ok(pedidos.every((x) => x.url.startsWith(DJANGO)));
      assert.equal(typeof (await pendientes()), "number"); // la base del equipo sigue ahí (no la de demostración)
    });

    console.log("Celular ya enlazado (con una llave que Django no conoce)");
    const { p: viejo, pedidos: suyos } = await telefono();
    await prueba("con servidor.json en «enlace» usa su enlace y su llave; al pasar a Django entra igual", async () => {
      await viejo.goto(`${APP}#config?u=${encodeURIComponent(GOOGLE)}&a=llave-de-google-inventada`);
      await viejo.waitForSelector("#rut");
      assert.ok(suyos.length > 0 && suyos.every((x) => x.url.startsWith(GOOGLE) && x.cuerpo.token === "llave-de-google-inventada"));
      assert.ok(!(await texto(viejo)).includes("Es mi primera vez"));
      archivo = servidorJson("local");
      await volverALaApp(viejo);
      await viejo.waitForSelector('button:text-is("Es mi primera vez")', { timeout: 15000 });
      await viejo.fill("#rut", UNO.correo);
      await viejo.fill("#pin", UNO.clave);
      await viejo.click("button[type=submit]");
      await viejo.waitForSelector("text=¿Cuáles son tus camas hoy?", { timeout: 15000 });
      assert.ok(suyos.filter((x) => x.url.startsWith(GOOGLE)).every((x) => x.cuerpo.token));
      assert.ok(suyos.filter((x) => x.url.startsWith(DJANGO)).every((x) => !("token" in x.cuerpo)), "la llave de Google no viaja a Django");
    });

    await prueba("sin errores de JavaScript en la página", async () => assert.deepEqual(errores, []));
    if (process.env.E2E_FOTOS) {
      const { p } = await telefono();
      await p.goto(APP);
      await p.waitForSelector("#rut");
      await p.screenshot({ path: path.join(process.env.E2E_FOTOS, "ingreso.png") });
      await p.click('button:text-is("Es mi primera vez")');
      await p.screenshot({ path: path.join(process.env.E2E_FOTOS, "primera-vez.png"), fullPage: true });
    }
    console.log(`\n${pasadas} pruebas ok: ingreso sin enlace.`);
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
