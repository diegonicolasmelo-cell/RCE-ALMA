#!/usr/bin/env node
/*
 * e2e mínimo de la pantalla del RCE servida por Django (bloque 4a de la etapa 4). Datos INVENTADOS.
 *
 *   NODE_PATH=<carpeta con playwright> node e2e/rce-pantalla.cjs
 *
 * Levanta Django (servidor/.venv, DEBUG, dos SQLite temporales), siembra (e2e/rce-pantalla-sembrar.py) y con
 * Chromium: abre /rce/, entra con correo + PIN, ve las camas, guarda una evolución inventada por el api() de la
 * pantalla (el adaptador: cookie + CSRF + patientId), comprueba que una pestaña vieja se rechaza (4b), «Cambiar de
 * persona» y el XSS almacenado (4c; revisión de seguridad del PR #64): las cargas sembradas en NOMBRE (comilla doble
 * en title="…"), DIAGNOSTICO (<b onmouseover>), VIA_AEREA (<img onerror>), ID_CAMA (entidad &#39; dentro de
 * onclick="mover('…')"), id y firma de una sugerencia y TEXTO_GENERADO de una evolución, pintadas por las funciones
 * reales de Diego, NO se ejecutan con el filtro; con el filtro anterior (solo «<») SÍ las de comillas y entidades, y
 * sin filtro todas. También la ida y vuelta: la ficha de identificación con O'Ryan y comillas se vuelve a guardar y
 * queda igual en la base.
 * Escrituras de la pantalla (arreglos A2, A4 y A5): una pestaña vieja que da de alta o guarda metas después de que la
 * cama cambió de paciente se rechaza sin escribir (las funciones reales de Diego: egreso/_ejecutarEgreso y
 * metasAbrir/metasGuardar); dos pestañas en el mismo equipo (en la B entra otra persona: la A pide el PIN y no
 * escribe hasta que vuelve a entrar quien la tenía); y con RCE_SOLO_LECTURA encendido (un segundo servidor sobre las
 * mismas bases) el aviso amarillo y el mensaje claro al intentar guardar.
 * Necesita la copia congelada: `cd servidor && .venv/bin/python manage.py rce_pantalla_traer`.
 */
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { chromium } = require("playwright");

