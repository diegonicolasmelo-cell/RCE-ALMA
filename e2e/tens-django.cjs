/**
 * Las pantallas de TENS dentro de la app Kaptus (`src/tens/VistaTens.tsx`) contra Django, con datos inventados.
 *
 *   node e2e/tens-django.cjs        (también corre en `npm run e2e:django`)
 *
 * Arma la app en `dist-e2e-tens-django/` y levanta `servidor/manage.py movil_ensayo` con MOVIL_ENSAYO_TENS=1: dos TENS, dos
 * camas ocupadas y el censo desde CAMAS_ESTADO. Requiere Playwright por NODE_PATH y `servidor/.venv`.
 * E2E_CAPTURAS=<carpeta> guarda las pantallas.
 */
const { spawn, spawnSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const RAIZ = path.join(__dirname, "..");
const PUERTO_APP = Number(process.env.E2E_PORT ?? 4181);
const PUERTO_DJANGO = Number(process.env.E2E_DJANGO_PORT ?? 8797);
const APP = `http://127.0.0.1:${PUERTO_APP}/`;
const DJANGO = `http://127.0.0.1:${PUERTO_DJANGO}/movil/exec`;
const LLAVE = "ensayo-movil";
const [UNO, DOS] = ["tens.uno@ensayo.test", "tens.dos@ensayo.test"];
const SALIDA = process.env.E2E_SALIDA || "dist-e2e-tens-django";

let pasadas = 0;
let contexto = async () => "";   // qué se veía al fallar
const prueba = async (nombre, fn) => {
  try {
    await fn();
    pasadas += 1;
    console.log(`  ok   ${nombre}`);
  } catch (e) {
    console.log(`  FALLA ${nombre}\n       ${String(e.message).split("\n").slice(0, 25).join("\n       ")}\n${await contexto().catch(() => "")}`);
    throw e;
  }
};
const pausa = (ms) => new Promise((r) => setTimeout(r, ms));
async function hasta(fn, ms, que) {
  const fin = Date.now() + ms;
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() > fin) throw new Error(`no pasó a tiempo: ${que}`);
    await pausa(250);
  }
}
const responde = (url) => hasta(() => fetch(url).then((r) => r.status < 500, () => false), 30000, url);

/** Como el Chrome de un teléfono al día (visto en el 159): los scroll devuelven una promesa, y un efecto de React que la
 * devuelva bota la pantalla al salir. El Chromium de Playwright todavía no lo hace. Sin huella: su oferta tapa las camas. */
const comoChromeNuevo = (ctx) => ctx.addInitScript(() => {
  delete window.PublicKeyCredential;
  for (const [dueno, metodos] of [[window, ["scroll", "scrollTo", "scrollBy"]], [Element.prototype, ["scroll", "scrollTo", "scrollBy", "scrollIntoView"]]]) {
    for (const m of metodos) {
      const original = dueno[m];
      dueno[m] = function (...x) { original.apply(this, x); return Promise.resolve(); };
    }
  }
});

