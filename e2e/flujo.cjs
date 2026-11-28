/**
 * Prueba de punta a punta en un navegador real: celular, PC de la estacion y
 * funcionamiento sin conexion. Levanta `vite preview` sobre el build.
 *
 *   npm run build && node e2e/flujo.cjs
 *
 * Requiere Playwright (npx playwright install chromium). Si Playwright esta
 * instalado globalmente: NODE_PATH=$(npm root -g) node e2e/flujo.cjs
 * Variable opcional: PLAYWRIGHT_CHROMIUM_PATH apunta a un Chromium ya instalado.
 */
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");

const PUERTO = Number(process.env.E2E_PORT ?? 4174);
const URL = `http://localhost:${PUERTO}/`;
const { chromium } = require("playwright");

let pasadas = 0;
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

(async () => {
  const servidor = spawn("npx", ["vite", "preview", "--port", String(PUERTO), "--strictPort"], { stdio: "ignore" });
  const errores = [];
  let navegador;
  try {
    await esperarServidor();
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});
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
      assert.match(await cel.textContent("[role=alert]"), /Contraseña incorrecta/);
      await entrar("Nadie Aqui", "Kine");
      assert.match(await cel.textContent("[role=alert]"), /dotación/);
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
      assert.equal(await cel.locator('[aria-label="Camas"] .chip').count(), 20);
      await cel.click('button:has-text("Ninguna")');
      await cel.click('.chip:text-is("07–12")');
      await cel.click('.chip:text-is("01–06")');
      await cel.click('#btn-ver-camas');
      await cel.waitForSelector('article[aria-label^="Cama"]');
      const camas = await cel.locator('article[aria-label^="Cama"]').evaluateAll((l) => l.map((x) => x.getAttribute("aria-label")));
      assert.equal(camas.length, 20, "todas las tarjetas son visibles (18 + 2 de prueba para Diego)");
      assert.deepEqual(camas.slice(-2), ["Cama UCI-19", "Cama UCI-20"], "las de prueba van al final");
      assert.deepEqual(camas.slice(0, 12), Array.from({ length: 12 }, (_, i) => `Cama UCI-${String(i + 1).padStart(2, "0")}`), "las mias (01-12) van primero, en orden");
      assert.match(await cel.textContent(".app-cel"), /Mis camas \(12\)/);
      assert.match(await cel.textContent(".app-cel"), /Otras camas/);
      assert.ok((await cel.locator('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")').count()) === 1);
      const tarjeta01 = await cel.textContent('article[aria-label="Cama UCI-01"]');
      assert.doesNotMatch(tarjeta01, /Enfermedades respiratorias|60–64 años/, "la edad y el diagnóstico REM son para la estadística: no se muestran en el celular");
      assert.doesNotMatch(tarjeta01, /Falta para el REM/, "con edad y diagnóstico no hay aviso");
      assert.doesNotMatch(tarjeta01, /Shock séptico/, "el diagnostico escrito no llega al celular");
      // Mias 07-12: arriba 07..12, despues 01..06 y 13..18, todas en una columna.
      await cel.click('button:has-text("Cambiar mis camas")');
      if (process.env.FOTO_PANEL) { await cel.waitForSelector(".marca-cab img"); await cel.waitForTimeout(400); await cel.screenshot({ path: process.env.FOTO_PANEL + "-entrada.png" }); }
      await cel.click('.chip:text-is("01–06")');
      await cel.click('#btn-ver-camas');
      await cel.waitForSelector("text=Mis camas (6)");
      const orden = (await cel.locator('article[aria-label^="Cama"]').evaluateAll((l) => l.map((x) => x.getAttribute("aria-label").slice(-2))));
      assert.deepEqual(orden, ["07", "08", "09", "10", "11", "12", "01", "02", "03", "04", "05", "06", "13", "14", "15", "16", "17", "18", "19", "20"]);
      // dejar solo 01-06 como "mias" para el resto del recorrido
      await cel.click('button:has-text("Cambiar mis camas")');
      await cel.click('.chip:text-is("07–12")');
      await cel.click('.chip:text-is("01–06")');
      await cel.click('#btn-ver-camas');
      await cel.waitForSelector("text=Mis camas (6)");
      // PVE directa: la cama en CPAP/PS la ofrece en su tarjeta; la que esta en modalidad controlada no.
      assert.equal(await cel.locator('article[aria-label="Cama UCI-02"] button:has-text("PVE")').count(), 0, "ventilado en ACVC: no se ofrece PVE (solo TET con el ultimo control en CPAP+PS)");
      // Cada tarjeta tiene sus tres accesos directos: Monitorización, Evaluaciones y Eventos.
      assert.deepEqual((await cel.locator('article[aria-label="Cama UCI-02"] .botones-cama button').allTextContents()).map((x) => x.trim()), ["Monitorización", "Evaluaciones", "Eventos"]);
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Evaluar PVE diaria")');
      await cel.waitForSelector('section[aria-label="Checklist"]');
      assert.match(await cel.textContent(".ctl-cabeza h1"), /PVE · Cama 1/);
      assert.match(await cel.textContent(".app-cel"), /Checklist: 8 criterios del protocolo/);
      assert.equal(await cel.locator("#btn-guardar-control").count(), 0, "la PVE directa no abre el control");
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector("#cuerpo");
      assert.equal(await cel.locator(".cel-camas").count(), 0, "sin franja de camas abajo: no se cambia de paciente sin querer");
      assert.equal(await cel.textContent("#btn-guardar-control"), "Guardar");
      assert.match(await cel.textContent("#btn-guardar-siguiente"), /Guardar y siguiente · 02/, "sigue con la cama siguiente");
      // Cabecera: «Control · Cama 1» con la fecha al lado, y la banda del paciente en dos lineas a lo ancho.
      assert.match(await cel.textContent(".ctl-cabeza h1"), /^Control · Cama 1$/);
      assert.match(await cel.textContent(".ctl-cabeza .fecha"), /^\S+ \d{1,2} \S+$/, "la fecha va al lado del titulo: " + (await cel.textContent(".ctl-cabeza .fecha")));
      assert.equal(await cel.locator(".banda > div").count(), 2, "la banda tiene dos lineas");
      assert.match(await cel.textContent(".banda .l1"), /TET .* · VM \d+ [hd]/);
      assert.match(await cel.textContent(".banda .l2"), /PI \d+(,\d)? kg · Vt 6-8 ml\/kg: \d+-\d+ ml · talla 172 cm/);
    });

    await prueba("inicio: saludo, barra con «+», controles, ayuda, panel de la cuenta y dia / noche", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector(".inicio-top");
      assert.match(await cel.textContent(".cel-top"), /Hola, Diego Melo/);
      // El «+» abre la hoja con iconos; elegir «Control» pide la cama y abre su control.
      await cel.click('nav[aria-label="Navegación"] button[aria-label="Registrar"]');
      const hoja = cel.locator('[role=dialog][aria-label="¿Qué quieres registrar?"]');
      assert.deepEqual(await hoja.locator(".tile").allTextContents(), ["Código PCR", "Ingresar", "Control", "Cambio de cama", "Evento", "PVE", "Evaluación", "Ronda de equipos"]);
      await hoja.locator('.tile:has-text("Control")').click();
      await cel.click('[role=dialog][aria-label="¿De qué paciente es el control?"] .fila-cama:has-text("Cama 3")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 3")');
      assert.equal(await cel.locator('nav[aria-label="Navegación"]').count(), 0, "dentro del control no hay barra: manda el teclado y guardar");
      await cel.click('button:has-text("‹ Pacientes")');
      // 25-nov-2026: en la barra, la Ronda de ventiladores reemplaza a Evaluaciones.
      assert.equal(await cel.locator('nav[aria-label="Navegación"] button:has-text("Evaluaciones")').count(), 0);
      await cel.click('nav[aria-label="Navegación"] button:has-text("Ronda")');
      await cel.waitForSelector(".ronda-cel");
      await cel.click('nav[aria-label="Navegación"] button:has-text("Controles")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Controles")');
      // La ayuda vive en el panel de la cuenta (22-nov-2026); su lugar en la barra es la Entrega.
      await cel.click('button.avatar[aria-label="Mi cuenta"]');
      assert.equal(await cel.locator('aside[aria-label="Mi cuenta"] button:has-text("Ayuda")').count(), 1, "una sola ayuda en el panel");
      await cel.click('aside[aria-label="Mi cuenta"] button:has-text("Ayuda y tutorial")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Ayuda")');
      // Entrega: una tarjeta por cada una de mis camas; al tocarla se da vuelta y muestra la historia y los hitos.
      await cel.click('nav[aria-label="Navegación"] button:has-text("Entrega")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Entrega")');
      const tarjetasEntrega = cel.locator(".ent-tarjeta");
      assert.ok((await tarjetasEntrega.count()) >= 1, "hay tarjetas de entrega de mis camas");
      const primera = tarjetasEntrega.first();
      assert.match(await primera.locator(".ent-cara").first().textContent(), /Cómo está[\s\S]*Hoy/);
      await primera.click();
      assert.equal(await primera.getAttribute("aria-pressed"), "true", "se da vuelta");
      assert.match(await primera.locator(".ent-atras").textContent(), /Hitos del episodio/);
      assert.equal(await primera.locator(".ent-hitos-pl").getAttribute("open"), null, "los hitos parten plegados");
      await cel.waitForTimeout(600); // lo que dura el giro
      await primera.locator(".ent-hitos-pl summary").click();
      assert.equal(await primera.getAttribute("aria-pressed"), "true", "abrir los hitos no da vuelta la tarjeta");
      assert.match(await primera.locator(".ent-atras").textContent(), /Nadie ha escrito la historia|La historia se ve con conexión/, "sin RCE, lo dice");
      // La historia se escribe (o dicta con el teclado) desde el celular, en cualquier momento (26-nov-2026).
      await primera.locator(".ent-escribir").click();
      assert.equal(await primera.getAttribute("aria-pressed"), "true", "abrir el editor no da vuelta la tarjeta");
      await primera.locator(".ent-editor textarea").fill("Ingresa por neumonía grave. RUT 12.345.678-5.");
      await primera.locator(".ent-editor textarea").press(" ");
      assert.equal(await primera.getAttribute("aria-pressed"), "true", "escribir un espacio no da vuelta la tarjeta");
      await primera.locator('.ent-editor button:text-is("Guardar")').click();
      await primera.locator(".ent-historia").waitFor();
      assert.match(await primera.locator(".ent-historia").textContent(), /Ingresa por neumonía grave/, "queda a la vista al guardar");
      assert.match(await primera.locator(".ent-escribir").textContent(), /Editar historia/);
      await primera.locator(".ent-giro").last().click();
      // Quien recibe anota en la tarjeta lo que le dijeron y no estaba anotado (26-nov-2026).
      await cel.waitForTimeout(600);
      await primera.locator(".ent-nota-nueva input").fill("Pendiente GSA de control a las 14");
      await primera.locator('.ent-nota-nueva button:text-is("Anotar")').click();
      await primera.locator(".ent-nota").first().waitFor();
      assert.match(await primera.locator(".ent-notas").textContent(), /Pendiente GSA de control a las 14/, "la nota queda en la tarjeta");
      assert.equal(await primera.getAttribute("aria-pressed"), "false", "anotar no da vuelta la tarjeta");
      assert.equal(await primera.getAttribute("aria-pressed"), "false", "vuelve a la cara de hoy");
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
      assert.match(await cuenta.textContent(), /Diego Melo[\s\S]*6 camas a tu cargo/);
      await cuenta.locator('[role=radio]:has-text("Noche")').click();
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.theme), "dark");
      // El logo de Kaptus al pie del panel: la luna de noche y el sol de dia.
      const logoVisible = () => cel.evaluate(() => [...document.querySelectorAll(".pc-banner img")].find((i) => i.offsetParent !== null && i.naturalWidth > 0)?.className ?? "");
      assert.equal(await logoVisible(), "de-noche");
      if (process.env.FOTO_PANEL) { await cuenta.locator(".pc-banner").scrollIntoViewIfNeeded(); await cel.waitForTimeout(400); await cel.screenshot({ path: process.env.FOTO_PANEL + "-noche.png" }); }
      await cuenta.locator('[role=radio]:has-text("Día")').click();
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.theme), "light");
      assert.equal(await logoVisible(), "de-dia");
      if (process.env.FOTO_PANEL) { await cel.waitForTimeout(400); await cel.screenshot({ path: process.env.FOTO_PANEL + "-dia.png" }); }
      await cuenta.locator('[role=radio]:has-text("Automático")').click();
      const hora = await cel.evaluate(() => new Date().getHours());
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.theme), hora >= 8 && hora < 20 ? "light" : "dark");
      // Color de tu Kaptus: azul por defecto; se elige entre cuatro.
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.acento), "kaptus", "de fábrica, el turquesa de Kaptus");
      assert.equal(await cuenta.locator('.acentos [role=radio]').count(), 5, "el turquesa y los cuatro de siempre");
      await cuenta.locator('[role=radio][aria-label="Rosado"]').click();
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.acento), "rosado");
      assert.equal(await cel.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim()), (await cel.evaluate(() => document.documentElement.dataset.theme)) === "dark" ? "#de86a9" : "#b94f7a", "el rosado según el tema (de noche el Automático es oscuro)");
      await cuenta.locator('[role=radio][aria-label="Azul profesional"]').click();
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.acento), "azul");
      assert.equal(await cel.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim()), (await cel.evaluate(() => document.documentElement.dataset.theme)) === "dark" ? "#3987e5" : "#2a78d6", "el azul sigue disponible");
      await cuenta.locator('[role=radio][aria-label="Turquesa Kaptus"]').click();
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.acento), "kaptus");
      // Diseño de las pantallas: solo el nuevo, sin nada que elegir.
      assert.equal(await cel.evaluate(() => document.documentElement.dataset.estilo), "nuevo");
      assert.equal(await cuenta.locator('[aria-label="Diseño de las pantallas"]').count(), 0, "ya no se ofrece el clásico");
      await cuenta.locator('button[aria-label="Cerrar"]').click();
      await cuenta.waitFor({ state: "detached" });
      // Vuelve a donde estaba el recorrido: el control de la cama 1.
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 1")');
    });

    await prueba("el control es el registro simple: dos tarjetas, CSV y terapia ventilatoria, una fila por dato", async () => {
      assert.deepEqual(await cel.locator(".hoja-simple > section > h2").evaluateAll((l) => l.map((x) => x.firstChild.textContent.trim())), ["CSV", "Terapia ventilatoria", "Secreciones, tos y deglución"]);
      const csv = (await cel.locator('section[aria-label="CSV"] > .fila > .et').allTextContents()).map((t) => t.split(/\s{2,}|Se guarda|lpm|mmHg|%|O · V · M|1-7/)[0].trim());
      assert.deepEqual(csv.slice(0, 6), ["Hora del control", "Frec. cardiaca", "P. arterial", "PAM", "SpO₂", "Glasgow"], csv.join(" | "));
      // SAS (o vigilia) va despues de las infusiones: la sedacion en curso decide cual se mide.
      assert.equal(csv.at(-1), "SAS", csv.join(" | "));
      assert.match(await cel.textContent('section[aria-label="CSV"]'), /Se guarda: hoy \d\d:\d\d \(\d\d-\d\d\)/);
      assert.equal(await cel.locator('section[aria-label="CSV"] .par #in-pas + span + #in-pad').count(), 1, "PAS / PAD en una fila");
      // Las lecturas nacen en blanco, sin el valor anterior a la vista.
      assert.equal(await cel.inputValue("#in-fc"), "");
      assert.ok(!(await cel.getAttribute("#in-fc", "placeholder")), "nada que parezca pre-rellenado");
      // En un PC no aparece el teclado propio: se escribe con el teclado fisico.
      await cel.click("#in-fc");
      assert.equal(await cel.locator(".kb").isVisible(), false);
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
      assert.equal(await cel.locator("#in-vent-ie").count(), 1, "en ACVC se anota la I:E");
      assert.equal(await cel.locator(".fila:has(#in-vent-ie) .ie-uno").textContent(), "1 :", "el «1 :» se ve al lado de la casilla del I:E");
      assert.equal(await cel.locator('.fila:has(.calc):has-text("Relación I:E")').count(), 1, "sin anotarla, la I:E calculada se ve en Calculado (pedido de Álvaro)");
      assert.equal(await cel.locator("#in-vent-compliance").count(), 1, "la compliance estática se anota en su casilla");
      assert.equal(await cel.locator('.fila:has(.calc):has-text("Compliance")').count(), 0, "ya no se calcula");
    });

    await prueba("el Vt dice cuanto es por kilo de peso ideal, y la talla se corrige ahi mismo", async () => {
      const fila = cel.locator('.fila:has(#in-vent-vtProgramado)');
      assert.match(await fila.textContent(), /6 ml\/kg 405 · 8 ml\/kg 540 \(PI 67,8 kg\)/);
      await cel.fill("#in-vent-vtProgramado", "430");
      assert.match(await fila.textContent(), /6,3 ml\/kg de peso ideal/);
      await cel.click('.guia-pi button:has-text("editar")');
      await cel.fill('input[aria-label="Talla en cm"]', "180");
      await cel.press('input[aria-label="Talla en cm"]', "Enter");
      await cel.waitForTimeout(400);
      assert.match(await cel.textContent(".banda .l2"), /PI 75,1 kg .* talla 180 cm/);
      await cel.fill("#in-vent-vtProgramado", "");
    });

    await prueba("asincronia en modalidad controlada bloquea el plateau", async () => {
      await cel.locator('[aria-label="Asincronía"] button:text-is("Sí")').click();
      assert.equal(await cel.locator("#in-vent-pPlateau").isDisabled(), true);
      assert.equal(await cel.locator("#in-vent-compliance").isDisabled(), true, "la compliance anotada también se bloquea");
      assert.match(await cel.textContent(".notice.crit"), /invalidados/);
      await cel.locator('[aria-label="Asincronía"] button:text-is("No")').click();
    });

    await prueba("Glasgow O, V y M en una fila (la V queda en T con TET, sin total) y sin S5Q", async () => {
      await cel.fill("#in-gcs-o", "3");
      await cel.fill("#in-gcs-o", "9");
      assert.equal(await cel.inputValue("#in-gcs-o"), "3", "un valor fuera de rango se ignora");
      await cel.fill("#in-gcs-m", "5");
      assert.equal(await cel.locator("#in-gcs-v").count(), 0, "con via aerea artificial el verbal no se pide");
      assert.equal(await cel.locator('[aria-label="Verbal T"]').count(), 1);
      assert.doesNotMatch(await cel.textContent('.fila.gcs'), /9T/, "sin total: se ve en la sabana");
      assert.equal(await cel.locator("#in-s5q").count(), 0, "el S5Q salio del control");
    });

    await prueba("infusiones en curso en filas, con lo de antes, ▼ ▲ y un solo «Agregar droga o infusión»", async () => {
      const nora = cel.locator('.fila.inf[aria-label="Noradrenalina"]');
      assert.match(await nora.textContent(), /antes 0\.03/);
      assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.03", "la infusion en curso se hereda");
      await cel.click('button[aria-label="Subir Noradrenalina"]');
      assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.04", "▲ sube un paso");
      await cel.click('button[aria-label="Bajar Noradrenalina"]');
      assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.03");
      await agregarDrogas(cel, ["rocuronio"]);
      assert.equal(await cel.locator('.fila.inf[aria-label="Rocuronio"]').count(), 1, "el bloqueo neuromuscular va en la misma lista");
      await cel.click('button[aria-label="Suspender Rocuronio"]');
      assert.equal(await cel.locator('.fila.inf[aria-label="Rocuronio"]').count(), 0);
    });

    await prueba("sedante: al agregarlo parte en el escalon 1, las flechas titulan por escalon y se guarda la dosis; suspender se puede deshacer", async () => {
      const fila = cel.locator('.fila.inf[aria-label="Propofol"]');
      assert.equal(await fila.count(), 0, "lo que no esta en curso no ocupa lugar hasta agregarlo");
      await agregarDrogas(cel, ["propofol"]);
      assert.equal(await cel.inputValue("#in-inf-propofol-dosis"), "0.5", "parte en la dosis del escalon 1");
      await cel.click('button[aria-label="Subir Propofol"]');
      assert.equal(await cel.inputValue("#in-inf-propofol-dosis"), "1", "la flecha sube al escalon siguiente");
      assert.match(await fila.textContent(), /escalón 2/);
      await cel.click('button[aria-label="Bajar Propofol"]');
      assert.equal(await cel.inputValue("#in-inf-propofol-dosis"), "0.5");
      await cel.click('button[aria-label="Suspender Propofol"]');
      assert.match(await aviso(), /Propofol suspendida/);
      assert.equal(await fila.count(), 0);
      await cel.click(".toast-btn");
      assert.equal(await fila.count(), 1, "deshacer la vuelve a poner");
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
      await m.tap('.chip:text-is("01–06")');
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
      await m.tap('.chip:text-is("01–06")');
      await m.tap('#btn-ver-camas');
      await m.tap('article[aria-label="Cama UCI-03"] button:has-text("Monitorización")');
      await m.waitForSelector(".hoja-simple");
      assert.equal(await m.getAttribute("#in-fc", "inputmode"), "none", "no se abre el teclado del sistema");
      await m.tap("#in-fc");
      await m.waitForSelector(".kb:not([hidden])");
      assert.equal(await m.locator(".cel-top").isVisible(), false, "la cabecera se oculta mientras se escribe");
      for (const k of ["9", "0"]) await m.tap(`.kb [data-kb="${k}"]`);
      await m.tap('.kb [data-kb="sig"]');
      assert.equal(await m.inputValue("#in-fc"), "90");
      assert.equal(await m.evaluate(() => document.activeElement.id), "in-pas", "Sig. pasa a la casilla siguiente");
      assert.equal(await m.locator(".fila.activa #in-pas").count(), 1, "la fila que se llena queda marcada");
      for (const k of ["1", "2", "5", "borrar", "0"]) await m.tap(`.kb [data-kb="${k}"]`);
      assert.equal(await m.inputValue("#in-pas"), "120");
      await m.tap('.kb [data-kb="ocultar"]');
      await m.waitForTimeout(200);
      assert.equal(await m.locator(".kb").isVisible(), false);
      assert.ok(await m.locator(".cel-top").isVisible(), "al ocultar el teclado vuelve la cabecera");
      // Glasgow: teclado con solo los valores validos (O 1-4, M 1-6); un toque deja el valor y «Sig.» avanza
      // (como en el resto del control: no avanza solo).
      await m.tap("#in-gcs-o");
      await m.waitForSelector(".kb.rango:not([hidden])");
      assert.deepEqual(await m.locator(".kb-vals button").allTextContents(), ["1", "2", "3", "4"], "ocular: 1 a 4");
      const kbCaja = await m.locator(".kb").boundingBox();
      const tecla = await m.locator(".kb-vals button").first().boundingBox();
      assert.ok(tecla.height >= 48, `teclas de al menos 48 px de alto (${tecla.height})`);
      assert.ok(kbCaja.height <= 844 * 0.4, `el teclado no tapa mas del 40 % de la pantalla (${kbCaja.height} px)`);
      await m.tap('.kb-vals button:text-is("3")');
      assert.equal(await m.inputValue("#in-gcs-o"), "3");
      assert.equal(await m.evaluate(() => document.activeElement.id), "in-gcs-o", "no avanza solo");
      await m.tap(".kb:not([hidden]) .sig");
      assert.equal(await m.evaluate(() => document.activeElement.id), "in-gcs-m", "con TQT el verbal es T: «Sig.» pasa directo al motor");
      assert.deepEqual(await m.locator(".kb-vals button").allTextContents(), ["1", "2", "3", "4", "5", "6"], "motor: 1 a 6");
      await m.tap('.kb-vals button:text-is("6")');
      assert.equal(await m.inputValue("#in-gcs-m"), "6");
      await m.tap(".kb:not([hidden]) .sig");
      await m.waitForTimeout(200);
      assert.equal(await m.locator(".kb").isVisible(), false, "tras el motor sigue un desplegable: el teclado de escala se oculta del todo");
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
      assert.match(await m.textContent(".pie-inf .btn.primary"), /Agregar \(3\)/, "marcar y desmarcar cuenta bien");
      const filasAntes = await m.locator(".fila.inf").count();
      // Con el boton a la vista (como lo tendria la persona), se mide la hoja antes y despues.
      await m.locator('.pie-inf button:has-text("Agregar (")').scrollIntoViewIfNeeded();
      const antesAgregar = await m.evaluate(() => ({ top: document.getElementById("cuerpo").scrollTop, panel: document.querySelector(".hoja-simple .acciones").getBoundingClientRect().top }));
      await m.tap('.pie-inf button:has-text("Agregar (")');
      await m.waitForTimeout(300);
      assert.equal(await m.locator(".fila.inf").count(), filasAntes + 3, "se agregan las tres juntas");
      assert.equal(await m.locator(".kb").isVisible(), false, "agregar no abre el teclado");
      assert.ok(await m.locator(".cel-top").isVisible(), "la cabecera no se oculta: la hoja no salta");
      const despues = await m.evaluate(() => ({ top: document.getElementById("cuerpo").scrollTop, nueva: document.querySelector(".fila.inf.reciente").getBoundingClientRect().top }));
      assert.ok(Math.abs(despues.nueva - antesAgregar.panel) < 4, `las nuevas aparecen donde estaba el panel (${antesAgregar.panel} -> ${despues.nueva})`);
      assert.equal(await m.locator(".fila.inf.reciente").count(), 3, "las nuevas se resaltan un momento");
      await m.tap("#in-inf-noradrenalina-dosis");
      await m.waitForSelector(".kb:not([hidden])");
      await m.waitForTimeout(500);
      const yAntes = (await m.locator("#in-inf-noradrenalina-dosis").boundingBox()).y;
      for (let i = 0; i < 3; i++) await m.tap('button[aria-label="Subir Noradrenalina"]');
      await m.tap('button[aria-label="Bajar Noradrenalina"]');
      await m.waitForTimeout(400);
      assert.equal(await m.evaluate(() => document.activeElement.id), "in-inf-noradrenalina-dosis", "la dosis sigue con el foco");
      assert.ok(await m.locator(".kb").isVisible(), "el teclado no se cierra");
      assert.equal(await m.locator(".cel-top").isVisible(), false, "la cabecera no vuelve (sin tiron)");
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
      assert.equal(await m.evaluate(() => document.activeElement.id), vecina, "el cursor pasa a la dosis de la fila de abajo");
      assert.ok(await m.locator(".kb").isVisible(), "el teclado sigue abierto");
      assert.equal(await m.locator(".cel-top").isVisible(), false, "sin tiron: la cabecera no vuelve");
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
        assert.ok(await m.locator(".kb").isVisible(), `al suspender ${idPrimera} el teclado sigue abierto`);
        assert.equal(await m.locator(".cel-top").isVisible(), false, `al suspender ${idPrimera} la cabecera no vuelve`);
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
      assert.equal(await m.locator('.kb [data-kb="6"]').count(), 0, "el teclado del MRC no tiene 6");
      assert.equal(await m.locator('.kb [data-kb="NE"]').count(), 1);
      await m.tap('.kb [data-kb="4"]');
      assert.equal(await m.inputValue("#ev-m1d"), "4");
      assert.equal(await m.evaluate(() => document.activeElement.id), "ev-m1i", "avanza solo al lado izquierdo");
      await m.tap('.kb [data-kb="NE"]');
      assert.equal(await m.inputValue("#ev-m1i"), "NE");
      await m.tap('.kb [data-kb="ocultar"]');
      // Eventos: las casillas numericas de los formularios usan el mismo teclado.
      await m.tap('button:has-text("‹ Pacientes")');
      await m.tap('article[aria-label="Cama UCI-02"] button:has-text("Eventos")');
      await m.tap('button:has-text("Ajustar posición del tubo")');
      assert.equal(await m.getAttribute("#evf-cm", "inputmode"), "none");
      await m.tap("#evf-cm");
      await m.waitForSelector(".kb:not([hidden])");
      assert.ok(await m.locator(".cel-top").isVisible(), "fuera de la hoja la cabecera no se oculta");
      for (const k of ["borrar", "borrar", "2", "3"]) await m.tap(`.kb [data-kb="${k}"]`);
      assert.equal(await m.inputValue("#evf-cm"), "23");
      await m.tap('.kb [data-kb="sig"]');
      await m.waitForTimeout(200);
      assert.equal(await m.locator(".kb").isVisible(), false, "en la ultima casilla, Sig. cierra el teclado");
      // El evento se abre a pantalla completa (Diego, 22-nov-2026) y «‹ Eventos» vuelve a la lista.
      assert.ok(await m.locator('[role=dialog][aria-label="Ajustar posición del tubo"]').isVisible(), "el evento se abre a la vista");
      await m.tap('[role=dialog][aria-label="Ajustar posición del tubo"] button[aria-label="Volver a eventos"]');
      await m.waitForSelector('[role=dialog][aria-label="Ajustar posición del tubo"]', { state: "detached" });
      // La busqueda encuentra por como se dice en la unidad: «cta» es la toma de cultivo.
      await m.fill("#ev-buscar", "cta");
      assert.equal(await m.locator(".ev-fila").count(), 1, "con «cta» queda solo el cultivo");
      assert.match(await m.textContent(".ev-fila"), /Toma de cultivo/);
      // Lo que no esta en la lista se anota como evento libre, con su hora, solo o con control.
      await m.fill("#ev-buscar", "electroencefalograma");
      assert.equal(await m.locator(".ev-fila").count(), 0);
      await m.tap('.ev-sin button:has-text("como evento libre")');
      await m.waitForSelector('[role=dialog][aria-label="Otro evento (escribirlo)"]');
      assert.equal(await m.inputValue("#evf-txt"), "electroencefalograma", "trae lo que se buscó");
      await m.fill("#evf-hora", "00:01");
      await m.tap('button:text-is("Registrar solo con la hora")');
      await m.waitForSelector('[role=dialog][aria-label="Otro evento (escribirlo)"]', { state: "detached" });
      assert.ok((await m.locator('.linea-tiempo li:has-text("electroencefalograma")').count()) >= 1, "queda en la línea de tiempo");
      assert.equal(await m.inputValue("#ev-buscar"), "", "la búsqueda se limpia al registrar");
      // Ingreso de una cama libre: talla, calibre y cm con el teclado propio; Sig. recorre las tres.
      const est = await movil.newPage();
      await est.goto(URL + "#estacion");
      await est.click('.cama:has-text("UCI-18")');
      await est.click('button:text-is("Dar de alta")');
      await est.selectOption("#destino-egreso", "Medicina");
      await est.click('button:has-text("Confirmar alta y borrar la identidad")');
      await est.waitForTimeout(500);
      await est.close();
      await m.tap('button:has-text("‹ Pacientes")');
      await m.tap('button[aria-label="Ingresar Cama 18"]');
      await m.locator('[aria-label="Sexo"] button:text-is("Hombre")').tap();
      await m.locator('[aria-label="Vía aérea"] button:text-is("TET")').tap();
      assert.equal(await m.getAttribute("#ir-talla", "inputmode"), "none", "el ingreso no abre el teclado del sistema");
      await m.tap("#ir-talla");
      await m.waitForSelector(".kb:not([hidden])");
      for (const k of ["1", "7", "0", "sig", "7", ",", "5", "sig", "2", "2"]) await m.tap(`.kb [data-kb="${k}"]`);
      assert.deepEqual([await m.inputValue("#ir-talla"), await m.inputValue("#ir-cal"), await m.inputValue("#ir-cm")], ["170", "7,5", "22"]);
      const cajaKb = await m.locator(".kb").boundingBox();
      const cajaCm = await m.locator("#ir-cm").boundingBox();
      assert.ok(cajaCm.y + cajaCm.height <= cajaKb.y, "el teclado no tapa la casilla que se llena");
      await m.tap('.kb [data-kb="ocultar"]');
      await m.tap("#ir-edad");
      await m.waitForSelector(".kb:not([hidden])");
      for (const k of ["6", "3"]) await m.tap(`.kb [data-kb="${k}"]`);
      await m.tap('.kb [data-kb="ocultar"]');
      await m.selectOption("#ir-cat", "Enfermedades respiratorias");
      await m.tap('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await m.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 18")');
      assert.match(await m.textContent(".banda .l1"), /TET 7,5 · 22 cm/);
      assert.equal(await m.inputValue("#in-modo"), "ACVC", "el control de ingreso con TET parte en volumen control");
      await movil.close();
    });

    await prueba("guardar incompleto dice que falta y lleva a la pestana correcta", async () => {
      await cel.fill("#in-sas", "3");
      assert.match(await cel.textContent('.fila:has(#in-sas)'), /Sedado/, "al lado del numero aparece la descripcion del SAS");
      await cel.click("#btn-guardar-control");
      assert.match(await aviso(), /Falta:.*FC.*SpO₂/);
      await cel.waitForTimeout(500);
      assert.match(await cel.textContent("[role=tab][aria-selected=true]"), /Control/, "lleva a la hoja donde falta el dato");
      assert.equal(await cel.evaluate(() => document.activeElement.id), "in-fc", "y deja el cursor en la FC");
      await cel.click('button:has-text("Rellenar signos de ejemplo")');
      // 25-nov-2026: «guardar y firmar APK»: sin APK del turno, al guardar se firma sola y se avisa.
      await cel.click("#btn-guardar-control");
      await cel.waitForTimeout(500);
      assert.match(await aviso(), /Guardado UCI-01.*APK firmada\./);
      await cel.waitForSelector('article[aria-label^="Cama"]');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
    });

    await prueba("el control es solo control: secreciones al final (también ventilado), sin auscultación ni eventos; la APK queda firmada", async () => {
      // Cama 1 está en VM: igual lleva secreciones, tos y deglución al final del control.
      assert.equal(await cel.locator('section[aria-label="Secreciones, tos y deglución"]').count(), 1);
      assert.equal(await cel.locator("#in-auscultacion").count(), 0, "la auscultación salió");
      assert.deepEqual(await cel.locator(".ph-tabs [role=tab]").allTextContents(), ["Control", "APK"], "sin pestaña Eventos");
      await cel.selectOption("#in-secreciones", "MUCOPURULENTA_TINTE_HEMATICO");
      await cel.selectOption("#in-cantidad", "MODERADA");
      await cel.click('[role=tab]:has-text("APK")');
      assert.match(await cel.textContent(".notice.good"), /APK firmada · \d\d\/\d\d\/\d{4} \d\d:\d\d · DM/, "la firmó al guardar, con fecha, hora y siglas");
      await cel.click('[role=tab]:has-text("Control")');
      await cel.click('button:has-text("Rellenar signos de ejemplo")');
      if (await cel.locator("#in-sas").count()) await cel.fill("#in-sas", "3");
      await cel.click("#btn-guardar-control");
      await cel.waitForTimeout(500);
      assert.match(await aviso(), /Guardado UCI-01/);
      assert.doesNotMatch(await aviso(), /APK firmada/, "la segunda vez ya no la firma de nuevo");
      await cel.waitForSelector('article[aria-label^="Cama"]');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
    });

    await prueba("el control siguiente hereda ajustes e infusiones, pero no las lecturas ni la APK ya firmada", async () => {
      await cel.click('[role=tab]:has-text("Control")');
      assert.equal(await cel.inputValue("#in-fc"), "");
      assert.ok(!(await cel.getAttribute("#in-fc", "placeholder")), "nada pre-rellenado");
      assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.03");
      await cel.click('button[aria-label="Subir Noradrenalina"]');
      assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.04", "▲ sube un paso");
      await cel.click('button[aria-label="Bajar Noradrenalina"]');
      assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0.03", "▼ baja un paso");
      await cel.click('[role=tab]:has-text("APK")');
      assert.ok((await cel.locator(".notice.good").count()) >= 1, "la APK del turno sigue vigente");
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
      assert.match(await aviso(), /Evento registrado: Autoextubación\. Sigue con su monitorización/);
      assert.match(await cel.textContent(".banda"), /Vía aérea natural/);
      assert.equal(await cel.inputValue("#in-modo"), "CNAF", "el control parte en el dispositivo con que quedo (CNAF)");
      const modos = await cel.locator("#in-modo option").evaluateAll((os) => os.map((o) => o.value));
      assert.ok(!modos.includes("ACVC") && !modos.includes("CPAP_PS"), "con via natural no se ofrecen modos de VM: " + modos.join(","));
      assert.equal(await cel.locator("#in-hora-evento").count(), 0, "extubar no es una desvinculacion");
      assert.equal(await cel.locator('section[aria-label="Secreciones, tos y deglución"]').count(), 1, "sin tubo se evaluan secreciones, tos y deglucion");
    });

    await prueba("intubar desde Eventos pide el tubo, los cm en la arcada, la talla y el sexo, y lleva al control", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-02"] button:has-text("Eventos")');
      // Con via aerea natural no hay cambios de HME, HEPA ni TrachCare, ni el cuadro de filtros.
      for (const t of ["Cambio de filtro HME", "Cambio de TrachCare", "Cambio de filtro HEPA", "Extubación fuera de protocolo", "Traqueostomía", "Ajustar posición del tubo", "Autoextubación", "Iniciar prono"]) assert.equal(await cel.locator(`button:has-text("${t}")`).count(), 0, t);
      assert.equal(await cel.locator('h3:text-is("Filtros y circuito")').count(), 0);
      // Ya se extubo (autoextubacion): lo que se ofrece es una REintubacion.
      assert.equal(await cel.locator('.evgrid button:text-is("Intubación")').count(), 0);
      await cel.click('.evgrid button:text-is("Reintubación")');
      assert.equal(await cel.inputValue("#evf-talla"), "162", "la talla del paciente viene puesta");
      await cel.click('button:text-matches("^Registrar( y monitorizar ›)?$")');
      assert.match(await aviso(), /Falta el calibre/);
      await cel.fill("#evf-cal", "7.5");
      await cel.fill("#evf-fij", "22");
      await cel.click('button:text-matches("^Registrar( y monitorizar ›)?$")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")');
      assert.match(await cel.textContent(".banda .l1"), /TET 7\.5 · 22 cm/);
      // La linea de tiempo junta los eventos y los controles, del mas nuevo al mas antiguo, con fecha y hora.
      await aEventos(2);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
      assert.equal(await cel.locator('.evgrid button:text-is("Reintubación")').count(), 0, "intubado: ya no se ofrece intubar");
      assert.equal(await cel.locator('.evgrid button:text-is("Extubación")').count(), 1, "una sola puerta para extubar");
      assert.equal(await cel.locator('.evgrid button:text-is("Extubación fuera de protocolo")').count(), 0, "fuera de protocolo se elige dentro de «Extubación»");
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
      assert.match(await cel.textContent('[aria-label="Vía aérea actual"]'), /TET 8\.0 · 23 cm[\s\S]*Corregido por Klgo\.? ?Diego Melo|TET 8\.0 · 23 cm[\s\S]*Corregido por Diego Melo/);
      assert.equal(await cel.locator('[aria-label="Línea de tiempo"] li').count(), nLinea, "la correccion no aparece como evento");
      // Cambio de tubo real: queda en la linea de tiempo con su motivo, sin reintubar.
      await cel.click('.evgrid button:text-is("Cambio de tubo")');
      assert.equal(await cel.inputValue("#evf-cal"), "8.0", "parte con el calibre actual");
      await cel.fill("#evf-cal", "7.0");
      await cel.selectOption("#evf-mot", "FUGA");
      await cel.click('button:has-text("Registrar y monitorizar ›")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 2")');
      assert.match(await cel.textContent(".franja-evento"), /Monitorización del evento: Cambio de tubo/);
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
      assert.equal(await tarjeta.locator('button:has-text("Extubación fuera de protocolo")').count(), 1);
      assert.equal(await tarjeta.locator('button:has-text("PVE")').count(), 0, "antes de 24 h no se ofrece PVE");
      await tarjeta.locator('button:has-text("Extubación fuera de protocolo")').click();
      await cel.waitForSelector("#evf-mot");
      assert.equal(await cel.inputValue("#evf-mot"), "MENOS_24H_VM", "el motivo viene marcado");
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
      assert.equal(await cel.inputValue("#evf-mot"), "", "con mas de 24 h el motivo no viene marcado: se elige");
      assert.ok((await cel.locator("#evf-mot option").allTextContents()).includes("Criterio clínico / indicación médica"));
      await cel.click('[role=dialog] .pie-inf button:text-is("Registrar")');
      assert.match(await aviso(), /Elige por qué fue fuera de protocolo/);
      await cel.click('button[aria-label="Volver a eventos"]');
      await cel.waitForSelector('[role=dialog]', { state: "detached" });
      const pveBtn = cel.locator('.evgrid button:has-text("PVE"):not(:has-text("no realizada"))');
      assert.match(await pveBtn.textContent(), /último control en CPAP\+PS[\s\S]*fuera de protocolo/);
      await pveBtn.click();
      await cel.click('button:has-text("No corresponde PVE: extubar fuera de protocolo")');
      const opciones = await cel.locator('[aria-label="Por qué sin PVE"] button').allTextContents();
      // 25-nov-2026: la misma lista que el RCE (se sumaron «dependiente de presión positiva» y «post pabellón»).
      assert.deepEqual(opciones, ["Adecuación del esfuerzo terapéutico", "Ventilación mecánica domiciliaria", "Agitación psicomotora", "Dependiente de presión positiva", "Post pabellón", "Criterio clínico / indicación médica", "Otro motivo"]);
      await cel.click('button:has-text("Registrar extubación fuera de protocolo")');
      assert.match(await cel.textContent("[role=alert]"), /por qué no corresponde PVE/);
      await cel.click('[aria-label="Por qué sin PVE"] button:text-is("Ventilación mecánica domiciliaria")');
      await cel.click('[aria-label="Queda con"] button:text-is("VMNI")');
      await cel.click('button:has-text("Registrar extubación fuera de protocolo")');
      // Sigue en la PVE con el control INMEDIATO post extubacion abierto (no el control general).
      await cel.waitForSelector('section[aria-label="Control post extubación"] h2:has-text("Inmediato")');
      assert.match(await cel.textContent(".banda"), /Vía aérea natural/);
      await cel.fill("#pve-fc", "96");
      await cel.fill("#pve-fr", "22");
      await cel.fill("#pve-spo2", "95");
      await cel.click('section[aria-label="Control post extubación"] button:text-is("Registrar")');
      await cel.waitForSelector('section[aria-label="Controles post extubación"] .fila:has-text("Inmediato") .pill:has-text("Hecho")');
      await cel.click('button:has-text("‹ Pacientes")');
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
      assert.match(await aviso(), /Ahora registra la reintubación/);
      assert.match(await cel.textContent("[role=dialog]:has(#evf-cal)"), /Reintubación/);
      await cel.fill("#evf-cal", "8");
      await cel.fill("#evf-fij", "23");
      await cel.click('button:text-matches("^Registrar( y monitorizar ›)?$")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 4")');
      assert.match(await cel.textContent(".banda .l1"), /TET 8 · 23 cm/);
      await aEventos(4);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
      const linea = await cel.locator('[aria-label="Línea de tiempo"] li').allTextContents();
      assert.ok(linea.some((x) => /AUTOEXTUBACIÓN con reintubación inmediata/.test(x)), linea.join(" | "));
      await aControl(4);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
    });

    await prueba("PVE como el registro simple: checklist, inicio, termino contrastado, extubacion, post extubacion y falla con reintubacion", async () => {
      assert.equal(await cel.locator('[role=tab]:has-text("PVE")').count(), 0, "sin pestaña PVE en el control");
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-06"] button:has-text("PVE")');
      await cel.waitForSelector('section[aria-label="Checklist"]');
      const todos = ["Resolución del cuadro", "Signos de infección", "DVA", "PaFi", "Volumen minuto", "GCS / SAS", "Estab. metab. o vías de corrección", "Hb ≥ 7"];
      // Un criterio no cumple: no hay PVE.
      await cel.click('button:has-text("Registrar checklist")');
      assert.match(await cel.textContent("[role=alert]"), /Marca los 8 criterios/);
      await cel.locator('[aria-label="Resolución del cuadro"] button:text-is("No cumple")').click();
      for (const n of todos.slice(1)) await cel.locator(`[aria-label="${n}"] button:text-is("Cumple")`).click();
      await cel.click('button:has-text("Registrar checklist")');
      await cel.waitForTimeout(400);
      assert.match(await cel.textContent(".notice.crit"), /no cumple · Resolución del cuadro/);
      assert.equal(await cel.locator('button:has-text("Iniciar PVE")').count(), 0, "checklist no apto bloquea la PVE");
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
      assert.match(await cel.textContent("#pve-timer"), new RegExp(`desde las ${real} · \\d+ / 30 min`));
      // Termino: cada fila muestra el valor de inicio y la diferencia.
      await cel.fill("#pve-fc", "88");
      assert.match(await cel.textContent('.fila:has(#pve-fc)'), /al inicio 82 · \+6/);
      for (const [id, val] of [["fr", "20"], ["pas", "118"], ["pad", "68"], ["spo2", "95"]]) await cel.fill(`#pve-${id}`, val);
      await cel.click('button:text-is("Tolerada")');
      await cel.waitForSelector('section[aria-label="¿Se extuba?"]');
      const filaFc = await cel.locator('.contraste tr:has-text("Frec. cardiaca")').textContent();
      assert.match(filaFc, /82\s*88\s*\+6/);
      assert.ok((await cel.evaluate(() => document.documentElement.scrollWidth)) <= 391, "el contraste no desborda en 390 px");
      // Extubacion programada: con que queda.
      await cel.click('button:has-text("Registrar extubación programada")');
      assert.match(await cel.textContent("[role=alert]"), /Indica con qué queda/);
      await cel.locator('[aria-label="Queda con"] button:text-is("CNAF")').click();
      await cel.click('button:has-text("Registrar extubación programada")');
      await cel.waitForSelector('section[aria-label="Controles post extubación"]');
      const lista = await cel.textContent('section[aria-label="Controles post extubación"]');
      for (const m of ["Inmediato", "30 min", "60 min", "120 min"]) assert.ok(lista.includes(m), "falta " + m);
      assert.ok(!lista.includes("48 h"), "el control de 48 h se eliminó (Diego, 22-nov-2026)");
      assert.match(lista, /hasta \d\d:\d\d/, "cada control muestra su plazo");
      // Se abre el control inmediato; con falla al tiro se pasa directo a la reintubacion.
      await cel.waitForSelector('section[aria-label="Control post extubación"] h2:has-text("Inmediato")');
      await cel.click('button:has-text("Hubo falla: se reintuba")');
      assert.equal(await cel.getAttribute('[aria-label="Falla post extubación"] button:text-is("Sí")', "aria-pressed"), "true");
      await cel.fill("#pve-hip", "Estridor laríngeo");
      await cel.locator('[aria-label="Vía"] button:text-is("TET")').click();
      await cel.click('button:has-text("Registrar falla y reintubación")');
      assert.match(await cel.textContent("[role=alert]"), /Falta el calibre/);
      await cel.fill("#pve-rcal", "7.5");
      await cel.fill("#pve-rcm", "21");
      await cel.click('button:has-text("Registrar falla y reintubación")');
      await cel.waitForTimeout(500);
      assert.match(await aviso(), /la vía aérea vuelve a TET/);
      await cel.click('button:has-text("‹ Pacientes")');
      assert.match(await cel.textContent('article[aria-label="Cama UCI-06"]'), /TET 7\.5 · 21 cm · TOT 0 d/);
      await cel.click('article[aria-label="Cama UCI-06"] button:has-text("Monitorización")');
    });

    await prueba("pasar de CPAP+PS a tubo T / HME es una desvinculacion, con su propia hora real", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-06"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
      await cel.selectOption("#in-modo", "TUBO_T");
      const ev = cel.locator(".evento-soporte");
      assert.match(await ev.textContent(), /Desvinculación · de CPAP\+PS a Tubo T \/ HME/);
      await cel.fill("#in-hora-evento", "00:00");
      assert.match(await ev.textContent(), /Se guarda: (hoy|ayer) 00:00 \(\d\d-\d\d\)|más de 12 h/);
      assert.match(await ev.textContent(), /no es una PVE/);
      // Volver a CPAP+PS: ya no hay cambio de soporte.
      await cel.selectOption("#in-modo", "CPAP_PS");
      assert.equal(await cel.locator(".evento-soporte").count(), 0);
      // Extubar desde el modo (28-nov-2026): con TOT, un modo de vía aérea natural abre la extubación.
      await cel.selectOption("#in-modo", "EXT:CNAF");
      assert.match(await cel.textContent(".extubar-modo"), /Extubación · queda con CNAF/);
      assert.ok((await cel.locator("#in-ext-motivo option").allTextContents()).some((t) => /Menos de 24 h de VM/.test(t)), "los motivos fuera de protocolo del weaning");
      assert.equal(await cel.locator('.extubar-modo button:has-text("Con protocolo")').count(), 1);
      await cel.selectOption("#in-modo", "CPAP_PS");
      assert.equal(await cel.locator(".extubar-modo").count(), 0, "volver a un modo del tubo deshace la extubación");
      // Deja la cama sin guardar: de vuelta a las tarjetas desde cero.
      await cel.reload();
      await cel.waitForSelector('article[aria-label^="Cama"], .ctl-cabeza');
    });

    await prueba("evaluaciones en cinco pestañas: cada bloque cabe en la pantalla, con hora real, botones y correccion del dato previo", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector('article[aria-label="Cama UCI-03"]');
      assert.ok((await cel.evaluate(() => document.documentElement.scrollWidth)) <= 391, "la lista de camas no desborda");
      await cel.click('article[aria-label="Cama UCI-03"] button:has-text("Evaluaciones")');
      assert.deepEqual(await cel.locator(".pestanas-ev button").allTextContents(), ["Previa a la UCI", "Delirio", "Fuerza y función", "PVE y extubación", "Imagen"]);
      for (const p of ["Previa a la UCI", "Delirio", "Fuerza y función", "PVE y extubación", "Imagen"]) {
        await cel.click(`.pestanas-ev button:text-is("${p}")`);
        const sobra = await cel.evaluate(() => { const c = document.querySelector(".cel-cuerpo"); return c ? c.scrollHeight - c.clientHeight : 0; });
        assert.ok(sobra <= 4, `${p}: el bloque cabe sin scroll (sobran ${sobra} px)`);
      }
      // Con TQT (cama 3) no hay PVE, y dice por que.
      await cel.click('.pestanas-ev button:text-is("PVE y extubación")');
      assert.ok(await cel.locator('[data-escala="PVE"]').isDisabled());
      assert.match(await cel.textContent('[data-escala="PVE"]'), /Con TQT no hay PVE/);
      // Tos y deglucion: con TQT aparecen el azul de metileno y la PTT. Hora real, unos minutos antes.
      await cel.click('[data-escala="TOS_DEGLUCION"]');
      assert.equal(await cel.locator('[aria-label="Test de azul de metileno (BDT)"]').count(), 1);
      await cel.fill("#ev-pcf", "55");
      await cel.locator('[aria-label="Deglución"] button:text-is("Alterada leve")').click();
      const real = await cel.evaluate(() => {
        const d = new Date(Date.now() - 7 * 60_000);
        return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
      });
      await cel.fill("#ev-hora", real);
      await cel.fill("#ev-nota", "Tose al tragar saliva; se mantiene régimen cero");
      assert.match(await cel.textContent(".ev-res"), /Tos ineficaz/);
      await cel.click('button:has-text("Guardar Tos y deglución")');
      await cel.waitForTimeout(400);
      assert.match(await aviso(), new RegExp(`Guardado: Tos y deglución: PCF 55 L/min · deglución alterada leve.* · ${real}`));
      assert.match(await cel.textContent('[data-escala="TOS_DEGLUCION"]'), /Última: Tos y deglución: PCF 55/);
      // MRC-ss con botones 0-5: 12 movimientos en 4 = 48, sin DAUCI (el corte es < 48).
      await cel.click('.pestanas-ev button:text-is("Fuerza y función")');
      await cel.click('[data-escala="MRC_SS"]');
      // Como el registro simple: una fila por movimiento con Der. e Izq.
      assert.equal(await cel.locator(".fila.mrc").count(), 6);
      for (const c of await cel.locator('.fila.mrc input').all()) await c.fill("4");
      assert.match(await cel.textContent(".ev-res"), /MRC-ss 48\/60/);
      assert.match(await cel.textContent(".ev-res"), /Sin DAUCI/);
      await cel.click('button:has-text("Guardar MRC-ss")');
      await cel.waitForTimeout(400);
      assert.match(await cel.textContent('[data-escala="MRC_SS"]'), /MRC-ss 48\/60/);
      // CAM-ICU (25-nov-2026): el delirio es una evaluación con sus cuatro rasgos.
      await cel.click('.pestanas-ev button:text-is("Delirio")');
      await cel.click('[data-escala="CAM_ICU"]');
      await cel.locator('[aria-label="¿Se puede evaluar?"] button:text-is("Sí")').click();
      await cel.locator('[aria-label="1. Cambio agudo o curso fluctuante del estado mental"] button:text-is("Sí")').click();
      await cel.locator('[aria-label="2. Inatención (más de 2 errores)"] button:text-is("Sí")').click();
      await cel.locator('[aria-label="3. Nivel de conciencia alterado (SAS distinto de 4)"] button:text-is("No")').click();
      await cel.locator('[aria-label="4. Pensamiento desorganizado"] button:text-is("Sí")').click();
      assert.match(await cel.textContent(".ev-res"), /CAM-ICU positivo/);
      await cel.click('button:has-text("Guardar CAM-ICU")');
      await cel.waitForTimeout(400);
      assert.match(await cel.textContent('[data-escala="CAM_ICU"]'), /CAM-ICU positivo/);
      // Fragilidad: dato unico del episodio; volver a registrarla la corrige.
      await cel.click('.pestanas-ev button:text-is("Previa a la UCI")');
      await cel.click('[data-escala="FRAGILIDAD"]');
      await cel.click('button:has-text("Guardar Fragilidad")');
      assert.match(await cel.textContent('[role=alert]'), /Falta: el nivel de fragilidad/);
      await cel.locator('.ecf button:has-text("Vive con fragilidad leve")').click();
      await cel.click('button:has-text("Guardar Fragilidad")');
      await cel.waitForTimeout(400);
      assert.match(await cel.textContent('[data-escala="FRAGILIDAD"]'), /Registrado: Fragilidad: ECF 5 .* tocar para corregir/);
      await cel.click('[data-escala="FRAGILIDAD"]');
      assert.equal(await cel.locator('.ecf button[aria-pressed="true"] .n').textContent(), "5", "reabre con lo registrado");
      await cel.locator('.ecf button:has-text("Vive con fragilidad moderada")').click();
      await cel.click('button:has-text("Guardar corrección")');
      await cel.waitForTimeout(400);
      assert.match(await aviso(), /Corregido: Fragilidad: ECF 6/);
      // Charlson: cada toque baja la pantalla un renglon.
      await cel.click('[data-escala="CHARLSON"]');
      const y0 = await cel.evaluate(() => document.querySelector("#cuerpo").scrollTop);
      await cel.locator(".ev-chk").nth(2).click();
      await cel.waitForTimeout(500);
      assert.ok((await cel.evaluate(() => document.querySelector("#cuerpo").scrollTop)) > y0, "al marcar, la pantalla avanza sola");
      assert.match(await cel.textContent(".ev-res"), /Charlson 1 pt sin edad/);
      await cel.click('button:text-is("Cancelar")');
    });

    await prueba("el cambio de HME queda registrado y el bloqueo neuromuscular vive en las infusiones en curso", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-03"] button:has-text("Monitorización")');
      await cel.click('[role=tab]:has-text("Control")');
      await cel.click(".agregar-inf");
      assert.ok((await cel.locator('.elegir-inf .sub-titulo:text-is("Bloqueo neuromuscular")').count()) === 1, "el BNM se agrega en las infusiones en curso, con la sedacion");
      await cel.click('.pie-inf button:text-is("Cancelar")');
      await aEventos(3);   // 25-nov-2026: los eventos se abren desde la tarjeta, no desde el control
      assert.ok((await cel.locator('button:has-text("Iniciar bloqueo neuromuscular")').count()) === 0, "ya no esta en Eventos");
      await cel.click('button:has-text("Cambio de filtro HME")');
      // La fecha de la etiqueta se escribe a mano (24-nov-2026): sin ella no se guarda.
      await cel.waitForSelector("#evf-fe");
      assert.equal(await cel.inputValue("#evf-fe"), "", "parte vacía");
      assert.match(await cel.textContent(".pf-cuerpo"), /Según la hora, la etiqueta de ahora es/);
      await cel.click('.pie-inf button:text-is("Registrar")');
      assert.match(await aviso(), /Escribe la fecha que pusiste en la etiqueta/);
      const etiqueta = await cel.evaluate(() => { const d = new Date(); if (d.getHours() >= 20) d.setDate(d.getDate() + 1); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); });
      await cel.fill("#evf-fe", etiqueta);
      await cel.click('.pie-inf button:text-is("Registrar")');
      await cel.waitForTimeout(400);
      assert.match(await cel.textContent(".app-cel"), /Línea de tiempo[\s\S]*Cambio de filtro HME/, "el cambio queda en la linea de tiempo");
      assert.equal(await cel.locator('h3:text-is("Filtros y circuito")').count(), 0, "Eventos muestra solo los eventos");
    });

    await prueba("un control nuevo hereda solo el modo y la FiO2; los demas ajustes nacen en blanco y se repiten con 'Usar lo anterior'", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Monitorización")');
      await cel.waitForSelector(".hoja-simple");
      assert.equal(await cel.inputValue("#in-vent-fio2"), "35", "la FiO2 se hereda");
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
        assert.equal(await cel.locator('button:has-text("Usar lo anterior")').count(), 0, "una vez usado, ya no hay nada que sugerir");
      }
    });

    await prueba("CNAF: flujo, temperatura, FiO2, FR y musculatura accesoria en el mismo cuadro; la SpO2 en CSV", async () => {
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-05"] button:has-text("Monitorización")');
      await cel.click('[role=tab]:has-text("Control")');
      await cel.selectOption("#in-modo", "CNAF");
      const etiquetas = await cel.locator('section[aria-label="Terapia ventilatoria"] .fila .et').allTextContents();
      assert.equal(await cel.locator('section[aria-label="CSV"] #in-spo2').count(), 1, "la SpO2 va en CSV, como en el registro simple");
      for (const e of ["Flujo", "Temperatura", "FiO₂", "FR"]) assert.ok(etiquetas.some((t) => t.startsWith(e)), "falta " + e + " en " + etiquetas.join("|"));
      assert.equal(await cel.locator('section[aria-label="Terapia ventilatoria"] [aria-label="Uso de musculatura accesoria"]').count(), 1);
      // La temperatura de la CNAF se pide: sin ella no se guarda.
      await cel.click("#btn-guardar-control");
      assert.match(await aviso(), /temperatura de la CNAF/);
    });

    await prueba("museo: se abre tocando el nombre, muestra los personajes descubiertos y no revela los secretos que faltan", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      // Se entra tocando el nombre del inicio; por ahora solo quien tiene «museo» en la hoja (en la demo, Diego).
      await cel.click('button.hola-museo');
      await cel.waitForSelector(".pk-svg");
      assert.match(await cel.textContent(".paisaje-cel > p"), /\d+ de 15 personajes/);
      const hueco = cel.locator('.pk-pj.hueco').first();
      if (await hueco.count()) {
        await hueco.click();
        assert.match(await cel.textContent(".pk-ficha"), /Por descubrir/);
        assert.doesNotMatch(await cel.textContent(".pk-ficha"), /controles|traslado|registrad/i, "un hueco no cuenta el secreto");
      }
      await cel.click('nav[aria-label="Navegación"] button:has-text("Pacientes")');
    });

    await prueba("la sábana se abre desde la tarjeta de cualquier cama, en 24 h, y pasa de cama en cama", async () => {
      // Diego, 21-nov-2026: para la entrega, aunque yo no haya controlado esa cama.
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      const boton = cel.locator('article[aria-label^="Cama"] button[aria-label^="Sábana · "]').first();
      await boton.waitFor();
      // Día de estadía en la tarjeta (25-nov-2026): el día del ingreso es el día 1.
      assert.match(await cel.locator('article[aria-label^="Cama"] .dia-estadia').first().textContent(), /^Día \d+ · $/);
      const cama = (await boton.getAttribute("aria-label")).replace("Sábana · ", "");
      await boton.click();
      const capa = cel.locator(".sabana-cel[role=dialog]");
      await capa.waitFor();
      assert.equal(await capa.locator(".sabana-cel-cab h2").textContent(), `Sábana · ${cama}`);
      assert.equal(await capa.locator('[role=tab][aria-selected="true"]').textContent(), "Sábana");
      // 25-nov-2026: el tamaño se cambia con dos dedos o con − / +; el resto de la app no tiene zoom.
      await capa.locator('button[aria-label="Acercar"]').click();
      assert.equal(await capa.locator('button[aria-label="Tamaño normal"]').textContent(), "125 %");
      assert.equal(await capa.locator(".sabana-zoom").evaluate((e) => e.style.zoom), "1.25");
      await capa.locator('button[aria-label="Tamaño normal"]').click();
      assert.equal(await capa.locator(".sabana-zoom").evaluate((e) => e.style.zoom), "1");
      // Con el teléfono girado la sábana sigue entera.
      const vp = cel.viewportSize();
      await cel.setViewportSize({ width: vp.height, height: vp.width });
      await cel.waitForTimeout(200);
      assert.ok(await capa.locator(".sabana-cel-cab h2").isVisible(), "en horizontal se ve la cabecera");
      await cel.setViewportSize(vp);
      const sig = capa.locator('button[aria-label^="Cama siguiente"]');
      if (await sig.isEnabled()) {
        await sig.click();
        assert.notEqual(await capa.locator(".sabana-cel-cab h2").textContent(), `Sábana · ${cama}`, "la flecha pasa a otra cama");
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
      assert.match(await cel.textContent('[aria-label="Mis controles"]'), /Tu turno (día|noche): el último control/);
      const camasLista = (await cel.locator(".tarjeta-control header b").allTextContents()).map((t) => t.split(" · ")[0]);
      assert.equal(new Set(camasLista).size, camasLista.length, "una tarjeta por cama: " + camasLista.join("|"));
      await tarjeta.click();
      // Se abre el control en grande, fuera de la lista con scroll (si no, el iPhone instalado se pega).
      const hoja = cel.locator("[role=dialog].ficha-alma");
      await hoja.waitFor();
      assert.match(await hoja.locator(".fa-tit b").textContent(), new RegExp(`${cama} · ${hora}`));
      assert.equal(await hoja.evaluate((d) => d.closest(".cel-cuerpo") === null && d.parentElement.classList.contains("app-cel")), true, "la ficha cuelga de .app-cel, no de la lista");
      // Fila de acceso rapido a los controles del turno de ese paciente (sugerencia de Alvaro, 20-nov-2026).
      const chips = hoja.locator(".fa-controles button");
      if ((await chips.count()) > 1) {
        await chips.first().click();
        assert.equal(await chips.first().getAttribute("aria-pressed"), "true", "C1 queda marcado");
        assert.match(await hoja.locator(".fa-tit b").textContent(), new RegExp(`${cama} · ${(await chips.first().textContent()).replace(/^C1\s*/, "")}`), "la ficha muestra el C1");
        await chips.last().click();
      }
      const signos = await hoja.locator(".fa-signos .fa-dato span").allTextContents();
      for (const e of ["FC", "PA", "Glasgow", "SpO₂", "FiO₂"]) assert.ok(signos.some((t) => t.startsWith(e)), "falta " + e + ": " + signos.join("|"));
      const filas = await hoja.locator(".fa-campos li span").allTextContents();
      assert.ok(!filas.includes("SAS"), "el SAS va arriba, no se repite: " + filas.join("|"));
      assert.equal(await hoja.locator(".fa-campos").textContent().then((t) => /en blanco/.test(t)), false, "sin casillas vacías");
      const desborde = await hoja.evaluate((d) => [d.scrollHeight - d.clientHeight, d.querySelector(".fa-campos").scrollHeight - d.querySelector(".fa-campos").clientHeight]);
      assert.ok(desborde[0] <= 1 && desborde[1] <= 1, "sin scroll: " + desborde.join(","));
      if (process.env.FOTO_FICHA) { await cel.waitForTimeout(400); await cel.screenshot({ path: process.env.FOTO_FICHA }); }
      assert.equal(await hoja.locator(".fa-cab button").count(), 1, "arriba solo la X: moverse entre camas va abajo");
      assert.equal(await hoja.locator('button:has-text("Ver sábana")').count(), 0, "la sábana va solo en las pestañas");
      // A la cama siguiente, directo desde el control. Solo hay «Siguiente» con dos camas o mas
      // controladas en el turno en curso: recien cambiado el turno (8:00 o 20:00) puede haber una.
      const sig = hoja.locator('.fa-pie button:has-text("Siguiente")');
      if (camasLista.length > 1 && (await sig.count()) === 0) {
        // La tarjeta tocada es la última cama de la lista (28-nov-2026: la PVE ahora deja su control): se va atrás y se vuelve.
        assert.match(await hoja.locator('.fa-pie button[aria-label="Cama siguiente"]').textContent(), /Última cama/);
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
        assert.equal(await sig.count(), 0, "con una sola cama controlada no se ofrece avanzar");
      }
      // La sábana sigue a un toque, con el control destacado.
      await hoja.locator('[role=tab]:has-text("Sábana")').click();
      const sab = cel.locator(`[role=dialog][aria-label="Sábana · ${cama}"]`);
      await sab.waitFor();
      // La columna puede llevar arriba el evento que ese control monitoriza (p. ej. «Extubación s/PVE · 15:09»).
      assert.ok((await sab.locator("thead th.sel").textContent()).endsWith(hora), "la columna del control tocado va destacada");
      const ancho = await cel.evaluate(() => document.documentElement.scrollWidth);
      const culpables = await cel.evaluate(() => [...document.querySelectorAll(".sabana-cel *")].filter((e) => e.getBoundingClientRect().right > 392 && !e.closest(".scroll-x")).slice(0, 5).map((e) => e.tagName + "." + e.className + " " + Math.round(e.getBoundingClientRect().right)).join(" | ") + " · padre " + (document.querySelector(".sabana-cel").offsetParent?.className) + " " + Math.round(document.querySelector(".sabana-cel").offsetParent?.getBoundingClientRect().width) + " · body " + document.body.scrollWidth + " app " + Math.round(document.querySelector(".app-cel").getBoundingClientRect().width));
      assert.ok(ancho <= 391, `la sabana no desborda la pantalla (${ancho}px): ${culpables}`);
      await sab.locator('[role=tab]:text-is("Control")').click();
      await hoja.waitFor();
      await hoja.locator('button[aria-label="Volver"]').click();
      await hoja.waitFor({ state: "detached" });
      // Panel de la cuenta: se cierra deslizando el dedo hacia la derecha.
      await cel.click('[aria-label="Mi cuenta"]');
      const panel = cel.locator('[role=dialog][aria-label="Mi cuenta"]');
      await panel.dispatchEvent("touchstart", { touches: [{ identifier: 1, clientX: 120, clientY: 400 }] });
      await panel.dispatchEvent("touchmove", { touches: [{ identifier: 1, clientX: 150, clientY: 402 }] });
      await panel.dispatchEvent("touchend", { touches: [] });
      assert.equal(await panel.count(), 1, "un arrastre corto lo devuelve a su lugar");
      await panel.dispatchEvent("touchstart", { touches: [{ identifier: 1, clientX: 120, clientY: 400 }] });
      await panel.dispatchEvent("touchmove", { touches: [{ identifier: 1, clientX: 260, clientY: 404 }] });
      await panel.dispatchEvent("touchend", { touches: [] });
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
      assert.ok(await cel.locator('article[aria-label^="Cama"]').count() > 0, "volvio a Pacientes");
      await cel.evaluate(() => history.back());
      await cel.waitForSelector('.toast-app:has-text("Toca atrás otra vez para salir")');
      assert.ok(await cel.locator(".inicio-top").count() === 1, "el primer atras en Pacientes no sale de la app");
      await cel.waitForTimeout(2800);
      assert.equal(await cel.evaluate(() => history.state && history.state.kapta), true, "pasado el aviso, la guardia vuelve");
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
        assert.doesNotMatch(await hoja.locator(".fa-signos").textContent(), /NaN|undefined/, "los signos se leen bien");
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
      assert.match(await cel.textContent(".cod-cab"), /cama al final/);
      await cel.click('.cod-bt.choque');
      await cel.click('.cod-bt.epi');
      await cel.click('[aria-label="Ritmo actual"] button:text-is("AESP")');
      const bit = cel.locator('[aria-label="Bitácora"]');
      assert.match(await bit.textContent(), /Choque #1 · 200 J · FV/);
      assert.match(await bit.textContent(), /Epinefrina 1 mg/);
      assert.match(await cel.textContent(".cod-bt.epi"), /próxima en/);
      // Se cierra la app a la mitad: al abrirla vuelve al codigo, con lo registrado.
      await cel.waitForTimeout(300);
      await cel.reload();
      await cel.waitForSelector('.cod-cab:has-text("CÓDIGO PCR EN CURSO")');
      assert.match(await cel.textContent('[aria-label="Bitácora"]'), /Ritmo: AESP[\s\S]*Choque #1/);
      // El boton atras del telefono no saca del codigo.
      await cel.evaluate(() => history.back());
      await cel.waitForTimeout(300);
      assert.equal(await cel.locator(".cod-cab").count(), 1);
      // Terminar sin ROSC pide confirmacion.
      await cel.click('.cod-pie .fin');
      await cel.click('[role=dialog][aria-label="Terminar sin ROSC"] button:has-text("Seguir con el código")');
      assert.match(await cel.textContent(".cod-cab"), /EN CURSO/);
      await cel.click('.cod-pie .fin');
      await cel.click('[role=dialog][aria-label="Terminar sin ROSC"] button:has-text("Sí, terminar")');
      await cel.waitForSelector('.cod-cab:has-text("Término sin ROSC")');
      await cel.click("#btn-guardar-pcr");
      assert.match(await aviso(), /Elige la cama/);
      await cel.click('[aria-label="Cama del paciente"] button:text-is("03")');
      await cel.click("#btn-guardar-pcr");
      await cel.waitForSelector(".inicio-top");
      assert.match(await aviso(), /Código PCR guardado en Cama 3/);
      assert.match(await cel.textContent('article[aria-label="Cama UCI-03"]'), /Evento sin monitorización/);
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
      assert.equal(await cel.locator('button:text-is("Registrar y monitorizar ›")').count(), 1, "también se ofrece seguir al control");
      await cel.click('button:text-is("Registrar sin control")');
      await cel.waitForSelector('.toast-app:has-text("Evento registrado sin control")');
      await cel.waitForSelector('[aria-label="Línea de tiempo"] li:has-text("fibrobroncoscop")');
      assert.equal(await cel.locator(".evgrid").count() > 0, true, "se queda en Eventos, no lleva al control");
      assert.equal(await cel.locator(".franja-evento").count(), 0, "no queda un evento por monitorizar");
      await cel.click('button:has-text("‹ Pacientes")');
      assert.doesNotMatch(await cel.textContent('article[aria-label="Cama UCI-05"]'), /Evento sin monitorización/);
    });

    await prueba("abrir Monitorización de una cama con un evento sin control liga ese control al evento (sin pasar por Eventos)", async () => {
      // La cama 3 quedo con el PCR sin monitorizar: su control se abre desde la tarjeta.
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-03"] button:has-text("Monitorización")');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 3")');
      assert.match(await cel.textContent(".franja-evento"), /Monitorización del evento: Paro cardiorrespiratorio/);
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
      assert.equal(await cel.locator('button[aria-label="Dictar por voz"]').count(), 0, "nace apagado");
      await cel.click('button:has-text("‹ Pacientes")');
      // Se activa en la cuenta, después de leer el aviso.
      await cel.click('[aria-label="Mi cuenta"]');
      await cel.click('[role=switch][aria-label="Dictado por voz"]');
      assert.match(await cel.textContent('[role=dialog][aria-label="Antes de activar el dictado"]'), /sale del celular/);
      await cel.click('button:has-text("Activar en este celular")');
      assert.equal(await cel.getAttribute('[role=switch][aria-label="Dictado por voz"]', "aria-checked"), "true");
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
      assert.match(await cel.textContent('[data-voz="fc"] .voz-fantasma'), /93/);
      assert.match(await cel.textContent('[data-voz="pa"] .voz-fantasma'), /94\/53/);
      assert.equal(await cel.inputValue("#in-fc"), fcAntes, "lo oído no se escribe todavía");
      assert.equal(await cel.locator(".barra-dictado.velo-inicio, .barra-dictado [role=dialog]").count(), 0, "la escucha no tapa el formulario con una ventana");
      // Revisión: «PIP» es PEEP; dicha con dos valores distintos, hay que elegir.
      await cel.click("#btn-voz-revisar");
      const rev = cel.locator('[role=dialog][aria-label="Revisa lo dictado"]');
      await rev.waitFor();
      assert.match(await cel.textContent("#btn-voz-aplicar"), /Falta resolver 1/);
      assert.equal(await cel.isDisabled("#btn-voz-aplicar"), true);
      await rev.locator('[role=group][aria-label*="PEEP con valores distintos"] button:text-is("24")').click();
      await cel.click("#btn-voz-aplicar");
      await rev.waitFor({ state: "detached" });
      assert.equal(await cel.inputValue("#in-fc"), "93");
      assert.equal(await cel.inputValue("#in-pas"), "94");
      assert.equal(await cel.inputValue("#in-pad"), "53");
      assert.equal(await cel.inputValue("#in-spo2"), "94");
      assert.equal(await cel.inputValue("#in-vent-peep"), "24");
      assert.equal(await cel.inputValue("#in-inf-noradrenalina-dosis"), "0,01", "la infusión dictada queda en curso con su dosis");
      assert.match(await cel.textContent(".voz-aviso"), /5 datos dictados/);
      // Deshacer deja todo como estaba; nada se guardó.
      await cel.click('.voz-aviso button:has-text("Deshacer")');
      assert.equal(await cel.inputValue("#in-fc"), fcAntes);
      assert.equal(await cel.locator(".voz-aviso").count(), 0);
      // Se apaga y se vuelve a encender desde el menú sin repetir el aviso; queda apagado para el resto.
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('[aria-label="Mi cuenta"]');
      await cel.click('[role=switch][aria-label="Dictado por voz"]');
      assert.equal(await cel.getAttribute('[role=switch][aria-label="Dictado por voz"]', "aria-checked"), "false");
      await cel.click('[role=switch][aria-label="Dictado por voz"]');
      assert.equal(await cel.locator('[role=dialog][aria-label="Antes de activar el dictado"]').count(), 0, "el aviso se lee una sola vez");
      assert.equal(await cel.getAttribute('[role=switch][aria-label="Dictado por voz"]', "aria-checked"), "true");
      await cel.click('[role=switch][aria-label="Dictado por voz"]');
      await cel.click('[role=dialog][aria-label="Mi cuenta"] button[aria-label="Cerrar"]');
      await cel.waitForSelector('[role=dialog][aria-label="Mi cuenta"]', { state: "detached" });
    });

    console.log("Estacion (PC)");
    const pc = await ctx.newPage();
    vigilar(pc);
    await pc.setViewportSize({ width: 1280, height: 900 });
    await pc.goto(URL + "#estacion");
    await pc.waitForSelector(".cama");

    await prueba("el tablero muestra la unidad con identidad, y la alerta llega desde el celular sin recargar", async () => {
      assert.equal(await pc.locator(".cama").count(), 18);
      assert.match(await pc.locator(".cama .nm").first().textContent(), /Paciente Prueba/);
      await pc.waitForSelector(".cama.alerta", { timeout: 5000 });
      assert.match(await pc.locator(".cama.alerta .pill.crit").first().textContent(), /Autoextubación/);
    });

    await prueba("el informe de riesgo viene pre-llenado con el evento, la identidad y el contexto previo", async () => {
      // La autoextubacion se registro en la cama 2 desde su tarjeta.
      await pc.click(".cama.alerta");
      const informe = await pc.locator("pre.nota").first().textContent();
      assert.match(informe, /Evento: Autoextubación/);
      assert.doesNotMatch(informe, /no planificada/i);
      assert.match(informe, /tracciona el TET/);
      assert.match(informe, /Paciente Prueba Dos · RUT 9\.876\.543-\w/);
      assert.match(informe, /Contexto de las horas previas/);
      await pc.click('.cama:has-text("UCI-01")');
    });

    await prueba("la hoja APK se descarga como copia de la hoja de papel, con el RUN del paciente", async () => {
      const [descarga] = await Promise.all([pc.waitForEvent("download"), pc.click('button:has-text("Descargar APK")')]);
      const ruta = await descarga.path();
      const html = require("node:fs").readFileSync(ruta, "utf8");
      assert.match(html, /PAUTA DE COTEJO PREPARACIÓN DEL PACIENTE PARA EJECUCIÓN DE KTR/);
      assert.match(html, /Ficha o RUN del paciente:/);
      assert.match(html, /12\.345\.678-5/);
      assert.match(html, /Alimentación suspendida \(\*\)/);
    });

    await prueba("la sabana bloquea los datos de mecanica invalidados por asincronia", async () => {
      assert.ok((await pc.locator("table.sab .lockc").count()) >= 3);
      // Plana, en el orden de la hoja: bloques Monitorizacion, Terapia ventilatoria y Kinesiologia, y la firma al final.
      const grupos = await pc.locator(".sabana-vista tr.sv-grupo td").allTextContents();
      assert.deepEqual(grupos, ["Monitorización", "Terapia ventilatoria", "Kinesiología"]);
      assert.equal((await pc.locator(".sabana-vista tbody tr").last().locator("td").first().textContent()).trim(), "Firma");
      assert.equal(await pc.locator(".spark svg").count(), 0, "sin curvas: la sabana es plana");
      // 24 h por defecto; toda la estadia muestra al menos lo mismo.
      const n24 = await pc.locator(".sabana-vista thead tr").nth(1).locator("th").count();
      await pc.click('.sv-rango button:has-text("Toda la estadía")');
      const nTodo = await pc.locator(".sabana-vista thead tr").nth(1).locator("th").count();
      assert.ok(nTodo >= n24, `estadia ${nTodo} >= 24 h ${n24}`);
      await pc.click('.sv-rango button:has-text("Últimas 24 h")');
      // Los demas eventos van aparte; las evaluaciones en su pestana.
      assert.equal(await pc.locator('.sabana-vista [aria-label="Otros eventos"]').count(), 1);
      await pc.click('.sv-pestanas button:has-text("Evaluaciones")');
      assert.ok((await pc.locator(".sv-evaluaciones").count()) === 1);
      await pc.click('.sv-pestanas button:text-is("Sábana")');
      // Las camas se pliegan con la flecha: la sabana gana el ancho; se despliegan igual.
      const anchoAntes = (await pc.locator(".tablero-ficha").boundingBox()).width;
      await pc.click('button[aria-label="Ocultar las camas"]');
      assert.equal(await pc.locator(".tablero-camas").count(), 0);
      const anchoDespues = (await pc.locator(".tablero-ficha").boundingBox()).width;
      assert.ok(anchoDespues > anchoAntes + 150, `la sabana se ensancha (${anchoAntes} -> ${anchoDespues})`);
      await pc.click('button[aria-label="Mostrar las camas"]');
      assert.equal(await pc.locator(".tablero-camas").count(), 1);
    });

    await prueba("el enlace a Sinapse dice por que esta desactivado", async () => {
      assert.match(await pc.locator('button:has-text("Abrir Sinapse")').textContent(), /VITE_SINAPSE_URL/);
    });

    await prueba("Para ALMA: paso a paso con Modelo Ventilador, y copiar deja la cama Transcrita", async () => {
      // La fase clinica se escribe en la ficha del paciente y abre la evolucion.
      await pc.waitForSelector("#fase-clinica");
      await pc.fill("#fase-clinica", "En proceso de weaning");
      await pc.press("#fase-clinica", "Enter");
      await pc.waitForTimeout(400);
      await pc.click('[role=tab]:has-text("Para ALMA")');
      await pc.waitForSelector(".alma");
      const campos = (await pc.locator(".flist li span:first-child").allTextContents()).map((s) => s.trim());
      assert.ok(campos.includes("Modelo Ventilador") && campos.includes("Vol. Minuto") && campos.includes("I:E"));
      await pc.click('button:has-text("Listo, siguiente")');
      await pc.click('button:has-text("Copiar evolución para ALMA")');
      await pc.waitForTimeout(500);
      assert.match(await pc.locator(".alma .pill").last().textContent(), /Transcrito/);
      const evo = await pc.evaluate(() => navigator.clipboard.readText());
      assert.match(evo, /^Paciente en día \d+ de estadía en UCI\./, "prosa del RCE: abre con el día de estadía");
      assert.match(evo, /\nEn proceso de weaning\.\n/, "la fase clínica va en la segunda línea");
      assert.doesNotMatch(evo, /KINESIOLOG|Klgo\.|--/, "sin encabezado, sin firma y sin vacíos");
    });

    await prueba("una cama libre aparece en la estacion; ingresar valida el RUT y la ocupa", async () => {
      await pc.click('[role=tab]:has-text("Tablero")');
      assert.equal(await pc.locator('[aria-label="Camas libres"]').count(), 0, "unidad llena: sin camas libres");
      await pc.click('.cama:has-text("UCI-17")');
      await pc.click('button:text-is("Dar de alta")');
      await pc.selectOption("#destino-egreso", "Medicina");
      await pc.click('button:has-text("Confirmar alta y borrar la identidad")');
      await pc.waitForSelector('[aria-label="Camas libres"] h3:has-text("Camas libres (1)")');
      await pc.click('button[aria-label="Ingresar paciente en Cama 17"]');
      assert.equal(await pc.inputValue("#in-cama"), "UCI-17", "el ingreso parte con la cama elegida");
      await pc.fill("#in-edad", "58");
      // Los equipos viven en la cama: el ingreso trae el ventilador que dejo el paciente anterior,
      // en uso porque llega con TET.
      await pc.waitForSelector('.editor-equipos b:text-is("Savina 18")');
      assert.equal(await pc.getAttribute('.editor-equipos button[aria-pressed]', "aria-pressed"), "true");
      await pc.click('[aria-label="Vía aérea de ingreso"] button:text-is("Natural")');
      assert.match(await pc.textContent(".editor-equipos"), /Savina 18[\s\S]*en la sala, sin uso/, "con via natural el ventilador queda sin uso");
      await pc.click('[aria-label="Vía aérea de ingreso"] button:text-is("TET")');
      await pc.selectOption("#in-cat", "Enfermedades respiratorias");
      await pc.fill("#in-talla", "175");
      await pc.fill("#in-nombre", "Paciente Prueba Nueve");
      await pc.fill("#in-rut", "12345678-9");
      await pc.click('button[type=submit]:has-text("Ingresar")');
      assert.match(await pc.locator("[role=alert]").textContent(), /RUT no es válido/);
      await pc.fill("#in-rut", "12345678-5");
      await pc.click('button[type=submit]:has-text("Ingresar")');
      await pc.waitForTimeout(600);
      assert.equal(await pc.locator(".cama").count(), 18);
      assert.equal(await pc.locator('[aria-label="Camas libres"]').count(), 0);
    });

    await prueba("ingreso rapido a pie de cama: el celular ingresa sin nombre ni RUT y el PC completa la identidad", async () => {
      // El PC libera la cama 18.
      await pc.click('.cama:has-text("UCI-18")');
      await pc.click('button:text-is("Dar de alta")');
      await pc.selectOption("#destino-egreso", "Medicina");
      await pc.click('button:has-text("Confirmar alta y borrar la identidad")');
      await pc.waitForTimeout(600);
      // El celular la ve libre y la ingresa.
      await cel.reload();
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector("article.cama-sin");
      // Libres: la 18 y, para Diego, las 2 camas de prueba (23-nov-2026).
      assert.equal(await cel.locator("article.cama-sin").count(), 3, "la cama libre y las 2 de prueba, en su lugar de la lista");
      assert.match(await cel.textContent('article.cama-sin >> nth=0'), /Cama 18[\s\S]*Sin ingreso/);
      assert.match(await cel.textContent('article.cama-sin >> nth=1'), /Cama de prueba 1/);
      await cel.click('button[aria-label="Ingresar Cama 18"]');
      assert.equal(await cel.locator('.fondo-flotante form[role=dialog][aria-label="Ingreso Cama 18"]').count(), 1, "el ingreso abre en una ventana flotante");
      assert.equal(await cel.locator('article.cama-sin form').count(), 0, "el ingreso no se abre dentro de la lista de camas");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] [role=alert]'), /sexo/);
      await cel.locator('[aria-label="Sexo"] button:text-is("Mujer")').click();
      await cel.fill("#ir-talla", "160");
      assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] .notice.acc'), /Peso ideal 52,4 kg · Vt 6 ml\/kg 315 · 7 ml\/kg 365 · 8 ml\/kg 420 ml/);
      await cel.locator('[aria-label="Vía aérea"] button:text-is("TET")').click();
      await cel.fill("#ir-cal", "7");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] [role=alert]'), /arcada/);
      await cel.fill("#ir-cm", "21");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] [role=alert]'), /Falta la edad/);
      await cel.fill("#ir-edad", "52");
      assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"]'), /tramo del REM \(50–54 años\)/);
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] [role=alert]'), /diagnóstico REM/);
      await cel.selectOption("#ir-cat", "Enfermedades respiratorias");
      // 28-nov-2026: la identificación es opcional y va al RCE; un RUT con el dígito malo no deja guardar.
      await cel.fill("#ir-nom", "Paciente Prueba Dieciocho");
      await cel.fill("#ir-rut", "12.345.678-0");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      assert.match(await cel.textContent('form[aria-label="Ingreso Cama 18"] .notice.crit'), /RUT/);
      await cel.fill("#ir-rut", "11.111.111-1");
      await cel.click('form[aria-label="Ingreso Cama 18"] button[type=submit]');
      await cel.waitForSelector('.ctl-cabeza h1:text-is("Control · Cama 18")');
      await cel.waitForSelector('.toast-app:has-text("Ingresado también en el RCE")');
      assert.match(await cel.textContent(".banda .l1"), /TET 7 · 21 cm/);
      assert.match(await cel.textContent(".banda .l2"), /PI 52,4 kg/);
      // El PC la ve sin identidad y la completa (cifrada en produccion).
      await pc.waitForTimeout(800);
      await pc.click('.cama:has-text("UCI-18")');
      await pc.waitForSelector('form[aria-label="Completar identidad"]');
      assert.match(await pc.textContent(".detail-head"), /50–54 años · Enfermedades respiratorias/, "el PC ve el tramo y el diagnóstico REM del celular");
      assert.equal(await pc.inputValue("#ci-cat"), "Enfermedades respiratorias", "el diagnóstico REM viene del celular");
      await pc.fill("#ci-nombre", "Paciente Prueba Dieciocho");
      await pc.fill("#ci-edad", "50");
      await pc.fill("#ci-dx", "Neumonía grave");
      await pc.selectOption("#ci-cat", "Enfermedades respiratorias");
      await pc.click('button:has-text("Guardar identidad")');
      await pc.waitForTimeout(600);
      assert.match(await pc.textContent(".detail-head h2"), /Paciente Prueba Dieciocho/);
      assert.match(await pc.textContent(".detail-head"), /50 años · Neumonía grave/);
      // El ingreso quedo grabado solo, con la hora del registro (llego ventilado: VM desde ahi).
      assert.match(await pc.textContent(".detail-head"), /Ingreso a la UCI: \d\d-\d\d-\d{4} \d\d:\d\d · VM 0 h/);
      // Se corrige en el PC: 30 horas antes, y la VM pasa a contarse desde ahi.
      await pc.click('.detail-head button:has-text("Corregir")');
      const antes = new Date(Date.now() - 30 * 3600_000);
      const p2 = (n) => String(n).padStart(2, "0");
      await pc.fill("#fi-ingreso", `${antes.getFullYear()}-${p2(antes.getMonth() + 1)}-${p2(antes.getDate())}T${p2(antes.getHours())}:${p2(antes.getMinutes())}`);
      await pc.click('form[aria-label="Corregir ingreso"] button:has-text("Guardar")');
      await pc.waitForSelector('.detail-head :text("VM 1 d")');
      // En el futuro no se puede.
      await pc.click('.detail-head button:has-text("Corregir")');
      const despues = new Date(Date.now() + 3 * 3600_000);
      await pc.fill("#fi-ingreso", `${despues.getFullYear()}-${p2(despues.getMonth() + 1)}-${p2(despues.getDate())}T${p2(despues.getHours())}:${p2(despues.getMinutes())}`);
      await pc.click('form[aria-label="Corregir ingreso"] button:has-text("Guardar")');
      assert.match(await pc.textContent('form[aria-label="Corregir ingreso"] [role=alert]'), /futuro/);
      await pc.click('form[aria-label="Corregir ingreso"] button:has-text("Cancelar")');
    });

    console.log("Sin conexion y en pantalla de celular");
    await prueba("la app se instala como PWA y funciona sin conexion", async () => {
      await cel.evaluate(() => navigator.serviceWorker.ready);
      await cel.reload();
      await cel.evaluate(() => navigator.serviceWorker.ready);
      await ctx.setOffline(true);
      await cel.reload();
      await cel.waitForSelector('article[aria-label^="Cama"]', { timeout: 8000 });
      assert.match(await cel.textContent(".cel-top"), /Sin señal/);
      assert.match(await cel.textContent('article[aria-label="Cama UCI-01"] header'), /Cama 1/);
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
      const c = await navegador.newContext({ viewport: { width: 390, height: 844 } });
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
      assert.equal(await m.locator('[aria-label="Entrar con huella"]').count(), 0, "sin huella activada no aparece el boton");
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
      assert.equal(await m.locator("text=¿Cuáles son tus camas hoy?").count(), 0, "sin verificar no abre");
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

    await prueba("Médico UCI: ve todas las camas, la sábana y la Entrega; no registra nada", async () => {
      const c = await navegador.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true });
      const m = await c.newPage();
      vigilar(m);
      await m.goto(URL + "#celular");
      await m.fill("#rut", "medico.uci@demo.upc");
      await m.fill("#pin", "kine");
      await m.click("button[type=submit]");
      // No pregunta «sus camas»: las ve todas.
      await m.waitForSelector('article[aria-label^="Cama"]');
      assert.equal(await m.locator("text=¿Cuáles son tus camas hoy?").count(), 0);
      // Sin «+», sin Evaluaciones; con Pacientes, Controles y Entrega.
      assert.equal(await m.locator('nav[aria-label="Navegación"] button.mas').count(), 0, "sin +");
      // 28-nov-2026: el médico ve la sábana en sí, no «los últimos controles».
      assert.deepEqual((await m.locator('nav[aria-label="Navegación"] button').allTextContents()).map((t) => t.trim()), ["Pacientes", "Entrega"]);
      assert.ok(await m.locator(".ficha-medico").first().textContent().then((t) => /Ingreso \d\d-\d\d-\d{4}/.test(t ?? "")), "fecha de ingreso en la tarjeta");
      // Las tarjetas no ofrecen registrar: ni monitorización, ni eventos, ni alta, ni ingresar.
      for (const t of ["Monitorización", "Eventos", "Dar de alta", "Ingresar"]) assert.equal(await m.locator(`article button:has-text("${t}")`).count(), 0, "sin " + t);
      assert.ok(await m.locator('article button:has-text("Sábana")').count() > 0, "con sábana");
      // 28-nov-2026: la lista del día para imprimir (con la columna de notas en blanco) y la APK de cada cama.
      await m.click('button:has-text("Lista del día para imprimir")');
      const marco = m.frameLocator(".visor-hoja-marco");
      await marco.locator("text=Pacientes UCI").waitFor();
      assert.ok(await marco.locator("td.nota").count() > 0, "una fila por cama ocupada, con notas en blanco");
      await m.click('.visor-hoja [aria-label="Cerrar"]');
      const verApk = m.locator('button[aria-label^="Ver APK"]').first();
      if (await verApk.count()) {
        await verApk.click();
        await m.frameLocator(".visor-hoja-marco").locator("text=PAUTA DE COTEJO").waitFor();
        await m.click('.visor-hoja [aria-label="Cerrar"]');
      }
      await m.click('nav[aria-label="Navegación"] button:has-text("Entrega")');
      await m.waitForSelector('.ctl-cabeza h1:text-is("Entrega")');
      assert.ok(await m.locator(".ent-tarjeta").count() > 0, "la Entrega de todas las camas");
      assert.equal(await m.locator(".ent-escribir").count(), 0, "el médico no escribe la historia");
      await m.click('[aria-label="Mi cuenta"]');
      assert.match(await m.textContent('aside[aria-label="Mi cuenta"]'), /Médico UCI · solo lectura/);
      await c.close();
    });

    await prueba("Médico UCI en el PC: la unidad, la sábana de cada paciente, ↑ ↓ para cambiar, la APK y la lista del día", async () => {
      const c = await navegador.newContext({ viewport: { width: 1366, height: 820 } });
      const m = await c.newPage();
      vigilar(m);
      await m.goto(URL + "#celular");
      await m.fill("#rut", "medico.uci@demo.upc");
      await m.fill("#pin", "kine");
      await m.click("button[type=submit]");
      // El mismo enlace y la misma cuenta: en pantalla ancha, Kaptus de escritorio (no la app del celular).
      await m.waitForSelector(".mpc .mpc-grilla");
      assert.equal(await m.locator(".app-cel").count(), 0, "no es la app del celular");
      const n = await m.locator(".mpc-tarjeta").count();
      assert.ok(n > 0, "una tarjeta por cama ocupada");
      await m.click('.mpc-filtros button:has-text("En VM")');
      assert.ok(await m.locator(".mpc-tarjeta").count() <= n, "el filtro En VM acota");
      await m.click('.mpc-filtros button:has-text("Todas")');
      await m.locator(".mpc-tarjeta").first().click();
      await m.waitForSelector(".mpc-detalle .sabana-vista");
      const primera = await m.locator(".mpc-detalle").getAttribute("aria-label");
      assert.match(await m.textContent(".mpc-ficha"), /Ingreso \d\d-\d\d-\d{4}/, "fecha de ingreso a la vista");
      // Sin evoluciones ni botones de registrar.
      for (const t of ["Monitorización", "Guardar", "Dar de alta"]) assert.equal(await m.locator(`.mpc button:has-text("${t}")`).count(), 0, "sin " + t);
      await m.keyboard.press("ArrowDown");
      await m.waitForFunction((a) => document.querySelector(".mpc-detalle")?.getAttribute("aria-label") !== a, primera);
      await m.click('.mpc-pestanas [role=tab]:has-text("APK")');
      await m.waitForSelector(".mpc-apk-vista");
      await m.click('button:has-text("Lista del día para imprimir")');
      await m.frameLocator(".visor-hoja-marco").locator("text=Pacientes UCI").waitFor();
      await m.click('.visor-hoja [aria-label="Cerrar"]');
      await m.click(".mpc-marca");
      await m.waitForSelector(".mpc-grilla");
      await m.click('button:has-text("Salir")');
      await m.waitForSelector("#rut");
      await c.close();
    });

    await prueba("cambiar un paciente de cama: solo a camas libres, y todo lo suyo lo sigue", async () => {
      // Se libera la 16 desde el PC (una cama libre es el unico destino posible).
      await pc.click('[role=tab]:has-text("Tablero")');
      await pc.click('.cama:has-text("UCI-16")');
      await pc.click('button:text-is("Dar de alta")');
      await pc.selectOption("#destino-egreso", "Medicina");
      await pc.click('button:has-text("Confirmar alta y borrar la identidad")');
      await pc.waitForTimeout(600);
      await cel.goto(URL + "#celular");
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.waitForSelector('article[aria-label="Cama UCI-04"]');
      const antes = await cel.textContent('article[aria-label="Cama UCI-04"]');
      // Las flechas de la tarjeta abren el panel con las camas libres; se elige y se confirma.
      await cel.click('article[aria-label="Cama UCI-04"] button[aria-label="Cambiar de cama · Cama 4"]');
      const panel = cel.locator('[role=dialog][aria-label="Cambiar de cama · Cama 4"]');
      await panel.waitFor();
      const opciones = await panel.locator(".camas-destino button").allTextContents();
      assert.deepEqual(opciones, ["16"], "solo las camas libres: " + opciones.join(" | "));
      assert.match(await panel.locator(".pie-inf .btn.primary").textContent(), /Elige la cama/);
      await panel.locator('.camas-destino button[data-cama="UCI-16"]').click();
      assert.match(await panel.locator(".pie-inf .btn.primary").textContent(), /Confirmar: Cama 4 → Cama 16/);
      await panel.locator(".pie-inf .btn.primary").click();
      await panel.waitFor({ state: "detached" });
      assert.match(await aviso(), /aseo terminal/);
      await cel.waitForSelector('article[aria-label="Cama UCI-16"]');
      assert.equal(
        (await cel.textContent('article[aria-label="Cama UCI-16"]')).replace("Cama 16", "Cama 4"),
        antes,
        "la vía, el tubo, los días de VM y las alertas van con el paciente"
      );
      // La cama que deja queda libre, y el PC muestra al paciente en la nueva.
      await cel.waitForSelector("article.cama-sin");
      assert.equal(await cel.locator('article.cama-sin:has-text("Cama 4")').count(), 1, "la cama que deja queda libre");
      await pc.waitForTimeout(900);
      await pc.click('.cama:has-text("UCI-16")');
      assert.match(await pc.textContent(".detail-head"), /UCI-16 · Paciente Prueba Cuatro/);
      // Y desde el PC vuelve a su cama.
      await pc.click('.detail-head button[aria-label="Cambiar de cama · Cama 16"]');
      await pc.selectOption("#tc-cama", "UCI-04");
      await pc.click('button:text-is("Trasladar")');
      await pc.waitForTimeout(700);
      assert.match(await pc.textContent(".detail-head"), /UCI-04 · Paciente Prueba Cuatro/);
    });

    await prueba("kinesiterapia como evento: KTM con nivel (pide el nivel), IMT, educación y PVE no realizada con su razón", async () => {
      if (await cel.locator('button:has-text("‹ Pacientes")').count()) await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-09"] button:has-text("Eventos")');
      await cel.waitForSelector('section:has(h3:text-is("Kinesiterapia"))');
      await cel.click('.evgrid button:has-text("Terapia física (KTM)")');
      await cel.waitForSelector("#evf-niv");
      await cel.click('button:text-is("Registrar")');
      assert.match(await aviso(), /Elige el nivel/);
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
      assert.equal(await cel.locator('.evgrid button:has-text("Extubación accidental")').count(), 0, "lo del tubo no se ofrece sin TET");
      // PVE no realizada en una cama con TET: siempre con razón.
      await cel.click('button:has-text("‹ Pacientes")');
      await cel.click('article[aria-label="Cama UCI-01"] button:has-text("Eventos")');
      assert.equal(await cel.locator('.evgrid button:has-text("Extubación accidental")').count(), 1);
      await cel.click('.evgrid button:has-text("PVE no realizada")');
      await cel.click('button:text-is("Registrar")');
      assert.match(await aviso(), /por qué no se realizó/);
      // Las del Protocolo de Destete, en dos niveles (25-nov-2026): 3 + 8, más «Otra» y la vacía.
      assert.equal(await cel.locator("#evf-raz option").count(), 13, "las 11 razones del protocolo, «Otra» y la vacía");
      assert.deepEqual(await cel.locator("#evf-raz optgroup").evaluateAll((g) => g.map((x) => x.label)), ["No aplica el protocolo (vale para el episodio)", "Criterio de la evaluación diaria (vale para hoy)"]);
      await cel.selectOption("#evf-raz", "Otra");
      await cel.click('button:text-is("Registrar")');
      assert.match(await aviso(), /Con «Otra», escribe cuál es la razón/);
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
      assert.match(await cel.textContent(".vence-hoy summary"), /Vence hoy en la unidad/);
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
      assert.match(await cel.textContent('button[aria-label="Sala · Cama 2"] .sala8-n'), /✓/);
      // Cama 2 es de Diego (01–06): la campana le avisa.
      await cel.click('button.bt-cab[aria-label^="Avisos"]');
      await cel.waitForSelector('[role=dialog][aria-label="Avisos"]');
      assert.match(await cel.textContent('[role=dialog][aria-label="Avisos"]'), /Cama 2 · Ronda[\s\S]*Filtro HME vencido/);
      await cel.click(".velo-inicio", { position: { x: 20, y: 20 } });
      // La sala en 8 bits con el inventario del RCE (25-nov-2026): tocar deja en la sala, otro toque pone
      // en uso o mueve, y «sigue igual» confirma la ronda. Cada toque se guarda (la cola los sube).
      await cel.waitForSelector(".sala8-grilla");
      // Quien tiene camas de atrás (o ninguna elegida) ve la unidad entera y los depósitos; el resto, solo sus camas.
      assert.deepEqual(await cel.locator(".sala8-secs button").allTextContents(), ["Adelante", "Medio", "Atrás", "Bodega", "Equipos médicos", "Préstamos", "Stock"]);
      assert.equal(await cel.locator(".sala8-cama").count(), 6);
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
      assert.equal(await sDlg.locator('button[aria-label="En la sala · V60 Nº1"]').count(), 0, "el V60 salió de la cama 4");
      await sDlg.locator('button:has-text("Sigue igual")').click();
      await sDlg.waitFor({ state: "detached" });
      assert.match(await cel.textContent('button[aria-label="Sala · Cama 4"]'), /Savina 3/);
      assert.match(await cel.textContent('button[aria-label="Sala · Cama 4"] .sala8-n'), /✓/);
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
        assert.ok(await cel.locator(".sala8-cama.libre canvas.sprite8").count() > 0, "la cama libre muestra su equipo");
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
      assert.match(await bDlg.locator('[role=alert]').textContent(), /en uso en Cama 4/);
      await bDlg.locator('button[aria-label="Volver a la sala"]').click();
      await cel.click('.sala8-secs button:text-is("Préstamos")');
      await cel.click('button[aria-label="Agregar a préstamos"]');
      const pDlg = cel.locator('[role=dialog][aria-label="Agregar a préstamos"]');
      await pDlg.waitFor();
      assert.ok(await pDlg.locator('button[aria-label^="Llevar a préstamos · "]').first().isDisabled(), "sin unidad no se presta");
      await pDlg.locator("input").fill("Intermedio");
      await pDlg.locator('button[aria-label="Llevar a préstamos · Savina 4"]').click();
      await cel.waitForSelector('.toast-app:has-text("Savina 4 queda en préstamos · Intermedio")');
      await pDlg.locator('button[aria-label="Volver a la sala"]').click();
      await cel.waitForSelector('button[aria-label="Préstamos · Savina 4"]');
      await cel.click('.sala8-secs button:text-is("Stock")');
      await cel.click('button[aria-label="Ficha · Savina 4"]');
      const fDlg = cel.locator('[aria-label="Ficha · Savina 4"].ficha-equipo');
      await fDlg.waitFor();
      assert.match(await fDlg.textContent(), /Préstamo · Intermedio/);
      await fDlg.locator("input").fill("SV-12345");
      await fDlg.locator('button:text-is("Guardar n.º de serie")').click();
      await cel.waitForSelector('.toast-app:has-text("n.º de serie guardado")');
      await fDlg.locator('button:has-text("Está aquí")').click();
      await fDlg.waitFor({ state: "detached" });
      assert.match(await cel.textContent('button[aria-label="Ficha · Savina 4"]'), /SV-12345/);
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
      assert.equal(await cel.inputValue("#evf-dest"), "", "el destino no viene elegido");
      await cel.click('button:text-is("Confirmar egreso")');
      assert.match(await aviso(), /Elige el destino del egreso/);
      await cel.selectOption("#evf-dest", "Medicina");
      await cel.click('button:text-is("Confirmar egreso")');
      await cel.waitForSelector('.toast-app:has-text("dada de alta")');
      await cel.waitForSelector('article.cama-sin:has-text("Cama 9")');
      assert.equal(await cel.locator('article[aria-label="Cama UCI-09"]:not(.cama-sin)').count(), 0, "el paciente sale de la lista");
    });

    await prueba("Estación en tres grupos: Entrega, Estadística, Indicadores y Archivados (deshacer alta)", async () => {
      await pc.waitForTimeout(800);
      const grupos = await pc.locator(".grupos-tabs .grupo-titulo").allTextContents();
      assert.deepEqual(grupos, ["Turno", "Cifras", "Archivo"]);
      const foto = async (n) => { if (process.env.FOTO_EST) { await pc.waitForTimeout(300); await pc.screenshot({ path: `${process.env.FOTO_EST}-${n}.png`, fullPage: true }); } };
      // Entrega: la ficha de cada cama se arma con lo registrado; el pendiente se guarda.
      await pc.click('[role=tab]:text-is("Entrega")');
      await pc.waitForSelector(".ent-ficha");
      assert.ok(await pc.locator(".ent-ficha").count() > 0);
      assert.match(await pc.textContent(".ent-ficha"), /Cómo queda[\s\S]*Eventos del turno[\s\S]*Atención/);
      await pc.locator(".ent-ficha textarea").first().fill("Vigilar trabajo respiratorio.");
      await pc.click('button:has-text("Guardar como entregada")');
      await pc.waitForSelector('.pill:has-text("Entregada a las")');
      await foto("entrega");
      // Estadística: KTR, KTM / IMT, modo ventilatorio y eventos por cama.
      await pc.click('[role=tab]:text-is("Estadística")');
      await pc.click('[aria-label="Periodo"] button:text-is("Este mes")');
      const cols = await pc.locator(".est-tabla thead th").allTextContents();
      assert.deepEqual(cols, ["Cama", "Modo ventilatorio", "KTR", "KTM / IMT", "APK", "Eventos (PVE incluida)", "Firmó"]);
      assert.ok(await pc.locator(".est-tabla tbody tr").count() > 0, "hay camas con registros este mes");
      await pc.waitForSelector('.est-tabla tbody tr:has-text("Cama 9"):has-text("nivel 4 · PTO · IMT")');
      assert.match(await pc.textContent(".est-dos"), /Infección activa/);
      await foto("estadistica");
      // Indicadores: los cuatro principales con su meta.
      await pc.click('[role=tab]:text-is("Indicadores")');
      const kpis = await pc.locator(".ind-kpi .t").allTextContents();
      assert.deepEqual(kpis, ["Fracaso de extubación (≤ 24 h)", "Autoextubaciones y accidentales", "Extubación fuera de protocolo", "PVE realizadas"]);
      assert.match(await pc.textContent(".ind-kpis"), /meta < 15 %/);
      assert.match(await pc.textContent('[aria-label="Indicadores"]'), /Egresos por destino[\s\S]*Medicina/);
      await foto("indicadores");
      // Archivados: la cama 9 recién egresada se puede deshacer.
      await pc.click('[role=tab]:text-is("Archivados")');
      const fila9 = pc.locator('.est-tabla tbody tr:has-text("Cama 9")');
      await fila9.waitFor();
      assert.match(await fila9.textContent(), /Medicina/, "el destino del egreso queda en el archivo");
      await fila9.locator('button:has-text("Ver sábana")').click();
      await pc.waitForSelector('[aria-label="Sábana del episodio"]');
      await foto("archivados");
      await fila9.locator('button:has-text("Deshacer alta")').click();
      await fila9.locator('button:has-text("Sí, deshacer")').click();
      await pc.waitForSelector('.est-tabla tbody tr:has-text("Cama 9")', { state: "detached" });
      await pc.click('[role=tab]:text-is("Tablero")');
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
      assert.match(await aviso(), /Motivo de la extubación sin protocolo/, "sin motivo no se guarda");
      await cel.selectOption("#in-ext-motivo", "MENOS_24H_VM");
      if (await cel.locator("#in-vigilia").count()) await cel.selectOption("#in-vigilia", "VIGIL_ALERTA");
      for (const id of ["in-vent-flujo", "in-vent-fio2"]) if (await cel.locator(`#${id}`).count()) await cel.fill(`#${id}`, id.endsWith("fio2") ? "28" : "3");
      await cel.click("#btn-guardar-control");
      await cel.waitForTimeout(600);
      assert.match(await aviso(), /Extubación fuera de protocolo registrada: este control es el inmediato post extubación/);
      await cel.waitForSelector('article[aria-label="Cama UCI-06"]');
      assert.doesNotMatch(await cel.textContent('article[aria-label="Cama UCI-06"]'), /TET 7\.5/, "la cama quedó con vía aérea natural");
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