const RAIZ = path.resolve(__dirname, "..");
const SRV = path.join(RAIZ, "servidor");
const PY = path.join(SRV, ".venv", "bin", "python");
const PUERTO = 8000 + Math.floor(Math.random() * 900);
const BASE = `http://127.0.0.1:${PUERTO}`;
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "rce-pantalla-e2e-"));
const ENV = {
  ...process.env, DEBUG: "true", SECRET_KEY: "e2e-no-secreto", KAPTUS_LLAVE_HASH: "", KAPTUS_PIMIENTA: "e2e-no-secreto",
  DATABASE_URL: `sqlite:///${TMP}/default.sqlite3`, DATABASE_RCE_URL: `sqlite:///${TMP}/rce.sqlite3`,
  RCE_LLAVE_IDENTIDAD: "e2e-no-secreto-identidad", RCE_LLAVE_HUELLA_RUT: "e2e-no-secreto-huella",
  MOVIL_PIMIENTA: "e2e-no-secreto-pimienta", RCE_API_TOKEN_CUERPO: "false",
};
const CORREO = "kine.e2e@inventado.test", CORREO2 = "kine.dos.e2e@inventado.test", PIN = "2468";
let fallas = 0;
function ok(cond, texto) { console.log((cond ? "  ✓ " : "  ✗ ") + texto); if (!cond) fallas++; }
function manage(args, extra) { return execFileSync(PY, ["manage.py", ...args], { cwd: SRV, env: { ...ENV, ...extra }, encoding: "utf8" }); }
// waitForFunction evalúa un texto y la CSP (sin 'unsafe-eval') lo prohíbe: se sondea con evaluate.
async function esperar(pag, fn, arg, ms = 20000) {
  const fin = Date.now() + ms;
  while (Date.now() < fin) { if (await pag.evaluate(fn, arg).catch(() => false)) return; await new Promise((r) => setTimeout(r, 150)); }
  throw new Error("No llegó a tiempo: " + String(fn).slice(0, 80));
}
// Dispara cada manejador en línea que nombre una marca __xss (lo que haría el mouse o un clic) y lee las marcas.
// Motivo = EXT_MOTIVO como CLAVE de motivosFuera (Indicadores); Foto = enlaces con href javascript: activo.
const MARCAS = ["Nombre", "Dx", "Img", "Cama", "Sug", "Firma", "Texto", "Motivo", "Foto"];
async function sondear(pag) {
  const disparar = () => pag.evaluate(() => {
    for (const el of document.querySelectorAll("*")) {
      for (const a of Array.from(el.attributes)) {
        if (!/^on/i.test(a.name) || !/__xss/.test(a.value)) continue;
        try { el.dispatchEvent(new Event(a.name.slice(2).toLowerCase(), { bubbles: false })); } catch (e) { /* sigue */ }
      }
    }
  });
  await disparar();
  // Sugerencias (coordinación): la función real de Diego, con su caja.
  await pag.evaluate(() => { if (!document.getElementById("sugCoordLista")) { const d = document.createElement("div");
    d.id = "sugCoordLista"; d.style.display = "none"; document.body.appendChild(d); } sugCoordRender(); });
  await pag.waitForTimeout(800);
  await disparar();
  // Evoluciones de un episodio archivado: TEXTO_GENERADO dentro de <pre>.
  await pag.evaluate(() => { ARC_VIEW = [{ cama: "3", patientId: "pid-e2e-xss", nombre: "Archivado", cod: "", fEgreso: "" }]; arcDetalle(0); });
  await pag.waitForTimeout(1200);
  await disparar();
  // Indicadores (segunda revisión del PR #64): indRender de Diego pinta las CLAVES de motivosFuera sin escapar.
  await pag.evaluate(() => { if (!document.getElementById("indOut")) { const d = document.createElement("div");
    d.id = "indOut"; d.style.display = "none"; document.body.appendChild(d); }
    return api("GET_INDICADORES", { desde: "2026-12-01", hasta: "2026-12-31" }).then((d) => indRender(d)); });
  // Historial de fallas de un ventilador: href="${x.foto}".
  await pag.evaluate(() => { if (!document.getElementById("vmFallasLista")) { const d = document.createElement("div");
    d.id = "vmFallasLista"; d.style.display = "none"; document.body.appendChild(d); } vmFallasCargar("VM_E2E"); });
  await pag.waitForTimeout(1200);
  await disparar();
  await pag.evaluate(() => { window.__xssFoto = Array.from(document.querySelectorAll("#vmFallasLista a"))
    .filter((a) => a.protocol === "javascript:").length; });
  await pag.waitForTimeout(300);
  return pag.evaluate((m) => Object.fromEntries(m.map((k) => [k, window["__xss" + k] || 0])), MARCAS);
}
// Abre /rce/ con el filtro cambiado (solo en el navegador de la prueba): «anterior» = el de 709a3ee (solo «<» de
// etiqueta), «ninguno» = sin filtro.
const FILTROS = {
  anterior: "var neutralizar = function n(x) { if (typeof x === 'string') return x.replace(/<(?!\\/?b>)(?=[A-Za-z\\/!?])/g, '\\u2039'); " +
    "if (Array.isArray(x)) return x.map(n); if (x && typeof x === 'object') { var o = {}; for (var k in x) o[k] = n(x[k]); return o; } return x; }, " +
    "restaurar = function (x) { return x; };",
  ninguno: "var neutralizar = function (x) { return x; }, restaurar = function (x) { return x; };",
};
// «c5d7f5d» = el filtro de la primera corrección, que no filtraba las claves de objeto (segunda revisión del PR #64).
const EN_FILTRO = { c5d7f5d: ["neutralizar: function (x) { return recorrer(x, neutralizarTexto, true); },",
  "neutralizar: function (x) { return recorrer(x, neutralizarTexto, false); },"] };
