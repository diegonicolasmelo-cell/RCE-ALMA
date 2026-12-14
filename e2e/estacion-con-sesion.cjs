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
const ENLACE_DJANGO = `#estacion?u=${encodeURIComponent(DJANGO)}&t=${LLAVE_ESTACION}`; // el que arma «Copiar enlace para otro PC»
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
const sesionGuardada = async (p) => (await tabla(p, "meta")).find((m) => m.clave === "sesionServidor")?.valor.sesion ?? null;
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
    /** Lo que el RCE dice de las camas, solo para el PC: con algo aquí, responde esto en vez de Django (misma forma). */
    const rce = { pacientes: [], censo: [] };
    /** Lo que tiene guardado el Apps Script de mentira. */
    const enGoogle = { episodios: [], controles: [], eventos: [], apk: [] };
    const equipo = async (viewport, desfase = 0) => {
      const ctx = await navegador.newContext({ viewport });
      const pedidos = [];
      await ctx.addInitScript((ms) => {
        // El reloj de este equipo, mal puesto.
        const Real = Date;
        if (ms) {
          window.Date = class extends Real { constructor(...a) { if (a.length) super(...a); else super(Real.now() + ms); } };
          window.Date.now = () => Real.now() + ms;
        }
        window.showDirectoryPicker = async () => (await navigator.storage.getDirectory()).getDirectoryHandle("hojas-apk", { create: true });
      }, desfase);
      await ctx.route("**/servidor.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: archivo }));
      await ctx.route(/\/movil(\/exec|-google)/, (r) => {
        const req = r.request();
        const cuerpo = req.method() === "POST" ? JSON.parse(req.postData() || "{}") : Object.fromEntries(new URL(req.url()).searchParams);
        pedidos.push({ url: req.url(), metodo: req.method(), cuerpo });
        if (cuerpo.accion === "historias" && rce.censo.length && viewport.width > 1000) {
          const de = (l) => l.filter((x) => cuerpo.camas.includes(x.cama));
          return r.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" },
            body: JSON.stringify({ ok: true, historias: [], pacientes: de(rce.pacientes), censo: de(rce.censo) }) });
        }
        if (!req.url().startsWith(GOOGLE)) return r.continue();
        const ok = cuerpo.recurso === "dotacion" ? { dotacion: [{ correo: UNO.correo, nombre: "Kine Uno Ensayo", turno: "T1", rol: "KINE_CLINICO" }] }
          : cuerpo.recurso === "referencia" ? { referencias: [] }
          : { ...enGoogle, servidorEn: new Date().toISOString() };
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
      assert.ok(t.includes("Sin llave de estación") && t.includes("no borra la identidad guardada de quien se va de alta") && t.includes("Conectado al servidor de Kaptus"), t);
      assert.equal(await pc.locator('button:has-text("Crear llave de estación")').count(), 0);
      await hasta(async () => (await pc.textContent(".estacion")).includes("En línea") && pedidos.some((x) => x.cuerpo.accion === "leer" && x.cuerpo.sesion), 15000, "una lectura con sesión");
      await hasta(async () => !(await pc.textContent(".estacion")).includes("No sube desde"), 5000, "sin el aviso de la sesión anterior");
      await foto(pc, "pc-sin-llave");
    });

    await prueba("el enlace con la llave de estación la deja en este PC y la borra de la barra; la sesión sigue", async () => {
      await abrir(pc, ENLACE_DJANGO);
      await abierta(pc, UNO);
      assert.ok(!pc.url().includes(LLAVE_ESTACION), pc.url());
      assert.ok((await pc.textContent(".estacion")).includes("Con llave de estación"));
    });

    /** Cambiar la contraseña cierra las sesiones de esa persona en el servidor: es un cierre de verdad. */
    const cerrarDesdeElServidor = async (quien, nueva) => {
      assert.deepEqual(await post({ accion: "definirPin", correo: quien.correo, pinActual: quien.clave, pinNuevo: nueva }), { ok: true });
      quien.clave = nueva;
      await volver(pc);
      await pc.waitForSelector('[role=dialog][aria-label="Vuelve a entrar"] #rut', { timeout: 45000 });
      assert.equal(await pc.locator(".estacion").isVisible(), false);
    };

    await prueba("cerrada la sesión por el servidor, pide entrar encima, no deja ver la estación y, si vuelve la misma persona, conserva lo abierto", async () => {
      await pc.fill("#in-contrasena", UNIDAD);
      await cerrarDesdeElServidor(UNO, "clave-ensayo-4");
      assert.equal(await pc.inputValue("#rut"), "", "no deja escrito el correo de quien estaba");
      await foto(pc, "pc-vuelve-a-entrar");
      // Una contraseña errada no abre nada.
      await entrar(pc, { ...UNO, clave: "errada-inventada" });
      await pc.waitForSelector("[role=alert]");
      assert.equal(await pc.locator(".estacion").isVisible(), false);
      await entrar(pc, UNO);
      await abierta(pc, UNO);
      await hasta(async () => (await pc.locator(ENCIMA).count()) === 0, 5000, "se va el ingreso");
      assert.equal(await pc.inputValue("#in-contrasena"), UNIDAD);
    });

    await prueba("si entra otra persona, la estación parte de nuevo: no ve lo que dejó abierto la anterior", async () => {
      await cerrarDesdeElServidor(UNO, "clave-ensayo-5");
      await entrar(pc, DOS);
      await abierta(pc, DOS);
      assert.equal(await pc.inputValue("#in-contrasena"), "");
      await pc.fill("#in-contrasena", UNIDAD);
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
      await cel.fill("#ir-cod", "CP-E2E-1"); // 13-dic-2026: sin RUT, el ingreso pide un código o ficha
      await cel.click(`${f} button[type=submit]`);
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")', { timeout: 15000 });
      const ep = await hasta(async () => {
        await volver(cel);
        await volver(pc);
        return (await tabla(pc, "episodios")).find((e) => e.cama === "UCI-02");
      }, 60000, "el ingreso del celular llega al PC");
      episodioId = ep.id;
    });

    const carpeta = (p = pc) => p.evaluate(async () => {
      const d = await (await navigator.storage.getDirectory()).getDirectoryHandle("hojas-apk", { create: true });
      const out = [];
      // Mientras escribe, Chrome deja además un archivo temporal que aparece y desaparece, y la hoja parte vacía.
      for await (const e of d.values()) {
        const html = e.name.endsWith(".html") ? await e.getFile().then((f) => f.text(), () => "") : "";
        if (html) out.push({ nombre: e.name, html });
      }
      return out;
    }).catch((e) => {
      // La app borró un archivo mientras se recorría la carpeta: se mira de nuevo.
      if (String(e.message).includes("NotFoundError")) return [];
      throw e;
    });

    /** Las firmas de la hoja terminada que este PC tiene anotada, o null. Es solo de este PC: no se sube. */
    const selladoEnElPc = async (id) => {
      const v = (await tabla(pc, "meta")).find((m) => m.clave === `apkLocal:${id}`)?.valor;
      return v?.completa ? v.firma : null;
    };

    await prueba("el respaldo: la APK firmada en el celular queda en la carpeta del PC con el RUN, sin reguardar la ficha del paciente", async () => {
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
        // Antes de leer la identidad puede quedar un momento sin RUN; termina una sola, con él.
        return h.length === 1 && h[0].html.includes("11.111.111-1") ? h : null;
      }, 90000, "la hoja APK en la carpeta, con el RUN");
      assert.equal(hojas.length, 1);
      assert.ok(hojas[0].nombre.includes("UCI-02") && hojas[0].html.includes("11.111.111-1"), hojas[0].nombre);
      await hasta(async () => (await selladoEnElPc(episodioId)) === "apk-inventada-1", 10000, "queda anotada en el PC");
      const s = (await post({ accion: "login", correo: UNO.correo, pin: UNO.clave })).sesion;
      assert.ok((await post({ accion: "leer", sesion: s })).episodios.every((e) => !e.apkArchivada), "en cama no se reguarda su ficha: no hay identidad que borrar todavía");
      await foto(pc, "pc-con-llave");
    });

    // ---- pacientes sin identidad guardada: todos, desde el 28-nov-2026 ----
    /** Un episodio y su APK, como los sube un celular. */
    const subir = async (id, cama, extra, firma) => {
      const s = (await post({ accion: "login", correo: DOS.correo, pin: DOS.clave })).sesion;
      // Sin la huella de la cama 2: es otra persona.
      const { huellaPersona: _, ...modelo } = (await post({ accion: "leer", sesion: s })).episodios.filter((e) => e.episodioId === episodioId).at(-1);
      const en = new Date().toISOString();
      const ep = { ...modelo, id: `${id}#${Date.now()}`, episodioId: id, cama, registradoEn: en, activo: true, apkArchivada: null, rutAutor: DOS.correo, ...extra };
      const apks = firma ? [{ ...apk(firma, en), episodioId: id }] : [];
      const r = await post({ accion: "sincronizar", sesion: s, episodios: [ep], controles: [], eventos: [], apk: apks });
      assert.equal(r.ok, true, JSON.stringify(r));
    };
    const hojaDe = (cama, listo) => hasta(async () => {
      await volver(pc);
      const h = (await carpeta()).filter((x) => x.nombre.includes(cama));
      return h.length === 1 && listo(h[0]) ? h[0] : null;
    }, 90000, `la hoja de ${cama}`);
    const historias = () => pedidos.filter((x) => x.cuerpo.accion === "historias");
    /** Un RUN inventado no aparece en la base del PC ni en nada de lo que salió de él. */
    const sinRastro = async (run) => {
      const base = JSON.stringify(await Promise.all(["episodios", "apk", "meta", "cola", "identidades", "eventos"].map((n) => tabla(pc, n))));
      const cuerpo = run.slice(0, -1);
      assert.ok(!base.replace(/\./g, "").includes(cuerpo), "en la base del PC");
      assert.ok(!JSON.stringify(pedidos).replace(/\./g, "").includes(cuerpo), "en un pedido");
    };

    await prueba("paciente en cama, sin identidad guardada: la hoja sale completa con el RUN del RCE, y se pregunta una sola vez", async () => {
      rce.censo.push({ cama: 4, ocupada: true, pid: "pid-cuatro", edad: 52 });
      rce.pacientes.push({ cama: 4, nombre: "", edad: 52, rut: "12.345.678-5" });
      await subir("ep-cama-cuatro", "UCI-04", { pidRce: "pid-cuatro" }, "apk-cuatro");
      const h = await hojaDe("UCI-04", (x) => x.html.includes("12.345.678-5"));
      assert.equal(h.nombre, "APK UCI-04 12.345.678-5.html");
      await hasta(async () => (await selladoEnElPc("ep-cama-cuatro")) === "apk-cuatro", 10000, "queda confirmada");
      const n = historias().length;
      assert.deepEqual(historias().at(-1).cuerpo.camas, [4], "solo la cama con la hoja por escribir");
      for (let i = 0; i < 4; i++) { await volver(pc); await pc.waitForTimeout(400); }
      assert.equal(historias().length, n, "sin hojas por hacer no pregunta más");
      await sinRastro("123456785");
    });

    await prueba("si la cama ya es de otro, la hoja queda «FALTA RUN», se avisa, y se completa sola cuando el RCE trae al mismo paciente", async () => {
      rce.censo.push({ cama: 5, ocupada: true, pid: "pid-de-otro", edad: 52 });
      rce.pacientes.push({ cama: 5, nombre: "", edad: 52, rut: "22.222.222-2" });
      await subir("ep-cama-cinco", "UCI-05", { pidRce: "pid-cinco" }, "apk-cinco");
      const h = await hojaDe("UCI-05", () => true);
      assert.match(h.nombre, /^APK UCI-05 FALTA RUN /);
      assert.ok(h.html.includes("FALTA RUN · HOJA INCOMPLETA") && !h.html.includes("22.222.222-2"));
      await pc.waitForSelector('[aria-label="Avisos de las hojas APK"]:has-text("1 hoja APK sin RUN")');
      await pc.waitForSelector("text=En cama, sin RUN: UCI-05.");
      assert.equal(await selladoEnElPc("ep-cama-cinco"), null, "no cuenta como guardada");
      await foto(pc, "pc-hoja-sin-run");
      rce.censo.at(-1).pid = "pid-cinco";
      rce.pacientes.at(-1).rut = "9.876.543-3";
      await pc.click('button:text-is("Rehacer hojas faltantes")');
      await hojaDe("UCI-05", (x) => x.nombre === "APK UCI-05 9.876.543-3.html");
      await hasta(async () => (await selladoEnElPc("ep-cama-cinco")) === "apk-cinco", 10000, "ahora sí");
      await pc.waitForSelector('[aria-label="Avisos de las hojas APK"]', { state: "detached" });
    });

    await prueba("egresado: el RUN equivocado se rechaza; el bueno se revisa junto a la cama y las fechas y queda solo en la hoja", async () => {
      // La huella, como la calculó en su momento la estación con la clave de la unidad.
      const huella = await pc.evaluate(async (rut) => {
        const req = indexedDB.open("upc-pulse");
        const db = await new Promise((ok) => { req.onsuccess = () => ok(req.result); });
        const g = db.transaction("meta", "readonly").objectStore("meta").get("claveUnidad");
        const clave = (await new Promise((ok) => { g.onsuccess = () => ok(g.result); })).valor;
        db.close();
        const datos = new TextEncoder().encode(`kaptus-persona:${rut}`);
        const iv = new Uint8Array(await crypto.subtle.digest("SHA-256", datos)).slice(0, 12);
        const h = new Uint8Array(await crypto.subtle.digest("SHA-256", await crypto.subtle.encrypt({ name: "AES-GCM", iv }, clave, datos)));
        return [...h.slice(0, 16)].map((x) => x.toString(16).padStart(2, "0")).join("");
      }, "16452891-K");
      await subir("ep-egresado-seis", "UCI-06", { pidRce: "pid-seis", activo: false, huellaPersona: huella, ingresadoEn: "2026-12-01T15:00:00.000Z", egreso: { motivo: "ALTA", en: "2026-12-05T15:00:00.000Z" } }, "apk-seis");
      assert.match((await hojaDe("UCI-06", () => true)).nombre, /FALTA RUN/);
      const li = pc.locator('li[aria-label="Hoja sin RUN UCI-06"]');
      await li.waitFor();
      assert.match(await li.textContent(), /UCI-06 · 01-12-2026 al 05-12-2026 · firmas: \d\d\/\d\d\/\d\d KD/);
      const escribir = async (run) => { await li.locator("input").fill(run); await li.locator('button:text-is("Revisar")').click(); };
      await escribir("16.452.891-1");
      await li.locator('[role=alert]:has-text("dígito verificador")').waitFor();
      await escribir("11.222.333-9");
      await li.locator('[role=alert]:has-text("no es de este paciente")').waitFor();
      assert.equal(await selladoEnElPc("ep-egresado-seis"), null);
      await escribir("16452891k");
      assert.match(await li.locator('[role=group]').textContent(), /16\.452\.891-K es del paciente que estuvo en UCI-06 del 01-12-2026 al 05-12-2026/);
      assert.match((await hojaDe("UCI-06", () => true)).nombre, /FALTA RUN/, "sin confirmar no se guarda");
      await foto(pc, "pc-egresado-run");
      await li.locator('button:text-is("Sí, guardar en la hoja")').click();
      const h = await hojaDe("UCI-06", (x) => !x.nombre.includes("FALTA RUN"));
      assert.ok(h.nombre === "APK UCI-06 16.452.891-K.html" && h.html.includes("16.452.891-K"));
      await hasta(async () => (await selladoEnElPc("ep-egresado-seis")) === "apk-seis", 10000, "queda confirmada");
      await li.waitFor({ state: "detached" });
      await sinRastro("16452891K");
      await sinRastro("112223339");
    });

    await prueba("tras recargar se puede decir que el RUN estaba mal; y un paciente sin RUN se cierra como documento extranjero", async () => {
      await pc.reload();
      await abierta(pc, DOS);
      await pc.click('p:has-text("Última terminada a mano: UCI-06") button:text-is("El RUN estaba mal")');
      await pc.click('[role=group][aria-label="El RUN estaba mal"] button:text-is("Sí, quitarla")');
      assert.match((await hojaDe("UCI-06", (x) => x.nombre.includes("FALTA RUN"))).html, /HOJA INCOMPLETA/);
      assert.equal(await pc.locator('li[aria-label="Hoja sin RUN UCI-06"] button:has-text("documento extranjero")').count(), 0, "su episodio trae la huella de un RUT");
      await subir("ep-egresado-once", "UCI-11", { pidRce: "pid-once", activo: false, ingresadoEn: "2026-12-01T15:00:00.000Z", egreso: { motivo: "ALTA", en: "2026-12-05T15:00:00.000Z" } }, "apk-once");
      // Lo que sube un celular llega al PC en su próxima lectura (cada 30 s, o al volver a la app, que es lo que hace `hojaDe`).
      await hojaDe("UCI-11", (x) => x.nombre.includes("FALTA RUN"));
      const li = pc.locator('li[aria-label="Hoja sin RUN UCI-11"]');
      await li.locator('button:text-is("No tiene RUN (documento extranjero)")').click();
      await foto(pc, "pc-extranjero");
      await li.locator('button:text-is("Sí, cerrar sin RUN")').click();
      const h = await hojaDe("UCI-11", (x) => !x.nombre.includes("FALTA RUN"));
      assert.ok(h.nombre.includes("SIN RUN doc extranjero") && h.html.includes("Sin RUN (documento extranjero)"), h.nombre);
      await pc.waitForSelector("text=Cerradas sin RUN, por documento extranjero (1)");
      const seis = pc.locator('li[aria-label="Hoja sin RUN UCI-06"]');
      await seis.locator("input").fill("16452891k");
      await seis.locator('button:text-is("Revisar")').click();
      await seis.locator('button:text-is("Sí, guardar en la hoja")').click();
      await hojaDe("UCI-06", (x) => x.nombre === "APK UCI-06 16.452.891-K.html");
      await pc.waitForSelector('[aria-label="Avisos de las hojas APK"]', { state: "detached" });
      const s = (await post({ accion: "login", correo: UNO.correo, pin: UNO.clave })).sesion;
      assert.ok((await post({ accion: "leer", sesion: s })).episodios.every((e) => !e.apkArchivada), "ninguna hoja reguardó la ficha de un paciente");
    });

    await prueba("en reposo el panel no trabaja de más: ni barridos encadenados, ni redibujos, ni pedidos fuera de la lectura de cada 30 s", async () => {
      const antes = pedidos.length;
      const r = await pc.evaluate(async () => {
        let barridos = 0, cambios = 0;
        const pedir = navigator.locks.request;
        navigator.locks.request = function (...a) { if (a[0] === "kaptus-hojas-apk") barridos += 1; return pedir.apply(this, a); };
        const o = new MutationObserver((l) => { cambios += l.length; });
        o.observe(document.getElementById("hojas-apk"), { subtree: true, childList: true, attributes: true, characterData: true });
        await new Promise((ok) => setTimeout(ok, 35_000));
        o.disconnect();
        const enReposo = barridos;
        // El contador sirve: al volver a la app sí barre.
        document.dispatchEvent(new Event("visibilitychange"));
        await new Promise((ok) => setTimeout(ok, 1500));
        navigator.locks.request = pedir;
        return { barridos: enReposo, alVolver: barridos - enReposo, cambios };
      });
      const acciones = pedidos.slice(antes).map((x) => x.cuerpo.accion);
      if (process.env.E2E_MEDIR) console.log("      ", JSON.stringify({ ...r, acciones }));
      assert.equal(r.cambios, 0, "el panel no se redibuja");
      assert.ok(r.barridos <= 2 && r.alVolver >= 1 && r.alVolver <= 6, JSON.stringify(r));
      assert.ok(acciones.length <= 6 && !acciones.includes("historias"), acciones.join());
    });

    await prueba("respaldo y vaciado: lo respaldado se borra; la hoja que cambió entremedio se queda y se dice", async () => {
      await pc.click('button:text-is("Generar el respaldo de la carpeta")');
      await pc.waitForSelector("text=Descargaste un respaldo con");
      const s = (await post({ accion: "login", correo: DOS.correo, pin: DOS.clave })).sesion;
      assert.equal((await post({ accion: "sincronizar", sesion: s, episodios: [], controles: [], eventos: [], apk: [{ ...apk("apk-cuatro-b", new Date().toISOString()), episodioId: "ep-cama-cuatro" }] })).ok, true);
      await hasta(async () => { await volver(pc); return (await selladoEnElPc("ep-cama-cuatro")) === "apk-cuatro,apk-cuatro-b"; }, 30000, "la hoja de la cama 4 se actualiza");
      await pc.click('button:text-is("Vaciar la carpeta de esas hojas")');
      await pc.click('button:text-is("Sí, vaciar")');
      await pc.waitForSelector('[aria-label="Resultado de vaciar la carpeta"]:has-text("Cambiaron después del respaldo y se conservan: «APK UCI-04 12.345.678-5»")');
      await foto(pc, "pc-vaciado");
      assert.deepEqual((await carpeta()).map((x) => x.nombre), ["APK UCI-04 12.345.678-5.html"]);
    });

    await prueba("cada cosa sube con la sesión de quien la firma: lo de otra persona espera, se avisa y sube al cambiar de persona", async () => {
      const base = { episodioId, registradoEn: new Date().toISOString() };
      await anotar(pc, "apk", [{ ...apk("apk-de-uno", new Date().toISOString()), ...base, rutAutor: UNO.correo }]);
      await pc.reload(); // la pantalla no se entera de lo escrito por fuera de la app
      await abierta(pc, DOS);
      await pc.waitForSelector("text=Hay 1 por subir que esta sesión no puede enviar", { timeout: 45000 });
      const tokenDeDos = (await sesionGuardada(pc)).token;
      await pc.click(SALIR);
      await pc.waitForSelector(`${ENCIMA} #rut`);
      assert.equal(await pc.locator(".estacion").count(), 0, "al salir no queda nada debajo");
      assert.equal(await sesionGuardada(pc), null, "el token de quien salió no queda en el PC");
      await hasta(async () => (await post({ accion: "leer", sesion: tokenDeDos })).error === "SESION_INVALIDA", 10000, "ni sirve en el servidor");
      await pc.reload();
      await pc.waitForSelector(`${ENCIMA} #rut`);
      assert.equal(await pc.locator(".estacion").count(), 0, "recargar no devuelve la sesión");
      await entrar(pc, UNO);
      await abierta(pc, UNO);
      const s = (await post({ accion: "login", correo: DOS.correo, pin: DOS.clave })).sesion;
      await hasta(async () => (await post({ accion: "leer", sesion: s })).apk.some((a) => a.id === "apk-de-uno" && a.rutAutor === UNO.correo), 20000, "la APK de Uno sube apenas entra");
      await hasta(async () => (await tabla(pc, "cola")).length === 0, 20000, "la cola del PC queda vacía");
    });

    await prueba("dos pestañas: cerrar en una cierra la otra, y no le quita la sesión a quien entró después", async () => {
      const otra = await ctxPc.newPage();
      await abrir(otra, "#estacion");
      await abierta(otra, UNO);
      const token = (await sesionGuardada(pc)).token;
      await pc.click(SALIR);
      await otra.waitForSelector(`${ENCIMA} #rut`, { timeout: 5000 });
      assert.equal(await otra.locator(".estacion").count(), 0);
      await hasta(async () => (await post({ accion: "leer", sesion: token })).error === "SESION_INVALIDA", 10000, "la sesión se cierra en el servidor");
      await entrar(pc, DOS);
      await abierta(pc, DOS);
      const deDos = (await sesionGuardada(pc)).token;
      await volver(otra);
      await otra.waitForTimeout(1500);
      assert.equal((await sesionGuardada(pc))?.token, deDos, "la otra pestaña no la borra");
      await pc.reload();
      await abierta(pc, DOS);
      // La misma persona en las dos pestañas con sesiones distintas: al salir se van las dos.
      await entrar(otra, DOS);
      await abierta(otra, DOS);
      await pc.click(SALIR);
      await otra.waitForSelector(`${ENCIMA} #rut`, { timeout: 5000 });
      await hasta(async () => (await sesionGuardada(pc)) === null, 5000, "no queda ninguna guardada");
      await otra.close();
      await entrar(pc, UNO);
      await abierta(pc, UNO);
    });

    await prueba("«Cerrar sesión» en el celular también borra la sesión del equipo y del servidor", async () => {
      const token = (await sesionGuardada(cel)).token;
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('[aria-label*="uenta"]');
      await cel.click('button:text-is("Cerrar sesión")');
      await cel.waitForSelector("#rut");
      await hasta(async () => (await sesionGuardada(cel)) === null, 5000, "el token no queda en el celular");
      await hasta(async () => (await post({ accion: "leer", sesion: token })).error === "SESION_INVALIDA", 10000, "ni sirve en el servidor");
      await cel.reload();
      await entrar(cel, DOS);
      await cel.waitForSelector("text=¿Cuáles son tus camas hoy?", { timeout: 15000 });
    });

    await prueba("con el reloj del equipo 13 horas adelantado se entra igual, en el PC y en el celular, y al recargar sigue adentro", async () => {
      const { ctx: c1, p: adelantado } = await equipo({ width: 1280, height: 900 }, 13 * 3600_000);
      await abrir(adelantado, ENLACE_DJANGO);
      await entrar(adelantado, UNO);
      await abierta(adelantado, UNO);
      await hasta(async () => (await tabla(adelantado, "episodios")).length > 0, 20000, "recibe datos");
      await adelantado.reload();
      await abierta(adelantado, UNO);
      await c1.close();
      const { ctx: c2, p: cel2 } = await equipo({ width: 390, height: 844 }, 13 * 3600_000);
      await abrir(cel2, "");
      await entrar(cel2, UNO);
      await cel2.waitForSelector("text=¿Cuáles son tus camas hoy?", { timeout: 15000 });
      await c2.close();
    });

    await prueba("al vencer el turno: sin señal no expulsa; con señal pide entrar, y al entrar recibe lo que llegó mientras tanto", async () => {
      await ctxPc.setOffline(true);
      django.kill("SIGUSR1"); // el reloj del servidor pasa al turno siguiente
      await volver(pc);
      await pc.waitForTimeout(2500);
      assert.ok(await pc.locator(".estacion").isVisible(), "sin señal sigue abierta");
      assert.equal(await pc.locator(ENCIMA).count(), 0);
      await ctxPc.setOffline(false);
      await pc.waitForSelector('[role=dialog][aria-label="Vuelve a entrar"] #rut', { timeout: 45000 });
      assert.equal(await pc.locator(".estacion").isVisible(), false);
      await volver(cel);
      await cel.waitForSelector('[role=dialog][aria-label="Vuelve a entrar"] #rut', { timeout: 45000 });
      await entrar(cel, DOS);
      await cel.waitForSelector('[aria-label="Vuelve a entrar"]', { state: "detached", timeout: 15000 });
      await anotar(cel, "apk", [apk("apk-inventada-2", new Date().toISOString())]);
      await volver(cel);
      const s = (await post({ accion: "login", correo: UNO.correo, pin: UNO.clave })).sesion;
      await hasta(async () => { await volver(cel); return (await post({ accion: "leer", sesion: s })).apk.some((a) => a.id === "apk-inventada-2"); }, 60000, "la segunda APK llega a Django");
      assert.ok(!(await tabla(pc, "apk")).some((a) => a.id === "apk-inventada-2"), "sin sesión el PC no recibe");
      await entrar(pc, UNO);
      await abierta(pc, UNO);
      await hasta(async () => (await tabla(pc, "apk")).some((a) => a.id === "apk-inventada-2"), 10000, "el PC se pone al día apenas entra");
    });

    await prueba("la llave de estación solo va en lo de nombres, sin sesión; lo demás, con sesión y sin llave", async () => {
      const aDjango = pedidos.filter((x) => x.url.startsWith(DJANGO));
      assert.equal(aDjango.length, pedidos.length);
      const nombres = (x) => ["leerReferencia", "guardarReferencia", "purgarReferencia"].includes(x.cuerpo.accion);
      assert.ok(aDjango.some(nombres));
      assert.ok(aDjango.every((x) => !x.url.includes("?")), "nada en la URL");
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
      // El enlace de Django abierto antes del corte no pisa la llave de Google.
      await abrir(viejo, ENLACE_DJANGO);
      await viejo.waitForSelector(".estacion");
      const llaves = async () => Object.fromEntries((await tabla(viejo, "meta")).filter((m) => m.clave.startsWith("tokenEstacion")).map((m) => [m.clave, m.valor]));
      assert.deepEqual(await llaves(), { tokenEstacion: "estacion-de-google", tokenEstacionDjango: LLAVE_ESTACION });
      await viejo.fill("#in-contrasena", "a-medio-escribir");
      archivo = servidorJson("local");
      await volver(viejo);
      await viejo.waitForSelector(`${ENCIMA} #rut`, { timeout: 15000 });
      assert.equal(await viejo.locator(".estacion").isVisible(), false);
      await entrar(viejo, UNO);
      await abierta(viejo, UNO);
      assert.equal(await viejo.inputValue("#in-contrasena"), "a-medio-escribir");
      await viejo.click('button:text-is("Instalar en este equipo")');
      await viejo.waitForSelector("text=Esa no es la contraseña de la unidad");
      // Un marcador antiguo, con solo la llave de Google, no cambia la de Django.
      await abrir(viejo, "#estacion?t=estacion-de-google");
      await abierta(viejo, UNO);
      assert.deepEqual(await llaves(), { tokenEstacion: "estacion-de-google", tokenEstacionDjango: LLAVE_ESTACION });
      const cruces = suyos.filter((x) => (x.url.startsWith(GOOGLE) ? x.cuerpo.token === LLAVE_ESTACION || "sesion" in x.cuerpo || "accion" in x.cuerpo : /google/.test(x.cuerpo.token ?? "")));
      assert.deepEqual(cruces, [], "ninguna llave viaja al otro servidor");
      archivo = servidorJson("enlace");
      await volver(viejo);
      await viejo.waitForSelector("text=Conectado a Apps Script", { timeout: 15000 });
      assert.equal(await viejo.locator(`${ENCIMA}, ${SALIR}`).count(), 0, "de vuelta en «enlace» es la de siempre");
    });

    await prueba("contra el Apps Script de hoy, sin ingreso: hoja completa del paciente en cama y egresado completado a mano", async () => {
      const s = (await post({ accion: "login", correo: UNO.correo, pin: UNO.clave })).sesion;
      const { huellaPersona: _, ...modelo } = (await post({ accion: "leer", sesion: s })).episodios.filter((e) => e.episodioId === episodioId).at(-1);
      const en = new Date().toISOString();
      const ep = (id, cama, extra) => ({ ...modelo, id: `${id}#1`, episodioId: id, cama, registradoEn: en, activo: true, apkArchivada: null, ...extra });
      enGoogle.episodios = [ep("g-siete", "UCI-07", { pidRce: "pid-siete" }), ep("g-ocho", "UCI-08", { activo: false, ingresadoEn: "2026-12-01T15:00:00.000Z", egreso: { motivo: "ALTA", en: "2026-12-05T15:00:00.000Z" } })];
      enGoogle.apk = [{ ...apk("g-apk-7", en), episodioId: "g-siete" }, { ...apk("g-apk-8", en), episodioId: "g-ocho" }];
      rce.censo = [{ cama: 7, ocupada: true, pid: "pid-siete", edad: 40 }];
      rce.pacientes = [{ cama: 7, nombre: "", edad: 40, rut: "12.345.678-5" }];
      assert.equal(await viejo.locator('[aria-label="Avisos de las hojas APK"]').count(), 0, "un PC que no es el de respaldo no se llena de avisos");
      await viejo.click('button:text-is("Elegir carpeta")');
      const li = viejo.locator('li[aria-label="Hoja sin RUN UCI-08"]');
      await hasta(async () => { await volver(viejo); return (await li.count()) === 1 && (await carpeta(viejo)).some((x) => x.nombre === "APK UCI-07 12.345.678-5.html"); }, 60000, "las dos hojas");
      const pedido = suyos.filter((x) => x.cuerpo.accion === "historias");
      assert.ok(pedido.some((x) => x.cuerpo.camas.includes(7)) && pedido.every((x) => x.url.startsWith(GOOGLE) && x.cuerpo.token === "llave-de-google" && !x.cuerpo.camas.includes(8)), JSON.stringify(pedido));
      await li.locator("input").fill("9876543-3");
      await li.locator('button:text-is("Revisar")').click();
      await li.locator('button:text-is("Sí, guardar en la hoja")').click();
      await hasta(async () => (await carpeta(viejo)).map((x) => x.nombre).filter((n) => /UCI-0[78]/.test(n)).sort().join() === "APK UCI-07 12.345.678-5.html,APK UCI-08 9.876.543-3.html", 15000, "la del egresado, completa y sola");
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