module.exports = async function principal() {
  if (await fetch(APP).then(() => true, () => false)) throw new Error(`El puerto ${PUERTO_APP} ya está ocupado: usa otro con E2E_PORT.`);
  const armado = spawnSync("npx", ["vite", "build", "--outDir", SALIDA, "--emptyOutDir", "--logLevel", "warn"], {
    cwd: RAIZ, stdio: "inherit", env: { ...process.env, VITE_SERVIDOR_LOCAL: "1", VITE_EXIGIR_CONFIG: "1", VITE_BASE: "/" }
  });
  if (armado.status !== 0) throw new Error("vite build falló");
  const django = spawn(path.join(RAIZ, "servidor", ".venv", "bin", "python"), ["manage.py", "movil_ensayo"], {
    cwd: path.join(RAIZ, "servidor"), stdio: ["ignore", "inherit", "inherit"],
    env: { ...process.env, DEBUG: "1", MOVIL_EXIGIR_SESION: "1", MOVIL_ENSAYO_TENS: "1", PUERTO: String(PUERTO_DJANGO), HOST: "127.0.0.1", TZ: "America/Santiago" }
  });
  const vista = spawn("npx", ["vite", "preview", "--outDir", SALIDA, "--host", "127.0.0.1", "--port", String(PUERTO_APP), "--strictPort"], { cwd: RAIZ, stdio: "ignore" });
  let navegador;
  try {
    await Promise.all([responde(APP), responde(DJANGO)]);
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
    const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 }, timezoneId: "America/Santiago", permissions: ["clipboard-read", "clipboard-write"] });
    await comoChromeNuevo(ctx);
    const cel = await ctx.newPage();
    cel.setDefaultTimeout(15000);
    const errores = [];
    cel.on("pageerror", (e) => errores.push(e.message));
    await ctx.route("**/servidor.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ formato: "kaptus-servidor/1", usar: "local", direcciones: { local: DJANGO } }) }));
    /** Cada llamada a /movil/exec con lo que respondió el servidor. */
    const pedidos = [];
    let sinRed = false;
    /** La cama 1 sale del censo en lo que responde el servidor. */
    let deAlta = false;
    await ctx.route(/\/movil\/exec/, async (r) => {
      const req = r.request();
      const cuerpo = req.method() === "POST" ? JSON.parse(req.postData() || "{}") : Object.fromEntries(new URL(req.url()).searchParams);
      if (sinRed) return r.abort("internetdisconnected");
      const resp = await r.fetch();
      const datos = await resp.json().catch(() => null);
      pedidos.push({ cuerpo, accion: cuerpo.accion ?? cuerpo.recurso ?? "leer", datos });
      if (deAlta && Array.isArray(datos?.pacientes)) return r.fulfill({ response: resp, json: { ...datos, pacientes: datos.pacientes.map((p) => (p.cama === 1 ? { ...p, ocupando: false } : p)) } });
      return r.fulfill({ response: resp });
    });
    contexto = async () => `Pantalla: ${(await cel.locator("body").innerText()).slice(0, 600)}\nPedidos: ${JSON.stringify(pedidos.slice(-6).map((p) => [p.accion, p.datos?.ok, p.datos?.error, Object.keys(p.datos ?? {})]))}\nErrores: ${errores.join(" | ")}`;
    const tens = () => pedidos.filter((p) => p.accion === "tensSincronizar");
    const subidos = () => tens().flatMap((p) => p.cuerpo.registros);
    const aceptado = (que) => hasta(() => tens().find((p) => p.datos?.ok && p.cuerpo.registros.some((r) => que(r) && p.datos.aceptados.includes(r.id))), 20000, "el servidor acepta el control");
    const foto = async (nombre) => { if (process.env.E2E_CAPTURAS) await cel.screenshot({ path: path.join(process.env.E2E_CAPTURAS, `${nombre}.png`) }); };
    const texto = () => cel.locator(".app-cel").innerText();
    const tarjeta = (quien) => `article.tarjeta-cama:has-text("${quien}")`;
    const abrirControl = async (quien) => { await cel.click(`${tarjeta(quien)} button:has-text("Control"):not(.linkbtn)`); await cel.waitForSelector(".ctl-cabeza"); };
    const cerrarSesion = async () => { await cel.click('button[aria-label="Mi cuenta"]'); await cel.click(".pc-salir"); };
    const cerrarConsulta = () => cel.click('.consulta-cama button[aria-label="Volver"]');
    /** Los primeros 0,4 s de cada paciente no cuentan (doble toque): se espera como una persona. */
    const pulsarPie = async (sel) => { await pausa(450); await cel.click(sel); };
    const entrar = async (correo, renovar = false) => {
      const donde = renovar ? cel.locator(".acceso-encima") : cel.locator("body");
      await donde.locator("#rut").fill(correo);
      await donde.locator("#pin").fill("1234");
      await donde.locator("button[type=submit]").click();
    };

    console.log("TENS dentro de la app, contra Django");
    await cel.goto(`${APP}#config?u=${encodeURIComponent(DJANGO)}&a=${encodeURIComponent(LLAVE)}`);
    await cel.waitForSelector("#rut");

    await prueba("R4: entra en un teléfono nuevo con su cuenta y ve cada cama con el nombre de su paciente", async () => {
      await entrar(UNO);
      await cel.waitForSelector("text=Paciente Inventado Uno");
      const filas = await cel.locator("article.tarjeta-cama").allInnerTexts();
      assert.equal(filas.length, 2);
      assert.match(filas[0], /Cama 1\s+Paciente Inventado Uno/);
      assert.match(filas[1], /Cama 2\s+Paciente Inventada Dos/);
      const lista = pedidos.filter((p) => p.accion === "dotacion").at(-1).datos;
      assert.deepEqual(lista.dotacion.map((u) => u.correo), [UNO], "el teléfono solo recibe su propia fila");
      await foto("1-camas");
    });

    await prueba("«Mis pacientes»: los elige, quedan primero al recargar y no se comparten con otra persona", async () => {
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.estilo), "nuevo", "el mismo estilo que el resto de Kaptus");
      await cel.click('button:has-text("Elegir mis pacientes")');
      await cel.click('.chip[aria-label*="Paciente Inventada Dos"]');
      await cel.waitForSelector('.chip[aria-pressed=true][aria-label*="Paciente Inventada Dos"]');
      await foto("1b-elegir");
      await cel.click("#btn-ver-camas");
      await cel.waitForSelector("article.tarjeta-cama");
      await cel.reload();
      await cel.waitForSelector('section[aria-label="Mis pacientes"] article:has-text("Paciente Inventada Dos")');
      assert.equal(await cel.locator('section[aria-label="Mis pacientes"] article').count(), 1);
      assert.match(await cel.locator("article.tarjeta-cama").first().innerText(), /Paciente Inventada Dos/, "lo suyo va primero");
      assert.equal(await cel.locator('section[aria-label="Otras camas"] article:has-text("Paciente Inventado Uno")').count(), 1);
      await foto("1c-mis-pacientes");
    });

    await prueba("R2: no hay pantallas de kinesiología ni pide nada de kinesiología", async () => {
      assert.equal(await cel.locator('.barra-inf, .btn-egresar, .ph-tabs').count(), 0);
      assert.doesNotMatch(await cel.locator("body").innerText(), /Monitoriza|Ventil|Evaluaciones|Entrega|PVE|APK|mis camas/i);
      const desde = pedidos.findIndex((p) => p.accion === "login");
      assert.deepEqual([...new Set(pedidos.slice(desde).map((p) => p.accion))].sort(), ["dotacion", "historias", "login", "tensSincronizar"]);
      assert.ok(pedidos.every((p) => p.datos?.error !== "SOLO_TENS"), "el servidor no tuvo que rechazar nada por el rol");
    });

    await prueba("R6: la diuresis del turno está a la vista y «Diuresis 350 mL» se guarda y sube con su paciente", async () => {
      await abrirControl("Paciente Inventado Uno");
      const turno = cel.locator('.fila:has(#total-turno)');
      assert.match(await turno.innerText(), /Diuresis\s*0/);
      assert.ok((await texto()).includes("Paciente Inventado Uno"));
      await foto("2-paciente");
      await cel.fill("#ctl-diuresis", "350");
      await pulsarPie('.cel-pie button:text-is("Guardar")');
      const p = await aceptado((r) => r.ml === 350);
      const r = p.cuerpo.registros.find((x) => x.ml === 350);
      assert.deepEqual([r.pid, r.cama, r.clase], ["pid-inventado-0001", 1, "DIURESIS"]);
      assert.ok(!("correo" in p.cuerpo) && /^[0-9a-f]{64}$/.test(p.cuerpo.sesion), "firma la sesión, no el cuerpo");
      await cel.waitForSelector(tarjeta("Paciente Inventado Uno"));   // «Guardar» vuelve a las tarjetas, como en Kaptus
      await cel.waitForSelector("text=Guardado Cama 1");
      await abrirControl("Paciente Inventado Uno");
      assert.match(await cel.locator('.fila:has(#ctl-diuresis) .previo').innerText(), /Último: 350/);
      await hasta(async () => /Diuresis\s*350/.test(await turno.innerText()), 5000, "el total del turno");
    });

    await prueba("R6: «Otra pérdida» sin nombre no se guarda; con nombre y mL, sí", async () => {
      await cel.fill("#ctl-otra-ml", "80");
      await pulsarPie('.cel-pie button:text-is("Guardar")');
      await cel.waitForSelector("text=Escribe qué pérdida es");
      await foto("3-otra-sin-nombre");
      await pausa(500);
      assert.ok(!subidos().some((r) => r.clase === "OTRA"));
      await cel.fill("#ctl-otra", "Vómito");
      await pulsarPie('.cel-pie button:text-is("Guardar")');
      const dialogo = cel.locator('.panel-flotante button:has-text("Sí")');
      if (await dialogo.isVisible().catch(() => false)) await dialogo.click();
      await aceptado((r) => r.clase === "OTRA" && r.detalle === "Vómito" && r.ml === 80);
    });

    await prueba("R9: el resumen va en orden y lo que copia no lleva el nombre", async () => {
      await cel.waitForSelector("article.tarjeta-cama");
      await cel.click(`${tarjeta("Paciente Inventado Uno")} button:has-text("Resumen")`);
      const t = await cel.locator('section:has-text("Turno actual")').first().innerText();
      const orden = ["Temperatura", "Diuresis", "Vómito", "Pertenencias"].map((x) => t.toLowerCase().indexOf(x.toLowerCase()));
      assert.ok(orden.every((x, i) => x >= 0 && (i === 0 || x > orden[i - 1])), `orden: ${orden}`);
      assert.ok((await texto()).includes("Paciente Inventado Uno"));
      await foto("4-resumen");
      await cel.click('button:has-text("Copiar")');
      const copiado = await cel.evaluate(() => navigator.clipboard.readText());
      assert.match(copiado, /350 mL/);
      assert.doesNotMatch(copiado, /Inventado/);
      await cerrarConsulta();
      await abrirControl("Paciente Inventado Uno");
    });

    await prueba("control completo: una hora para todo, «Guardar y siguiente/anterior» y nada queda en el paciente equivocado", async () => {
      // Mis pacientes primero: el orden es cama 2 (mía) y después cama 1.
      await cel.fill("#ctl-temp", "36,4");
      await pulsarPie('.cel-pie button:has-text("Guardar y anterior · 2")');
      await cel.waitForSelector('h1:has-text("Cama 2")');
      await cel.waitForSelector("text=Guardado Cama 1");
      assert.equal(await cel.locator("#ctl-temp").inputValue(), "", "el control de la otra cama parte vacío");
      const p1 = await aceptado((r) => r.tempC === 36.4);
      assert.equal(p1.cuerpo.registros.find((r) => r.tempC === 36.4).pid, "pid-inventado-0001");

      // Una hora que aún no llega no se guarda como de ayer. De noche puede ser de este mismo turno: no se prueba.
      const luego = new Date(Date.now() + 20 * 60_000);
      if (luego.getHours() >= 9 && luego.getHours() < 20) {
        await cel.fill("#ctl-hora", luego.toTimeString().slice(0, 5));
        await cel.fill("#ctl-temp", "36,6");
        await pausa(450);
        await cel.click("[data-guardar]");
        await cel.waitForSelector('.notice.crit:has-text("no el día")');
        await foto("9a-hora");
        assert.equal(await cel.locator("#ctl-temp").inputValue(), "36,6", "lo escrito sigue ahí para corregir la hora");
      }

      const hace = new Date(Date.now() - 60_000).toTimeString().slice(0, 5);
      await cel.fill("#ctl-hora", hace);
      await cel.fill("#ctl-temp", "38,1");
      await cel.fill("#ctl-diuresis", "210");
      await cel.fill("#ctl-obs", "Observación inventada");
      await cel.click('.banda button:has-text("Hoja de registro")');
      await cel.click('[role=tab]:has-text("Pertenencias")');
      await cerrarConsulta();
      assert.equal(await cel.locator("#ctl-diuresis").inputValue(), "210", "ir a otra pantalla no borra lo escrito");
      await foto("9-control");
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector(`${tarjeta("Paciente Inventada Dos")} :text("Control sin guardar")`);
      await cerrarSesion();
      await cel.waitForSelector("text=Se pierde el control sin guardar");
      await cel.click('.panel-flotante button:text-is("Volver")');
      await abrirControl("Paciente Inventada Dos");
      await pulsarPie('.cel-pie button:has-text("Guardar y siguiente · 1")');
      const dialogo = cel.locator('.panel-flotante button:has-text("Sí, guardar")');
      await dialogo.click({ timeout: 1500 }).catch(() => undefined);
      await cel.waitForSelector('h1:has-text("Cama 1")');
      const p2 = await aceptado((r) => r.ml === 210);
      const dos = p2.cuerpo.registros.filter((r) => r.ml === 210 || r.tempC === 38.1);
      assert.deepEqual(dos.map((r) => r.pid), ["pid-inventado-0002", "pid-inventado-0002"]);
      assert.equal(new Set(dos.map((r) => r.horaControl)).size, 1, "la misma hora para todo el control");
      assert.equal(new Date(dos[0].horaControl).toTimeString().slice(0, 5), hace);

      await pulsarPie('.cel-pie button:has-text("Anterior · 2")');
      await cel.waitForSelector('h1:has-text("Cama 2")');
      await cel.click('.banda button:has-text("Hoja de registro")');
      const columnas = await cel.locator(".sab thead tr:nth-child(2) th").allInnerTexts();
      assert.deepEqual(columnas.map((x) => x.trim().slice(0, 5)), [hace]);
      const filas = (await cel.locator(".sab tbody tr:not(.sv-grupo)").allInnerTexts()).join("\n");
      assert.match(filas, /Temperatura[^]*38,1[^]*Diuresis[^]*210[^]*Observación inventada[^]*Firma[^]*tú/);
      await foto("10-hoja");
      await cel.click('[role=tab]:has-text("Resumen")');
      await cel.waitForSelector(".sab :text('Total 210')");
      await cel.click('[role=tab]:has-text("Hoja de registro")');
      await cel.click(".t-hora-col");
      assert.equal(await cel.locator('.panel-flotante button:text-is("Corregir")').count(), 2);
      await foto("10b-detalle");
      await cel.click('.panel-flotante article:has-text("38,1") button:text-is("Corregir")');
      await cel.fill("#cor-valor", "38,2");
      await foto("10c-corregir");
      await cel.click('button:text-is("Guardar corrección")');
      await cel.click('.panel-flotante button:has-text("Sí, guardar")', { timeout: 1500 }).catch(() => undefined);
      const p3 = await aceptado((r) => r.tempC === 38.2);
      const nueva = p3.cuerpo.registros.find((r) => r.tempC === 38.2);
      assert.equal(nueva.corrige, dos.find((r) => r.tempC === 38.1).id);
      assert.equal(new Date(nueva.horaControl).toTimeString().slice(0, 5), hace);
      await hasta(async () => /38,2/.test(await cel.locator(".sab").innerText()) && !/38,1/.test(await cel.locator(".sab").innerText()), 5000, "la hoja muestra la corrección");
      await cel.click(".t-hora-col");
      await cel.click('.panel-flotante article:has-text("210") button:text-is("Anular")');
      await cel.fill("#motivo", "prueba");
      await cel.click('.panel-flotante button.danger');
      await aceptado((r) => r.anulado === true && r.motivo === "prueba");
      await hasta(async () => !/210/.test(await cel.locator(".sab").innerText()), 5000, "lo anulado sale de la hoja");
      await cerrarConsulta();
      await cel.goBack();
      await cel.waitForSelector('section[aria-label="Mis pacientes"]');
    });

    await prueba("pertenencias: dice quién modificó la lista, cuándo y qué cambió", async () => {
      await cel.click(`${tarjeta("Paciente Inventado Uno")} button:has-text("Pertenencias")`);
      await cel.fill("#bloc", "Celular inventado\nAnillo inventado");
      await cel.click('[role=tab]:has-text("Resumen")');
      await cel.click('[role=tab]:has-text("Pertenencias")');
      assert.equal(await cel.locator("#bloc").inputValue(), "Celular inventado\nAnillo inventado", "mirar otra pestaña no borra la lista escrita");
      await cel.click('section[aria-label="Lista vigente"] button:has-text("Guardar")');
      const hist = cel.locator('section[aria-label="Historial de pertenencias"]');
      await hasta(async () => /Creó la lista/.test(await hist.innerText().catch(() => "")), 5000, "la primera versión en el historial");
      await hasta(async () => !/por subir/.test(await hist.innerText()), 15000, "que suba la primera");
      await cel.fill("#bloc", "Celular inventado\nLentes inventados");
      await cel.click('section[aria-label="Lista vigente"] button:has-text("Guardar")');
      await hasta(async () => /Agregó: Lentes inventados\s+Quitó: Anillo inventado/.test(await hist.innerText()), 5000, "qué cambió");
      assert.match(await texto(), /Última modificación:\s+Tens Uno Ensayo · \d\d-\d\d-\d{4} \d\d:\d\d/);
      await foto("11-pertenencias");
    });

    await prueba("pertenencias: si otra persona cambió la lista mientras escribía, avisa y no la reemplaza sin preguntar", async () => {
      await cel.fill("#bloc", "Celular inventado\nLentes inventados\nBolso inventado");
      await cerrarConsulta();
      await cel.waitForSelector(`${tarjeta("Paciente Inventado Uno")} :text("Pertenencias sin guardar")`);
      const ctx2 = await navegador.newContext({ viewport: { width: 390, height: 844 }, timezoneId: "America/Santiago" });
      await comoChromeNuevo(ctx2);
      await ctx2.route("**/servidor.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ formato: "kaptus-servidor/1", usar: "local", direcciones: { local: DJANGO } }) }));
      const otro = await ctx2.newPage();
      otro.setDefaultTimeout(15000);
      await otro.goto(`${APP}#config?u=${encodeURIComponent(DJANGO)}&a=${encodeURIComponent(LLAVE)}`);
      await otro.fill("#rut", DOS);
      await otro.fill("#pin", "1234");
      await otro.click("button[type=submit]");
      await otro.click(`${tarjeta("Paciente Inventado Uno")} button:has-text("Pertenencias")`);
      await hasta(async () => /Lentes/.test(await otro.locator("#bloc").inputValue()), 15000, "la otra persona ve la lista");
      await otro.fill("#bloc", "Celular inventado\nLentes inventados\nReloj inventado");
      await otro.click('section[aria-label="Lista vigente"] button:has-text("Guardar")');
      const hist2 = otro.locator('section[aria-label="Historial de pertenencias"]');
      await hasta(async () => { const t = await hist2.innerText(); return /Reloj/.test(t) && !/por subir/.test(t); }, 15000, "que suba la de la otra persona");
      await ctx2.close();
      await cel.click(`${tarjeta("Paciente Inventado Uno")} button:has-text("Pertenencias")`);
      await cel.evaluate(() => window.dispatchEvent(new Event("online")));
      const aviso = cel.locator('[role=alert]:has-text("La lista cambió mientras escribías")');
      await aviso.waitFor({ timeout: 40000 });
      assert.match(await aviso.innerText(), /Tens Dos Ensayo[^]*Reloj inventado/);
      assert.match(await cel.locator("#bloc").inputValue(), /Bolso inventado/, "lo escrito sigue ahí");
      const guardar = cel.locator('section[aria-label="Lista vigente"] button:has-text("Guardar")');
      assert.equal(await guardar.isDisabled(), true);
      await foto("12-lista-cambio");
      await cel.click('button:text-is("Seguir con lo mío")');
      assert.equal(await guardar.isDisabled(), false);
      await cel.fill("#bloc", "Celular inventado\nLentes inventados\nReloj inventado");
      await cerrarConsulta();
      assert.equal(await cel.locator(':text("Pertenencias sin guardar")').count(), 0);
    });

    await prueba("si el paciente sale con algo a medio escribir, se ve y no se pierde en silencio", async () => {
      await abrirControl("Paciente Inventado Uno");
      await cel.fill("#ctl-obs", "Observación a medias");
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click(`${tarjeta("Paciente Inventado Uno")} button:has-text("Pertenencias")`);
      await cel.fill("#bloc", "Lista a medias");
      deAlta = true;
      await cel.evaluate(() => window.dispatchEvent(new Event("online")));
      await cel.waitForSelector('[role=alert]:has-text("Quedó una lista sin guardar"):has-text("Lista a medias")', { timeout: 40000 });
      await foto("13-lista-de-alta");
      await cel.click('button:text-is("Descartar lo escrito")');
      await cerrarConsulta();
      await abrirControl("Paciente Inventado Uno");
      await cel.waitForSelector('[role=alert]:has-text("Observación a medias")');
      await cel.click('button:text-is("Descartar lo escrito")');
      await cel.waitForSelector("article.tarjeta-cama");
      assert.equal(await cel.locator(':text("sin guardar")').count(), 0);
      deAlta = false;
      await cel.evaluate(() => window.dispatchEvent(new Event("online")));
      await hasta(() => cel.locator(`${tarjeta("Paciente Inventado Uno")} button:has-text("Control"):not(.linkbtn)`).count(), 40000, "vuelve a la lista de camas");
      await abrirControl("Paciente Inventado Uno");
    });

    await prueba("R14: con la sesión terminada pide entrar encima; el formulario sigue escrito y el control sube después", async () => {
      await cel.fill("#ctl-otra", "Drenaje inventado");
      await cel.fill("#ctl-otra-ml", "125");
      django.kill("SIGUSR1");
      await pausa(2500);
      await cel.evaluate(() => window.dispatchEvent(new Event("online")));   // no esperar los 30 s
      await cel.waitForSelector(".acceso-encima #pin");
      assert.equal(await cel.locator("#ctl-otra").inputValue(), "Drenaje inventado");
      await foto("5-vuelve-a-entrar");
      await entrar(UNO, true);
      await cel.waitForSelector(".acceso-encima", { state: "detached" });
      assert.equal(await cel.locator("#ctl-otra").inputValue(), "Drenaje inventado");
      assert.equal(await cel.locator("#ctl-otra-ml").inputValue(), "125");
      await pulsarPie('.cel-pie button:text-is("Guardar")');
      const dialogo = cel.locator('.panel-flotante button:has-text("Sí")');
      await dialogo.click({ timeout: 2000 }).catch(() => undefined);
      await aceptado((r) => r.detalle === "Drenaje inventado" && r.ml === 125);
    });

    await prueba("R14: lo que una anotó sin señal no lo sube otra; sube cuando ella vuelve, con su hora", async () => {
      sinRed = true;
      await cel.waitForSelector("article.tarjeta-cama");
      await abrirControl("Paciente Inventado Uno");
      await cel.fill("#ctl-temp", "37,2");
      await pulsarPie('.cel-pie button:text-is("Guardar")');
      await cel.click(`${tarjeta("Paciente Inventado Uno")} button:has-text("Hoja de registro")`);
      await cel.waitForSelector('.sab thead :text("por subir")');
      await cerrarConsulta();
      await cerrarSesion();
      await cel.waitForSelector("text=Tienes 1 anotación sin subir");
      await foto("8-salir-sin-subir");
      await cel.click('button:has-text("Cerrar sesión igual")');
      await cel.waitForSelector("#rut");
      sinRed = false;
      await entrar(DOS);
      await cel.waitForSelector("text=Paciente Inventado Uno");
      await cel.waitForSelector("text=Hay 1 anotación de otra persona sin subir");
      assert.equal(await cel.locator('section[aria-label="Mis pacientes"]').count(), 0, "no ve «Mis pacientes» de la otra");
      await foto("6-otra-persona");
      assert.ok(!subidos().some((r) => r.tempC === 37.2), "la otra TENS no lo sube");
      const guardado = await cel.evaluate(async () => {
        const db = await new Promise((ok) => { const q = indexedDB.open("kaptus-tens-app"); q.onsuccess = () => ok(q.result); });
        const g = db.transaction("registros").objectStore("registros").getAll();
        return new Promise((ok) => { g.onsuccess = () => ok(g.result.find((r) => r.tempC === 37.2)); });
      });
      await cerrarSesion();
      await entrar(UNO);
      const p = await aceptado((r) => r.tempC === 37.2);
      assert.equal(p.cuerpo.registros.find((r) => r.tempC === 37.2).horaControl, guardado.horaControl);
      assert.equal(p.datos.novedades.find((r) => r.tempC === 37.2).autor, UNO);
    });

    await prueba("ningún nombre de paciente queda guardado en el teléfono", async () => {
      const todo = await cel.evaluate(async () => {
        const partes = [JSON.stringify(localStorage), JSON.stringify(sessionStorage), JSON.stringify(history.state)];
        for (const { name } of await indexedDB.databases()) {
          const db = await new Promise((ok) => { const q = indexedDB.open(name); q.onsuccess = () => ok(q.result); });
          for (const t of db.objectStoreNames) partes.push(await new Promise((ok) => { const g = db.transaction(t).objectStore(t).getAll(); g.onsuccess = () => ok(JSON.stringify(g.result)); }));
          db.close();
        }
        return partes.join("\n");
      });
      assert.ok(todo.includes("pid-inventado-0001"), "la búsqueda sí mira la base de TENS");
      assert.doesNotMatch(todo, /Paciente Inventad/);
    });

    await prueba("R4: con KAPTUS_NOMBRES_CELULAR apagado dice «Sin nombre · cama 1»", async () => {
      django.kill("SIGUSR2");
      await pausa(2500);
      await cel.reload();
      await cel.waitForSelector("text=Sin nombre · cama 1");
      assert.doesNotMatch(await texto(), /Paciente Inventad/);
      await foto("7-sin-nombre");
    });

    await prueba("el PC de estación no le muestra kinesiología a un TENS", async () => {
      await cel.goto(`${APP}#estacion`);
      await cel.waitForSelector(".acceso-encima #rut");
      await entrar(UNO, true);
      await cel.waitForSelector("text=El perfil TENS entra desde el celular");
    });

    await prueba("sin errores de JavaScript en la página", async () => assert.deepEqual(errores, []));
    console.log(`\n${pasadas} pruebas ok: TENS dentro de la app contra Django.`);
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