async function abrirConFiltro(navegador, modo) {
  const pag = await navegador.newPage();
  let cambiado = false;
  await pag.route(BASE + "/rce/", async (ruta) => {
    const resp = await ruta.fetch();
    const original = await resp.text();
    const cuerpo = EN_FILTRO[modo] ? original.replace(EN_FILTRO[modo][0], EN_FILTRO[modo][1])
      : original.replace("var neutralizar = FILTRO.neutralizar, restaurar = FILTRO.restaurar;", FILTROS[modo]);
    cambiado = cuerpo !== original;
    await ruta.fulfill({ response: resp, body: cuerpo });
  });
  await pag.goto(BASE + "/rce/");
  await pag.fill("#rceCorreo", CORREO); await pag.fill("#rcePin", PIN); await pag.click("#rceEntrar");
  await esperar(pag, () => typeof DB !== "undefined" && DB.length === 4);
  await pag.waitForTimeout(1000);
  return { pag, cambiado };
}
const leerJson = (paso) => JSON.parse(sembrar({ E2E_PASO: paso }).split("\n").find((l) => l.startsWith("{")));
const toasts = (pag) => pag.evaluate(() => Array.from(document.querySelectorAll("#tc .toast")).map((t) => t.textContent).join(" | "));
async function entrarComo(pag, correo) {
  await pag.fill("#rceCorreo", correo); await pag.fill("#rcePin", PIN); await pag.click("#rceEntrar");
}
const sembrar = (extra) => manage(["shell", "-c", fs.readFileSync(path.join(__dirname, "rce-pantalla-sembrar.py"), "utf8")], extra);

