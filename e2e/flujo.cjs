/**
 * Prueba de punta a punta en un navegador real: celular, PC de la estacion y
 * funcionamiento sin conexion. Levanta `vite preview` sobre el build.
 *
 *   npm run build && node e2e/flujo.cjs
 *
 * Requiere Playwright (npx playwright install chromium). Si Playwright esta
 * instalado globalmente: NODE_PATH=$(npm root -g) node e2e/flujo.cjs
 * Variable opcional: PLAYWRIGHT_CHROMIUM_PATH apunta a un Chromium ya instalado.
 * Con E2E_SERVIDOR=django corre en cambio la prueba contra Django (e2e/kine-django.cjs).
 */
// De noche el control pide la revisión de equipos (e2e/revision-noche.cjs): este recorrido corre siempre de día.
if (process.env.E2E_SERVIDOR !== "django") process.env.TZ = require("./zona.cjs").zonaConHora(12);
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");

const PUERTO = Number(process.env.E2E_PORT ?? 4174);
const URL = `http://localhost:${PUERTO}/`;
const { chromium } = require("playwright");

let pasadas = 0;
/**
 * Repite una comprobación de pantalla hasta que se cumpla, o falla a los 5 s. Tras un clic, la pantalla cambia cuando
 * responde la base local: leer al instante hacía fallar el recorrido en pasos distintos cada vez (23-dic-2026).
 */
const pronto = async (comprobar) => {
  const desde = Date.now();
  for (;;) {
    try {
      await comprobar();
      const ms = Date.now() - desde;
      if (process.env.E2E_DEMORAS && ms > 300) console.log(`       demora ${ms} ms: ${String(comprobar).slice(14, 130)}`);
      return;
    } catch (e) {
      if (e.code !== "ERR_ASSERTION" || Date.now() - desde > 5000) throw e;
    }
    await new Promise((r) => setTimeout(r, 50));
  }
};
/** Un toque con el dedo, armado en la página: `dispatchEvent` de Playwright 1.48 no acepta `touches` como objetos simples. */
const dedo = (loc, tipo, x, y) => loc.evaluate((el, d) => {
  const touches = d.x === undefined ? [] : [new Touch({ identifier: 1, target: el, clientX: d.x, clientY: d.y })];
  el.dispatchEvent(new TouchEvent(d.tipo, { touches, bubbles: true, cancelable: true }));
}, { tipo, x, y });
/** Agrega varias drogas de una vez con el panel de seleccion multiple. */
const agregarDrogas = async (pg, ids, tocar = false) => {
  const toque = (sel) => (tocar ? pg.tap(sel) : pg.click(sel));
  await toque(".agregar-inf");
  for (const id of ids) await toque(`.elegir-inf button[data-id="${id}"]`);
  await toque('.pie-inf button:has-text("Agregar (")');
};

const prueba = async (nombre, fn) => {
  try {
    await fn();
    pasadas += 1;
    console.log(`  ok   ${nombre}`);
  } catch (e) {
    console.log(`  FALLA ${nombre}\n       ${String(e.message).split("\n").slice(0, 400).join("\n       ")}`);
    throw e;
  }
};

async function esperarServidor() {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(URL);
      if (r.ok) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("vite preview no arranco");
}