(async () => {
  manage(["migrate", "-v0"]);
  manage(["migrate", "--database", "rce", "-v0"]);
  sembrar({});
  const srv = spawn(PY, ["manage.py", "runserver", `127.0.0.1:${PUERTO}`, "--noreload"], { cwd: SRV, env: ENV, stdio: ["ignore", "ignore", "pipe"] });
  let log = ""; srv.stderr.on("data", (d) => { log += d; });
  let srvSL = null;
  const navegador = await chromium.launch();
  try {
    for (let i = 0; i < 50; i++) { try { if ((await fetch(BASE + "/salud")).ok) break; } catch (_) {} await new Promise((r) => setTimeout(r, 200)); }
    const contexto = await navegador.newContext();   // un mismo equipo: la pestaña B (A4) comparte sus cookies
    const pagina = await contexto.newPage();
    const errores = []; pagina.on("pageerror", (e) => errores.push(String(e)));
    const r = await pagina.goto(BASE + "/rce/");
    ok(r.status() === 200, "GET /rce/ responde 200");
    const csp = r.headers()["content-security-policy"] || "";
    ok(/frame-ancestors 'none'/.test(csp) && r.headers()["x-frame-options"] === "DENY", "CSP y X-Frame-Options");
    await pagina.waitForSelector("#rceIng.on", { timeout: 10000 });
    ok(await pagina.evaluate(() => typeof DB === "undefined" || DB.length === 0), "sin sesión no se cargan camas");
    await pagina.fill("#rceCorreo", CORREO);
    await pagina.fill("#rcePin", "0000");
    await pagina.click("#rceEntrar");
    await esperar(pagina, () => /incorrecto/.test(document.querySelector("#rceIngMsg").textContent));
    ok(true, "PIN errado: «Correo o PIN incorrecto»");
    await pagina.fill("#rcePin", PIN);
    await pagina.click("#rceEntrar");
    await esperar(pagina, () => typeof DB !== "undefined" && DB.length === 4);
    ok(!(await pagina.isVisible("#rceIng.on")), "entra con correo + PIN y se cierra el ingreso");
    await esperar(pagina, () => /Paciente/.test(document.querySelector("#bedGrid").innerText));
    ok(true, "ve las camas (cama 1 con su paciente en la grilla)");
    // RUT obligatorio (13-dic-2026): «Falta RUT» en la tarjeta, se completa y después no se puede borrar.
    const faltan = () => pagina.evaluate(() => Array.from(document.querySelectorAll("#bedGrid .rceFaltaRut")).length);
    ok((await faltan()) === 3, "«Falta RUT» en las tres camas ocupadas sin RUT (la libre, no)");
    ok(await pagina.evaluate(() => /obligatorio al ingresar/.test(document.querySelector("#fRut").parentNode.querySelector("label").textContent)
      && /ficha/.test(document.querySelector("#fCodHosp").parentNode.querySelector("label").textContent)), "el formulario rotula el RUT como obligatorio");
    if (process.env.CAPTURA) await pagina.screenshot({ path: process.env.CAPTURA });
    const identificar = async (rut) => {
      await pagina.evaluate((x) => { identAbrir("2"); document.querySelector("#idRut").value = x; document.querySelector("#tc").innerHTML = ""; identGuardar(); }, rut);
      await esperar(pagina, () => document.querySelectorAll("#tc .toast").length > 0);
      return toasts(pagina);
    };
    ok(/Identificación corregida/.test(await identificar("21.555.666-2")) && (await faltan()) === 2, "al completar el RUT de la cama 2, su aviso se va");
    ok(/no se puede borrar/.test(await identificar("")) && (await faltan()) === 2, "borrar el RUT se rechaza con un mensaje claro");
    await pagina.evaluate(() => { identCerrar(); document.querySelector("#tc").innerHTML = ""; });
    const sinRut = await pagina.evaluate(() => api("GUARDAR_EVOLUCION", { ID_CAMA: "3", TURNO_KEY: hoy() + "-Dia", ES_INGRESO: true,
      PAC_NOMBRE: "Inventada Sin Rut", PLAN_FIRMA_KINE: "KE2E" }).then(() => "guardó", (e) => String(e)));
    ok(/Falta el RUT/.test(sinRut), "el PC no ingresa a un paciente sin RUT ni código: «" + sinRut.slice(0, 90) + "»");
    ok(await pagina.evaluate(() => abrirPanel.length === 3 && medirDesdeTarjeta.length === 2),
      "el adaptador envuelve abrirPanel y medirDesdeTarjeta sin cambiar su aridad (guardia ficha_y_antes de Diego)");
    ok(/KE2E/.test(await pagina.innerText("#rceCambiar")),"botón «Cambiar de persona» con la firma");
    ok(await pagina.evaluate(() => { const b = document.getElementById("rceCambiar"), r = b.getBoundingClientRect();
      return !!b.closest("#hSes") && r.top < 60 && r.right <= innerWidth && document.documentElement.scrollWidth <= innerWidth; }), "y va en la barra de arriba, sin salirse del ancho");
    const cookies = await pagina.context().cookies();
    const galleta = cookies.find((c) => c.name === "rce_sesion");
    ok(galleta && galleta.httpOnly && galleta.sameSite === "Strict", "cookie de sesión HttpOnly + SameSite=Strict");
    ok(await pagina.evaluate(() => !document.cookie.includes("rce_sesion")), "el JS de la página no ve la sesión");

    // 4c: XSS almacenado con el filtro (revisión del PR #64): ninguna carga se ejecuta
    await pagina.waitForTimeout(800);
    const conFiltro = await sondear(pagina);
    ok(MARCAS.every((k) => conFiltro[k] === 0), "4c: con el filtro NINGUNA carga se ejecuta " + JSON.stringify(conFiltro));
    const grilla = await pagina.innerText("#bedGrid");
    ok(/‹img/.test(grilla) && /OʼRyan ＂Toto＂ DʼAngelo R&B/.test(grilla), "4c: se ven como texto («‹img…», «OʼRyan ＂Toto＂»)");
    const titulo = await pagina.evaluate(() => document.querySelector(".pname").getAttribute("title"));
    ok(/^＂ onmouseover=＂/.test(titulo || ""), "4c: la comilla doble de NOMBRE queda dentro de title=\"…\"");
    await pagina.evaluate(() => { const m = document.getElementById("arcMod"); if (m) m.classList.remove("on");
      const o = document.getElementById("ovl"); if (o) o.classList.remove("on"); });

    // Una columna *_JSON se filtra por dentro y sigue siendo JSON: _tlFaseTxt de Diego (JSON.parse de FASE_JSON).
    const fase = await pagina.evaluate(() => api("GET_HISTORIAL_PACIENTE", { idCama: "3", patientId: "pid-e2e-xss" })
      .then((d) => _tlFaseTxt(d.evoluciones.find((e) => e.ID_EVOLUCION === "EVO_E2E_XSS"))));
    ok(fase === "‹img src=x onerror=window.__xssJson=1> + OʼRyan ＂x＂", "4c: FASE_JSON filtrado por dentro y JSON.parse de Diego sigue: «" + fase + "»");

    // Ida y vuelta: la ficha de identificación (O'Ryan, comillas, &#39;, barra invertida) se vuelve a guardar igual
    await pagina.evaluate(() => identAbrir("2"));
    const enFicha = await pagina.inputValue("#idNombre");
    ok(enFicha === "OʼRyan ＂Toto＂ DʼAngelo R&B", "ida y vuelta: la ficha muestra «" + enFicha + "»");
    await pagina.evaluate(() => identGuardar());
    await esperar(pagina, () => !document.getElementById("idMod").classList.contains("on"));
    const guardada = JSON.parse(sembrar({ E2E_PASO: "leer_cama2" }).split("\n").find((l) => l.startsWith("{")));
    ok(guardada.NOMBRE === guardada.esperado[0] && guardada.DIAGNOSTICO === guardada.esperado[1],
      "ida y vuelta: NOMBRE y DIAGNOSTICO quedan exactos en la base (" + JSON.stringify([guardada.NOMBRE, guardada.DIAGNOSTICO]) + ")");

    // Guardar una evolución inventada por el api() de la pantalla
    const hoy = await pagina.evaluate(() => (typeof v === "function" && v("gDate")) || hoy());
    const turno = await pagina.evaluate(() => SHIFT);
    await pagina.evaluate(() => abrirPanel("1", false));
    const guardado = await pagina.evaluate((tk) => api("GUARDAR_EVOLUCION", { ID_CAMA: "1", TURNO_KEY: tk,
      PLAN_FIRMA_KINE: "KE2E", PLAN_NOTA_TURNO: "Evolución inventada e2e" }).then((d) => ({ ok: true, d }), (e) => ({ ok: false, e: e.message })), `${hoy}-${turno}`);
    ok(guardado.ok, "guarda una evolución inventada" + (guardado.ok ? "" : ": " + guardado.e));
    const evos = await pagina.evaluate((f) => api("GET_EVOS_DEL_DIA", { fecha: f }), hoy);
    ok(Array.isArray(evos) && evos.some((e) => String(e.ID_CAMA) === "1" && e.PLAN_FIRMA_KINE === "KE2E"), "la evolución vuelve con la firma de la sesión");

    // 4b: una pestaña vieja (la cama cambió de paciente después de abrir el formulario) se rechaza
    await pagina.evaluate(() => abrirPanel("1", false));
    // A2: el egreso y las metas de la cama 1 se abren con el paciente de antes
    await pagina.evaluate(() => { metasAbrir("1"); egreso("1"); labPegarAbrir("1"); labCerrar(); });
    // Barrido de la pestaña vieja (PR #78): la escala se abre desde la tarjeta, como en el turno (el adaptador toma el
    // paciente AL ABRIR, nunca el de DB al enviar).
    await pagina.evaluate(() => { escalaDesdeTarjeta("1", "ecf"); cerrarEscala("mEcf"); });
    ok((await pagina.evaluate(() => window.__rceSinEnvolver)).length === 0,
      "M3: el adaptador envolvió todas las funciones de Diego que necesita (__rceSinEnvolver vacío)");
    sembrar({ E2E_PASO: "cambiar_paciente" });
    const vieja = await pagina.evaluate((tk) => api("GUARDAR_EVOLUCION", { ID_CAMA: "1", TURNO_KEY: tk, PLAN_FIRMA_KINE: "KE2E" })
      .then(() => "guardó", (e) => e.message), `${hoy}-${turno}`);
    // Desde el PR #72 el mensaje es el de Diego 0b22283 («…ya no está en la cama 1 (una pestaña antigua)…»).
    ok(/ya no está en la cama 1 \(una pestaña antigua\)/.test(vieja), "4b: GUARDAR_EVOLUCION de una pestaña vieja se rechaza («" + vieja.slice(0, 60) + "…»)");
    const escala = await pagina.evaluate(() => api("EPISODIO_ESCALA", { idCama: "1", escala: "ECF", valor: "3", items: "" })
      .then(() => "guardó", (e) => e.message));
    ok(/otro paciente/.test(escala), "4b: EPISODIO_ESCALA con el paciente de la pantalla vieja se rechaza");
    await pagina.evaluate(() => { document.getElementById("tc").innerHTML = ""; _ejecutarEgreso("Domicilio", "Alta"); });
    await esperar(pagina, () => /otro paciente/.test(document.getElementById("tc").innerText));
    ok(true, "A2: DAR_ALTA de una pestaña vieja (egreso de Diego) se rechaza: «" + (await toasts(pagina)).slice(0, 70) + "…»");
    await pagina.evaluate(() => { document.getElementById("tc").innerHTML = ""; document.getElementById("mt_protPulm").checked = true; metasGuardar("1"); });
    await esperar(pagina, () => /otro paciente/.test(document.getElementById("tc").innerText));
    ok(true, "A2: GUARDAR_METAS de una pestaña vieja (metas de Diego) se rechaza: «" + (await toasts(pagina)).slice(0, 70) + "…»");
    const gsaAntes = leerJson("leer_estado").gsa;
    const gas = await pagina.evaluate(() => api("GSA_PEGAR", { idCama: "1", fecha: "2026-12-10", hora: "10:00", valores: { PH: 7.31 } })
      .then(() => "guardó", (e) => e.message));
    ok(/cambió de paciente/.test(gas) && leerJson("leer_estado").gsa === gsaAntes,
      "M1: GSA_PEGAR (laboratorio pegado en la tarjeta) de una pestaña vieja se rechaza y no inserta el gas («" + gas.slice(0, 50) + "…»)");
    const cama1 = leerJson("leer_cama1");
    ok(cama1.OCUPADA === true && cama1.PATIENT_ID === "pid-e2e-otro" && !cama1.METAS_JSON && cama1.archivados === 0,
      "A2: la cama 1 sigue con el paciente nuevo, sin metas y sin egreso " + JSON.stringify(cama1));
    await pagina.evaluate(() => { for (const id of ["egMod", "ovl"]) { const m = document.getElementById(id); if (m) m.classList.remove("on"); }
      const d = document.getElementById("metasDlg"); if (d) d.classList.add("hidden"); });

    // A4: dos pestañas en el mismo equipo. En la B entra otra persona; la A (que sigue mostrando a KE2E) no escribe.
    const pestanaB = await contexto.newPage();
    await pestanaB.goto(BASE + "/rce/");
    await esperar(pestanaB, () => typeof DB !== "undefined" && DB.length === 4);
    await pestanaB.click("#rceCambiar"); await pestanaB.waitForSelector("#rceIng.on");
    await entrarComo(pestanaB, CORREO2);
    await esperar(pestanaB, () => typeof DB !== "undefined" && DB.length === 4 && /KE2B/.test(document.getElementById("rceCambiar").textContent));
    const metasAntes = leerJson("leer_metas2");
    await pagina.evaluate(() => { window.__metas2 = api("GUARDAR_METAS", { idCama: "2", metas: { protPulm: true } }).then(() => "guardó", (e) => e.message); });
    await pagina.waitForSelector("#rceIng.on", { timeout: 10000 });
    const tituloA = await pagina.innerText("#rceIng h2");
    ok(/Otra persona entró/.test(tituloA), "A4: la pestaña A pide el PIN («" + tituloA + "») en vez de escribir como la otra persona");
    ok(JSON.stringify(leerJson("leer_metas2")) === JSON.stringify(metasAntes), "A4: mientras tanto no se escribió nada en la cama 2");
    await pagina.fill("#rcePin", PIN); await pagina.click("#rceEntrar");
    const reintento = await pagina.evaluate(() => window.__metas2);
    const metasDespues = leerJson("leer_metas2");
    ok(reintento === "guardó" && /protPulm/.test(metasDespues.METAS_JSON) && metasDespues.email === CORREO,
      "A4: al volver a entrar quien tenía la pestaña, se reintenta y sale a su nombre " + JSON.stringify(metasDespues));
    await pestanaB.close();

    // M3: la grilla mostraba al paciente de la cama 2; DB se refresca sin volver a pintar y el servidor ya tiene otro.
    await pagina.evaluate(() => renderGrid());
    sembrar({ E2E_PASO: "cambiar_paciente2" });
    await pagina.evaluate(() => { DB.find((c) => String(c.ID_CAMA) === "2").PATIENT_ID = "pid-e2e-nuevo2"; });
    const limpiar = await pagina.evaluate(() => api("LIMPIAR_CAMA", { idCama: "2" }).then(() => "guardó", (e) => e.message));
    const est = leerJson("leer_estado");
    ok(/otro paciente/.test(limpiar) && est.cama2[0] === true && est.cama2[1] === "pid-e2e-nuevo2",
      "M3: LIMPIAR_CAMA manda el paciente que se VIO (no el de DB al enviar) y se rechaza; la cama 2 sigue ocupada");

    // Cambiar de persona
    // El botón va en la barra de arriba (PC): con una ventana abierta encima, primero se cierra.
    await pagina.evaluate(() => document.querySelectorAll(".tlmodal.on, .spanel.on").forEach((m) => m.classList.remove("on")));
    await pagina.click("#rceCambiar");
    await pagina.waitForSelector("#rceIng.on");
    ok((await pagina.inputValue("#rceCorreo")) === "", "«Cambiar de persona» cierra la sesión y pide correo + PIN");
    const tras = await pagina.evaluate(() => fetch("/rce/api", { method: "POST", body: JSON.stringify({ accion: "WHOAMI", datos: {}, token: "" }) }).then((r) => r.json()));
    ok(tras.ok === false, "tras cambiar de persona el servidor ya no atiende la sesión anterior");

    // 4c sin el arreglo: con el filtro anterior (solo «<») SÍ corren las de comillas y entidades; sin filtro, todas
    const ant = await abrirConFiltro(navegador, "anterior");
    const sinArreglo = await sondear(ant.pag);
    ok(ant.cambiado && sinArreglo.Nombre > 0 && sinArreglo.Cama > 0 && sinArreglo.Sug > 0 && sinArreglo.Motivo > 0 && sinArreglo.Foto > 0,
      "4c: con el filtro ANTERIOR (709a3ee) SÍ se ejecutan NOMBRE con comilla, ID_CAMA con &#39;, el id de la sugerencia y el EXT_MOTIVO, y el href javascript: queda activo " + JSON.stringify(sinArreglo));
    const pri = await abrirConFiltro(navegador, "c5d7f5d");
    const sinClaves = await sondear(pri.pag);
    ok(pri.cambiado && sinClaves.Motivo > 0 && MARCAS.filter((k) => k !== "Motivo").every((k) => sinClaves[k] === 0),
      "4c: con el filtro de c5d7f5d (sin claves) SÍ se ejecuta el EXT_MOTIVO al abrir Indicadores, y nada más " + JSON.stringify(sinClaves));
    const nada = await abrirConFiltro(navegador, "ninguno");
    const sinFiltro = await sondear(nada.pag);
    ok(nada.cambiado && MARCAS.every((k) => sinFiltro[k] > 0), "4c: SIN filtro se ejecutan TODAS (y el href javascript: queda activo) " + JSON.stringify(sinFiltro));
    // A5: con RCE_SOLO_LECTURA encendido (otro servidor sobre las mismas bases), aviso visible y mensaje claro
    const PUERTO_SL = PUERTO + 1000;
    srvSL = spawn(PY, ["manage.py", "runserver", `127.0.0.1:${PUERTO_SL}`, "--noreload"], { cwd: SRV, env: { ...ENV, RCE_SOLO_LECTURA: "true" }, stdio: ["ignore", "ignore", "pipe"] });
    for (let i = 0; i < 50; i++) { try { if ((await fetch(`http://127.0.0.1:${PUERTO_SL}/salud`)).ok) break; } catch (_) {} await new Promise((r) => setTimeout(r, 200)); }
    const sl = await navegador.newPage();
    await sl.goto(`http://127.0.0.1:${PUERTO_SL}/rce/`);
    await sl.waitForSelector("#rceIng.on");
    await entrarComo(sl, CORREO);
    await esperar(sl, () => typeof DB !== "undefined" && DB.length === 4);
    ok(await sl.isVisible("#rceSoloLectura.on") && /solo lectura/i.test(await sl.innerText("#rceSoloLectura")),
      "A5: con RCE_SOLO_LECTURA se ve el aviso «" + (await sl.innerText("#rceSoloLectura")).slice(0, 40) + "…»");
    const tapa = await sl.evaluate(() => { const a = document.getElementById("rceSoloLectura").getBoundingClientRect();
      const h = document.querySelector(".hdr"); const r = h ? h.getBoundingClientRect() : null;
      return !r || a.bottom <= r.top + 0.5; });
    ok(tapa, "A5: el aviso va en el flujo, arriba de la barra de Diego, sin taparla");
    const metasSL = leerJson("leer_metas2");
    await sl.evaluate(() => { document.getElementById("tc").innerHTML = ""; metasAbrir("2"); document.getElementById("mt_protPulm").checked = false; metasGuardar("2"); });
    await esperar(sl, () => /solo lectura/.test(document.getElementById("tc").innerText));
    ok(true, "A5: guardar responde el mensaje claro de solo lectura: «" + (await toasts(sl)).slice(0, 80) + "…»");
    ok(JSON.stringify(leerJson("leer_metas2")) === JSON.stringify(metasSL), "A5: y no escribió nada");
    const normal = await navegador.newPage();
    await normal.goto(BASE + "/rce/"); await normal.waitForSelector("#rceIng.on");
    ok(!(await normal.isVisible("#rceSoloLectura.on")), "A5: con el interruptor apagado no hay aviso");

    ok(errores.length === 0, "sin errores de JS en la página" + (errores.length ? ": " + errores.slice(0, 2).join(" | ") : ""));
  } finally {
    await navegador.close();
    srv.kill();
    if (srvSL) srvSL.kill();
    fs.rmSync(TMP, { recursive: true, force: true });
  }
  if (fallas) { console.log(`\n${fallas} comprobación(es) fallaron.\n` + log.split("\n").filter((l) => /Error|Traceback/.test(l)).slice(0, 10).join("\n")); process.exit(1); }
  console.log("\nTodo bien.");
})().catch((e) => { console.error(e); process.exit(1); });