// Contra Django en este equipo (mudanza, bloque 5): otra prueba, en e2e/kine-django.cjs.
if (process.env.E2E_SERVIDOR === "django") {
  require("./kine-django.cjs")().catch((e) => {
    console.error(e);
    process.exit(1);
  });
} else (async () => {
  const servidor = spawn("npx", ["vite", "preview", "--port", String(PUERTO), "--strictPort"], { stdio: "ignore" });
  const errores = [];
  let navegador;
  try {
    await esperarServidor();
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
    // El Chrome instalado en un computador con lector ofrece la huella al entrar y tapa la pantalla: estos celulares no
    // tienen lector. La prueba de la huella pone el suyo, con el newContext original.
    const contextoConHuella = navegador.newContext.bind(navegador);
    navegador.newContext = async (o) => {
      const c = await contextoConHuella(o);
      if (process.env.PLAYWRIGHT_CHROMIUM_PATH) await c.addInitScript(() => { delete window.PublicKeyCredential; });
      return c;
    };
    const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 }, permissions: ["clipboard-read", "clipboard-write"] });
    const vigilar = (p) => {
      p.on("pageerror", (e) => errores.push("pageerror: " + e.message));
      p.on("console", (m) => m.type() === "error" && errores.push("console: " + m.text()));
    };
    const cel = await ctx.newPage();
    vigilar(cel);
  // 25-nov-2026: el control ya no tiene pestaña Eventos; se entra desde la tarjeta de la cama.
  const aEventos = async (n) => {
    if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
    await cel.click(`article[aria-label="Cama UCI-0${n}"] button:has-text("Eventos")`);
    await cel.waitForSelector(`.ctl-cabeza h1:text-is("Eventos · Cama ${n}")`);
  };
  const aControl = async (n) => {
    if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
    await cel.click(`article[aria-label="Cama UCI-0${n}"] button:has-text("Monitorización")`);
    await cel.waitForSelector(".hoja-simple");
  };
    const aviso = () => cel.textContent(".toast-app");
    const parada = () => cel.evaluate(() => document.activeElement?.dataset?.stop);
    const franja = () => cel.locator(".franja-opciones .qchip").allTextContents();
    const entrar = async (rut = "Diego Melo", pin = "Kine") => {
      await cel.fill("#rut", rut);
      await cel.fill("#pin", pin);
      await cel.click("button[type=submit]");
    };

    console.log("Celular");
    await cel.goto(URL + "#celular");
    await cel.waitForSelector("#rut");

    await prueba("el codigo publicado no trae correos reales ni RUT de profesionales (viven en la hoja usuarios)", async () => {
      const fs = require("node:fs");
      const dir = require("node:path").join(__dirname, "..", "dist", "assets");
      const js = fs.readdirSync(dir).filter((f) => f.endsWith(".js")).map((f) => fs.readFileSync(require("node:path").join(dir, f), "utf8")).join("\n");
      assert.ok(!/@(gmail|hotmail|outlook|yahoo)\./i.test(js), "hay un correo real en el codigo publicado");
      assert.ok(!js.includes("16.452.891"), "hay un RUT de profesional en el codigo publicado");
    });

    await prueba("un correo fuera de la dotacion no entra", async () => {
      await entrar("Diego Melo", "9999");
      await pronto(async () => { assert.match(await cel.textContent("[role=alert]"), /Contraseña incorrecta/); });
      await entrar("Nadie Aqui", "Kine");
      await pronto(async () => { assert.match(await cel.textContent("[role=alert]"), /dotación/); });
    });

    await prueba("entra con correo y contraseña, elige sus camas y la portada las muestra primero", async () => {
      // La tarjeta de acceso queda centrada entre la franja con el logo y el paisaje.
      await cel.waitForSelector(".acceso-tarjeta");
      const [arriba, abajo] = await cel.evaluate(() => {
        const cab = document.querySelector(".marca-cab").getBoundingClientRect();
        const t = document.querySelector(".acceso-tarjeta").getBoundingClientRect();
        const p = document.querySelector(".acceso .paisaje").getBoundingClientRect();
        return [Math.round(t.top - cab.bottom), Math.round(p.top - t.bottom)];
      });
      assert.ok(arriba >= 0 && Math.abs(arriba - abajo) <= 4, `centrada: ${arriba} px arriba y ${abajo} px abajo`);
      if (process.env.FOTO_PANEL) await cel.screenshot({ path: process.env.FOTO_PANEL + "-acceso.png" });
      await entrar("diego.melo@demo.upc", "kine");
      await cel.waitForSelector("text=¿Cuáles son tus camas hoy?");
      // Diego ve también las 2 camas de prueba (columna «museo»: lo que está en prueba, 23-nov-2026).
      await pronto(async () => { assert.equal(await cel.locator('[aria-label="Camas"] .chip').count(), 20); });
      // Atajos con nombre (28-nov-2026) y «Tester» con las 2 camas de prueba, solo para quien las ve.
      await pronto(async () => { assert.deepEqual(await cel.locator(".atajos .chip").allTextContents(), ["Adelante 01–06", "Medio 07–12", "Atrás 13–18", "Tester", "Ninguna"]); });
      await cel.click('button:has-text("Ninguna")');
      await cel.click('.chip:text-is("Medio 07–12")');
      await cel.click('.chip:text-is("Adelante 01–06")');
      await cel.click('#btn-ver-camas');
      await cel.waitForSelector('article[aria-label^="Cama"]');
      const camas = await cel.locator('article[aria-label^="Cama"]').evaluateAll((l) => l.map((x) => x.getAttribute("aria-label")));
      assert.equal(camas.length, 20, "todas las tarjetas son visibles (18 + 2 de prueba para Diego)");
      assert.deepEqual(camas.slice(-2), ["Cama UCI-19", "Cama UCI-20"], "las de prueba van al final");
      assert.deepEqual(camas.slice(0, 12), Array.from({ length: 12 }, (_, i) => `Cama UCI-${String(i + 1).padStart(2, "0")}`), "las mias (01-12) van primero, en orden");
      await pronto(async () => { assert.match(await cel.textContent(".app-cel"), /Mis camas \(12\)/); });
      await pronto(async () => { assert.match(await cel.textContent(".app-cel"), /Otras camas/); });
      await pronto(async () => { assert.ok((await cel.locator('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")').count()) === 1); });
      const tarjeta01 = await cel.textContent('article[aria-label="Cama UCI-01"]');
      assert.doesNotMatch(tarjeta01, /Enfermedades respiratorias|60–64 años/, "la edad y el diagnóstico REM son para la estadística: no se muestran en el celular");
      assert.doesNotMatch(tarjeta01, /Falta para el REM/, "con edad y diagnóstico no hay aviso");
      assert.doesNotMatch(tarjeta01, /Shock séptico/, "el diagnostico escrito no llega al celular");
      // Mias 07-12: arriba 07..12, despues 01..06 y 13..18, todas en una columna.
      await cel.click('button:has-text("Cambiar mis camas")');
      if (process.env.FOTO_PANEL) { await cel.waitForSelector(".marca-cab img"); await cel.waitForTimeout(400); await cel.screenshot({ path: process.env.FOTO_PANEL + "-entrada.png" }); }
      await cel.click('.chip:text-is("Adelante 01–06")');
      await cel.click('#btn-ver-camas');
      await cel.waitForSelector("text=Mis camas (6)");
      const orden = (await cel.locator('article[aria-label^="Cama"]').evaluateAll((l) => l.map((x) => x.getAttribute("aria-label").slice(-2))));
      assert.deepEqual(orden, ["07", "08", "09", "10", "11", "12", "01", "02", "03", "04", "05", "06", "13", "14", "15", "16", "17", "18", "19", "20"]);
      // dejar solo 01-06 como "mias" para el resto del recorrido
      await cel.click('button:has-text("Cambiar mis camas")');
      await cel.click('.chip:text-is("Medio 07–12")');
      await cel.click('.chip:text-is("Adelante 01–06")');
      await cel.click('#btn-ver-camas');
      await cel.waitForSelector("text=Mis camas (6)");
      // PVE directa: la cama en CPAP/PS la ofrece en su tarjeta; la que esta en modalidad controlada no.
      await pronto(async () => { assert.equal(await cel.locator('article[aria-label="Cama UCI-02"] button:has-text("PVE")').count(), 0, "ventilado en ACVC: no se ofrece PVE (solo TET con el ultimo control en CPAP+PS)"); });
      // Cada tarjeta tiene sus tres accesos directos: Monitorización, Evaluaciones y Eventos.
      await pronto(async () => { assert.deepEqual((await cel.locator('article[aria-label="Cama UCI-02"] .botones-cama button').allTextContents()).map((x) => x.trim()), ["Monitorización", "Evaluaciones", "Eventos"]); });
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Evaluar PVE diaria")');
      await cel.waitForSelector('section[aria-label="Checklist"]');
      await pronto(async () => { assert.match(await cel.textContent(".ctl-cabeza h1"), /PVE · Cama 1/); });
      await pronto(async () => { assert.match(await cel.textContent(".app-cel"), /Checklist: 8 criterios del protocolo/); });
      await pronto(async () => { assert.equal(await cel.locator("#btn-guardar-control").count(), 0, "la PVE directa no abre el control"); });
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector("#cuerpo");
      await pronto(async () => { assert.equal(await cel.locator(".cel-camas").count(), 0, "sin franja de camas abajo: no se cambia de paciente sin querer"); });
      await pronto(async () => { assert.equal(await cel.textContent("#btn-guardar-control"), "Guardar"); });
      await pronto(async () => { assert.match(await cel.textContent("#btn-guardar-siguiente"), /Guardar y siguiente · 02/, "sigue con la cama siguiente"); });
      // Cabecera: «Control · Cama 1» con la fecha al lado, y la banda del paciente en dos lineas a lo ancho.
      await pronto(async () => { assert.match(await cel.textContent(".ctl-cabeza h1"), /^Control · Cama 1$/); });
      await pronto(async () => { assert.match(await cel.textContent(".ctl-cabeza .fecha"), /^\S+ \d{1,2} \S+$/, "la fecha va al lado del titulo: " + (await cel.textContent(".ctl-cabeza .fecha"))); });
      await pronto(async () => { assert.equal(await cel.locator(".banda > div").count(), 2, "la banda tiene dos lineas"); });
      await pronto(async () => { assert.match(await cel.textContent(".banda .l1"), /TET .* · VM \d+ [hd]/); });
      await pronto(async () => { assert.match(await cel.textContent(".banda .l2"), /PI \d+(,\d)? kg · Vt 6-8 ml\/kg: \d+-\d+ ml · talla 172 cm/); });
    });

    await prueba("inicio: saludo, barra con «+», controles, ayuda, panel de la cuenta y dia / noche", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector(".inicio-top");
      await pronto(async () => { assert.match(await cel.textContent(".cel-top"), /Hola, Diego Melo/); });
      // El «+» abre la hoja con iconos; elegir «Control» pide la cama y abre su control.
      await cel.click('nav[aria-label="Navegación"] button[aria-label="Registrar"]');
      const hoja = cel.locator('[role=dialog][aria-label="¿Qué quieres registrar?"]');
      await pronto(async () => { assert.deepEqual(await hoja.locator(".tile").allTextContents(), ["Código PCR", "Pauta 22 · Aspiración", "Ingresar", "Control", "Cambio de cama", "Evento", "PVE", "Evaluación", "Ronda de equipos"]); });
      await hoja.locator('.tile:has-text("Control")').click();
      await cel.click('[role=dialog][aria-label="¿De qué paciente es el control?"] .fila-cama:has-text("Cama 3")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 3")');
      await pronto(async () => { assert.equal(await cel.locator('nav[aria-label="Navegación"]').count(), 0, "dentro del control no hay barra: manda el teclado y guardar"); });
      await cel.click('button:has-text("‹ Pacientes")');
      // 25-nov-2026: en la barra, la Ronda de ventiladores reemplaza a Evaluaciones.
      await pronto(async () => { assert.equal(await cel.locator('nav[aria-label="Navegación"] button:has-text("Evaluaciones")').count(), 0); });
      await cel.click('nav[aria-label="Navegación"] button:has-text("Ronda")');
      await cel.waitForSelector(".ronda-cel");
      await cel.click('nav[aria-label="Navegación"] button:has-text("Controles")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Controles")');
      // La ayuda vive en el panel de la cuenta (22-nov-2026); su lugar en la barra es la Entrega.
      await cel.click('button.avatar[aria-label="Mi cuenta"]');
      await pronto(async () => { assert.equal(await cel.locator('aside[aria-label="Mi cuenta"] button:has-text("Ayuda")').count(), 1, "una sola ayuda en el panel"); });
      await cel.click('aside[aria-label="Mi cuenta"] button:has-text("Ayuda y tutorial")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Ayuda")');
      // Entrega: una tarjeta por cada una de mis camas; al tocarla se da vuelta y muestra la historia y los hitos.
      await cel.click('nav[aria-label="Navegación"] button:has-text("Entrega")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Entrega")');
      const tarjetasEntrega = cel.locator(".ent-tarjeta");
      await pronto(async () => { assert.ok((await tarjetasEntrega.count()) >= 1, "hay tarjetas de entrega de mis camas"); });
      const primera = tarjetasEntrega.first();
      await pronto(async () => { assert.match(await primera.locator(".ent-cara").first().textContent(), /Cómo está[\s\S]*Hoy/); });
      await primera.click();
      await pronto(async () => { assert.equal(await primera.getAttribute("aria-pressed"), "true", "se da vuelta"); });
      await pronto(async () => { assert.match(await primera.locator(".ent-atras").textContent(), /Hitos del episodio/); });
      await pronto(async () => { assert.equal(await primera.locator(".ent-hitos-pl").getAttribute("open"), null, "los hitos parten plegados"); });
      await cel.waitForTimeout(600); // lo que dura el giro
      await primera.locator(".ent-hitos-pl summary").click();
      await pronto(async () => { assert.equal(await primera.getAttribute("aria-pressed"), "true", "abrir los hitos no da vuelta la tarjeta"); });
      await pronto(async () => { assert.match(await primera.locator(".ent-atras").textContent(), /Nadie ha escrito la historia|La historia se ve con conexión/, "sin RCE, lo dice"); });
      // La historia se escribe (o dicta con el teclado) desde el celular, en cualquier momento (26-nov-2026).
      await primera.locator(".ent-escribir").click();
      await pronto(async () => { assert.equal(await primera.getAttribute("aria-pressed"), "true", "abrir el editor no da vuelta la tarjeta"); });
      await primera.locator(".ent-editor textarea").fill("Ingresa por neumonía grave. RUT 12.345.678-5.");
      await primera.locator(".ent-editor textarea").press(" ");
      await pronto(async () => { assert.equal(await primera.getAttribute("aria-pressed"), "true", "escribir un espacio no da vuelta la tarjeta"); });
      await primera.locator('.ent-editor button:text-is("Guardar")').click();
      await primera.locator(".ent-historia").waitFor();
      await pronto(async () => { assert.match(await primera.locator(".ent-historia").textContent(), /Ingresa por neumonía grave/, "queda a la vista al guardar"); });
      await pronto(async () => { assert.match(await primera.locator(".ent-escribir").textContent(), /Editar historia/); });
      await primera.locator(".ent-giro").last().click();
      // Quien recibe anota en la tarjeta lo que le dijeron y no estaba anotado (26-nov-2026).
      await cel.waitForTimeout(600);
      await primera.locator(".ent-nota-nueva input").fill("Pendiente GSA de control a las 14");
      await primera.locator('.ent-nota-nueva button:text-is("Anotar")').click();
      await primera.locator(".ent-nota").first().waitFor();
      await pronto(async () => { assert.match(await primera.locator(".ent-notas").textContent(), /Pendiente GSA de control a las 14/, "la nota queda en la tarjeta"); });
      await pronto(async () => { assert.equal(await primera.getAttribute("aria-pressed"), "false", "anotar no da vuelta la tarjeta"); });
      await pronto(async () => { assert.equal(await primera.getAttribute("aria-pressed"), "false", "vuelve a la cara de hoy"); });
      await cel.click('nav[aria-label="Navegación"] button:has-text("Pacientes")');
      await cel.waitForSelector('article[aria-label^="Cama"]');
      // La barra se esconde al deslizar hacia abajo y vuelve al tocar la pantalla.
      await cel.evaluate(() => { document.querySelector(".cel-cuerpo").scrollTop = 500; });
      await cel.waitForSelector("nav.barra-inf.oculta");
      // (Se toca el borde de la lista: el saludo ahora abre el Museo de quien lo tiene habilitado.)
      await cel.click(".cel-cuerpo", { position: { x: 3, y: 3 } });
      await cel.waitForSelector("nav.barra-inf:not(.oculta)");
      await cel.evaluate(() => { document.querySelector(".cel-cuerpo").scrollTop = 0; });
      // Panel de la cuenta: dia, noche o automatico (noche en el turno noche).
      await cel.click('[aria-label="Mi cuenta"]');
      const cuenta = cel.locator('[role=dialog][aria-label="Mi cuenta"]');
      await pronto(async () => { assert.match(await cuenta.textContent(), /Diego Melo[\s\S]*6 camas a tu cargo/); });
      await cuenta.locator('[role=radio]:has-text("Noche")').click();
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.documentElement.dataset.theme), "dark"); });
      // El logo de Kaptus al pie del panel: la luna de noche y el sol de dia.
      const logoVisible = () => cel.evaluate(() => [...document.querySelectorAll(".pc-banner img")].find((i) => i.offsetParent !== null && i.naturalWidth > 0)?.className ?? "");
      await pronto(async () => { assert.equal(await logoVisible(), "de-noche"); });
      if (process.env.FOTO_PANEL) { await cuenta.locator(".pc-banner").scrollIntoViewIfNeeded(); await cel.waitForTimeout(400); await cel.screenshot({ path: process.env.FOTO_PANEL + "-noche.png" }); }
      await cuenta.locator('[role=radio]:has-text("Día")').click();
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.documentElement.dataset.theme), "light"); });
      await pronto(async () => { assert.equal(await logoVisible(), "de-dia"); });
      if (process.env.FOTO_PANEL) { await cel.waitForTimeout(400); await cel.screenshot({ path: process.env.FOTO_PANEL + "-dia.png" }); }
      await cuenta.locator('[role=radio]:has-text("Automático")').click();
      const hora = await cel.evaluate(() => new Date().getHours());
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.documentElement.dataset.theme), hora >= 8 && hora < 20 ? "light" : "dark"); });
      // Color de tu Kaptus: azul por defecto; se elige entre cuatro.
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.documentElement.dataset.acento), "kaptus", "de fábrica, el turquesa de Kaptus"); });
      await pronto(async () => { assert.equal(await cuenta.locator('.acentos [role=radio]').count(), 5, "el turquesa y los cuatro de siempre"); });
      await cuenta.locator('[role=radio][aria-label="Rosado"]').click();
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.documentElement.dataset.acento), "rosado"); });
      await pronto(async () => { assert.equal(await cel.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim()), (await cel.evaluate(() => document.documentElement.dataset.theme)) === "dark" ? "#de86a9" : "#b94f7a", "el rosado según el tema (de noche el Automático es oscuro)"); });
      await cuenta.locator('[role=radio][aria-label="Azul profesional"]').click();
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.documentElement.dataset.acento), "azul"); });
      await pronto(async () => { assert.equal(await cel.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim()), (await cel.evaluate(() => document.documentElement.dataset.theme)) === "dark" ? "#3987e5" : "#2a78d6", "el azul sigue disponible"); });
      await cuenta.locator('[role=radio][aria-label="Turquesa Kaptus"]').click();
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.documentElement.dataset.acento), "kaptus"); });
      // Diseño de las pantallas: solo el nuevo, sin nada que elegir.
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.documentElement.dataset.estilo), "nuevo"); });
      await pronto(async () => { assert.equal(await cuenta.locator('[aria-label="Diseño de las pantallas"]').count(), 0, "ya no se ofrece el clásico"); });
      await cuenta.locator('button[aria-label="Cerrar"]').click();
      await cuenta.waitFor({ state: "detached" });
      // Vuelve a donde estaba el recorrido: el control de la cama 1.
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 1")');
    });

    await prueba("el control es el registro simple: dos tarjetas, CSV y terapia ventilatoria, una fila por dato", async () => {
      await pronto(async () => { assert.deepEqual(await cel.locator(".hoja-simple > section > h2").evaluateAll((l) => l.map((x) => x.firstChild.textContent.trim())), ["CSV", "Terapia ventilatoria", "Secreciones, tos y deglución", "KTM", "Ventilador de la cama"]); });
      const csv = (await cel.locator('section[aria-label="CSV"] > .fila > .et').allTextContents()).map((t) => t.split(/\s{2,}|Se guarda|lpm|mmHg|%|O · V · M|1-7/)[0].trim());
      assert.deepEqual(csv.slice(0, 6), ["Hora del control", "Frec. cardiaca", "P. arterial", "PAM", "SpO₂", "Glasgow"], csv.join(" | "));
      // SAS (o vigilia) va despues de las infusiones: la sedacion en curso decide cual se mide.
      assert.equal(csv.at(-1), "SAS", csv.join(" | "));
      await pronto(async () => { assert.match(await cel.textContent('section[aria-label="CSV"]'), /Se guarda: hoy \d\d:\d\d \(\d\d-\d\d\)/); });
      await pronto(async () => { assert.equal(await cel.locator('section[aria-label="CSV"] .par #in-pas + span + #in-pad').count(), 1, "PAS / PAD en una fila"); });
      // Las lecturas nacen en blanco, sin el valor anterior a la vista.
      await pronto(async () => { assert.equal(await cel.inputValue("#in-fc"), ""); });
      await pronto(async () => { assert.ok(!(await cel.getAttribute("#in-fc", "placeholder")), "nada que parezca pre-rellenado"); });
      // En un PC no aparece el teclado propio: se escribe con el teclado fisico.
      await cel.click("#in-fc");
      await pronto(async () => { assert.equal(await cel.locator(".kb").isVisible(), false); });
    });

    await prueba("Enter pasa a la casilla siguiente, como en la hoja", async () => {
      await cel.focus("#in-fc");
      const orden = [];
      for (let i = 0; i < 4; i++) {
        await cel.keyboard.press("Enter");
        orden.push(await cel.evaluate(() => document.activeElement.id));
      }
      assert.deepEqual(orden, ["in-pas", "in-pad", "in-spo2", "in-gcs-o"]);
    });

    await prueba("el modo ofrece solo los de la via aerea y cada modo pide solo sus casillas", async () => {
      const opciones = await cel.locator("#in-modo option").allTextContents();
      assert.ok(opciones.includes("ACPC") && opciones.includes("Tubo T / HME"), opciones.join(" | "));
      // Con TET, la oxigenoterapia y la VNI solo aparecen como «Extubar → …» (28-nov-2026): elegirlas es extubar.
      assert.ok(!opciones.some((o) => /CNAF|Naricera|VNI/.test(o) && !/^Extubar →/.test(o)), "con TET no hay oxigenoterapia ni VNI sin extubar: " + opciones.join(" | "));
      await cel.selectOption("#in-modo", "PCV");
      const et = await cel.locator('section[aria-label="Terapia ventilatoria"] .fila .et').allTextContents();
      assert.ok(et.some((t) => t.startsWith("P. control")) && et.some((t) => t.startsWith("Auto PEEP")), et.join(" | "));
      assert.ok(!et.some((t) => t.startsWith("Vt programado")), "en ACPC no hay volumen programado");
      // La I:E se anota en las controladas (aunque falten TI o flujo); en CPAP+PS no hay.
      assert.ok(et.some((t) => t.startsWith("I:E")), "en ACPC se anota la I:E: " + et.join(" | "));
      await cel.selectOption("#in-modo", "ACVC");
      await pronto(async () => { assert.equal(await cel.locator("#in-vent-ie").count(), 1, "en ACVC se anota la I:E"); });
      await pronto(async () => { assert.equal(await cel.locator(".fila:has(#in-vent-ie) .ie-uno").textContent(), "1 :", "el «1 :» se ve al lado de la casilla del I:E"); });
      await pronto(async () => { assert.equal(await cel.locator('.fila:has(.calc):has-text("Relación I:E")').count(), 1, "sin anotarla, la I:E calculada se ve en Calculado (pedido de Álvaro)"); });
      await pronto(async () => { assert.equal(await cel.locator("#in-vent-compliance").count(), 1, "la compliance estática se anota en su casilla"); });
      await pronto(async () => { assert.equal(await cel.locator('.fila:has(.calc):has-text("Compliance")').count(), 0, "ya no se calcula"); });
    });

    await prueba("el Vt dice cuanto es por kilo de peso ideal, y la talla se corrige ahi mismo", async () => {
      const fila = cel.locator('.fila:has(#in-vent-vtProgramado)');
      await pronto(async () => { assert.match(await fila.textContent(), /6 ml\/kg 405 · 8 ml\/kg 540 \(PI 67,8 kg\)/); });
      await cel.fill("#in-vent-vtProgramado", "430");
      await pronto(async () => { assert.match(await fila.textContent(), /6,3 ml\/kg de peso ideal/); });
      await cel.click('.guia-pi button:has-text("editar")');
      await cel.fill('input[aria-label="Talla en cm"]', "180");
      await cel.press('input[aria-label="Talla en cm"]', "Enter");
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent(".banda .l2"), /PI 75,1 kg .* talla 180 cm/); });
      await cel.fill("#in-vent-vtProgramado", "");
    });

    await prueba("asincronia en modalidad controlada bloquea el plateau", async () => {
      await cel.locator('[aria-label="Asincronía"] button:text-is("Sí")').click();
      await pronto(async () => { assert.equal(await cel.locator("#in-vent-pPlateau").isDisabled(), true); });
      await pronto(async () => { assert.equal(await cel.locator("#in-vent-compliance").isDisabled(), true, "la compliance anotada también se bloquea"); });
      await pronto(async () => { assert.match(await cel.textContent(".notice.crit"), /invalidados/); });
      await cel.locator('[aria-label="Asincronía"] button:text-is("No")').click();
    });

    await prueba("Glasgow O, V y M en una fila (la V queda en T con TET, sin total) y sin S5Q", async () => {
      await cel.fill("#in-gcs-o", "3");
      await cel.fill("#in-gcs-o", "9");
      await pronto(async () => { assert.equal(await cel.inputValue("#in-gcs-o"), "3", "un valor fuera de rango se ignora"); });
      await cel.fill("#in-gcs-m", "5");
      await pronto(async () => { assert.equal(await cel.locator("#in-gcs-v").count(), 0, "con via aerea artificial el verbal no se pide"); });
      await pronto(async () => { assert.equal(await cel.locator('[aria-label="Verbal T"]').count(), 1); });
      await pronto(async () => { assert.doesNotMatch(await cel.textContent('.fila.gcs'), /9T/, "sin total: se ve en la sabana"); });
      await pronto(async () => { assert.equal(await cel.locator("#in-s5q").count(), 0, "el S5Q salio del control"); });
    });

    await prueba("infusiones en curso en filas, con lo de antes, ▼ ▲ y un solo «Agregar droga o infusión»", async () => {
      const nora = cel.locator('.fila.inf[aria-label="Noradrenalina"]');
      await pronto(async () => { assert.match(await nora.textContent(), /antes 0\.03/); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.03", "la infusion en curso se hereda"); });
      await cel.click('button[aria-label="Subir Noradrenalina"]');
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.04", "▲ sube un paso"); });
      await cel.click('button[aria-label="Bajar Noradrenalina"]');
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.03"); });
      await agregarDrogas(cel, ["rocuronio"]);
      await pronto(async () => { assert.equal(await cel.locator('.fila.inf[aria-label="Rocuronio"]').count(), 1, "el bloqueo neuromuscular va en la misma lista"); });
      await cel.click('button[aria-label="Suspender Rocuronio"]');
      await pronto(async () => { assert.equal(await cel.locator('.fila.inf[aria-label="Rocuronio"]').count(), 0); });
    });

    await prueba("sedante: al agregarlo parte en el escalon 1, las flechas titulan por escalon y se guarda la dosis; suspender se puede deshacer", async () => {
      const fila = cel.locator('.fila.inf[aria-label="Propofol"]');
      await pronto(async () => { assert.equal(await fila.count(), 0, "lo que no esta en curso no ocupa lugar hasta agregarlo"); });
      await agregarDrogas(cel, ["propofol"]);
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-propofol-dosis"), "0.5", "parte en la dosis del escalon 1"); });
      await cel.click('button[aria-label="Subir Propofol"]');
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-propofol-dosis"), "1", "la flecha sube al escalon siguiente"); });
      await pronto(async () => { assert.match(await fila.textContent(), /escalón 2/); });
      await cel.click('button[aria-label="Bajar Propofol"]');
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-propofol-dosis"), "0.5"); });
      await cel.click('button[aria-label="Suspender Propofol"]');
      await pronto(async () => { assert.match(await aviso(), /Propofol suspendida/); });
      await pronto(async () => { assert.equal(await fila.count(), 0); });
      await cel.click(".toast-btn");
      await pronto(async () => { assert.equal(await fila.count(), 1, "deshacer la vuelve a poner"); });
      await cel.click('button[aria-label="Suspender Propofol"]');
    });

    await prueba("en un iPhone pequeño (SE) el botón «Agregar» del panel de drogas queda a la vista", async () => {
      // Diego, 19-nov-2026: «en iPhone no se ve la parte de agregar drogas».
      const chico = await navegador.newContext({ viewport: { width: 320, height: 460 }, isMobile: true, hasTouch: true });
      const m = await chico.newPage();
      vigilar(m);
      await m.goto(URL + "#celular");
      await m.fill("#rut", "diego.melo@demo.upc");
      await m.fill("#pin", "kine");
      await m.tap("button[type=submit]");
      await m.waitForSelector("text=¿Cuáles son tus camas hoy?");
      await m.tap('.chip:text-is("Adelante 01–06")');
      await m.tap('#btn-ver-camas');
      await m.tap('article[aria-label="Cama UCI-03"] button:has-text("Monitorización")');
      await m.waitForSelector(".hoja-simple");
      await m.locator(".agregar-inf").scrollIntoViewIfNeeded();
      await m.tap(".agregar-inf");
      await m.waitForSelector(".elegir-inf");
      await m.waitForTimeout(300);
      const caja = await m.locator(".elegir-inf .pie-inf .btn.primary").boundingBox();
      const primera = await m.locator(".elegir-inf .marcas button").first().boundingBox();
      assert.ok(caja && caja.y + caja.height <= 460 * 0.6, `el botón Agregar queda en la mitad de arriba (${caja && Math.round(caja.y)} px)`);
      assert.ok(primera.y > caja.y, "los botones van sobre la lista de drogas");
      await m.tap('.elegir-inf button[data-id="fentanilo"]');
      await m.tap('.pie-inf button:has-text("Agregar (")');
      await m.waitForSelector(".elegir-inf", { state: "detached" });
      await chico.close();
    });

    await prueba("en el celular, el teclado propio del registro simple: Sig. avanza, la fila queda marcada y la cabecera se oculta", async () => {
      const movil = await navegador.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
      const m = await movil.newPage();
      vigilar(m);
      await m.goto(URL + "#celular");
      await m.fill("#rut", "diego.melo@demo.upc");
      await m.fill("#pin", "kine");
      await m.tap("button[type=submit]");
      await m.waitForSelector("text=¿Cuáles son tus camas hoy?");
      await m.tap('.chip:text-is("Adelante 01–06")');
      await m.tap('#btn-ver-camas');
      await m.tap('article[aria-label="Cama UCI-03"] button:has-text("Monitorización")');
      await m.waitForSelector(".hoja-simple");
      await pronto(async () => { assert.equal(await m.getAttribute("#in-fc", "inputmode"), "none", "no se abre el teclado del sistema"); });
      await m.tap("#in-fc");
      await m.waitForSelector(".kb:not([hidden])");
      await pronto(async () => { assert.equal(await m.locator(".cel-top").isVisible(), false, "la cabecera se oculta mientras se escribe"); });
      for (const k of ["9", "0"]) await m.tap(`.kb [data-kb="${k}"]`);
      await m.tap('.kb [data-kb="sig"]');
      await pronto(async () => { assert.equal(await m.inputValue("#in-fc"), "90"); });
      await pronto(async () => { assert.equal(await m.evaluate(() => document.activeElement.id), "in-pas", "Sig. pasa a la casilla siguiente"); });
      await pronto(async () => { assert.equal(await m.locator(".fila.activa #in-pas").count(), 1, "la fila que se llena queda marcada"); });
      for (const k of ["1", "2", "5", "borrar", "0"]) await m.tap(`.kb [data-kb="${k}"]`);
      await pronto(async () => { assert.equal(await m.inputValue("#in-pas"), "120"); });
      await m.tap('.kb [data-kb="ocultar"]');
      await m.waitForTimeout(200);
      await pronto(async () => { assert.equal(await m.locator(".kb").isVisible(), false); });
      await pronto(async () => { assert.ok(await m.locator(".cel-top").isVisible(), "al ocultar el teclado vuelve la cabecera"); });
      // Glasgow: teclado con solo los valores validos (O 1-4, M 1-6); un toque deja el valor y «Sig.» avanza
      // (como en el resto del control: no avanza solo).
      await m.tap("#in-gcs-o");
      await m.waitForSelector(".kb.rango:not([hidden])");
      await pronto(async () => { assert.deepEqual(await m.locator(".kb-vals button").allTextContents(), ["1", "2", "3", "4"], "ocular: 1 a 4"); });
      const kbCaja = await m.locator(".kb").boundingBox();
      const tecla = await m.locator(".kb-vals button").first().boundingBox();
      assert.ok(tecla.height >= 48, `teclas de al menos 48 px de alto (${tecla.height})`);
      assert.ok(kbCaja.height <= 844 * 0.4, `el teclado no tapa mas del 40 % de la pantalla (${kbCaja.height} px)`);
      await m.tap('.kb-vals button:text-is("3")');
      await pronto(async () => { assert.equal(await m.inputValue("#in-gcs-o"), "3"); });
      await pronto(async () => { assert.equal(await m.evaluate(() => document.activeElement.id), "in-gcs-o", "no avanza solo"); });
      await m.tap(".kb:not([hidden]) .sig");
      await pronto(async () => { assert.equal(await m.evaluate(() => document.activeElement.id), "in-gcs-m", "con TQT el verbal es T: «Sig.» pasa directo al motor"); });
      await pronto(async () => { assert.deepEqual(await m.locator(".kb-vals button").allTextContents(), ["1", "2", "3", "4", "5", "6"], "motor: 1 a 6"); });
      await m.tap('.kb-vals button:text-is("6")');
      await pronto(async () => { assert.equal(await m.inputValue("#in-gcs-m"), "6"); });
      await m.tap(".kb:not([hidden]) .sig");
      await m.waitForTimeout(200);
      await pronto(async () => { assert.equal(await m.locator(".kb").isVisible(), false, "tras el motor sigue un desplegable: el teclado de escala se oculta del todo"); });
      // Agregar una droga deja el teclado en su dosis; ▲ ▼ titulan sin cerrar el teclado ni mover la hoja.
      // Seleccion multiple: se marcan varias y se agregan juntas, sin abrir el teclado ni mover la hoja.
      await m.locator(".agregar-inf").scrollIntoViewIfNeeded();
      const hojaAntes = await m.evaluate(() => ({ top: document.getElementById("cuerpo").scrollTop, alto: document.getElementById("cuerpo").scrollHeight }));
      await m.tap(".agregar-inf");
      await m.waitForSelector('[role=dialog][aria-label="Agregar drogas o infusiones"]');
      const hojaAbierto = await m.evaluate(() => ({ top: document.getElementById("cuerpo").scrollTop, alto: document.getElementById("cuerpo").scrollHeight }));
      assert.equal(hojaAbierto.alto, hojaAntes.alto, "el panel flota: la hoja no cambia de tamano");
      assert.ok(Math.abs(hojaAbierto.top - hojaAntes.top) < 8, `ni se mueve (${hojaAntes.top} -> ${hojaAbierto.top})`);
      // Tocar fuera del panel lo cierra sin agregar nada.
      await m.mouse.click(195, 60);
      await m.waitForSelector('[role=dialog][aria-label="Agregar drogas o infusiones"]', { state: "detached" });
      await m.tap(".agregar-inf");
      for (const id of ["fentanilo", "midazolam", "adrenalina"]) await m.tap(`.elegir-inf button[data-id="${id}"]`);
      await m.tap('.elegir-inf button[data-id="midazolam"]');
      await m.tap('.elegir-inf button[data-id="noradrenalina"]');
      await pronto(async () => { assert.match(await m.textContent(".pie-inf .btn.primary"), /Agregar \(3\)/, "marcar y desmarcar cuenta bien"); });
      const filasAntes = await m.locator(".fila.inf").count();
      // Con el boton a la vista (como lo tendria la persona), se mide la hoja antes y despues.
      await m.locator('.pie-inf button:has-text("Agregar (")').scrollIntoViewIfNeeded();
      const antesAgregar = await m.evaluate(() => ({ top: document.getElementById("cuerpo").scrollTop, panel: document.querySelector(".hoja-simple .acciones").getBoundingClientRect().top }));
      await m.tap('.pie-inf button:has-text("Agregar (")');
      await m.waitForTimeout(300);
      await pronto(async () => { assert.equal(await m.locator(".fila.inf").count(), filasAntes + 3, "se agregan las tres juntas"); });
      await pronto(async () => { assert.equal(await m.locator(".kb").isVisible(), false, "agregar no abre el teclado"); });
      await pronto(async () => { assert.ok(await m.locator(".cel-top").isVisible(), "la cabecera no se oculta: la hoja no salta"); });
      const despues = await m.evaluate(() => ({ top: document.getElementById("cuerpo").scrollTop, nueva: document.querySelector(".fila.inf.reciente").getBoundingClientRect().top }));
      assert.ok(Math.abs(despues.nueva - antesAgregar.panel) < 4, `las nuevas aparecen donde estaba el panel (${antesAgregar.panel} -> ${despues.nueva})`);
      await pronto(async () => { assert.equal(await m.locator(".fila.inf.reciente").count(), 3, "las nuevas se resaltan un momento"); });
      await m.tap("#in-inf-noradrenalina-dosis");
      await m.waitForSelector(".kb:not([hidden])");
      await m.waitForTimeout(500);
      const yAntes = (await m.locator("#in-inf-noradrenalina-dosis").boundingBox()).y;
      for (let i = 0; i < 3; i++) await m.tap('button[aria-label="Subir Noradrenalina"]');
      await m.tap('button[aria-label="Bajar Noradrenalina"]');
      await m.waitForTimeout(400);
      await pronto(async () => { assert.equal(await m.evaluate(() => document.activeElement.id), "in-inf-noradrenalina-dosis", "la dosis sigue con el foco"); });
      await pronto(async () => { assert.ok(await m.locator(".kb").isVisible(), "el teclado no se cierra"); });
      await pronto(async () => { assert.equal(await m.locator(".cel-top").isVisible(), false, "la cabecera no vuelve (sin tiron)"); });
      const yDespues = (await m.locator("#in-inf-noradrenalina-dosis").boundingBox()).y;
      assert.ok(Math.abs(yDespues - yAntes) < 4, `la fila no se mueve (${yAntes} -> ${yDespues})`);
      // Suspender con el cursor en la dosis: con otra infusion debajo, el cursor pasa a ella y
      // el teclado sigue abierto; la fila vecina ocupa el lugar sin que la hoja salte.
      await m.tap('.kb [data-kb="ocultar"]');
      await m.waitForTimeout(200);
      await agregarDrogas(m, ["vasopresina"], true);
      await m.waitForTimeout(400);
      await m.tap("#in-inf-noradrenalina-dosis");
      await m.waitForTimeout(500);
      const yNora = (await m.locator("#in-inf-noradrenalina-dosis").boundingBox()).y;
      const vecina = await m.evaluate(() => {
        const l = [...document.querySelectorAll('.fila.inf input[id^="in-inf-"]')].map((x) => x.id);
        return l[l.indexOf("in-inf-noradrenalina-dosis") + 1];
      });
      await m.tap('button[aria-label="Suspender Noradrenalina"]');
      await m.waitForTimeout(500);
      await pronto(async () => { assert.equal(await m.evaluate(() => document.activeElement.id), vecina, "el cursor pasa a la dosis de la fila de abajo"); });
      await pronto(async () => { assert.ok(await m.locator(".kb").isVisible(), "el teclado sigue abierto"); });
      await pronto(async () => { assert.equal(await m.locator(".cel-top").isVisible(), false, "sin tiron: la cabecera no vuelve"); });
      const yVaso = (await m.locator(`#${vecina}`).boundingBox()).y;
      assert.ok(Math.abs(yVaso - yNora) < 6, `la vecina ocupa el lugar (${yNora} -> ${yVaso})`);
      // Suspender todas: con la ultima, el cursor pasa a la casilla siguiente de la hoja y el
      // teclado sigue abierto (sin cabecera que vuelva ni salto).
      while ((await m.locator('.fila.inf input[id^="in-inf-"]').count()) > 0) {
        const primera = m.locator('.fila.inf input[id^="in-inf-"]').first();
        const idPrimera = await primera.getAttribute("id");
        await primera.tap();
        await m.waitForTimeout(400);
        await m.tap(`.fila.inf:has(#${idPrimera}) button.quitar`);
        await m.waitForTimeout(400);
        await pronto(async () => { assert.ok(await m.locator(".kb").isVisible(), `al suspender ${idPrimera} el teclado sigue abierto`); });
        await pronto(async () => { assert.equal(await m.locator(".cel-top").isVisible(), false, `al suspender ${idPrimera} la cabecera no vuelve`); });
      }
      const foco = await m.evaluate(() => document.activeElement.id);
      assert.ok(foco && !foco.startsWith("in-inf-"), `tras la ultima, el cursor queda en otra casilla de la hoja (${foco})`);
      if (await m.locator(".kb").isVisible()) await m.tap('.kb [data-kb="ocultar"]');
      await m.waitForTimeout(200);
      // Evaluaciones: el MRC-ss con su teclado (solo 0 a 5 y NE); cada toque deja el valor y avanza.
      await m.tap('button:has-text("‹ Pacientes")');
      await m.tap('article[aria-label="Cama UCI-03"] button:has-text("Evaluaciones")');
      await m.tap('.pestanas-ev button:text-is("Fuerza y función")');
      await m.tap('[data-escala="MRC_SS"]');
      await m.tap("#ev-m1d");
      await m.waitForSelector(".kb.mrc:not([hidden])");
      await pronto(async () => { assert.equal(await m.locator('.kb [data-kb="6"]').count(), 0, "el teclado del MRC no tiene 6"); });
      await pronto(async () => { assert.equal(await m.locator('.kb [data-kb="NE"]').count(), 1); });
      await m.tap('.kb [data-kb="4"]');
      await pronto(async () => { assert.equal(await m.inputValue("#ev-m1d"), "4"); });
      await pronto(async () => { assert.equal(await m.evaluate(() => document.activeElement.id), "ev-m1i", "avanza solo al lado izquierdo"); });
      await m.tap('.kb [data-kb="NE"]');
      await pronto(async () => { assert.equal(await m.inputValue("#ev-m1i"), "NE"); });
      await m.tap('.kb [data-kb="ocultar"]');
      // Eventos: las casillas numericas de los formularios usan el mismo teclado.
      await m.tap('button:has-text("‹ Pacientes")');
      await m.tap('article[aria-label="Cama UCI-02"] button:has-text("Eventos")');
      await m.tap('button:has-text("Ajustar posición del tubo")');
      await pronto(async () => { assert.equal(await m.getAttribute("#evf-cm", "inputmode"), "none"); });
      await m.tap("#evf-cm");
      await m.waitForSelector(".kb:not([hidden])");
      await pronto(async () => { assert.ok(await m.locator(".cel-top").isVisible(), "fuera de la hoja la cabecera no se oculta"); });
      for (const k of ["borrar", "borrar", "2", "3"]) await m.tap(`.kb [data-kb="${k}"]`);
      await pronto(async () => { assert.equal(await m.inputValue("#evf-cm"), "23"); });
      await m.tap('.kb [data-kb="sig"]');
      await m.waitForTimeout(200);
      await pronto(async () => { assert.equal(await m.locator(".kb").isVisible(), false, "en la ultima casilla, Sig. cierra el teclado"); });
      // El evento se abre a pantalla completa (Diego, 22-nov-2026) y «‹ Eventos» vuelve a la lista.
      await pronto(async () => { assert.ok(await m.locator('[role=dialog][aria-label="Ajustar posición del tubo"]').isVisible(), "el evento se abre a la vista"); });
      await m.tap('[role=dialog][aria-label="Ajustar posición del tubo"] button[aria-label="Volver a eventos"]');
      await m.waitForSelector('[role=dialog][aria-label="Ajustar posición del tubo"]', { state: "detached" });
      // La busqueda encuentra por como se dice en la unidad: «cta» es la toma de cultivo.
      await m.fill("#ev-buscar", "cta");
      await pronto(async () => { assert.equal(await m.locator(".ev-fila").count(), 1, "con «cta» queda solo el cultivo"); });
      await pronto(async () => { assert.match(await m.textContent(".ev-fila"), /Toma de cultivo/); });
      // Lo que no esta en la lista se anota como evento libre, con su hora, solo o con control.
      await m.fill("#ev-buscar", "electroencefalograma");
      await pronto(async () => { assert.equal(await m.locator(".ev-fila").count(), 0); });
      await m.tap('.ev-sin button:has-text("como evento libre")');
      await m.waitForSelector('[role=dialog][aria-label="Otro evento (escribirlo)"]');
      await pronto(async () => { assert.equal(await m.inputValue("#evf-txt"), "electroencefalograma", "trae lo que se buscó"); });
      await m.fill("#evf-hora", "00:01");
      await m.tap('button:text-is("Registrar solo con la hora")');
      await m.waitForSelector('[role=dialog][aria-label="Otro evento (escribirlo)"]', { state: "detached" });
      await pronto(async () => { assert.ok((await m.locator('.linea-tiempo li:has-text("electroencefalograma")').count()) >= 1, "queda en la línea de tiempo"); });
      await pronto(async () => { assert.equal(await m.inputValue("#ev-buscar"), "", "la búsqueda se limpia al registrar"); });
      // Ingreso de una cama libre: talla, calibre y cm con el teclado propio; Sig. recorre las tres.
      await m.tap('button:has-text("‹ Pacientes")');
      // La cama 18 se libera desde el mismo celular (el alta pide el destino).
      await m.waitForSelector('article[aria-label="Cama UCI-18"]');
      if (await m.locator('article[aria-label="Cama UCI-18"] button.btn-egresar').count()) {
        await m.tap('article[aria-label="Cama UCI-18"] button.btn-egresar');
        await m.waitForSelector("#evf-dest");
        await m.selectOption("#evf-dest", "Medicina");
        await m.tap('button:text-is("Confirmar egreso")');
        await m.waitForSelector('.toast-app:has-text("dada de alta")');
        if (await m.locator('button:has-text("‹ Pacientes")').count()) await m.tap('button:has-text("‹ Pacientes")');
      }
      await m.tap('button[aria-label="Ingresar Cama 18"]');
      await m.locator('[aria-label="Sexo"] button:text-is("Hombre")').tap();
      await m.locator('[aria-label="Vía aérea"] button:text-is("TET")').tap();
      await pronto(async () => { assert.equal(await m.getAttribute("#ir-talla", "inputmode"), "none", "el ingreso no abre el teclado del sistema"); });
      await m.tap("#ir-talla");
      await m.waitForSelector(".kb:not([hidden])");
      for (const k of ["1", "7", "0", "sig", "7", ",", "5", "sig", "2", "2"]) await m.tap(`.kb [data-kb="${k}"]`);
      await pronto(async () => { assert.deepEqual([await m.inputValue("#ir-talla"), await m.inputValue("#ir-cal"), await m.inputValue("#ir-cm")], ["170", "7,5", "22"]); });
      const cajaKb = await m.locator(".kb").boundingBox();
      const cajaCm = await m.locator("#ir-cm").boundingBox();
      assert.ok(cajaCm.y + cajaCm.height <= cajaKb.y, "el teclado no tapa la casilla que se llena");
      await m.tap('.kb [data-kb="ocultar"]');
      await m.tap("#ir-edad");
      await m.waitForSelector(".kb:not([hidden])");
      for (const k of ["6", "3"]) await m.tap(`.kb [data-kb="${k}"]`);
      await m.tap('.kb [data-kb="ocultar"]');
      await m.selectOption("#ir-cat", "Enfermedades respiratorias");
      await m.fill("#ir-cod", "CP-E2E-1"); // 13-dic-2026: sin RUT, el ingreso pide un código o ficha
      await m.tap('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await m.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 18")');
      await pronto(async () => { assert.match(await m.textContent(".banda .l1"), /TET 7,5 · 22 cm/); });
      await pronto(async () => { assert.equal(await m.inputValue("#in-modo"), "ACVC", "el control de ingreso con TET parte en volumen control"); });
      await movil.close();
    });

    await prueba("guardar incompleto dice que falta y lleva a la pestana correcta", async () => {
      await cel.fill("#in-sas", "3");
      await pronto(async () => { assert.match(await cel.textContent('.fila:has(#in-sas)'), /Sedado/, "al lado del numero aparece la descripcion del SAS"); });
      await cel.click("#btn-guardar-control");
      await pronto(async () => { assert.match(await aviso(), /Falta:.*FC.*SpO₂/); });
      await cel.waitForTimeout(500);
      await pronto(async () => { assert.match(await cel.textContent("[role=tab][aria-selected=true]"), /Control/, "lleva a la hoja donde falta el dato"); });
      await pronto(async () => { assert.equal(await cel.evaluate(() => document.activeElement.id), "in-fc", "y deja el cursor en la FC"); });
      await cel.click('button:has-text("Rellenar signos de ejemplo")');
      // 25-nov-2026: «guardar y firmar APK»: sin APK del turno, al guardar se firma sola y se avisa.
      await cel.click("#btn-guardar-control");
      await cel.waitForTimeout(500);
      await pronto(async () => { assert.match(await aviso(), /Guardado UCI-01.*APK firmada\./); });
      await cel.waitForSelector('article[aria-label^="Cama"]');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
    });

    await prueba("el control es solo control: secreciones al final (también ventilado), sin auscultación ni eventos; la APK queda firmada", async () => {
      // Cama 1 está en VM: igual lleva secreciones, tos y deglución al final del control.
      await pronto(async () => { assert.equal(await cel.locator('section[aria-label="Secreciones, tos y deglución"]').count(), 1); });
      await pronto(async () => { assert.equal(await cel.locator("#in-auscultacion").count(), 0, "la auscultación salió"); });
      await pronto(async () => { assert.deepEqual(await cel.locator(".ph-tabs [role=tab]").allTextContents(), ["Control", "APK"], "sin pestaña Eventos"); });
      await cel.selectOption("#in-secreciones", "MUCOPURULENTA_TINTE_HEMATICO");
      await cel.selectOption("#in-cantidad", "MODERADA");
      // 29-nov-2026: bajo las secreciones, el ventilador de la cama; se anota en la ronda, no en la sábana.
      await cel.waitForFunction(() => document.querySelectorAll("#in-ventilador option").length > 2);
      const deBodega = await cel.locator("#in-ventilador option").evaluateAll((o) => o.map((x) => [x.value, x.textContent]).find(([, t]) => / · Bodega$/.test(t))?.[0]);
      assert.ok(deBodega, "la lista ofrece los ventiladores de bodega");
      await cel.selectOption("#in-ventilador", deBodega);
      await cel.waitForSelector(`.toast-app:has-text("${deBodega} queda en Cama 1 en uso")`);
      await pronto(async () => { assert.match((await cel.locator(".toast-app").allTextContents()).join(" "), /Se ve en la ronda/); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-ventilador"), deBodega); });
      await cel.click('[role=tab]:has-text("APK")');
      await pronto(async () => { assert.match(await cel.textContent(".notice.good"), /APK firmada · \d\d\/\d\d\/\d{4} \d\d:\d\d · DM/, "la firmó al guardar, con fecha, hora y siglas"); });
      await cel.click('[role=tab]:has-text("Control")');
      await cel.click('button:has-text("Rellenar signos de ejemplo")');
      if (await cel.locator("#in-sas").count()) await cel.fill("#in-sas", "3");
      await cel.click("#btn-guardar-control");
      await cel.waitForTimeout(500);
      await pronto(async () => { assert.match(await aviso(), /Guardado UCI-01/); });
      await pronto(async () => { assert.doesNotMatch(await aviso(), /APK firmada/, "la segunda vez ya no la firma de nuevo"); });
      await cel.waitForSelector('article[aria-label^="Cama"]');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
    });

    await prueba("el control siguiente hereda ajustes e infusiones, pero no las lecturas ni la APK ya firmada", async () => {
      await cel.click('[role=tab]:has-text("Control")');
      await pronto(async () => { assert.equal(await cel.inputValue("#in-fc"), ""); });
      await pronto(async () => { assert.ok(!(await cel.getAttribute("#in-fc", "placeholder")), "nada pre-rellenado"); });
      // «Último: x» (Diego, 7-dic-2026): la lectura anterior se ve como referencia, sin rellenar la casilla.
      await pronto(async () => { assert.match(await cel.textContent('.fila:has(#in-fc) .previo'), /^Último: \d+$/); });
      await pronto(async () => { assert.match(await cel.textContent('.fila:has(#in-pas) .previo'), /^Último: \d+\/\d+$/); });
      if (process.env.FOTO_ULTIMO) { await cel.locator('.fila:has(#in-fc)').scrollIntoViewIfNeeded(); await cel.screenshot({ path: process.env.FOTO_ULTIMO }); }
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.03"); });
      await cel.click('button[aria-label="Subir Noradrenalina"]');
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.04", "▲ sube un paso"); });
      await cel.click('button[aria-label="Bajar Noradrenalina"]');
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.03", "▼ baja un paso"); });
      await cel.click('[role=tab]:has-text("APK")');
      await pronto(async () => { assert.ok((await cel.locator(".notice.good").count()) >= 1, "la APK del turno sigue vigente"); });
    });

    await prueba("prono: al iniciarlo, la monitorización muestra la posición; «Supinar» desde ahí registra el evento", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Eventos")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Eventos · Cama 1")');
      await cel.click('button:has-text("Iniciar prono")');
      await cel.click('button:has-text("Registrar")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 1")');
      await cel.waitForSelector('section[aria-label="Posición"]');
      await pronto(async () => { assert.match(await cel.textContent('section[aria-label="Posición"] .chip-prono'), /Prono desde \d\d:\d\d/); });
      await cel.click('section[aria-label="Posición"] button:text-is("Supinar")');
      await cel.click('[role=alertdialog][aria-label="Supinar"] button:text-is("Supinar")');
      await cel.waitForSelector('.toast-app:has-text("Supinado a las")');
      await cel.waitForSelector('section[aria-label="Posición"]', { state: "detached" });
    });

    await prueba("Eventos desde la tarjeta: una autoextubacion cambia la via aerea y lleva al control post evento", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-02"] button:has-text("Eventos")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Eventos · Cama 2")');
      await cel.click('button:has-text("Autoextubación")');
      const opciones = await cel.locator("#evf-disp option").allTextContents();
      assert.ok(opciones.includes("Reintubación inmediata"), "la autoextubacion puede terminar en reintubacion inmediata: " + opciones.join(" | "));
      await cel.fill("#evf-txt", "tracciona el TET durante el aseo");
      await cel.click('button:has-text("Registrar")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")');
      await pronto(async () => { assert.match(await aviso(), /Evento registrado: Autoextubación\. Sigue con su monitorización/); });
      await pronto(async () => { assert.match(await cel.textContent(".banda"), /Vía aérea natural/); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-modo"), "CNAF", "el control parte en el dispositivo con que quedo (CNAF)"); });
      const modos = await cel.locator("#in-modo option").evaluateAll((os) => os.map((o) => o.value));
      assert.ok(!modos.includes("ACVC") && !modos.includes("CPAP_PS"), "con via natural no se ofrecen modos de VM: " + modos.join(","));
      await pronto(async () => { assert.equal(await cel.locator("#in-hora-evento").count(), 0, "extubar no es una desvinculacion"); });
      await pronto(async () => { assert.equal(await cel.locator('section[aria-label="Secreciones, tos y deglución"]').count(), 1, "sin tubo se evaluan secreciones, tos y deglucion"); });
    });

    await prueba("intubar desde Eventos pide el tubo, los cm en la arcada, la talla y el sexo, y lleva al control", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-02"] button:has-text("Eventos")');
      // Con via aerea natural no hay cambios de HME, HEPA ni TrachCare, ni el cuadro de filtros.
      for (const t of ["Cambio de filtro HME", "Cambio de TrachCare", "Cambio de filtro HEPA", "Extubación fuera de protocolo", "Traqueostomía", "Ajustar posición del tubo", "Autoextubación", "Iniciar prono"]) assert.equal(await cel.locator(`button:has-text("${t}")`).count(), 0, t);
      await pronto(async () => { assert.equal(await cel.locator('h3:text-is("Filtros y circuito")').count(), 0); });
      // Ya se extubo (autoextubacion): lo que se ofrece es una REintubacion.
      await pronto(async () => { assert.equal(await cel.locator('.evgrid button:text-is("Intubación")').count(), 0); });
      await cel.click('.evgrid button:text-is("Reintubación")');
      await pronto(async () => { assert.equal(await cel.inputValue("#evf-talla"), "162", "la talla del paciente viene puesta"); });
      await cel.click('button:text-matches("^Registrar( y monitorizar ›)?$")');
      await pronto(async () => { assert.match(await aviso(), /Falta el calibre/); });
      await cel.fill("#evf-cal", "7.5");
      await cel.fill("#evf-fij", "22");
      await cel.click('button:text-matches("^Registrar( y monitorizar ›)?$")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")');
      await pronto(async () => { assert.match(await cel.textContent(".banda .l1"), /TET 7\.5 · 22 cm/); });
      // La linea de tiempo junta los eventos y los controles, del mas nuevo al mas antiguo, con fecha y hora.
      await aEventos(2);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
      await pronto(async () => { assert.equal(await cel.locator('.evgrid button:text-is("Reintubación")').count(), 0, "intubado: ya no se ofrece intubar"); });
      await pronto(async () => { assert.equal(await cel.locator('.evgrid button:text-is("Extubación")').count(), 1, "una sola puerta para extubar"); });
      await pronto(async () => { assert.equal(await cel.locator('.evgrid button:text-is("Extubación fuera de protocolo")').count(), 0, "fuera de protocolo se elige dentro de «Extubación»"); });
      // Con TET: cambio de tubo si; lo de la canula (TQT), no.
      for (const t of ["Cambio de cánula", "Decanulación"]) assert.equal(await cel.locator(`.evgrid button:text-is("${t}")`).count(), 0, t);
      const linea = await cel.locator('[aria-label="Línea de tiempo"] li').allTextContents();
      assert.match(linea[0] ?? "", /^hoy \d\d:\d\d\s*Reintubación TET calibre 7\.5/, linea.join(" | "));
      assert.ok(linea.some((x) => /AUTOEXTUBACIÓN, queda en/.test(x)), "la autoextubacion queda en la linea: " + linea.join(" | "));
      assert.ok(linea.some((x) => /Control · ACVC/.test(x)), "los controles tambien");
      await aControl(2);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
    });

    await prueba("corregir un dato mal anotado no crea evento; un cambio de tubo real si, y no es reintubacion", async () => {
      await aEventos(2);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
      const nLinea = await cel.locator('[aria-label="Línea de tiempo"] li').count();
      // Correccion: el colega anoto 7.5 / 22 y era 8.0 / 23.
      await cel.click('[aria-label="Vía aérea actual"] button:has-text("Corregir dato")');
      await cel.fill("#cv-calibre", "8.0");
      await cel.fill("#cv-cm", "23");
      await cel.click('button:has-text("Guardar corrección")');
      await cel.waitForSelector('.toast-app:has-text("No se registró ningún evento")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent('[aria-label="Vía aérea actual"]'), /TET 8\.0 · 23 cm[\s\S]*Corregido por Klgo\.? ?Diego Melo|TET 8\.0 · 23 cm[\s\S]*Corregido por Diego Melo/); });
      await pronto(async () => { assert.equal(await cel.locator('[aria-label="Línea de tiempo"] li').count(), nLinea, "la correccion no aparece como evento"); });
      // Cambio de tubo real: queda en la linea de tiempo con su motivo, sin reintubar.
      await cel.click('.evgrid button:text-is("Cambio de tubo")');
      await pronto(async () => { assert.equal(await cel.inputValue("#evf-cal"), "8.0", "parte con el calibre actual"); });
      await cel.fill("#evf-cal", "7.0");
      await cel.selectOption("#evf-mot", "FUGA");
      await cel.click('button:has-text("Registrar y monitorizar ›")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")');
      await pronto(async () => { assert.match(await cel.textContent(".franja-evento"), /Monitorización del evento: Cambio de tubo/); });
      await cel.waitForSelector('.banda .l1:has-text("TET 7.0 · 23 cm")');
      await aEventos(2);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
      const linea = await cel.locator('[aria-label="Línea de tiempo"] li').allTextContents();
      assert.match(linea[0] ?? "", /Cambio de tubo: TET calibre 7\.0, fijación 23 cm \(fuga\)/, linea.join(" | "));
      await aControl(2);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
    });

    await prueba("un solo boton de extubacion: fuera de protocolo antes de 24 h de VM, PVE despues; sin PVE posible, se extuba fuera de protocolo desde la PVE", async () => {
      // UCI-02 se reintubo recien (menos de 24 h): la tarjeta ofrece la extubacion fuera de protocolo.
      await cel.click('button:has-text("‹ Pacientes")');
      const tarjeta = cel.locator('article[aria-label="Cama UCI-02"]');
      await tarjeta.waitFor();
      await pronto(async () => { assert.equal(await tarjeta.locator('button:has-text("Extubación fuera de protocolo")').count(), 1); });
      await pronto(async () => { assert.equal(await tarjeta.locator('button:has-text("PVE")').count(), 0, "antes de 24 h no se ofrece PVE"); });
      await tarjeta.locator('button:has-text("Extubación fuera de protocolo")').click();
      await cel.waitForSelector("#evf-mot");
      await pronto(async () => { assert.equal(await cel.inputValue("#evf-mot"), "MENOS_24H_VM", "el motivo viene marcado"); });
      const motivos = await cel.locator("#evf-mot option").allTextContents();
      assert.ok(motivos.includes("Agitación psicomotora"), motivos.join(" | "));
      await cel.click('button[aria-label="Volver a eventos"]');
      // UCI-09 (mas de 24 h, en ACVC, ventilacion domiciliaria): la PVE no se puede, pero desde ahi se extuba.
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-09"] button:has-text("Eventos")');
      // «Extubación» abre las cuatro vias del retiro del tubo (Diego, 22-nov-2026).
      await cel.click('.evgrid button:text-is("Extubación")');
      const vias = await cel.locator('[role=dialog][aria-label="Extubación"] .ev-fila').allTextContents();
      ["Extubación con protocolo", "Extubación fuera de protocolo", "Autoextubación", "Extubación accidental"].forEach((t, i) => assert.ok((vias[i] ?? "").startsWith(t), `${i}: ${vias[i]}`));
      assert.equal(vias.length, 4);
      await cel.click('[role=dialog][aria-label="Extubación"] .ev-fila:has-text("Extubación fuera de protocolo")');
      await cel.waitForSelector("#evf-mot");
      await pronto(async () => { assert.equal(await cel.inputValue("#evf-mot"), "", "con mas de 24 h el motivo no viene marcado: se elige"); });
      await pronto(async () => { assert.ok((await cel.locator("#evf-mot option").allTextContents()).includes("Criterio clínico / indicación médica")); });
      await cel.click('[role=dialog] .pie-inf button:text-is("Registrar")');
      await pronto(async () => { assert.match(await aviso(), /Elige por qué fue fuera de protocolo/); });
      await cel.click('button[aria-label="Volver a eventos"]');
      await cel.waitForSelector('[role=dialog]', { state: "detached" });
      const pveBtn = cel.locator('.evgrid button:has-text("PVE"):not(:has-text("no realizada"))');
      await pronto(async () => { assert.match(await pveBtn.textContent(), /último control en CPAP\+PS[\s\S]*fuera de protocolo/); });
      await pveBtn.click();
      await cel.click('button:has-text("No corresponde PVE: extubar fuera de protocolo")');
      const opciones = await cel.locator('[aria-label="Por qué sin PVE"] button').allTextContents();
      // 25-nov-2026: la misma lista que el RCE (se sumaron «dependiente de presión positiva» y «post pabellón»).
      assert.deepEqual(opciones, ["Adecuación del esfuerzo terapéutico", "Ventilación mecánica domiciliaria", "Agitación psicomotora", "Dependiente de presión positiva", "Post pabellón", "Criterio clínico / indicación médica", "Otro motivo"]);
      await cel.click('button:has-text("Registrar extubación fuera de protocolo")');
      await pronto(async () => { assert.match(await cel.textContent("[role=alert]"), /por qué no corresponde PVE/); });
      await cel.click('[aria-label="Por qué sin PVE"] button:text-is("Ventilación mecánica domiciliaria")');
      await cel.click('[aria-label="Queda con"] button:text-is("VMNI")');
      await cel.click('button:has-text("Registrar extubación fuera de protocolo")');
      // 7-dic-2026 (Diego): los controles post extubación son controles NORMALES. Se va al control de siempre,
      // que avisa el momento y, al guardarlo, queda como el inmediato post extubación.
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 9")');
      await pronto(async () => { assert.match(await cel.textContent(".banda"), /Vía aérea natural/); });
      await cel.waitForSelector('.post-extub:has-text("Control post extubación · Extubación")');
      await cel.click('button:has-text("Rellenar signos de ejemplo")');
      if (await cel.locator("#in-sas").count()) await cel.fill("#in-sas", "4");
      if (await cel.locator("#in-vigilia").count()) await cel.selectOption("#in-vigilia", "VIGIL_ALERTA");
      for (const id of ["in-vent-flujo", "in-vent-fio2", "in-vent-peep", "in-vent-ps"]) if (await cel.locator(`#${id}`).count() && !(await cel.inputValue(`#${id}`))) await cel.fill(`#${id}`, id.endsWith("fio2") ? "35" : "8");
      await cel.click("#btn-guardar-control");
      await cel.waitForSelector('.toast-app:has-text("Queda como el control inmediato post extubación")', { timeout: 8000 }).catch(async () => { throw new Error("no se guardó: " + (await cel.locator(".toast-app").allTextContents()).join(" | ")); });
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-09"] button:has-text("Eventos")');
      const linea = await cel.locator('[aria-label="Línea de tiempo"] li').allTextContents();
      assert.ok(linea.some((l) => /Extubación fuera de protocolo \(sin PVE: ventilación mecánica domiciliaria\), queda en/.test(l)), linea.join(" | "));
    });

    await prueba("autoextubacion con reintubacion inmediata: sigue por el mismo camino de la intubacion y lleva al control", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-04"] button:has-text("Eventos")');
      await cel.click('button:has-text("Autoextubación")');
      await cel.fill("#evf-txt", "se retira el TET en agitación");
      await cel.selectOption("#evf-disp", "REINTUBACION_INMEDIATA");
      await cel.click('button:text-matches("^Registrar( y monitorizar ›)?$")');
      await cel.waitForSelector("#evf-cal");
      await pronto(async () => { assert.match(await aviso(), /Ahora registra la reintubación/); });
      await pronto(async () => { assert.match(await cel.textContent("[role=dialog]:has(#evf-cal)"), /Reintubación/); });
      await cel.fill("#evf-cal", "8");
      await cel.fill("#evf-fij", "23");
      await cel.click('button:text-matches("^Registrar( y monitorizar ›)?$")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 4")');
      await pronto(async () => { assert.match(await cel.textContent(".banda .l1"), /TET 8 · 23 cm/); });
      await aEventos(4);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
      const linea = await cel.locator('[aria-label="Línea de tiempo"] li').allTextContents();
      assert.ok(linea.some((x) => /AUTOEXTUBACIÓN con reintubación inmediata/.test(x)), linea.join(" | "));
      await aControl(4);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
    });

    await prueba("PVE como el registro simple: checklist, inicio, termino contrastado, extubacion, post extubacion y falla con reintubacion", async () => {
      await pronto(async () => { assert.equal(await cel.locator('[role=tab]:has-text("PVE")').count(), 0, "sin pestaña PVE en el control"); });
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-06"] button:has-text("PVE")');
      await cel.waitForSelector('section[aria-label="Checklist"]');
      const todos = ["Resolución del cuadro", "Signos de infección", "DVA", "PaFi", "Volumen minuto", "GCS / SAS", "Estab. metab. o vías de corrección", "Hb ≥ 7"];
      // Un criterio no cumple: no hay PVE.
      await cel.click('button:has-text("Registrar checklist")');
      await pronto(async () => { assert.match(await cel.textContent("[role=alert]"), /Marca los 8 criterios/); });
      await cel.locator('[aria-label="Resolución del cuadro"] button:text-is("No cumple")').click();
      for (const n of todos.slice(1)) await cel.locator(`[aria-label="${n}"] button:text-is("Cumple")`).click();
      await cel.click('button:has-text("Registrar checklist")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent(".notice.crit"), /no cumple · Resolución del cuadro/); });
      await pronto(async () => { assert.equal(await cel.locator('button:has-text("Iniciar PVE")').count(), 0, "checklist no apto bloquea la PVE"); });
      // Corregido: los 8 cumplen.
      for (const n of todos) await cel.locator(`[aria-label="${n}"] button:text-is("Cumple")`).click();
      await cel.click('button:has-text("Registrar checklist")');
      await cel.waitForSelector('section[aria-label="Control de inicio"]');
      // Control de inicio: hora real unos minutos antes.
      const real = await cel.evaluate(() => { const d = new Date(Date.now() - 5 * 60_000); return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; });
      for (const [id, val] of [["fc", "82"], ["fr", "18"], ["pas", "122"], ["pad", "70"], ["spo2", "96"], ["gcsO", "4"], ["gcsM", "6"], ["vm", "7"]]) await cel.fill(`#pve-${id}`, val);
      await cel.locator('[aria-label="Trabajo respiratorio"] button:text-is("Sin aumento")').click();
      await cel.fill("#pve-hora", real);
      await cel.click('button:has-text("Iniciar PVE")');
      await cel.waitForSelector('section[aria-label="Control de término"]');
      await pronto(async () => { assert.match(await cel.textContent("#pve-timer"), new RegExp(`desde las ${real} · \\d+ / 30 min`)); });
      // Termino: cada fila muestra el valor de inicio y la diferencia.
      await cel.fill("#pve-fc", "88");
      await pronto(async () => { assert.match(await cel.textContent('.fila:has(#pve-fc)'), /al inicio 82 · \+6/); });
      for (const [id, val] of [["fr", "20"], ["pas", "118"], ["pad", "68"], ["spo2", "95"]]) await cel.fill(`#pve-${id}`, val);
      await cel.click('button:text-is("Tolerada")');
      await cel.waitForSelector('section[aria-label="¿Se extuba?"]');
      const filaFc = await cel.locator('.contraste tr:has-text("Frec. cardiaca")').textContent();
      assert.match(filaFc, /82\s*88\s*\+6/);
      await pronto(async () => { assert.ok((await cel.evaluate(() => document.documentElement.scrollWidth)) <= 391, "el contraste no desborda en 390 px"); });
      // Extubacion programada: con que queda.
      await cel.click('button:has-text("Registrar extubación programada")');
      await pronto(async () => { assert.match(await cel.textContent("[role=alert]"), /Indica con qué queda/); });
      await cel.locator('[aria-label="Queda con"] button:text-is("CNAF")').click();
      await cel.click('button:has-text("Registrar extubación programada")');
      // 7-dic-2026 (Diego, opción A): tras la PVE superada se va al CONTROL normal; el aviso dice qué momento es.
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 6")');
      await cel.waitForSelector('.post-extub:has-text("Control post extubación · Extubación")');
      await pronto(async () => { assert.equal(await cel.locator("#in-hora-evento").count(), 0, "extubar no es una desvinculación"); });
      // La falla se registra como cualquier reintubación, desde Eventos.
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-06"] button:has-text("Eventos")');
      await cel.click('.evgrid button:text-is("Reintubación")');
      await cel.fill("#evf-cal", "7.5");
      await cel.fill("#evf-fij", "21");
      await cel.click('button:text-matches("^Registrar( y monitorizar ›)?$")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 6")');
      await cel.click('button:has-text("‹ Pacientes")');
      await pronto(async () => { assert.match(await cel.textContent('article[aria-label="Cama UCI-06"]'), /TET 7\.5 · 21 cm · TOT 0 d/); });
      await cel.click('article[aria-label="Cama UCI-06"] button:has-text("Monitorización")');
    });

    await prueba("pasar de CPAP+PS a tubo T / HME es una desvinculacion, con su propia hora real", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-06"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
      await cel.selectOption("#in-modo", "TUBO_T");
      const ev = cel.locator(".evento-soporte");
      await pronto(async () => { assert.match(await ev.textContent(), /Desvinculación · de CPAP\+PS a Tubo T \/ HME/); });
      await cel.fill("#in-hora-evento", "00:00");
      await pronto(async () => { assert.match(await ev.textContent(), /Se guarda: (hoy|ayer) 00:00 \(\d\d-\d\d\)|más de 12 h/); });
      await pronto(async () => { assert.match(await ev.textContent(), /no es una PVE/); });
      // Volver a CPAP+PS: ya no hay cambio de soporte.
      await cel.selectOption("#in-modo", "CPAP_PS");
      await pronto(async () => { assert.equal(await cel.locator(".evento-soporte").count(), 0); });
      // Extubar desde el modo (28-nov-2026): con TOT, un modo de vía aérea natural abre la extubación.
      await cel.selectOption("#in-modo", "EXT:CNAF");
      await pronto(async () => { assert.match(await cel.textContent(".extubar-modo"), /Extubación · queda con CNAF/); });
      await pronto(async () => { assert.ok((await cel.locator("#in-ext-motivo option").allTextContents()).some((t) => /Menos de 24 h de VM/.test(t)), "los motivos fuera de protocolo del weaning"); });
      await pronto(async () => { assert.equal(await cel.locator('.extubar-modo button:has-text("Con protocolo")').count(), 1); });
      await cel.selectOption("#in-modo", "CPAP_PS");
      await pronto(async () => { assert.equal(await cel.locator(".extubar-modo").count(), 0, "volver a un modo del tubo deshace la extubación"); });
      // Deja la cama sin guardar: de vuelta a las tarjetas desde cero.
      await cel.reload();
      await cel.waitForSelector('article[aria-label^="Cama"], .ctl-cabeza');
    });

    await prueba("evaluaciones en cinco pestañas: cada bloque cabe en la pantalla, con hora real, botones y correccion del dato previo", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector('article[aria-label="Cama UCI-03"]');
      await pronto(async () => { assert.ok((await cel.evaluate(() => document.documentElement.scrollWidth)) <= 391, "la lista de camas no desborda"); });
      await cel.click('article[aria-label="Cama UCI-03"] button:has-text("Evaluaciones")');
      await pronto(async () => { assert.deepEqual(await cel.locator(".pestanas-ev button").allTextContents(), ["Previa a la UCI", "Conciencia", "Fuerza y función", "PVE y extubación", "Gases", "Imagen"]); });
      for (const p of ["Previa a la UCI", "Conciencia", "Fuerza y función", "PVE y extubación", "Gases", "Imagen"]) {
        await cel.click(`.pestanas-ev button:text-is("${p}")`);
        const sobra = await cel.evaluate(() => { const c = document.querySelector(".cel-cuerpo"); return c ? c.scrollHeight - c.clientHeight : 0; });
        assert.ok(sobra <= 4, `${p}: el bloque cabe sin scroll (sobran ${sobra} px)`);
      }
      // Con TQT (cama 3) no hay PVE, y dice por que.
      await cel.click('.pestanas-ev button:text-is("PVE y extubación")');
      await pronto(async () => { assert.ok(await cel.locator('[data-escala="PVE"]').isDisabled()); });
      await pronto(async () => { assert.match(await cel.textContent('[data-escala="PVE"]'), /Con TQT no hay PVE/); });
      // Tos y deglucion: con TQT aparecen el azul de metileno y la PTT. Hora real, unos minutos antes.
      await cel.click('[data-escala="TOS_DEGLUCION"]');
      await pronto(async () => { assert.equal(await cel.locator('[aria-label="Test de azul de metileno (BDT)"]').count(), 1); });
      await cel.fill("#ev-pcf", "55");
      await cel.locator('[aria-label="Deglución"] button:text-is("Alterada leve")').click();
      const real = await cel.evaluate(() => {
        const d = new Date(Date.now() - 7 * 60_000);
        return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
      });
      await cel.fill("#ev-hora", real);
      await cel.fill("#ev-nota", "Tose al tragar saliva; se mantiene régimen cero");
      await pronto(async () => { assert.match(await cel.textContent(".ev-res"), /Tos ineficaz/); });
      await cel.click('button:has-text("Guardar Tos y deglución")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await aviso(), new RegExp(`Guardado: Tos y deglución: PCF 55 L/min · deglución alterada leve.* · ${real}`)); });
      await pronto(async () => { assert.match(await cel.textContent('[data-escala="TOS_DEGLUCION"]'), /Última: Tos y deglución: PCF 55/); });
      // MRC-ss con botones 0-5: 12 movimientos en 4 = 48, sin DAUCI (el corte es < 48).
      await cel.click('.pestanas-ev button:text-is("Fuerza y función")');
      await cel.click('[data-escala="MRC_SS"]');
      // Como el registro simple: una fila por movimiento con Der. e Izq.
      await pronto(async () => { assert.equal(await cel.locator(".fila.mrc").count(), 6); });
      for (const c of await cel.locator('.fila.mrc input').all()) await c.fill("4");
      await pronto(async () => { assert.match(await cel.textContent(".ev-res"), /MRC-ss 48\/60/); });
      await pronto(async () => { assert.match(await cel.textContent(".ev-res"), /Sin DAUCI/); });
      await cel.click('button:has-text("Guardar MRC-ss")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent('[data-escala="MRC_SS"]'), /MRC-ss 48\/60/); });
      // CAM-ICU (25-nov-2026): el delirio es una evaluación con sus cuatro rasgos.
      await cel.click('.pestanas-ev button:text-is("Conciencia")');
      await cel.click('[data-escala="CAM_ICU"]');
      await cel.locator('[aria-label="¿Se puede evaluar?"] button:text-is("Sí")').click();
      await cel.locator('[aria-label="1. Cambio agudo o curso fluctuante del estado mental"] button:text-is("Sí")').click();
      await cel.locator('[aria-label="2. Inatención (más de 2 errores)"] button:text-is("Sí")').click();
      await cel.locator('[aria-label="3. Nivel de conciencia alterado (SAS distinto de 4)"] button:text-is("No")').click();
      await cel.locator('[aria-label="4. Pensamiento desorganizado"] button:text-is("Sí")').click();
      await pronto(async () => { assert.match(await cel.textContent(".ev-res"), /CAM-ICU positivo/); });
      await cel.click('button:has-text("Guardar CAM-ICU")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent('[data-escala="CAM_ICU"]'), /CAM-ICU positivo/); });
      // 29-nov-2026 (Diego): el S5Q vuelve al celular, junto al CAM-ICU.
      await cel.click('[data-escala="S5Q"]');
      for (const q of ["1. Abra y cierre los ojos", "2. Míreme", "3. Abra la boca y saque la lengua"]) await cel.locator(`[aria-label="${q}"] button:text-is("Sí")`).click();
      for (const q of ["4. Asienta con la cabeza", "5. Levante las cejas cuando yo cuente hasta 5"]) await cel.locator(`[aria-label="${q}"] button:text-is("No")`).click();
      await pronto(async () => { assert.match(await cel.textContent(".ev-res"), /S5Q 3\/5/); });
      await cel.click('button:has-text("Guardar S5Q")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent('[data-escala="S5Q"]'), /S5Q 3\/5/); });
      // 30-nov-2026 (Diego): la gasometría se anota a mano; basta la PaFi.
      await cel.click('.pestanas-ev button:text-is("Gases")');
      await cel.click('[data-escala="GSA"]');
      await cel.fill('[aria-label="PaFi"] input, input[aria-label="PaFi"]', "180").catch(async () => { await cel.locator('label:has-text("PaFi")').locator('xpath=..').locator("input").fill("180"); });
      await pronto(async () => { assert.match(await cel.textContent(".ev-res"), /PaFi 180/); });
      await cel.click('button:has-text("Guardar GSA")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent('[data-escala="GSA"]'), /PaFi 180/); });
      // Fragilidad: dato unico del episodio; volver a registrarla la corrige.
      await cel.click('.pestanas-ev button:text-is("Previa a la UCI")');
      await cel.click('[data-escala="FRAGILIDAD"]');
      await cel.click('button:has-text("Guardar Fragilidad")');
      await pronto(async () => { assert.match(await cel.textContent('[role=alert]'), /Falta: el nivel de fragilidad/); });
      await cel.locator('.ecf button:has-text("Vive con fragilidad leve")').click();
      await cel.click('button:has-text("Guardar Fragilidad")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent('[data-escala="FRAGILIDAD"]'), /Registrado: Fragilidad: ECF 5 .* tocar para corregir/); });
      await cel.click('[data-escala="FRAGILIDAD"]');
      await pronto(async () => { assert.equal(await cel.locator('.ecf button[aria-pressed="true"] .n').textContent(), "5", "reabre con lo registrado"); });
      await cel.locator('.ecf button:has-text("Vive con fragilidad moderada")').click();
      await cel.click('button:has-text("Guardar corrección")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await aviso(), /Corregido: Fragilidad: ECF 6/); });
      // 6-dic-2026: Charlson, APACHE II y SOFA los completa solo el médico: la kinesiología no los ve para registrar.
      await pronto(async () => { assert.equal(await cel.locator('[data-escala="CHARLSON"]').count(), 0, "el kinesiólogo no registra Charlson"); });
      await pronto(async () => { assert.equal(await cel.locator('.pestanas-ev button:has-text("Gravedad")').count(), 0, "ni la pestaña del médico"); });
    });

    await prueba("el cambio de HME queda registrado y el bloqueo neuromuscular vive en las infusiones en curso", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-03"] button:has-text("Monitorización")');
      await cel.click('[role=tab]:has-text("Control")');
      await cel.click(".agregar-inf");
      await pronto(async () => { assert.ok((await cel.locator('.elegir-inf .sub-titulo:text-is("Bloqueo neuromuscular")').count()) === 1, "el BNM se agrega en las infusiones en curso, con la sedacion"); });
      await cel.click('.pie-inf button:text-is("Cancelar")');
      await aEventos(3);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
      await pronto(async () => { assert.ok((await cel.locator('button:has-text("Iniciar bloqueo neuromuscular")').count()) === 0, "ya no esta en Eventos"); });
      await cel.click('button:has-text("Cambio de filtro HME")');
      // La fecha de la etiqueta se escribe a mano (24-nov-2026): sin ella no se guarda.
      await cel.waitForSelector("#evf-fe");
      await pronto(async () => { assert.equal(await cel.inputValue("#evf-fe"), "", "parte vacía"); });
      await pronto(async () => { assert.match(await cel.textContent(".pf-cuerpo"), /Según la hora, la etiqueta de ahora es/); });
      await cel.click('.pie-inf button:text-is("Registrar")');
      await pronto(async () => { assert.match(await aviso(), /Escribe la fecha que pusiste en la etiqueta/); });
      const etiqueta = await cel.evaluate(() => { const d = new Date(); if (d.getHours() >= 20) d.setDate(d.getDate() + 1); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); });
      await cel.fill("#evf-fe", etiqueta);
      await cel.click('.pie-inf button:text-is("Registrar")');
      await cel.waitForTimeout(400);
      await pronto(async () => { assert.match(await cel.textContent(".app-cel"), /Línea de tiempo[\s\S]*Cambio de filtro HME/, "el cambio queda en la linea de tiempo"); });
      await pronto(async () => { assert.equal(await cel.locator('h3:text-is("Filtros y circuito")').count(), 0, "Eventos muestra solo los eventos"); });
    });

    await prueba("un control nuevo hereda solo el modo y la FiO2; los demas ajustes nacen en blanco y se repiten con 'Usar lo anterior'", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
      await pronto(async () => { assert.equal(await cel.inputValue("#in-vent-fio2"), "35", "la FiO2 se hereda"); });
      for (const id of ["peep", "vtProgramado", "frProgramada", "flujo", "ti"]) {
        const n = await cel.locator(`#in-vent-${id}`).count();
        if (n) assert.equal(await cel.inputValue(`#in-vent-${id}`), "", id + " nace en blanco");
      }
      const boton = cel.locator('button:has-text("Usar lo anterior")');
      if (await boton.count()) {
        await boton.click();
        let alguno = false;
        for (const id of ["peep", "vtProgramado", "frProgramada", "flujo", "ti"]) {
          if ((await cel.locator(`#in-vent-${id}`).count()) && (await cel.inputValue(`#in-vent-${id}`)) !== "") alguno = true;
        }
        assert.ok(alguno, "el boton repite los ajustes anteriores");
        await pronto(async () => { assert.equal(await cel.locator('button:has-text("Usar lo anterior")').count(), 0, "una vez usado, ya no hay nada que sugerir"); });
      }
    });

    await prueba("CNAF: flujo, temperatura, FiO2, FR y musculatura accesoria en el mismo cuadro; la SpO2 en CSV", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-05"] button:has-text("Monitorización")');
      await cel.click('[role=tab]:has-text("Control")');
      await cel.selectOption("#in-modo", "CNAF");
      const etiquetas = await cel.locator('section[aria-label="Terapia ventilatoria"] .fila .et').allTextContents();
      await pronto(async () => { assert.equal(await cel.locator('section[aria-label="CSV"] #in-spo2').count(), 1, "la SpO2 va en CSV, como en el registro simple"); });
      for (const e of ["Flujo", "Temperatura", "FiO₂", "FR"]) assert.ok(etiquetas.some((t) => t.startsWith(e)), "falta " + e + " en " + etiquetas.join("|"));
      await pronto(async () => { assert.equal(await cel.locator('section[aria-label="Terapia ventilatoria"] [aria-label="Uso de musculatura accesoria"]').count(), 1); });
      // La temperatura de la CNAF se pide: sin ella no se guarda.
      await cel.click("#btn-guardar-control");
      await pronto(async () => { assert.match(await aviso(), /temperatura de la CNAF/); });
    });

    await prueba("museo: se abre tocando el nombre, muestra los personajes descubiertos y no revela los secretos que faltan", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      // Se entra tocando el nombre del inicio; por ahora solo quien tiene «museo» en la hoja (en la demo, Diego).
      await cel.click('button.hola-museo');
      await cel.waitForSelector(".pk-svg");
      await pronto(async () => { assert.match(await cel.textContent(".paisaje-cel > p"), /\d+ de 15 personajes/); });
      const hueco = cel.locator('.pk-pj.hueco').first();
      if (await hueco.count()) {
        await hueco.click();
        await pronto(async () => { assert.match(await cel.textContent(".pk-ficha"), /Por descubrir/); });
        await pronto(async () => { assert.doesNotMatch(await cel.textContent(".pk-ficha"), /controles|traslado|registrad/i, "un hueco no cuenta el secreto"); });
      }
      await cel.click('nav[aria-label="Navegación"] button:has-text("Pacientes")');
    });

    await prueba("la hoja de registro (antes «sábana») se abre desde la tarjeta de cualquier cama y pasa de cama en cama", async () => {
      // Diego, 21-nov-2026: para la entrega, aunque yo no haya controlado esa cama.
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      const boton = cel.locator('article[aria-label^="Cama"] button[aria-label^="Hoja de registro · "]').first();
      await boton.waitFor();
      // Día de estadía en la tarjeta (25-nov-2026): el día del ingreso es el día 1.
      await pronto(async () => { assert.match(await cel.locator('article[aria-label^="Cama"] .dia-estadia').first().textContent(), /^Día \d+ · $/); });
      const cama = (await boton.getAttribute("aria-label")).replace("Hoja de registro · ", "");
      await boton.click();
      const capa = cel.locator(".sabana-cel[role=dialog]");
      await capa.waitFor();
      await pronto(async () => { assert.equal(await capa.locator(".sabana-cel-cab h2").textContent(), `Hoja de registro · ${cama}`); });
      await pronto(async () => { assert.equal(await capa.locator('[role=tab][aria-selected="true"]').textContent(), "Hoja de registro"); });
      // 6-dic-2026: la consulta por cama trae también Exámenes, Evaluaciones e Historia clínica.
      await pronto(async () => { assert.deepEqual(await capa.locator("[role=tab]").allTextContents(), ["Hoja de registro", "Exámenes", "Evaluaciones", "Historia clínica"]); });
      // 25-nov-2026: el tamaño se cambia con dos dedos o con − / +; el resto de la app no tiene zoom.
      await capa.locator('button[aria-label="Acercar"]').click();
      await pronto(async () => { assert.equal(await capa.locator('button[aria-label="Tamaño normal"]').textContent(), "125 %"); });
      await pronto(async () => { assert.equal(await capa.locator(".sabana-zoom").evaluate((e) => e.style.zoom), "1.25"); });
      await capa.locator('button[aria-label="Tamaño normal"]').click();
      await pronto(async () => { assert.equal(await capa.locator(".sabana-zoom").evaluate((e) => e.style.zoom), "1"); });
      // Con el teléfono girado la sábana sigue entera.
      const vp = cel.viewportSize();
      await cel.setViewportSize({ width: vp.height, height: vp.width });
      await cel.waitForTimeout(200);
      await pronto(async () => { assert.ok(await capa.locator(".sabana-cel-cab h2").isVisible(), "en horizontal se ve la cabecera"); });
      await cel.setViewportSize(vp);
      const sig = capa.locator('button[aria-label^="Cama siguiente"]');
      if (await sig.isEnabled()) {
        await sig.click();
        await pronto(async () => { assert.notEqual(await capa.locator(".sabana-cel-cab h2").textContent(), `Hoja de registro · ${cama}`, "la flecha pasa a otra cama"); });
      }
      // 28-nov-2026: el evento baja en VERTICAL por la columna, atravesando las casillas: la hora no se corre.
      for (let i = 0; i < 18 && !(await capa.locator(".sv-evento").count()); i++) {
        const s2 = capa.locator('button[aria-label^="Cama siguiente"]');
        if (!(await s2.isEnabled())) break;
        await s2.click();
        await cel.waitForTimeout(150);
      }
      if (await capa.locator(".sv-evento").count()) {
        const m = await capa.evaluate((c) => {
          const ev = c.querySelector(".sv-evento"), th = ev.closest("th"), fila = c.querySelector("thead tr:last-child th:not(.con-evento)");
          const cs = getComputedStyle(ev);
          return { alto: Math.round(th.getBoundingClientRect().height), altoOtra: fila ? Math.round(fila.getBoundingClientRect().height) : null, largo: Math.round(ev.getBoundingClientRect().height),
            var: ev.closest("table").style.getPropertyValue("--alto-cuerpo"), maxH: cs.maxHeight, scrollH: ev.scrollHeight, txt: ev.textContent };
        });
        assert.ok(m.altoOtra === null || Math.abs(m.alto - m.altoOtra) <= 2, `la columna con evento mide lo mismo que las otras: ${JSON.stringify(m)}`);
        { const r = await capa.evaluate((c) => { const ev = c.querySelector('.sv-evento'), th = ev.closest('th'); const a = ev.getBoundingClientRect(), b = th.getBoundingClientRect(); return [a.left - b.left, a.top - b.bottom]; }); assert.ok(r[0] >= 0 && r[0] < 10 && r[1] >= 0 && r[1] < 12, 'el rótulo queda pegado a su columna: ' + r); }
        // 29-nov-2026: el primer rótulo puede ser corto («Prono · 18:06»): lo que importa es que se lea entero.
        assert.ok(m.largo >= Math.min(m.scrollH, 100) - 1 && m.largo > 40, `el evento baja por las casillas: ${JSON.stringify(m)}`);
        if (process.env.FOTO_SABANA) { console.log(JSON.stringify(m)); await capa.screenshot({ path: process.env.FOTO_SABANA }); }
      }
      await capa.locator('button[aria-label="Volver"]').click();
      await capa.waitFor({ state: "detached" });
    });

    await prueba("Controles: tocar una tarjeta abre el control en grande, avanza de cama y abre la sabana con ese control destacado; el panel se cierra deslizando a la derecha", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('nav[aria-label="Navegación"] button:has-text("Controles")');
      const tarjeta = cel.locator(".tarjeta-control").first();
      await tarjeta.waitFor();
      const [cama, hora] = (await tarjeta.locator("header b").textContent()).split(" · ");
      // Solo el turno en curso, y de cada cama el ultimo control.
      await pronto(async () => { assert.match(await cel.textContent('[aria-label="Mis controles"]'), /Tu turno (día|noche): el último control/); });
      const camasLista = (await cel.locator(".tarjeta-control header b").allTextContents()).map((t) => t.split(" · ")[0]);
      assert.equal(new Set(camasLista).size, camasLista.length, "una tarjeta por cama: " + camasLista.join("|"));
      await tarjeta.click();
      // Se abre el control en grande, fuera de la lista con scroll (si no, el iPhone instalado se pega).
      const hoja = cel.locator("[role=dialog].ficha-alma");
      await hoja.waitFor();
      await pronto(async () => { assert.match(await hoja.locator(".fa-tit b").textContent(), new RegExp(`${cama} · ${hora}`)); });
      await pronto(async () => { assert.equal(await hoja.evaluate((d) => d.closest(".cel-cuerpo") === null && d.parentElement.classList.contains("app-cel")), true, "la ficha cuelga de .app-cel, no de la lista"); });
      // Fila de acceso rapido a los controles del turno de ese paciente (sugerencia de Alvaro, 20-nov-2026).
      const chips = hoja.locator(".fa-controles button");
      if ((await chips.count()) > 1) {
        await chips.first().click();
        await pronto(async () => { assert.equal(await chips.first().getAttribute("aria-pressed"), "true", "C1 queda marcado"); });
        await pronto(async () => { assert.match(await hoja.locator(".fa-tit b").textContent(), new RegExp(`${cama} · ${(await chips.first().textContent()).replace(/^C1\s*/, "")}`), "la ficha muestra el C1"); });
        await chips.last().click();
      }
      const signos = await hoja.locator(".fa-signos .fa-dato span").allTextContents();
      for (const e of ["FC", "PA", "Glasgow", "SpO₂", "FiO₂"]) assert.ok(signos.some((t) => t.startsWith(e)), "falta " + e + ": " + signos.join("|"));
      const filas = await hoja.locator(".fa-campos li span").allTextContents();
      assert.ok(!filas.includes("SAS"), "el SAS va arriba, no se repite: " + filas.join("|"));
      await pronto(async () => { assert.equal(await hoja.locator(".fa-campos").textContent().then((t) => /en blanco/.test(t)), false, "sin casillas vacías"); });
      const desborde = await hoja.evaluate((d) => [d.scrollHeight - d.clientHeight, d.querySelector(".fa-campos").scrollHeight - d.querySelector(".fa-campos").clientHeight]);
      assert.ok(desborde[0] <= 1 && desborde[1] <= 1, "sin scroll: " + desborde.join(","));
      if (process.env.FOTO_FICHA) { await cel.waitForTimeout(400); await cel.screenshot({ path: process.env.FOTO_FICHA }); }
      await pronto(async () => { assert.equal(await hoja.locator(".fa-cab button").count(), 1, "arriba solo la X: moverse entre camas va abajo"); });
      await pronto(async () => { assert.equal(await hoja.locator('button:has-text("Ver sábana")').count(), 0, "la sábana va solo en las pestañas"); });
      // A la cama siguiente, directo desde el control. Solo hay «Siguiente» con dos camas o mas
      // controladas en el turno en curso: recien cambiado el turno (8:00 o 20:00) puede haber una.
      const sig = hoja.locator('.fa-pie button:has-text("Siguiente")');
      if (camasLista.length > 1 && (await sig.count()) === 0) {
        // La tarjeta tocada es la última cama de la lista (28-nov-2026: la PVE ahora deja su control): se va atrás y se vuelve.
        await pronto(async () => { assert.match(await hoja.locator('.fa-pie button[aria-label="Cama siguiente"]').textContent(), /Última cama/); });
        await hoja.locator('.fa-pie button[aria-label^="Cama anterior"]').click();
        await cel.waitForFunction((c) => !document.querySelector(".ficha-alma .fa-tit b")?.textContent.startsWith(c + " · "), cama);
        await hoja.locator('.fa-pie button:has-text("Siguiente")').click();
        await cel.waitForFunction((c) => document.querySelector(".ficha-alma .fa-tit b")?.textContent.startsWith(c + " · "), cama);
      } else if (camasLista.length > 1) {
        const destino = (await sig.textContent()).replace(/^Siguiente: | ›$/g, "");
        await sig.click();
        await cel.waitForFunction((c) => document.querySelector(".ficha-alma .fa-tit b")?.textContent.startsWith(c + " · "), destino);
        await hoja.locator('.fa-pie button[aria-label^="Cama anterior"]').click();
        await cel.waitForFunction((c) => document.querySelector(".ficha-alma .fa-tit b")?.textContent.startsWith(c + " · "), cama);
      } else {
        await pronto(async () => { assert.equal(await sig.count(), 0, "con una sola cama controlada no se ofrece avanzar"); });
      }
      // 30-nov-2026 (Diego): la sábana se abre desde la tarjeta; dentro del control no hay pestaña «Sábana».
      await pronto(async () => { assert.equal(await hoja.locator('[role=tab]:has-text("Hoja de registro")').count(), 1, "dentro del control hay acceso a la hoja de registro (2-dic-2026)"); });
      await hoja.locator('button[aria-label="Volver"]').click();
      await hoja.waitFor({ state: "detached" });
      // Panel de la cuenta: se cierra deslizando el dedo hacia la derecha.
      await cel.click('[aria-label="Mi cuenta"]');
      const panel = cel.locator('[role=dialog][aria-label="Mi cuenta"]');
      await dedo(panel, "touchstart", 120, 400);
      await dedo(panel, "touchmove", 150, 402);
      await dedo(panel, "touchend");
      await pronto(async () => { assert.equal(await panel.count(), 1, "un arrastre corto lo devuelve a su lugar"); });
      await dedo(panel, "touchstart", 120, 400);
      await dedo(panel, "touchmove", 260, 404);
      await dedo(panel, "touchend");
      await panel.waitFor({ state: "detached" });
      // El boton «atras» del telefono retrocede dentro de la app: cierra la sabana, vuelve del
      // control a Pacientes y, en Pacientes, avisa antes de salir.
      await tarjeta.click();
      await hoja.waitFor();
      await cel.evaluate(() => history.back());
      await hoja.waitFor({ state: "detached" });
      await cel.click('nav[aria-label="Navegación"] button:has-text("Pacientes")');
      await cel.click('article[aria-label="Cama UCI-02"] button:has-text("Monitorización")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")');
      await cel.evaluate(() => history.back());
      await cel.waitForSelector(".inicio-top");
      await pronto(async () => { assert.ok(await cel.locator('article[aria-label^="Cama"]').count() > 0, "volvio a Pacientes"); });
      await cel.evaluate(() => history.back());
      await cel.waitForSelector('.toast-app:has-text("Toca atrás otra vez para salir")');
      await pronto(async () => { assert.ok(await cel.locator(".inicio-top").count() === 1, "el primer atras en Pacientes no sale de la app"); });
      await cel.waitForTimeout(2800);
      await pronto(async () => { assert.equal(await cel.evaluate(() => history.state && history.state.kapta), true, "pasado el aviso, la guardia vuelve"); });
    });

    await prueba("control en grande, peor caso: un control de ACVC con TODOS los campos anotados y un evento cabe sin scroll en 390 x 844 y en 360 x 640", async () => {
      // Se copia el ultimo control registrado y se le anotan todos los campos de ventilacion.
      await cel.evaluate(() => new Promise((listo, falla) => {
        const req = indexedDB.open("upc-pulse");
        req.onerror = () => falla(req.error);
        req.onsuccess = () => {
          const db = req.result;
          const tx = db.transaction(["controles", "eventos"], "readwrite");
          const todos = tx.objectStore("controles").getAll();
          const evs = tx.objectStore("eventos").getAll();
          tx.objectStore("controles").getAll().onsuccess = () => {
            const ultimo = todos.result.sort((a, b) => (a.registradoEn < b.registradoEn ? 1 : -1))[0];
            const ev = evs.result.find((e) => e.episodioId === ultimo.episodioId);
            const largo = {
              ...ultimo, id: "ct-largo", registradoEn: new Date().toISOString(), hora: new Date().toTimeString().slice(0, 5), viaAerea: "TET",
              ...(ev ? { eventoId: ev.id } : {}),
              fc: 112, pas: 138, pad: 74, spo2: 93, sas: 2, glasgow: { ocular: 2, verbal: 1, motora: 5 },
              ventilacion: { ...ultimo.ventilacion, modalidad: "ACVC", asincronico: false, frProgramada: 18, vtProgramado: 450, flujo: 50, ti: 0.9, presion: null, peep: 8, fio2: 40, frTotal: 22,
                vtEspirado: 445, pPico: 28, pPlateau: 22, pMedia: 13, autoPeep: 1, volMinuto: 9.8, ie: 2.5, compliance: 34, temperatura: null, fuga: null, presionMax: null, musculaturaAccesoria: null }
            };
            tx.objectStore("controles").put(largo);
          };
          tx.oncomplete = () => listo();
          tx.onerror = () => falla(tx.error);
        };
      }));
      await cel.reload();
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('nav[aria-label="Navegación"] button:has-text("Controles")');
      await cel.locator(".tarjeta-control").first().click();
      const hoja = cel.locator("[role=dialog].ficha-alma");
      await hoja.waitFor();
      const filas = await hoja.locator(".fa-campos li").count();
      assert.ok(filas >= 15, "el peor caso trae muchas filas: " + filas);
      for (const [w, h] of [[390, 844], [360, 640]]) {
        await cel.setViewportSize({ width: w, height: h });
        await cel.waitForTimeout(300);
        const r = await hoja.evaluate((d) => {
          const lista = d.querySelector(".fa-campos");
          const textos = [...d.querySelectorAll(".fa-campos li b, .fa-campos li span, .fa-dato b")].filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent);
          const altoFila = Math.min(...[...lista.querySelectorAll("li")].map((li) => li.getBoundingClientRect().height));
          return { sobra: d.scrollHeight - d.clientHeight, lista: lista.scrollHeight - lista.clientHeight, altoFila, cortados: textos };
        });
        assert.ok(r.sobra <= 1 && r.lista <= 1, `${w}x${h}: sin scroll (${r.sobra}, ${r.lista})`);
        assert.ok(r.altoFila >= 18, `${w}x${h}: cada fila se puede leer (${r.altoFila.toFixed(1)} px)`);
        assert.deepEqual(r.cortados, [], `${w}x${h}: ningún valor queda cortado`);
        await pronto(async () => { assert.doesNotMatch(await hoja.locator(".fa-signos").textContent(), /NaN|undefined/, "los signos se leen bien"); });
        if (process.env.FOTO_FICHA) await cel.screenshot({ path: process.env.FOTO_FICHA.replace(/\.png$/, `-${w}x${h}.png`) });
      }
      await cel.setViewportSize({ width: 390, height: 844 });
      await hoja.locator('button[aria-label="Volver"]').click();
    });

    await prueba("codigo PCR: parte sin cama desde el +, guarda cada toque, sobrevive a cerrar la app y al final se elige la cama", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('nav[aria-label="Navegación"] button[aria-label="Registrar"]');
      await cel.click('.tile:has-text("Código PCR")');
      await cel.waitForSelector('.cod-cab:has-text("CÓDIGO PCR EN CURSO")');
      await pronto(async () => { assert.match(await cel.textContent(".cod-cab"), /cama al final/); });
      await cel.click('.cod-bt.choque');
      await cel.click('.cod-bt.epi');
      await cel.click('[aria-label="Ritmo actual"] button:text-is("AESP")');
      const bit = cel.locator('[aria-label="Bitácora"]');
      await pronto(async () => { assert.match(await bit.textContent(), /Choque #1 · 200 J · FV/); });
      await pronto(async () => { assert.match(await bit.textContent(), /Epinefrina 1 mg/); });
      await pronto(async () => { assert.match(await cel.textContent(".cod-bt.epi"), /próxima en/); });
      // Se cierra la app a la mitad: al abrirla vuelve al codigo, con lo registrado.
      await cel.waitForTimeout(300);
      await cel.reload();
      await cel.waitForSelector('.cod-cab:has-text("CÓDIGO PCR EN CURSO")');
      await pronto(async () => { assert.match(await cel.textContent('[aria-label="Bitácora"]'), /Ritmo: AESP[\s\S]*Choque #1/); });
      // El boton atras del telefono no saca del codigo.
      await cel.evaluate(() => history.back());
      await cel.waitForTimeout(300);
      await pronto(async () => { assert.equal(await cel.locator(".cod-cab").count(), 1); });
      // Terminar sin ROSC pide confirmacion.
      await cel.click('.cod-pie .fin');
      await cel.click('[role=dialog][aria-label="Terminar sin ROSC"] button:has-text("Seguir con el código")');
      await pronto(async () => { assert.match(await cel.textContent(".cod-cab"), /EN CURSO/); });
      await cel.click('.cod-pie .fin');
      await cel.click('[role=dialog][aria-label="Terminar sin ROSC"] button:has-text("Sí, terminar")');
      await cel.waitForSelector('.cod-cab:has-text("Término sin ROSC")');
      await cel.click("#btn-guardar-pcr");
      await pronto(async () => { assert.match(await aviso(), /Elige la cama/); });
      await cel.click('[aria-label="Cama del paciente"] button:text-is("03")');
      await cel.click("#btn-guardar-pcr");
      await cel.waitForSelector(".inicio-top");
      await pronto(async () => { assert.match(await aviso(), /Código PCR guardado en Cama 3/); });
      await pronto(async () => { assert.match(await cel.textContent('article[aria-label="Cama UCI-03"]'), /Evento sin monitorización/); });
      await cel.click('article[aria-label="Cama UCI-03"] button:has-text("Eventos")');
      await cel.waitForSelector('[aria-label="Línea de tiempo"] li:has-text("Paro cardiorrespiratorio")');
      const linea = await cel.locator('[aria-label="Línea de tiempo"] li').allTextContents();
      assert.ok(linea.some((x) => /Paro cardiorrespiratorio, reanimación \d+ min, sin ROSC, 1 choque/.test(x)), linea.join(" | "));
      await cel.click('button:has-text("‹ Pacientes")');
    });

    await prueba("un evento se puede registrar sin control: queda en la linea de tiempo y no queda pendiente", async () => {
      await cel.click('article[aria-label="Cama UCI-05"] button:has-text("Eventos")');
      await cel.click('.evgrid button:has-text("fibrobroncoscopía")');
      await cel.waitForSelector('button:text-is("Registrar sin control")');
      await pronto(async () => { assert.equal(await cel.locator('button:text-is("Registrar y monitorizar ›")').count(), 1, "también se ofrece seguir al control"); });
      await cel.click('button:text-is("Registrar sin control")');
      await cel.waitForSelector('.toast-app:has-text("Evento registrado sin control")');
      await cel.waitForSelector('[aria-label="Línea de tiempo"] li:has-text("fibrobroncoscop")');
      await pronto(async () => { assert.equal(await cel.locator(".evgrid").count() > 0, true, "se queda en Eventos, no lleva al control"); });
      await pronto(async () => { assert.equal(await cel.locator(".franja-evento").count(), 0, "no queda un evento por monitorizar"); });
      await cel.click('button:has-text("‹ Pacientes")');
      await pronto(async () => { assert.doesNotMatch(await cel.textContent('article[aria-label="Cama UCI-05"]'), /Evento sin monitorización/); });
    });

    await prueba("abrir Monitorización de una cama con un evento sin control liga ese control al evento (sin pasar por Eventos)", async () => {
      // La cama 3 quedo con el PCR sin monitorizar: su control se abre desde la tarjeta.
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-03"] button:has-text("Monitorización")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 3")');
      await pronto(async () => { assert.match(await cel.textContent(".franja-evento"), /Monitorización del evento: Paro cardiorrespiratorio/); });
      await cel.click('button:has-text("‹ Pacientes")');
    });

    await prueba("dictado por voz: apagado por defecto, se activa con aviso, la franja deja ver el formulario, lo dudoso se resuelve y solo se aplica lo revisado", async () => {
      // Micrófono simulado: la prueba «dice» el texto que entregaría el reconocedor del teléfono.
      await cel.addInitScript(() => {
        window.SpeechRecognition = class {
          constructor() { window.__reco = this; }
          start() { window.__recoActivo = true; }
          stop() { window.__recoActivo = false; this.onend && this.onend(); }
          abort() { window.__recoActivo = false; }
        };
        window.__decir = (t) => {
          const res = [{ transcript: t }];
          res.isFinal = true;
          window.__reco.onresult({ resultIndex: 0, results: [res] });
        };
      });
      await cel.reload();
      await cel.waitForSelector(".inicio-top");
      // Apagado: en el control no hay micrófono.
      await cel.click('article[aria-label="Cama UCI-02"] button:has-text("Monitorización")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")');
      await pronto(async () => { assert.equal(await cel.locator('button[aria-label="Dictar por voz"]').count(), 0, "nace apagado"); });
      await cel.click('button:has-text("‹ Pacientes")');
      // Se activa en la cuenta, después de leer el aviso.
      await cel.click('[aria-label="Mi cuenta"]');
      await cel.click('[role=switch][aria-label="Dictado por voz"]');
      await pronto(async () => { assert.match(await cel.textContent('[role=dialog][aria-label="Antes de activar el dictado"]'), /sale del celular/); });
      await cel.click('button:has-text("Activar en este celular")');
      await pronto(async () => { assert.equal(await cel.getAttribute('[role=switch][aria-label="Dictado por voz"]', "aria-checked"), "true"); });
      await cel.click('[role=dialog][aria-label="Mi cuenta"] button[aria-label="Cerrar"]');
      await cel.waitForSelector('[role=dialog][aria-label="Mi cuenta"]', { state: "detached" });
      await cel.click('article[aria-label="Cama UCI-02"] button:has-text("Monitorización")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")');
      const fcAntes = await cel.inputValue("#in-fc");
      await cel.click('button[aria-label="Dictar por voz"]');
      await cel.waitForSelector('.barra-dictado');
      await cel.evaluate(() => window.__decir("frecuencia cardíaca 93, presión arterial 94 sobre 53, noradrenalina cero coma cero uno, PEEP ocho, PIP 24, saturación 94"));
      // Mientras se escucha: guía y valores en gris junto a cada casilla, sin escribirlas.
      await cel.waitForSelector('.voz-guia .ok:has-text("FC 93")');
      await pronto(async () => { assert.match(await cel.textContent('[data-voz="fc"] .voz-fantasma'), /93/); });
      await pronto(async () => { assert.match(await cel.textContent('[data-voz="pa"] .voz-fantasma'), /94\/53/); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-fc"), fcAntes, "lo oído no se escribe todavía"); });
      await pronto(async () => { assert.equal(await cel.locator(".barra-dictado.velo-inicio, .barra-dictado [role=dialog]").count(), 0, "la escucha no tapa el formulario con una ventana"); });
      // Revisión: «PIP» es PEEP; dicha con dos valores distintos, hay que elegir.
      await cel.click("#btn-voz-revisar");
      const rev = cel.locator('[role=dialog][aria-label="Revisa lo dictado"]');
      await rev.waitFor();
      await pronto(async () => { assert.match(await cel.textContent("#btn-voz-aplicar"), /Falta resolver 1/); });
      await pronto(async () => { assert.equal(await cel.isDisabled("#btn-voz-aplicar"), true); });
      await rev.locator('[role=group][aria-label*="PEEP con valores distintos"] button:text-is("24")').click();
      await cel.click("#btn-voz-aplicar");
      await rev.waitFor({ state: "detached" });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-fc"), "93"); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-pas"), "94"); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-pad"), "53"); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-spo2"), "94"); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-vent-peep"), "24"); });
      await pronto(async () => { assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0,01", "la infusión dictada queda en curso con su dosis"); });
      await pronto(async () => { assert.match(await cel.textContent(".voz-aviso"), /5 datos dictados/); });
      // Deshacer deja todo como estaba; nada se guardó.
      await cel.click('.voz-aviso button:has-text("Deshacer")');
      await pronto(async () => { assert.equal(await cel.inputValue("#in-fc"), fcAntes); });
      await pronto(async () => { assert.equal(await cel.locator(".voz-aviso").count(), 0); });
      // Se apaga y se vuelve a encender desde el menú sin repetir el aviso; queda apagado para el resto.
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('[aria-label="Mi cuenta"]');
      await cel.click('[role=switch][aria-label="Dictado por voz"]');
      await pronto(async () => { assert.equal(await cel.getAttribute('[role=switch][aria-label="Dictado por voz"]', "aria-checked"), "false"); });
      await cel.click('[role=switch][aria-label="Dictado por voz"]');
      await pronto(async () => { assert.equal(await cel.locator('[role=dialog][aria-label="Antes de activar el dictado"]').count(), 0, "el aviso se lee una sola vez"); });
      await pronto(async () => { assert.equal(await cel.getAttribute('[role=switch][aria-label="Dictado por voz"]', "aria-checked"), "true"); });
      await cel.click('[role=switch][aria-label="Dictado por voz"]');
      await cel.click('[role=dialog][aria-label="Mi cuenta"] button[aria-label="Cerrar"]');
      await cel.waitForSelector('[role=dialog][aria-label="Mi cuenta"]', { state: "detached" });
    });

    console.log("Kaptus administración (PC)");
    const pc = await ctx.newPage();
    vigilar(pc);
    await pc.setViewportSize({ width: 1280, height: 900 });
    await pc.goto(URL + "#estacion");

    await prueba("la estación quedó solo como administración: llaves, enlace de los celulares, clave y respaldo APK", async () => {
      await pc.waitForSelector("text=Kaptus · Administración");
      await pronto(async () => { assert.equal(await pc.locator('[role=tab]:has-text("Tablero")').count(), 0, "el tablero vive en el RCE"); });
      await pronto(async () => { assert.equal(await pc.locator('[role=tab]:has-text("Para ALMA")').count(), 0, "la evolución vive en el RCE"); });
    });

    await prueba("ingreso rapido a pie de cama: el celular ingresa; nombre y RUT opcionales van al RCE", async () => {
      // Se libera la cama 18 desde el celular (si estaba ocupada) y se ingresa de nuevo.
      await cel.reload();
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector('article[aria-label="Cama UCI-18"]');
      if (await cel.locator('article[aria-label="Cama UCI-18"] button.btn-egresar').count()) {
        await cel.click('article[aria-label="Cama UCI-18"] button.btn-egresar');
        await cel.waitForSelector("#evf-dest");
        await cel.selectOption("#evf-dest", "Medicina");
        await cel.click('button:text-is("Confirmar egreso")');
        await cel.waitForSelector('.toast-app:has-text("dada de alta")');
        if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      }
      await cel.waitForSelector("article.cama-sin");
      // Libres: la 18 y, para Diego, las 2 camas de prueba (23-nov-2026).
      await pronto(async () => { assert.equal(await cel.locator("article.cama-sin").count(), 3, "la cama libre y las 2 de prueba, en su lugar de la lista"); });
      await pronto(async () => { assert.match(await cel.textContent('article.cama-sin >> nth=0'), /Cama 18[\s\S]*Sin ingreso/); });
      await pronto(async () => { assert.match(await cel.textContent('article.cama-sin >> nth=1'), /Cama de prueba 1/); });
      await cel.click('button[aria-label="Ingresar Cama 18"]');
      await pronto(async () => { assert.equal(await cel.locator('.fondo-flotante form[role=dialog][aria-label="Ingreso Cama 18"]').count(), 1, "el ingreso abre en una ventana flotante"); });
      await pronto(async () => { assert.equal(await cel.locator('article.cama-sin form').count(), 0, "el ingreso no se abre dentro de la lista de camas"); });
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await pronto(async () => { assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] [role=alert]'), /sexo/); });
      await cel.locator('[aria-label="Sexo"] button:text-is("Mujer")').click();
      await cel.fill("#ir-talla", "160");
      await pronto(async () => { assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] .notice.acc'), /Peso ideal 52,4 kg · Vt 6 ml\/kg 315 · 7 ml\/kg 365 · 8 ml\/kg 420 ml/); });
      await cel.locator('[aria-label="Vía aérea"] button:text-is("TET")').click();
      await cel.fill("#ir-cal", "7");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await pronto(async () => { assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] [role=alert]'), /arcada/); });
      await cel.fill("#ir-cm", "21");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await pronto(async () => { assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] [role=alert]'), /Falta la edad/); });
      await cel.fill("#ir-edad", "52");
      await pronto(async () => { assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"]'), /tramo del REM \(50–54 años\)/); });
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await pronto(async () => { assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] [role=alert]'), /diagnóstico REM/); });
      await cel.selectOption("#ir-cat", "Enfermedades respiratorias");
      await cel.fill("#ir-cod", "CP-E2E-2"); // 13-dic-2026: sin RUT, el ingreso pide un código o ficha
      // 28-nov-2026: la identificación es opcional y va al RCE; un RUT con el dígito malo no deja guardar.
      await cel.fill("#ir-nom", "Paciente Prueba Dieciocho");
      await cel.fill("#ir-rut", "12.345.678-0");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await pronto(async () => { assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] .notice.crit'), /RUT/); });
      await cel.fill("#ir-rut", "11.111.111-1");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 18")');
      await cel.waitForSelector('.toast-app:has-text("Ingresado también en el RCE")');
      await pronto(async () => { assert.match(await cel.textContent(".banda .l1"), /TET 7 · 21 cm/); });
      await pronto(async () => { assert.match(await cel.textContent(".banda .l2"), /PI 52,4 kg/); });
    });

    console.log("Sin conexion y en pantalla de celular");
    await prueba("la app se instala como PWA y funciona sin conexion", async () => {
      await cel.evaluate(() => navigator.serviceWorker.ready);
      await cel.reload();
      await cel.evaluate(() => navigator.serviceWorker.ready);
      await ctx.setOffline(true);
      await cel.reload();
      await cel.waitForSelector('article[aria-label^="Cama"]', { timeout: 8000 });
      await pronto(async () => { assert.match(await cel.textContent(".cel-top"), /Sin señal/); });
      await pronto(async () => { assert.match(await cel.textContent('article[aria-label="Cama UCI-01"] header'), /Cama 1/); });
      await ctx.setOffline(false);
    });

    await prueba("iPhone: en Safari el enlace se queda en la dirección (la app instalada nace conectada); ya instalada se borra; sin conectar pide pegarlo", async () => {
      const iphoneUA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1";
      const enlace = "#config?u=" + encodeURIComponent("https://script.google.com/macros/s/AKfyPRUEBA/exec") + "&a=llave_prueba";
      const manifiesto = await (await cel.request.get(URL + "manifest.webmanifest")).json();
      assert.equal(manifiesto.start_url, undefined, "sin start_url: al instalar se usa la dirección con el enlace");
      const safari = await navegador.newContext({ viewport: { width: 390, height: 844 }, userAgent: iphoneUA, isMobile: true, hasTouch: true });
      const ps = await safari.newPage();
      await ps.goto(URL + enlace);
      await ps.waitForTimeout(1500);
      assert.match(ps.url().replace(/^[^#]*/, ""), /^#config\?u=/, "en Safari el enlace queda en la dirección");
      await safari.close();
      const instalada = await navegador.newContext({ viewport: { width: 390, height: 844 }, userAgent: iphoneUA, isMobile: true, hasTouch: true });
      await instalada.addInitScript(() => Object.defineProperty(navigator, "standalone", { get: () => true }));
      const pi = await instalada.newPage();
      await pi.goto(URL + enlace);
      await pi.waitForTimeout(1500);
      assert.equal(pi.url().includes("#config"), false, "ya instalada, el enlace se borra de la barra");
      await instalada.close();
      const sinConectar = await navegador.newContext({ viewport: { width: 390, height: 844 }, userAgent: iphoneUA, isMobile: true, hasTouch: true });
      await sinConectar.addInitScript(() => Object.defineProperty(navigator, "standalone", { get: () => true }));
      const pn = await sinConectar.newPage();
      await pn.goto(URL);
      await pn.waitForTimeout(1200);
      const texto = await pn.textContent("body");
      if (/Falta conectar/.test(texto)) assert.match(texto, /pégalo aquí/);
      await sinConectar.close();
    });

    await prueba("ninguna pantalla desborda horizontalmente en un celular de 390 px", async () => {
      for (const ruta of ["#celular", "#estacion"]) {
        await cel.goto(URL + ruta);
        await cel.waitForTimeout(400);
        const ancho = await cel.evaluate(() => document.documentElement.scrollWidth);
        assert.ok(ancho <= 391, `${ruta} mide ${ancho}px`);
      }
    });

    await prueba("entrar con huella: se ofrece una vez, exige verificar al usuario y abre solo la sesion de esa persona", async () => {
      const c = await contextoConHuella({ viewport: { width: 390, height: 844 } });
      const m = await c.newPage();
      vigilar(m);
      // Lector de huella virtual (como el del telefono).
      const cdp = await c.newCDPSession(m);
      await cdp.send("WebAuthn.enable");
      const { authenticatorId } = await cdp.send("WebAuthn.addVirtualAuthenticator", {
        options: { protocol: "ctap2", transport: "internal", hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true }
      });
      await m.goto(URL + "#celular");
      await m.waitForSelector("#rut");
      await pronto(async () => { assert.equal(await m.locator('[aria-label="Entrar con huella"]').count(), 0, "sin huella activada no aparece el boton"); });
      await m.fill("#rut", "diego.melo@demo.upc");
      await m.fill("#pin", "kine");
      await m.click("button[type=submit]");
      await m.waitForSelector("text=¿Entrar con tu huella en este celular?");
      await m.click('button:has-text("Usar mi huella")');
      await m.waitForSelector("text=¿Cuáles son tus camas hoy?");
      const { credentials } = await cdp.send("WebAuthn.getCredentials", { authenticatorId });
      assert.equal(credentials.length, 1, "el telefono guardo una llave de acceso");
      // Sale y vuelve a entrar: solo con la huella.
      await m.reload();
      await m.click('[aria-label="Mi cuenta"]');
      await m.click('button:has-text("Cerrar sesión")');
      await m.waitForSelector('button:has-text("Entrar con huella · Diego Melo")');
      await m.click('button:has-text("Entrar con huella")');
      await m.waitForSelector("text=¿Cuáles son tus camas hoy?");
      // Si el telefono no verifica a la persona (solo un toque), no abre.
      await m.reload();
      await m.click('[aria-label="Mi cuenta"]');
      await m.click('button:has-text("Cerrar sesión")');
      await cdp.send("WebAuthn.setUserVerified", { authenticatorId, isUserVerified: false });
      await m.click('button:has-text("Entrar con huella")');
      await m.waitForSelector("[role=alert]");
      await pronto(async () => { assert.equal(await m.locator("text=¿Cuáles son tus camas hoy?").count(), 0, "sin verificar no abre"); });
      // Quitarla deja solo la contrasena; y quien dijo «Ahora no» no vuelve a ver la oferta.
      await m.click('button:has-text("Quitar")');
      await m.waitForSelector('[aria-label="Entrar con huella"]', { state: "detached" });
      await m.fill("#rut", "karen.gonzalez@demo.upc");
      await m.fill("#pin", "kine");
      await m.click("button[type=submit]");
      await m.click('button:has-text("Ahora no")');
      await m.waitForSelector("text=¿Cuáles son tus camas hoy?");
      await m.reload();
      await m.click('[aria-label="Mi cuenta"]');
      await m.click('button:has-text("Cerrar sesión")');
      await m.fill("#rut", "karen.gonzalez@demo.upc");
      await m.fill("#pin", "kine");
      await m.click("button[type=submit]");
      await m.waitForSelector("text=¿Cuáles son tus camas hoy?");
      await c.close();
    });

    await prueba("Médico UCI: tarjetas por cama con R1/R2/R3, hoja de registro, exámenes, historia y sus tres escalas; nada de kinesiología", async () => {
      // 30-nov-2026 (Diego): «que no sea el acceso enredado de antes». La misma vista en el celular y en el PC.
      for (const viewport of [{ width: 390, height: 844 }, { width: 1366, height: 820 }]) {
        const c = await navegador.newContext({ viewport, hasTouch: viewport.width < 500 });
        const m = await c.newPage();
        vigilar(m);
        await m.goto(URL + "#celular");
        await m.fill("#rut", "medico.uci@demo.upc");
        await m.fill("#pin", "kine");
        await m.click("button[type=submit]");
        // 6-dic-2026 (Diego): parte en las tarjetas por cama, como el kinesiólogo; la lista de pacientes solo en el RCE.
        await m.waitForSelector(".vista-medico .tarjeta-medico");
        await pronto(async () => { assert.equal(await m.locator(".ld-med").count(), 0, "sin la lista de pacientes en el celular"); });
        await pronto(async () => { assert.equal(await m.locator('button:has-text("Lista del día para imprimir")').count(), 0, "sin imprimir la lista"); });
        await pronto(async () => { assert.equal(await m.locator("text=¿Cuáles son tus camas hoy?").count(), 0, "no pregunta sus camas"); });
        await pronto(async () => { assert.equal(await m.locator('nav[aria-label="Navegación"]').count(), 0, "sin barra de navegación"); });
        await pronto(async () => { assert.match(await m.locator(".tarjeta-medico .ficha-medico").first().textContent(), /Ingreso \d\d-\d\d-\d{4}/, "fecha de ingreso a la vista"); });
        await m.click('[aria-label="Mi cuenta"]');
        for (const t of ["Mis camas de hoy", "Ayuda y tutorial", "Dictado por voz", "Monitoreo"]) assert.equal(await m.locator(`aside[aria-label="Mi cuenta"] :text("${t}")`).count(), 0, "sin " + t);
        await m.click(".velo-inicio", { position: { x: 5, y: 5 } });
        await m.locator(".velo-inicio").waitFor({ state: "detached" });
        // 6-dic-2026: tarjetas por cama. Cada tarjeta tiene sus cuatro accesos y nada de la kinesiología ni de ALMA.
        const tarjeta = m.locator(".tarjeta-medico").first();
        for (const t of ["Hoja de registro", "Laboratorio", "Escalas", "Historia"]) assert.equal(await tarjeta.locator(`button:has-text("${t}")`).count(), 1, "con " + t);
        // 7-dic-2026 (Diego): Hoja de registro primero; la Historia donde estaba la hoja; sin APK.
        await pronto(async () => { assert.deepEqual((await tarjeta.locator(".botones-cama button").allTextContents()).map((t) => t.trim()), ["Hoja de registro", "Laboratorio", "Escalas"]); });
        await pronto(async () => { assert.equal(await m.locator('.tarjeta-medico :text("APK")').count(), 0, "el médico no ve la APK"); });
        if (process.env.FOTO_MEDICO && viewport.width < 500) await m.screenshot({ path: process.env.FOTO_MEDICO });
        // Las alertas del médico: los eventos de kinesiología (sin filtros, TrachCare ni KTM).
        await m.click('[aria-label^="Avisos"]');
        await pronto(async () => { assert.equal(await m.locator('[role=dialog][aria-label="Avisos"] h2').textContent(), "Eventos de kinesiología"); });
        const alertas = await m.locator('[role=dialog][aria-label="Avisos"] .fila-aviso').allTextContents();
        assert.ok(!alertas.some((t) => /HME|filtro|TrachCare|KTM|Terapia física/i.test(t)), alertas.join(" | "));
        if (process.env.FOTO_MEDICO && viewport.width < 500) await m.screenshot({ path: process.env.FOTO_MEDICO.replace(".png", "-alertas.png") });
        await m.click(".velo-inicio", { position: { x: 5, y: 5 } });
        await m.locator(".velo-inicio").waitFor({ state: "detached" });
        for (const t of ["Monitorización", "Eventos", "Dar de alta", "Ingresar"]) assert.equal(await m.locator(`button:has-text("${t}")`).count(), 0, "sin " + t);
        // R1/R2/R3: se elige y se puede cambiar; se siguen viendo TODAS las camas.
        const total = await m.locator(".tarjeta-medico").count();
        await m.click('.mi-r button:text-is("R2")');
        await pronto(async () => { assert.equal(await m.locator('.mi-r button[aria-pressed="true"]').textContent(), "R2"); });
        await pronto(async () => { assert.equal(await m.locator(".tarjeta-medico").count(), total, "el R no esconde camas"); });
        await m.click('.mi-r button:text-is("R1")');
        await pronto(async () => { assert.equal(await m.locator('.mi-r button[aria-pressed="true"]').textContent(), "R1"); });
        // La hoja de registro se abre aunque la cama no tenga controles (estado vacío claro).
        await tarjeta.locator('button:has-text("Hoja de registro")').click();
        const capa = m.locator('[role=dialog][aria-label^="Consulta"]');
        await capa.waitFor();
        await pronto(async () => { assert.deepEqual(await capa.locator("[role=tab]").allTextContents(), ["Hoja de registro", "Laboratorio", "Evaluaciones", "Historia clínica"]); });
        await pronto(async () => { assert.ok((await capa.locator(".sabana-vista, .consulta-vacia").count()) > 0, "hoja de registro o estado vacío"); });
        await pronto(async () => { assert.equal(await capa.locator('[role=tab]:has-text("Control")').count(), 0, "sin «control para ALMA»"); });
        await capa.locator('[role=tab]:text-is("Laboratorio")').click();
        await capa.locator(".examenes-cama").waitFor();
        // 11-dic-2026 (Diego: «lo que necesito que me aparezca primero es la hoja»): al pasar de cama se vuelve a la Hoja de registro.
        const sigMed = capa.locator('.fa-pie button[aria-label^="Cama siguiente"]');
        if (await sigMed.count() && await sigMed.isEnabled()) {
          await capa.locator('[role=tab]:text-is("Historia clínica")').click();
          await sigMed.click();
          await m.waitForTimeout(200);
          await pronto(async () => { assert.equal(await m.locator('[role=dialog][aria-label^="Consulta"] [role=tab][aria-selected="true"]').textContent(), "Hoja de registro", "otra cama parte en la Hoja de registro"); });
          await m.locator('[role=dialog][aria-label^="Consulta"] .fa-pie button[aria-label^="Cama anterior"]').click();
          await m.locator('[role=dialog][aria-label^="Consulta"] [role=tab]:text-is("Laboratorio")').click();
          await m.locator('[role=dialog][aria-label^="Consulta"] .examenes-cama').waitFor();
        }
        if (viewport.width < 500) {
          // Historia clínica: la escribe el médico, queda con su nombre y la hora.
          await capa.locator('[role=tab]:text-is("Historia clínica")').click();
          await capa.locator("textarea").fill("Ingresa por neumonía grave; plan: ventilación protectora.");
          await capa.locator('button:text-is("Guardar")').click();
          await capa.locator(".historia-entrada").first().waitFor();
          await pronto(async () => { assert.match(await capa.locator(".historia-entrada").first().textContent(), /Ingresa por neumonía grave/); });
          await capa.locator('textarea').fill("RUT 12.345.678-5");
          await capa.locator('button:text-is("Guardar")').click();
          await pronto(async () => { assert.match(await capa.locator('[role=alert]').textContent(), /Sin RUT/); });
        }
        await capa.locator('[aria-label="Volver"]').click();
        await capa.waitFor({ state: "detached" });
        if (viewport.width < 500) {
          // Sus tres escalas, y solo esas. Una puntuación incompleta no se guarda.
          await tarjeta.locator('button:has-text("Escalas")').click();
          const ev = m.locator('[role=dialog][aria-label^="Evaluaciones del médico"]');
          await ev.waitFor();
          await pronto(async () => { assert.deepEqual(await ev.locator(".pestanas-ev button").allTextContents(), ["Gravedad y comorbilidad"]); });
          await pronto(async () => { assert.deepEqual(await ev.locator(".ev-item[data-escala]").evaluateAll((xs) => xs.map((x) => x.getAttribute("data-escala"))), ["CHARLSON", "APACHE_II", "SOFA"]); });
          await ev.locator('[data-escala="SOFA"]').click();
          await ev.locator('button:has-text("Guardar SOFA")').click();
          await pronto(async () => { assert.match(await ev.locator("[role=alert]").textContent(), /Falta:/); });
          await ev.locator('button:text-is("Cancelar")').click();
          await ev.locator('[aria-label="Volver"]').click();
        }
        await m.click('[aria-label="Mi cuenta"]');
        await pronto(async () => { assert.match(await m.textContent('aside[aria-label="Mi cuenta"]'), /Médico UCI/); });
        await c.close();
      }
    });
    await prueba("cambiar un paciente de cama: solo a camas libres, y todo lo suyo lo sigue", async () => {
      // Se libera la 16 desde el celular (una cama libre es el unico destino posible).
      await cel.goto(URL + "#celular");
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-16"] button.btn-egresar');
      await cel.waitForSelector("#evf-dest");
      await cel.selectOption("#evf-dest", "Medicina");
      await cel.click('button:text-is("Confirmar egreso")');
      await cel.waitForSelector('.toast-app:has-text("dada de alta")');
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector('article[aria-label="Cama UCI-04"]');
      const antes = await cel.textContent('article[aria-label="Cama UCI-04"]');
      // Las flechas de la tarjeta abren el panel con las camas libres; se elige y se confirma.
      await cel.click('article[aria-label="Cama UCI-04"] button[aria-label="Cambiar de cama · Cama 4"]');
      const panel = cel.locator('[role=dialog][aria-label="Cambiar de cama · Cama 4"]');
      await panel.waitFor();
      const opciones = await panel.locator(".camas-destino button").allTextContents();
      assert.deepEqual(opciones, ["16"], "solo las camas libres: " + opciones.join(" | "));
      await pronto(async () => { assert.match(await panel.locator(".pie-inf .btn.primary").textContent(), /Elige la cama/); });
      await panel.locator('.camas-destino button[data-cama="UCI-16"]').click();
      await pronto(async () => { assert.match(await panel.locator(".pie-inf .btn.primary").textContent(), /Confirmar: Cama 4 → Cama 16/); });
      await panel.locator(".pie-inf .btn.primary").click();
      await panel.waitFor({ state: "detached" });
      await pronto(async () => { assert.match(await aviso(), /aseo terminal/); });
      await cel.waitForSelector('article[aria-label="Cama UCI-16"]');
      assert.equal(
        (await cel.textContent('article[aria-label="Cama UCI-16"]')).replace("Cama 16", "Cama 4"),
        antes,
        "la vía, el tubo, los días de VM y las alertas van con el paciente"
      );
      // La cama que deja queda libre, y el PC muestra al paciente en la nueva.
      await cel.waitForSelector("article.cama-sin");
      await pronto(async () => { assert.equal(await cel.locator('article.cama-sin:has-text("Cama 4")').count(), 1, "la cama que deja queda libre"); });
      // Y vuelve a su cama, también desde el celular.
      await cel.click('article[aria-label="Cama UCI-16"] button[aria-label="Cambiar de cama · Cama 16"]');
      const vuelta = cel.locator('[role=dialog][aria-label="Cambiar de cama · Cama 16"]');
      await vuelta.waitFor();
      await vuelta.locator('.camas-destino button[data-cama="UCI-04"]').click();
      await vuelta.locator(".pie-inf .btn.primary").click();
      await vuelta.waitFor({ state: "detached" });
      await cel.waitForSelector('article[aria-label="Cama UCI-04"]');
    });

    await prueba("kinesiterapia como evento: KTM con nivel (pide el nivel), IMT, educación y PVE no realizada con su razón", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-09"] button:has-text("Eventos")');
      await cel.waitForSelector('section:has(h3:text-is("Kinesiterapia"))');
      await cel.click('.evgrid button:has-text("Terapia física (KTM)")');
      await cel.waitForSelector("#evf-niv");
      await cel.click('button:text-is("Registrar")');
      await pronto(async () => { assert.match(await aviso(), /Elige el nivel/); });
      const niveles = await cel.locator("#evf-niv option").allTextContents();
      assert.equal(niveles.length, 6, "cinco niveles del RCE: " + niveles.join(" | "));
      await cel.selectOption("#evf-niv", "4");
      await cel.click('button:text-is("Registrar")');
      await cel.waitForSelector('.linea-tiempo:has-text("nivel 4")');
      await cel.click('.evgrid button:has-text("IMT")');
      await cel.waitForSelector('.linea-tiempo:has-text("IMT")');
      await cel.click('.evgrid button:has-text("Educación")');
      await cel.selectOption("#evf-a", "FAMILIA");
      await cel.click('button:text-is("Registrar")');
      await cel.waitForSelector('.linea-tiempo:has-text("Educación a la familia")');
      await pronto(async () => { assert.equal(await cel.locator('.evgrid button:has-text("Extubación accidental")').count(), 0, "lo del tubo no se ofrece sin TET"); });
      // PVE no realizada en una cama con TET: siempre con razón.
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Eventos")');
      await pronto(async () => { assert.equal(await cel.locator('.evgrid button:has-text("Extubación accidental")').count(), 1); });
      await cel.click('.evgrid button:has-text("PVE no realizada")');
      await cel.click('button:text-is("Registrar")');
      await pronto(async () => { assert.match(await aviso(), /por qué no se realizó/); });
      // Las del Protocolo de Destete, en dos niveles (25-nov-2026): 3 + 8, más «Otra» y la vacía.
      await pronto(async () => { assert.equal(await cel.locator("#evf-raz option").count(), 13, "las 11 razones del protocolo, «Otra» y la vacía"); });
      await pronto(async () => { assert.deepEqual(await cel.locator("#evf-raz optgroup").evaluateAll((g) => g.map((x) => x.label)), ["No aplica el protocolo (vale para el episodio)", "Criterio de la evaluación diaria (vale para hoy)"]); });
      await cel.selectOption("#evf-raz", "Otra");
      await cel.click('button:text-is("Registrar")');
      await pronto(async () => { assert.match(await aviso(), /Con «Otra», escribe cuál es la razón/); });
      await cel.selectOption("#evf-raz", "Infección activa");
      await cel.click('button:text-is("Registrar")');
      await cel.waitForSelector('.linea-tiempo:has-text("PVE no realizada: Infección activa")');
      await cel.click('button:has-text("‹ Pacientes")');
    });

    await prueba("ronda de equipos: cama por cama, la fecha de la etiqueta manda y el hallazgo le llega al colega a cargo", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('nav[aria-label="Navegación"] button.mas');
      await cel.click('.tile:has-text("Ronda de equipos")');
      await cel.waitForSelector(".ronda-cel");
      // Arriba, todo lo que vence hoy en la unidad (lo que antes se copiaba del cuaderno).
      await pronto(async () => { assert.match(await cel.textContent(".vence-hoy summary"), /Vence hoy en la unidad/); });
      // 25-nov-2026: la ronda ES la sala en 8 bits. Desde la cama se abren filtros y hallazgos.
      await cel.locator('button[aria-label="Sala · Cama 2"]').evaluate((el) => el.scrollIntoView({ block: "center" }));
      await cel.click('button[aria-label="Sala · Cama 2"]');
      await cel.click('[role=dialog][aria-label="Equipo · Cama 2"] button:has-text("iltros y hallazgos")');
      const dlg = cel.locator('[role=dialog][aria-label="Ronda · Cama 2"]');
      await dlg.waitFor();
      // La etiqueta del HME dice hace 4 días: está vencido aunque lo anotado diga otra cosa.
      const hace4 = await cel.evaluate(() => { const d = new Date(); d.setDate(d.getDate() - 4); return d.toISOString().slice(0, 10); });
      await dlg.locator('input[aria-label="Fecha de la etiqueta del Filtro HME"]').fill(hace4);
      await dlg.locator('.ronda-hall:has-text("Filtro HME vencido")').waitFor();
      await dlg.locator('button:has-text("Revisada y volver")').click();
      await dlg.waitFor({ state: "detached" });
      await pronto(async () => { assert.equal(await cel.getAttribute('.sala8-celda:has(button[aria-label="Sala · Cama 2"]) .sala8-casilla', "aria-pressed"), "true"); });
      // Cama 2 es de Diego (01–06): la campana le avisa.
      await cel.click('button.bt-cab[aria-label^="Avisos"]');
      await cel.waitForSelector('[role=dialog][aria-label="Avisos"]');
      await pronto(async () => { assert.match(await cel.textContent('[role=dialog][aria-label="Avisos"]'), /Cama 2 · Ronda[\s\S]*Filtro HME vencido/); });
      // 29-nov-2026 (Diego): en un filtro el aviso dice «Cambiar»; un toque registra el cambio con la etiqueta de hoy.
      const avHme = cel.locator('.aviso-con-cambio:has-text("Cama 2 · Ronda"):has-text("Filtro HME vencido")');
      await pronto(async () => { assert.match(await avHme.locator(".ir").textContent(), /Cambiar/); });
      await avHme.locator(".fila-aviso").click();
      await avHme.locator('button:has-text("Cambiado hoy")').click();
      await cel.waitForSelector('.toast-app:has-text("cambio de filtro HME registrado")');
      await cel.waitForFunction(() => !/Filtro HME vencido/.test(document.querySelector('[role=dialog][aria-label="Avisos"]')?.textContent || ""));
      await cel.click(".velo-inicio", { position: { x: 20, y: 20 } });
      // La sala en 8 bits con el inventario del RCE (25-nov-2026): tocar deja en la sala, otro toque pone
      // en uso o mueve, y «sigue igual» confirma la ronda. Cada toque se guarda (la cola los sube).
      await cel.waitForSelector(".sala8-grilla");
      // Quien tiene camas de atrás (o ninguna elegida) ve la unidad entera y los depósitos; el resto, solo sus camas.
      await pronto(async () => { assert.deepEqual(await cel.locator(".sala8-secs button").allTextContents(), ["Adelante", "Medio", "Atrás", "Bodega", "Equipos médicos", "Préstamos", "Stock"]); });
      // 28-nov-2026 (Diego: «solo se queda hasta Bodega y de Bodega no puedo devolverme»): con el dedo, de
      // Adelante a Stock y de vuelta. Toques reales por CDP (deslizar sobre la sala).
      {
        const cdp = await cel.context().newCDPSession(cel);
        await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 1 });
        // Se desliza a media altura de la PANTALLA (donde cae el dedo), no sobre una tarjeta en particular.
        const y = 560;
        const deslizar = async (desde, hasta) => {
          await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: desde, y }] });
          for (let k = 1; k <= 6; k++) await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: Math.round(desde + ((hasta - desde) * k) / 6), y }] });
          await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
          await cel.waitForTimeout(120);
        };
        const sel = () => cel.locator('.sala8-secs [aria-selected="true"]').textContent();
        const orden = ["Adelante", "Medio", "Atrás", "Bodega", "Equipos médicos", "Préstamos", "Stock"];
        for (let k = 1; k < orden.length; k++) { await deslizar(320, 60); assert.equal(await sel(), orden[k], "deslizando a la izquierda llega a " + orden[k]); }
        for (let k = orden.length - 2; k >= 0; k--) { await deslizar(60, 320); assert.equal(await sel(), orden[k], "deslizando a la derecha vuelve a " + orden[k]); }
        await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: false });
        await cdp.detach();
      }
      await pronto(async () => { assert.equal(await cel.locator(".sala8-cama").count(), 6); });
      await cel.click('button[aria-label="Sala · Cama 4"]');
      const sDlg = cel.locator('[role=dialog][aria-label="Equipo · Cama 4"]');
      await sDlg.waitFor();
      await sDlg.locator('button[aria-label="Agregar · Savina 3"]').click();
      await sDlg.locator('button[aria-label="En la sala · Savina 3"]').waitFor();
      await sDlg.locator('button[aria-label="En la sala · Savina 3"]').click();
      if (await sDlg.locator('.sala8-acciones button:text-is("Poner en uso")').count()) await sDlg.locator('.sala8-acciones button:text-is("Poner en uso")').click();
      await sDlg.locator('button[aria-label="En la sala · Savina 3"] .sala8-uso.si').waitFor();
      // Un segundo equipo y se mueve a otra cama: varios movimientos seguidos.
      await sDlg.locator('.sala8-secs button:text-is("VNI")').click();
      await sDlg.locator('button[aria-label="Agregar · V60 Nº1"]').click();
      await sDlg.locator('button[aria-label="En la sala · V60 Nº1"]').click();
      await sDlg.locator('.sala8-acciones button:text-is("Mover a otra cama")').click();
      await sDlg.locator('.sala8-destinos button:text-is("Cama 5")').click();
      await cel.waitForTimeout(300);
      await pronto(async () => { assert.equal(await sDlg.locator('button[aria-label="En la sala · V60 Nº1"]').count(), 0, "el V60 salió de la cama 4"); });
      // 28-nov-2026: traerlo de vuelta desde OTRA cama pide confirmar («¿Moverlo a Cama 4?»).
      await sDlg.locator('.sala8-secs button:text-is("VNI")').click();
      await pronto(async () => { assert.equal(await sDlg.locator('button[aria-label="Agregar · V60 Nº1"] small').textContent(), "Cama 5", "el celular lo anota en la cama nueva, no en el pasillo"); });
      await sDlg.locator('button[aria-label="Agregar · V60 Nº1"]').click();
      await sDlg.locator('[role=alertdialog][aria-label="Mover V60 Nº1"]').waitFor({ timeout: 4000 });
      await pronto(async () => { assert.match(await sDlg.locator(".mover-aviso").textContent(), /está en Cama 5[\s\S]*¿Moverlo a Cama 4\?/); });
      await sDlg.locator('.mover-aviso button:text-is("Cancelar")').click();
      await pronto(async () => { assert.equal(await sDlg.locator('button[aria-label="En la sala · V60 Nº1"]').count(), 0, "cancelar no lo mueve"); });
      await sDlg.locator('button:has-text("Sigue igual")').click();
      await sDlg.waitFor({ state: "detached" });
      await pronto(async () => { assert.match(await cel.textContent('button[aria-label="Sala · Cama 4"]'), /Savina 3/); });
      await pronto(async () => { assert.equal(await cel.getAttribute('.sala8-celda:has(button[aria-label="Sala · Cama 4"]) .sala8-casilla', "aria-pressed"), "true", "confirmada desde adentro: la casilla queda marcada"); });
      // 28-nov-2026: la casilla confirma desde afuera, sin entrar; el botón del sector confirma las que faltan.
      await cel.click('button[aria-label="Confirmar que sigue igual · Cama 1"]');
      await cel.waitForSelector('.sala8-celda:has(button[aria-label="Sala · Cama 1"]) .sala8-casilla[aria-pressed="true"]');
      await pronto(async () => { assert.equal(await cel.locator('[role=dialog][aria-label="Equipo · Cama 1"]').count(), 0, "la casilla no entra a la cama"); });
      await cel.click(".sala8-sector");
      // Cama libre (25-nov-2026): los ventiladores habitan la cama aunque no haya paciente.
      let libreOk = false;
      for (const secc of ["Adelante", "Medio", "Atrás"]) {
        await cel.click(`.sala8-secs button:text-is("${secc}")`);
        const libre = cel.locator(".sala8-cama.libre").first();
        if (!(await libre.count())) continue;
        await libre.click();
        const lDlg = cel.locator('[role=dialog][aria-label$=" libre"]');
        await lDlg.waitFor();
        await lDlg.locator('button[aria-label^="Agregar · "]').first().click();
        await lDlg.waitFor({ state: "detached" });
        await pronto(async () => { assert.ok(await cel.locator(".sala8-cama.libre canvas.sprite8").count() > 0, "la cama libre muestra su equipo"); });
        libreOk = true; break;
      }
      assert.ok(libreOk, "hay al menos una cama libre para probar");
      // 28-nov-2026: cargar la bodega a mano, prestar con su unidad y la ficha con n.º de serie (Stock).
      await cel.click('.sala8-secs button:text-is("Bodega")');
      await cel.click('button[aria-label="Agregar a bodega"]');
      const bDlg = cel.locator('[role=dialog][aria-label="Agregar a bodega"]');
      await bDlg.waitFor();
      // Ofrece lo que NO está en bodega (el Savina 3 está en la cama 4, en uso: no se puede llevar sin cambiarlo allá).
      await bDlg.locator('button[aria-label="Llevar a bodega · Savina 3"]').click();
      await pronto(async () => { assert.match(await bDlg.locator('[role=alert]').textContent(), /en uso en Cama 4/); });
      await bDlg.locator('button[aria-label="Volver a la sala"]').click();
      await cel.click('.sala8-secs button:text-is("Préstamos")');
      await cel.click('button[aria-label="Agregar a préstamos"]');
      const pDlg = cel.locator('[role=dialog][aria-label="Agregar a préstamos"]');
      await pDlg.waitFor();
      await pronto(async () => { assert.ok(await pDlg.locator('button[aria-label^="Llevar a préstamos · "]').first().isDisabled(), "sin unidad no se presta"); });
      await pDlg.locator("input").fill("Intermedio");
      await pDlg.locator('button[aria-label="Llevar a préstamos · Savina 4"]').click();
      await cel.waitForSelector('.toast-app:has-text("Savina 4 queda en préstamos · Intermedio")');
      await pDlg.locator('button[aria-label="Volver a la sala"]').click();
      await cel.waitForSelector('button[aria-label="Préstamos · Savina 4"]');
      // 28-nov-2026: en bodega, un equipo NUEVO desde la grilla en 8 bits (modelo + número) se carga al stock.
      await cel.click('.sala8-secs button:text-is("Bodega")');
      await cel.click('button[aria-label="Agregar a bodega"]');
      const nDlg = cel.locator('[role=dialog][aria-label="Agregar a bodega"]');
      await nDlg.locator('button:has-text("Equipo nuevo")').click();
      await nDlg.locator('button[aria-label="Modelo · Vela"]').click();
      await nDlg.locator('[aria-label="Número del equipo nuevo"] button[aria-label="9"]').click();
      await nDlg.locator('button:has-text("Agregar a bodega: Vela 9")').click();
      await cel.waitForSelector('.toast-app:has-text("Vela 9 agregado a la bodega")');
      await nDlg.locator('button[aria-label="Volver a la sala"]').click();
      await cel.waitForSelector('button[aria-label="Bodega · Vela 9"]');
      await cel.click('.sala8-secs button:text-is("Stock")');
      await cel.click('button[aria-label="Ficha · Savina 4"]');
      const fDlg = cel.locator('[aria-label="Ficha · Savina 4"].ficha-equipo');
      await fDlg.waitFor();
      await pronto(async () => { assert.match(await fDlg.textContent(), /Préstamo · Intermedio/); });
      await fDlg.locator("input").fill("SV-12345");
      await fDlg.locator('button:text-is("Guardar n.º de serie")').click();
      await cel.waitForSelector('.toast-app:has-text("n.º de serie guardado")');
      await fDlg.locator('button:has-text("Está aquí")').click();
      await fDlg.waitFor({ state: "detached" });
      await pronto(async () => { assert.match(await cel.textContent('button[aria-label="Ficha · Savina 4"]'), /SV-12345/); });
      await cel.click('.sala8-secs button:text-is("Adelante")');
      if (process.env.FOTO_SALA) await cel.screenshot({ path: process.env.FOTO_SALA });
      await cel.click('nav[aria-label="Navegación"] button:has-text("Pacientes")');
      await cel.waitForSelector('article[aria-label^="Cama"]');
    });

    await prueba("dar de alta desde el celular: pide el motivo, confirma aparte y la cama queda libre", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      // El egreso se abre desde la esquina de la tarjeta (22-nov-2026), en cualquier cama.
      await cel.click('article[aria-label="Cama UCI-09"] button.btn-egresar');
      await cel.waitForSelector('[role=dialog][aria-label="Dar de alta (egreso)"]');
      await cel.waitForSelector("#evf-dest");
      await pronto(async () => { assert.equal(await cel.inputValue("#evf-dest"), "", "el destino no viene elegido"); });
      await cel.click('button:text-is("Confirmar egreso")');
      await pronto(async () => { assert.match(await aviso(), /Elige el destino del egreso/); });
      await cel.selectOption("#evf-dest", "Medicina");
      await cel.click('button:text-is("Confirmar egreso")');
      await cel.waitForSelector('.toast-app:has-text("dada de alta")');
      await cel.waitForSelector('article.cama-sin:has-text("Cama 9")');
      await pronto(async () => { assert.equal(await cel.locator('article[aria-label="Cama UCI-09"]:not(.cama-sin)').count(), 0, "el paciente sale de la lista"); });
    });

    await prueba("extubar desde el modo: sin protocolo con su motivo; el control queda como el inmediato post extubación", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector('article[aria-label="Cama UCI-06"]');
      await cel.click('article[aria-label="Cama UCI-06"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
      await cel.selectOption("#in-modo", "EXT:O2_NARICERA");
      await cel.click('button:has-text("Rellenar signos de ejemplo")');
      if (await cel.locator("#in-sas").count()) await cel.fill("#in-sas", "4");
      await cel.click("#btn-guardar-control");
      await pronto(async () => { assert.match(await aviso(), /Motivo de la extubación sin protocolo/, "sin motivo no se guarda"); });
      await cel.selectOption("#in-ext-motivo", "MENOS_24H_VM");
      if (await cel.locator("#in-vigilia").count()) await cel.selectOption("#in-vigilia", "VIGIL_ALERTA");
      for (const id of ["in-vent-flujo", "in-vent-fio2"]) if (await cel.locator(`#${id}`).count()) await cel.fill(`#${id}`, id.endsWith("fio2") ? "28" : "3");
      await cel.click("#btn-guardar-control");
      await cel.waitForTimeout(600);
      await pronto(async () => { assert.match(await aviso(), /Extubación fuera de protocolo registrada: este control es el inmediato post extubación/); });
      await cel.waitForSelector('article[aria-label="Cama UCI-06"]');
      await pronto(async () => { assert.doesNotMatch(await cel.textContent('article[aria-label="Cama UCI-06"]'), /TET 7\.5/, "la cama quedó con vía aérea natural"); });
    });

    await prueba("sin errores en la consola durante todo el recorrido", async () => {
      assert.deepEqual(errores, []);
    });
    console.log(`\n${pasadas} pruebas de punta a punta pasaron.`);
  } catch (e) {
    console.error("\nFalló la prueba de punta a punta.");
    process.exitCode = 1;
  } finally {
    await navegador?.close();
    servidor.kill();
  }
})();
