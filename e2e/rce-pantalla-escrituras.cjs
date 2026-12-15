#!/usr/bin/env node
/*
 * e2e de las ESCRITURAS de cama desde la pantalla del RCE servida por Django (A8 de la nota de escrituras). Datos
 * INVENTADOS (e2e/rce-pantalla-escrituras-sembrar.py).
 *
 *   NODE_PATH=<carpeta con playwright> node e2e/rce-pantalla-escrituras.cjs
 *
 * Cada acción pasa por pantalla (las funciones reales de Diego cuando existen) → adaptador (paciente a la vista,
 * cookie + CSRF + X-RCE-Persona) → filtro (neutralizar / restaurar) → servidor. Por acción, en este orden:
 *   (c) pestaña vieja: se abre el formulario, otra pestaña cambia el paciente de la cama, y el guardado se rechaza
 *       («otro paciente») SIN escribir nada (la base queda igual y la auditoría anota el _RECHAZADO);
 *   (a) se recarga la pantalla (🔄 de Diego, `recargar`) y el mismo guardado entra con el paciente correcto (el nuevo):
 *       en la cama, en el archivado / gas y en la auditoría;
 *   (b) los textos con < > " ' ` \ & y «javascript:» vuelven a la base exactos (ida y vuelta del filtro), y ninguna
 *       carga se ejecuta en la pantalla (marcas window.__xssEsc*).
 * Acciones: DAR_ALTA (egreso de Diego), GUARDAR_IDENTIFICACION (identAbrir/identGuardar), GUARDAR_METAS
 * (metasAbrir/metasGuardar), MOVER_A_CAMA_VACIA e INTERCAMBIAR_CAMAS (mover + confirmación), LIMPIAR_CAMA (sin botón
 * en la pantalla de Diego: api() directo, que igual pasa por el adaptador y el filtro) y GSA_PEGAR (labPegarAbrir +
 * api(), como el e2e de la pantalla).
 * Pantalla de Diego (hoy 691eb09, 7.32): ANULAR_EVENTO desde `anularEvento` de Diego (sin motivo no sale nada; el servidor
 * rechaza un motivo vacío; con un motivo de la lista anula) y GENERAR_REM desde `generarREMui` (sin sesión de
 * coordinación no sale nada y el servidor rechaza sin coordToken; con la sesión, que se abre por las dos puertas de
 * Diego —la pestaña 🔐 y la llave del ➕— con el código del segundo factor que agrega el adaptador, genera). Con esa
 * sesión, Coordinación corrige SOLO la hora de ingreso y avisa lo que queda fuera de la hospitalización, y al guardar la
 * evolución se ve `avisoIngreso` (7.32). «Cambiar de persona» cierra también Coordinación. Las 4 acciones de gases por PDF que Diego retiró ya no están en la pantalla.
 * Coordinación en un PC compartido (revisión de la 7.32): otra persona, con una o dos pestañas, por «Cambiar de persona»
 * o tras el cierre por inactividad, no usa la sesión de quien la abrió; COORD_ENTRAR nunca se reenvía solo; y dos entradas
 * a la vez no traban el botón de la llave. Un anexo pasado del ➕ a medio escribir no se pierde si Coordinación vence (S1) o
 * la cierra «Cambiar de persona» en otra pestaña (S6): se avisa que NO se guardó, vuelve con lo escrito, nunca se reenvía
 * solo y queda a nombre de quien lo escribió; un «expiró» de otro token no cierra la sesión vigente.
 * Hora fija: el servidor (/_ensayo/reloj) y el navegador (clock de Playwright) parten juntos a las 12:00 del 14-dic-2026 y
 * corren desde ahí; así no aparece el aviso de fin de turno de Diego ni se cruza un corte. E2E_HORA=<ISO> la cambia. La
 * cookie de la sesión vence con el fin de turno de esa hora y el navegador la compara con la hora real: después de las 20:00
 * correr con E2E_HORA=2026-12-14T23:00:00-03:00.
 * Puerto propio (libre, lo da el sistema) y bases SQLite temporales: no choca con e2e/rce-pantalla.cjs ni con el
 * arnés de guardias. Control negativo: con E2E_CONTROL=sin-filtro la página se sirve sin el filtro y la prueba debe
 * FALLAR en (b) (las cargas se ejecutan). Necesita la copia congelada: `cd servidor && .venv/bin/python manage.py rce_pantalla_traer`.
 */
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");
const { chromium } = require("playwright");

const RAIZ = path.resolve(__dirname, "..");
const SRV = path.join(RAIZ, "servidor");
const PY = path.join(SRV, ".venv", "bin", "python");
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "rce-escrituras-e2e-"));
const ENV = {
  ...process.env, DEBUG: "true", SECRET_KEY: "e2e-no-secreto", KAPTUS_LLAVE_HASH: "", KAPTUS_PIMIENTA: "e2e-no-secreto",
  DATABASE_URL: `sqlite:///${TMP}/default.sqlite3`, DATABASE_RCE_URL: `sqlite:///${TMP}/rce.sqlite3`,
  RCE_LLAVE_IDENTIDAD: "e2e-no-secreto-identidad", RCE_LLAVE_HUELLA_RUT: "e2e-no-secreto-huella",
  MOVIL_PIMIENTA: "e2e-no-secreto-pimienta", RCE_API_TOKEN_CUERPO: "false", RCE_SOLO_LECTURA: "false",
  KAPTUS_ENSAYO: "1",   // solo para fijar la hora del servidor
};
const HORA = process.env.E2E_HORA || "2026-12-14T12:00:00-03:00";
const CORREO = "kine.esc@inventado.test", CORREO_B = "kine.b.esc@inventado.test", PIN = "1357";
const COORD = "coord.esc@inventado.test", CLAVE = "clave-inventada-coord-esc";
// Textos con los caracteres que el filtro neutraliza en lo que llega y restaura en lo que sale.
const TXT = {
  obs: "Obs O'Ryan \"x\" <img src=x onerror=window.__xssEscObs=1> & `t` \\ javascript:window.__xssEscJs=1",
  destino: "Otro <b>sitio</b> \"D'Angelo\" & `y`",
  nombre: "O'Ryan \"Toto\" <img src=x onerror=window.__xssEscNom=1> & `b` \\",
  dx: "Dx \"grave\" &#39; <b onmouseover=window.__xssEscDx=1>x</b> C:\\ruta javascript:alert(1)",
  otra: "No sentar \"hasta\" TAC <i>'ya'</i> & `z` \\",
  plan: "Plan O'Ryan: <svg onload=window.__xssEscPlan=1> \"PEEP\" & `w` \\ javascript:x",
};
let fallas = 0;
function ok(cond, texto) { console.log((cond ? "  ✓ " : "  ✗ ") + texto); if (!cond) fallas++; }
function manage(args, extra) { return execFileSync(PY, ["manage.py", ...args], { cwd: SRV, env: { ...ENV, ...extra }, encoding: "utf8" }); }
const sembrar = (extra) => manage(["shell", "-c", fs.readFileSync(path.join(__dirname, "rce-pantalla-escrituras-sembrar.py"), "utf8")], extra);
const leer = () => JSON.parse(sembrar({ E2E_PASO: "leer" }).split("\n").find((l) => l.startsWith("{")));
const paso = (p) => JSON.parse(sembrar({ E2E_PASO: p }).split("\n").find((l) => l.startsWith("{")));
const cambiar = (cama) => paso("cambiar:" + cama).pid;
const auditDe = (est, accion) => est.audit.filter((a) => a.accion === accion);
function puertoLibre() {
  return new Promise((res, rej) => {
    const s = net.createServer();
    s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => res(p)); });
    s.on("error", rej);
  });
}
// waitForFunction evalúa un texto y la CSP (sin 'unsafe-eval') lo prohíbe: se sondea con evaluate.
async function esperar(pag, fn, arg, ms = 20000) {
  const fin = Date.now() + ms;
  while (Date.now() < fin) { if (await pag.evaluate(fn, arg).catch(() => false)) return; await new Promise((r) => setTimeout(r, 150)); }
  throw new Error("No llegó a tiempo: " + String(fn).slice(0, 100));
}
// La pantalla terminó de arrancar: sin el ingreso a la vista, con la identidad y las camas de GET_BOOT (YO llega junto con
// ellas) y con la carga de la sábana de la unidad que Diego pide 1,5 s después (GET_HISTORIAL_UNIDAD) ya de vuelta. Tras
// una recarga, DB.length === 9 solo no basta: Diego pinta antes las camas guardadas en sessionStorage (sin YO), y una
// petición de arranque atrasada que llegue después de paso("inactiva") abre la pausa del PIN por su cuenta.
const pantallaLista = (pag) => esperar(pag, () => typeof DB !== "undefined" && DB.length === 9 && !document.querySelector("#rceIng.on")
  && !!(YO && YO.firma) && _HU.t > 0 && !_HU.deDisco && !_HU.cargando);
const toasts = (pag) => pag.evaluate(() => document.getElementById("tc").innerText);
const limpiarToasts = (pag) => pag.evaluate(() => { document.getElementById("tc").innerHTML = ""; });
async function esperarToast(pag, re) {
  await esperar(pag, (src) => new RegExp(src).test(document.getElementById("tc").innerText), re.source);
  return (await toasts(pag)).replace(/\s+/g, " ").slice(0, 90);
}
// 🔄 de Diego: vuelve a leer las camas; espera a que la cama tenga el paciente que se espera (o quede libre).
async function recargarHasta(pag, cama, pid) {
  await pag.evaluate(() => recargar());
  await esperar(pag, (a) => { const c = (DB || []).find((x) => String(x.ID_CAMA) === a.cama);
    return c && String(c.PATIENT_ID || "") === a.pid; }, { cama, pid });
  await pag.waitForTimeout(400);
}
async function cerrarModales(pag) {
  await pag.evaluate(() => {
    for (const id of ["egMod", "idMod", "ovl", "ucOvl", "sp"]) { const m = document.getElementById(id); if (m) m.classList.remove("on"); }
    for (const id of ["metasDlg", "labPegar"]) { const d = document.getElementById(id); if (d) d.classList.add("hidden"); }
  });
}
// Dispara cada manejador en línea que nombre una marca __xss y lee las marcas window.__xssEsc*.
async function marcasXss(pag) {
  await pag.evaluate(() => {
    for (const el of document.querySelectorAll("*")) {
      for (const a of Array.from(el.attributes)) {
        if (!/^on/i.test(a.name) || !/__xss/.test(a.value)) continue;
        try { el.dispatchEvent(new Event(a.name.slice(2).toLowerCase(), { bubbles: false })); } catch (e) { /* sigue */ }
      }
    }
    for (const a of document.querySelectorAll("a")) if (a.protocol === "javascript:" && /__xss/.test(a.href)) window.__xssEscHref = 1;
  });
  await pag.waitForTimeout(300);
  return pag.evaluate(() => Object.keys(window).filter((k) => /^__xssEsc/.test(k)));
}

(async () => {
  manage(["migrate", "-v0"]);
  manage(["migrate", "--database", "rce", "-v0"]);
  sembrar({});
  const PUERTO = Number(process.env.E2E_ESCRITURAS_PORT || 0) || await puertoLibre();
  const BASE = `http://127.0.0.1:${PUERTO}`;
  const srv = spawn(PY, ["manage.py", "runserver", `127.0.0.1:${PUERTO}`, "--noreload"], { cwd: SRV, env: ENV, stdio: ["ignore", "ignore", "pipe"] });
  let log = ""; srv.stderr.on("data", (d) => { log += d; });
  const navegador = await chromium.launch();
  try {
    for (let i = 0; i < 50; i++) { try { if ((await fetch(BASE + "/salud")).ok) break; } catch (_) {} await new Promise((r) => setTimeout(r, 200)); }
    const fijada = await (await fetch(BASE + "/_ensayo/reloj", { method: "POST", body: JSON.stringify({ iso: HORA }) })).json();
    ok(fijada.ok === true, "la hora del servidor queda fija en " + HORA);
    const equipo = async () => {   // un navegador (un PC): sus pestañas comparten cookie y localStorage
      const c = await navegador.newContext({ timezoneId: "America/Santiago" });
      await c.clock.install({ time: new Date(HORA) });
      return c;
    };
    const pag = await (await equipo()).newPage();
    const errores = []; pag.on("pageerror", (e) => errores.push(String(e)));
    const pedidas = [];   // las acciones que la pantalla manda a /rce/api, en orden
    pag.on("request", (r) => { if (r.url() === BASE + "/rce/api") try { pedidas.push(JSON.parse(r.postData()).accion); } catch (e) { /* sigue */ } });
    if (process.env.E2E_CONTROL === "sin-filtro") {   // control negativo: sin el filtro esta prueba DEBE fallar en (b)
      await pag.route(BASE + "/rce/", async (ruta) => {
        const resp = await ruta.fetch();
        await ruta.fulfill({ response: resp, body: (await resp.text()).replace("var neutralizar = FILTRO.neutralizar, restaurar = FILTRO.restaurar;",
          "var neutralizar = function (x) { return x; }, restaurar = function (x) { return x; };") });
      });
    }
    await pag.goto(BASE + "/rce/");
    await pag.waitForSelector("#rceIng.on", { timeout: 10000 });
    await pag.fill("#rceCorreo", CORREO); await pag.fill("#rcePin", PIN); await pag.click("#rceEntrar");
    await pantallaLista(pag);
    await pag.waitForTimeout(800);
    ok((await pag.evaluate(() => window.__rceSinEnvolver)).length === 0, "el adaptador envolvió todas las funciones de Diego");
    const grilla = await pag.innerText("#bedGrid");
    ok(/OʼRyan ＂Uno＂ ‹img/.test(grilla), "la grilla pinta los nombres neutralizados como texto («OʼRyan ＂Uno＂ ‹img…»)");

    // ── DAR_ALTA (cama 1): egreso de Diego ──────────────────────────────────────────────────────────────────────
    await pag.evaluate(() => egreso("1"));
    const pid1 = cambiar("1");
    await limpiarToasts(pag);
    await pag.evaluate((t) => { document.getElementById("egObs").value = t.obs; _ejecutarEgreso(t.destino, t.destino); }, TXT);
    const tAlta = await esperarToast(pag, /otro paciente/);
    let est = leer();
    ok(est.archivo.length === 0 && est.camas["1"].ocupada && est.camas["1"].pid === pid1
       && auditDe(est, "DAR_ALTA_RECHAZADO").some((a) => a.pid === "pid-esc-1"),
      "(c) DAR_ALTA de una pestaña vieja se rechaza sin archivar ni liberar la cama («" + tAlta + "»)");
    await cerrarModales(pag);
    await recargarHasta(pag, "1", pid1);
    await pag.evaluate(() => egreso("1"));
    await limpiarToasts(pag);
    await pag.evaluate((t) => { document.getElementById("egObs").value = t.obs; _ejecutarEgreso(t.destino, t.destino); }, TXT);
    await esperarToast(pag, /Egreso registrado/);
    est = leer();
    const arch = est.archivo[0] || {};
    ok(est.archivo.length === 1 && arch.pid === pid1 && arch.cama === "1" && !est.camas["1"].ocupada
       && auditDe(est, "DAR_ALTA").some((a) => a.pid === pid1 && a.firma === "KESC"),
      "(a) DAR_ALTA archiva al paciente correcto (" + arch.pid + ") con la firma de la sesión y libera la cama");
    ok(arch.obs === TXT.obs && arch.destino === TXT.destino && arch.motivo === TXT.destino,
      "(b) DAR_ALTA: OBSERVACIONES, DESTINO y MOTIVO vuelven exactos a la base " + JSON.stringify([arch.obs, arch.destino]));
    ok(arch.nombre === "Alta O'Ryan \"Uno\" <img src=x onerror=window.__xssEsc1=1> & `b`",
      "(b) DAR_ALTA: el NOMBRE archivado es el de la cama, sin pasar por el filtro");

    // ── GUARDAR_IDENTIFICACION (cama 2): identAbrir / identGuardar de Diego ─────────────────────────────────────
    await pag.evaluate((t) => { identAbrir("2"); document.getElementById("idNombre").value = t.nombre;
      document.getElementById("idDiag").value = t.dx; }, TXT);
    const pid2 = cambiar("2");
    await limpiarToasts(pag);
    await pag.evaluate(() => identGuardar());
    const tId = await esperarToast(pag, /otro paciente/);
    est = leer();
    ok(est.camas["2"].nombre === "Ident D'Angelo \"Dos\" R&B" && est.camas["2"].dx === "Dx inventado 2"
       && auditDe(est, "GUARDAR_IDENTIFICACION_RECHAZADO").some((a) => a.pid === "pid-esc-2"),
      "(c) GUARDAR_IDENTIFICACION de una pestaña vieja se rechaza y no cambia NOMBRE ni DIAGNOSTICO («" + tId + "»)");
    await cerrarModales(pag);
    await recargarHasta(pag, "2", pid2);
    await pag.evaluate((t) => { identAbrir("2"); document.getElementById("idNombre").value = t.nombre;
      document.getElementById("idDiag").value = t.dx; identGuardar(); }, TXT);
    await esperar(pag, () => !document.getElementById("idMod").classList.contains("on"));
    est = leer();
    // AUDIT_LOG de esta acción no lleva PATIENT_ID (su respuesta no lo trae): el paciente se comprueba en la cama.
    ok(est.camas["2"].pid === pid2 && est.camas["2"].ocupada && auditDe(est, "GUARDAR_IDENTIFICACION").some((a) => a.email === CORREO),
      "(a) GUARDAR_IDENTIFICACION se guarda en la cama 2, que sigue con el paciente correcto (" + pid2 + ")");
    ok(est.camas["2"].nombre === TXT.nombre && est.camas["2"].dx === TXT.dx,
      "(b) GUARDAR_IDENTIFICACION: NOMBRE y DIAGNOSTICO exactos en la base " + JSON.stringify([est.camas["2"].nombre, est.camas["2"].dx]));
    // Segunda vuelta: la ficha se abre con lo neutralizado y se vuelve a guardar sin tocar: la base queda igual.
    await pag.evaluate(() => { identAbrir("2"); identGuardar(); });
    await esperar(pag, () => !document.getElementById("idMod").classList.contains("on"));
    const enFicha = leer().camas["2"];
    ok(enFicha.nombre === TXT.nombre && enFicha.dx === TXT.dx, "(b) abrir y volver a guardar la ficha no cambia nada en la base");

    // ── GUARDAR_METAS (cama 3): metasAbrir / metasGuardar de Diego ──────────────────────────────────────────────
    const llenarMetas = (t) => { metasAbrir("3"); document.getElementById("mt_protPulm").checked = true;
      document.getElementById("mt_otra").value = t.otra; document.getElementById("mt_plan").value = t.plan; };
    await pag.evaluate(llenarMetas, TXT);
    const pid3 = cambiar("3");
    await limpiarToasts(pag);
    await pag.evaluate(() => metasGuardar("3"));
    const tMe = await esperarToast(pag, /otro paciente/);
    est = leer();
    ok(est.camas["3"].metas === "" && auditDe(est, "GUARDAR_METAS_RECHAZADO").some((a) => a.pid === "pid-esc-3"),
      "(c) GUARDAR_METAS de una pestaña vieja se rechaza sin escribir metas («" + tMe + "»)");
    await cerrarModales(pag);
    await recargarHasta(pag, "3", pid3);
    await pag.evaluate(llenarMetas, TXT);
    await limpiarToasts(pag);
    await pag.evaluate(() => metasGuardar("3"));
    await esperarToast(pag, /Metas guardadas/);
    est = leer();
    const metas = est.camas["3"].metas ? JSON.parse(est.camas["3"].metas) : {};
    ok(est.camas["3"].pid === pid3 && metas.protPulm === true && auditDe(est, "GUARDAR_METAS").some((a) => a.email === CORREO),
      "(a) GUARDAR_METAS se guarda en la cama 3 con el paciente correcto (" + pid3 + ")");
    ok(metas.otra === TXT.otra && metas.plan === TXT.plan, "(b) GUARDAR_METAS: «otra» y «plan» exactos en la base " + JSON.stringify([metas.otra, metas.plan]));
    await cerrarModales(pag);

    // ── MOVER_A_CAMA_VACIA (4 → 5): mover() de Diego + confirmación ────────────────────────────────────────────
    await pag.evaluate(() => mover("4"));
    const pid4 = cambiar("4");
    await limpiarToasts(pag);
    await pag.evaluate(() => mover("5"));
    await pag.waitForSelector("#ucOvl.on"); await pag.click("#ucOk");
    const tMo = await esperarToast(pag, /otro paciente/);
    est = leer();
    ok(!est.camas["5"].ocupada && est.camas["4"].ocupada && est.camas["4"].pid === pid4
       && auditDe(est, "MOVER_A_CAMA_VACIA_RECHAZADO").length === 1,
      "(c) MOVER_A_CAMA_VACIA de una pestaña vieja se rechaza: nadie se movió («" + tMo + "»)");
    await recargarHasta(pag, "4", pid4);
    await pag.evaluate(() => { if (MOVECAMA !== null) { MOVECAMA = null; renderGrid(); } mover("4"); });
    await limpiarToasts(pag);
    await pag.evaluate(() => mover("5"));
    await pag.waitForSelector("#ucOvl.on"); await pag.click("#ucOk");
    await esperarToast(pag, /trasladado/);
    est = leer();
    ok(!est.camas["4"].ocupada && est.camas["5"].ocupada && est.camas["5"].pid === pid4,
      "(a) MOVER_A_CAMA_VACIA lleva al paciente correcto (" + pid4 + ") a la cama 5 y libera la 4");
    ok(est.camas["5"].nombre === "Mover O'Hara \"Cuatro\" <b onmouseover=window.__xssEsc4=1>x</b> C:\\ruta",
      "(b) MOVER_A_CAMA_VACIA: el NOMBRE llega exacto a la cama 5");

    // ── INTERCAMBIAR_CAMAS (6 ⇄ 7): la cama de DESTINO cambia de paciente entre el clic y la confirmación ──────────
    await recargarHasta(pag, "5", pid4);
    await pag.evaluate(() => { mover("6"); mover("7"); });
    await pag.waitForSelector("#ucOvl.on");
    const pid7 = cambiar("7");
    await limpiarToasts(pag);
    await pag.click("#ucOk");
    const tIn = await esperarToast(pag, /otro paciente/);
    est = leer();
    ok(est.camas["6"].pid === "pid-esc-6" && est.camas["7"].pid === pid7 && auditDe(est, "INTERCAMBIAR_CAMAS_RECHAZADO").map((a) => a.pid).sort().join() === "pid-esc-6," + pid7,
      "(c) INTERCAMBIAR_CAMAS de una pestaña vieja (cambió la cama de destino) se rechaza sin intercambiar («" + tIn + "»)");
    await recargarHasta(pag, "7", pid7);
    await pag.evaluate(() => { if (MOVECAMA !== null) { MOVECAMA = null; renderGrid(); } mover("6"); mover("7"); });
    await pag.waitForSelector("#ucOvl.on");
    await limpiarToasts(pag);
    await pag.click("#ucOk");
    await esperarToast(pag, /intercambiadas/);
    est = leer();
    ok(est.camas["6"].pid === pid7 && est.camas["7"].pid === "pid-esc-6",
      "(a) INTERCAMBIAR_CAMAS cruza a los pacientes correctos (6 ← " + pid7 + ", 7 ← pid-esc-6)");
    ok(est.camas["6"].nombre === "Inter `Siete` & <svg onload=window.__xssEsc7=1>" && est.camas["7"].nombre === "Inter \"Seis\" ' javascript:window.__xssEsc6=1",
      "(b) INTERCAMBIAR_CAMAS: los NOMBRE viajan exactos con cada paciente");

    // ── LIMPIAR_CAMA (cama 8): sin botón en Diego; api() pasa igual por el adaptador y el filtro ───────────────
    await recargarHasta(pag, "6", pid7);
    const pid8 = cambiar("8");
    const limpiarVieja = await pag.evaluate(() => api("LIMPIAR_CAMA", { idCama: "8" }).then(() => "guardó", (e) => e.message));
    est = leer();
    ok(/otro paciente/.test(limpiarVieja) && est.camas["8"].ocupada && est.camas["8"].pid === pid8,
      "(c) LIMPIAR_CAMA de una pestaña vieja se rechaza y la cama 8 sigue ocupada («" + limpiarVieja.slice(0, 60) + "…»)");
    await recargarHasta(pag, "8", pid8);
    const limpiar = await pag.evaluate(() => api("LIMPIAR_CAMA", { idCama: "8" }).then(() => "guardó", (e) => e.message));
    est = leer();
    ok(limpiar === "guardó" && !est.camas["8"].ocupada && est.camas["8"].pid === ""
       && auditDe(est, "LIMPIAR_CAMA").some((a) => a.email === CORREO),
      "(a) LIMPIAR_CAMA con el paciente correcto libera la cama 8");

    // ── GSA_PEGAR (cama 9): labPegarAbrir de Diego + api() ──────────────────────────────────────────────────────
    await pag.evaluate(() => { labPegarAbrir("9"); labCerrar(); });
    const pid9 = cambiar("9");
    const gasViejo = await pag.evaluate(() => api("GSA_PEGAR", { idCama: "9", fecha: "2026-12-10", hora: "10:00", valores: { PH: 7.31 } })
      .then(() => "guardó", (e) => e.message));
    est = leer();
    ok(/cambió de paciente|otro paciente/.test(gasViejo) && est.gases.length === 0,
      "(c) GSA_PEGAR de una pestaña vieja se rechaza y no inserta el gas («" + gasViejo.slice(0, 60) + "…»)");
    await recargarHasta(pag, "9", pid9);
    await pag.evaluate(() => { labPegarAbrir("9"); labCerrar(); });
    const gas = await pag.evaluate(() => api("GSA_PEGAR", { idCama: "9", fecha: "2026-12-10", hora: "10:00", valores: { PH: 7.31 } })
      .then(() => "guardó", (e) => e.message));
    est = leer();
    ok(gas === "guardó" && est.gases.length === 1 && est.gases[0].pid === pid9 && est.gases[0].cama === "9"
       && Number(est.gases[0].ph) === 7.31,
      "(a) GSA_PEGAR inserta el gas con el paciente correcto (" + (est.gases[0] || {}).pid + ", pH " + (est.gases[0] || {}).ph + ")");

    // ── Gases por PDF (retirados por Diego en la 7.29): la pantalla ya no los tiene ──────────────────────
    const retiradas = await pag.evaluate(() => Promise.all(["GSA_IMPORTAR", "GET_GSA_PENDIENTES", "GSA_ASIGNAR", "GSA_DESCARTAR"]
      .map((a) => api(a, { idGsa: "gsa-inventado", idCama: "9" }).then(() => a + ": respondió ok", (e) => e.message))));
    const sinBandeja = await pag.evaluate(() => ["gsaImportar", "gsaBandejaAbrir", "gsaBandejaAsignar", "gsaBandejaDescartar"]
      .filter((f) => typeof window[f] === "function"));
    est = leer();
    ok(retiradas.every((m) => /se retiró/.test(m)) && sinBandeja.length === 0 && est.gases.length === 1
       && est.audit.every((a) => !/^GSA_(IMPORTAR|ASIGNAR|DESCARTAR)/.test(a.accion)),
      "las 4 acciones de gases por PDF responden el retiro sin escribir y la pantalla ya no tiene la bandeja"
      + (sinBandeja.length ? " (quedan: " + sinBandeja.join(", ") + ")" : ""));

    // ── ANULAR_EVENTO (cama 2): anularEvento de Diego pide un motivo de la lista (7.26) ───────────────────────────
    await cerrarModales(pag);
    const evo2 = paso("evo:2");
    const prepararAnular = () => pag.evaluate(() => {
      document.getElementById("cBed").value = "2"; document.getElementById("gDate").value = "2026-12-10"; SHIFT = "Dia";
      anularEvento("cambio_tot", "Cambio de tubo");
    });
    const tieneCambio = (id) => { const e = leer().evos.find((x) => x.id === id);
      return !!e && (e.totCambio === true || e.totCambio === "TRUE" || e.totCambio === 1 || e.totCambio === "1"); };
    const copias = () => leer().audit.filter((a) => a.accion === "ANULAR_EVENTO_COPIA");
    await pag.evaluate(() => abrirPanel("2", false));   // la persona abre la cama 2 (paciente a la vista)
    // (1) Sin elegir motivo: la pantalla avisa y no manda nada.
    await prepararAnular();
    await pag.waitForSelector("#ucOvl.on");
    await limpiarToasts(pag);
    let antesPedidas = pedidas.length;
    await pag.click("#ucOk");
    const tSinMotivo = await esperarToast(pag, /motivo/);
    ok(!pedidas.slice(antesPedidas).includes("ANULAR_EVENTO") && tieneCambio(evo2.id),
      "ANULAR_EVENTO sin motivo: la pantalla no lo manda y el evento sigue («" + tSinMotivo + "»)");
    // (2) Motivo vacío directo al servidor (una pantalla vieja o un cliente cualquiera): rechazo sin escribir.
    const anularVacio = await pag.evaluate((pid) => api("ANULAR_EVENTO", { idCama: "2", turnoKey: "2026-12-10-Dia", tipo: "cambio_tot",
      motivo: "  ", patientId: pid }).then(() => "anuló", (e) => e.message), evo2.pid);
    ok(/motivo/.test(anularVacio) && tieneCambio(evo2.id) && copias().length === 0,
      "ANULAR_EVENTO con motivo vacío: el servidor lo rechaza sin anular («" + anularVacio + "»)");
    // (3) Pestaña vieja (revisión del PR #75): la cama 2 cambió de paciente después de abrirla y el nuevo también tiene
    //     un cambio de tubo en ese turno. Anular desde la pestaña vieja no toca a ninguno de los dos.
    const pid2n = cambiar("2");
    const evo2n = paso("evo:2:nuevo");
    await prepararAnular();
    await pag.waitForSelector("#ucOvl.on");
    await pag.selectOption("#anuMot", "Duplicado");
    await limpiarToasts(pag);
    antesPedidas = pedidas.length;
    await pag.click("#ucOk");
    const tAnularViejo = await esperarToast(pag, /❌|Error|anulado/i);
    ok(pedidas.slice(antesPedidas).includes("ANULAR_EVENTO") && !/anulado/.test(tAnularViejo)
       && tieneCambio(evo2.id) && tieneCambio(evo2n.id) && copias().length === 0,
      "(c) ANULAR_EVENTO de una pestaña vieja se rechaza sin anular el evento del paciente nuevo (" + pid2n + ") («" + tAnularViejo + "»)");
    await cerrarModales(pag);
    // (4) Recargada la pantalla, con un motivo de la lista: anula el del paciente que la cama tiene ahora.
    await recargarHasta(pag, "2", pid2n);
    await pag.evaluate(() => abrirPanel("2", false));
    await prepararAnular();
    await pag.waitForSelector("#ucOvl.on");
    await pag.selectOption("#anuMot", "Duplicado");
    await limpiarToasts(pag);
    antesPedidas = pedidas.length;
    await pag.click("#ucOk");
    const tAnulado = await esperarToast(pag, /anulado|motivo|❌|Error/i);
    est = leer();
    ok(pedidas.slice(antesPedidas).includes("ANULAR_EVENTO") && !tieneCambio(evo2n.id) && tieneCambio(evo2.id)
       && est.audit.some((a) => a.accion === "ANULAR_EVENTO_COPIA" && a.pid === pid2n)
       && est.audit.some((a) => a.accion === "ANULAR_EVENTO" && a.email === CORREO),
      "(a) ANULAR_EVENTO con el motivo de la lista anula el cambio de tubo de " + pid2n + " y no el de " + evo2.pid + " («" + tAnulado + "»)");
    await cerrarModales(pag);

    // ── GENERAR_REM: generarREMui de Diego (solo coordinación, con su coordToken; Diego 7.27) ─────────────────────
    await pag.evaluate(() => { COORD_TK = null; document.getElementById("remMes").value = "2026-11"; });
    antesPedidas = pedidas.length;
    await pag.evaluate(() => generarREMui());
    const remSin = (await pag.textContent("#remOut")).trim();
    ok(/coordinadores/.test(remSin) && !pedidas.slice(antesPedidas).includes("GENERAR_REM"),
      "GENERAR_REM sin sesión de coordinación: la pantalla no lo manda («" + remSin.slice(0, 60) + "…»)");
    const remDirecto = await pag.evaluate(() => api("GENERAR_REM", { anio: "2026", mes: "11" }).then(() => "generó", (e) => e.message));
    ok(remDirecto !== "generó" && !leer().audit.some((a) => a.accion === "GENERAR_REM"),
      "GENERAR_REM sin coordToken directo al servidor: rechazo sin auditar ni generar («" + remDirecto.slice(0, 60) + "»)");

    // ── Entrar a Coordinación desde la pantalla, por sus dos puertas, con el código del segundo factor ─────────────
    const malo = (c) => String((Number(c) + 500001) % 1000000).padStart(6, "0");
    const abierta = () => pag.evaluate(() => !!COORD_TK && COORD_FIRMA);
    const fallidos = () => auditDe(leer(), "COORD_INTENTO_FALLIDO").length;
    const enviados = [];   // lo que viaja en cada COORD_ENTRAR
    pag.on("request", (q) => { if (q.url() === BASE + "/rce/api") { const c = JSON.parse(q.postData()); if (c.accion === "COORD_ENTRAR") enviados.push(c.datos); } });
    const puertas = [
      { nombre: "pestaña 🔐", usr: "#coordUsuario", clave: "#coordClave", cod: "#rceCoordCodigo", err: "#coordErr",
        boton: "#coordPuerta button.btn-p", abrir: () => pag.evaluate(() => setTab("C")) },
      { nombre: "llave del ➕", usr: "#evLlaveUsr", clave: "#evLlaveClave", cod: "#rceEvCodigo", err: "#evLlaveErr",
        boton: "#evLlaveGo", abrir: () => pag.evaluate(() => { setTab("G"); document.getElementById("gDate").value = "2026-12-01"; evAbrir("3", null, "pid-esc-3b"); }) },
    ];
    for (const p of puertas) {
      await p.abrir();
      await pag.waitForSelector(p.cod, { state: "visible", timeout: 5000 });
      await pag.waitForTimeout(150);   // Diego enfoca la clave con un temporizador
      const probar = async (codigo) => {
        const antes = enviados.length;
        await pag.fill(p.usr, COORD); await pag.fill(p.clave, CLAVE); await pag.fill(p.cod, codigo);
        await pag.click(p.boton);
        return antes;
      };
      for (const incompleto of ["", "12345"]) {
        const antes = await probar(incompleto);
        await esperar(pag, (s) => /6 dígitos/.test(document.querySelector(s).textContent), p.err);
        await pag.waitForTimeout(200);
        ok(enviados.length === antes && !(await abierta()) && !(await pag.isDisabled(p.boton)),
          p.nombre + ": con el código " + (incompleto ? "incompleto" : "vacío") + " no sale nada y lo pide («" + (await pag.textContent(p.err)) + "»)");
      }
      const aLaVista = await pag.evaluate((s) => document.querySelector(s).getBoundingClientRect().bottom <= innerHeight, p.boton);
      ok(aLaVista, p.nombre + ": con el campo nuevo y el aviso, el botón de entrar cabe en la pantalla (1280 × 720)");
      const f0 = fallidos(), e0 = await probar(malo(paso("totp").codigo));
      await esperar(pag, (s) => /incorrectos/.test(document.querySelector(s).textContent), p.err);
      ok(enviados.length === e0 + 1 && fallidos() === f0 + 1 && !(await abierta()) && (await pag.inputValue(p.cod)) === ""
         && (await pag.textContent(p.err)) === "Usuario o clave incorrectos.",
        p.nombre + ": con el código incorrecto no entra, muestra el mensaje del servidor y borra el código");
      const bueno = paso("totp").codigo;
      const e1 = await probar(bueno);
      await esperar(pag, () => !!COORD_TK);
      const quedo = await pag.evaluate((c) => JSON.stringify(Object.assign({}, localStorage, sessionStorage)).includes(c), bueno);
      ok(enviados.length === e1 + 1 && enviados[e1].codigo === bueno && (await abierta()) === "CESC" && !quedo
         && (await pag.inputValue(p.cod)) === "" && (await pag.inputValue(p.clave)) === "" && !(await pag.isVisible(p.cod)),
        p.nombre + ": con el código correcto abre la sesión de coordinación, y el código no queda en la pantalla ni en el navegador");
      if (p === puertas[0]) {
        await pag.evaluate(() => coordSalir());
        await esperar(pag, () => !COORD_TK);
      } else {
        ok(await pag.isVisible("#evLista"), p.nombre + ": al entrar sigue en la lista de eventos");
        await pag.evaluate(() => evCerrar());
      }
    }

    antesPedidas = pedidas.length;
    await pag.evaluate(() => generarREMui());
    let remCon = "";
    for (let k = 0; k < 100 && /^⏳|^$/.test(remCon); k++) { await pag.waitForTimeout(100); remCon = (await pag.textContent("#remOut")).trim(); }
    est = leer();
    ok(pedidas.slice(antesPedidas).includes("GENERAR_REM") && !/^❌|^🔐/.test(remCon) && remCon.length > 0
       && est.audit.some((a) => a.accion === "GENERAR_REM" && a.email === CORREO),
      "GENERAR_REM con la sesión de coordinación genera el informe («" + remCon.replace(/\s+/g, " ").slice(0, 60) + "…»)");

    // ── 7.32: Coordinación corrige SOLO la hora de ingreso y avisa lo que queda fuera de la hospitalización ─────────
    paso("medir:3");   // una MRC del 1-dic, turno Día; la cama 3 ingresó el 1-dic, sin hora
    await pag.evaluate(() => { setTab("C"); coordAbrir("pid-esc-3b", "3"); });
    await pag.waitForSelector("#cf_FECHA_INGRESO_h");
    await pag.fill("#cf_FECHA_INGRESO_h", "22:30");
    await limpiarToasts(pag);
    await pag.evaluate(() => { coordGuardar(); });
    await pag.waitForSelector("#ucOvl.on");
    const confirma = (await pag.innerText("#ucOvl")).replace(/\s+/g, " ");
    await pag.click("#ucOk");
    await esperarToast(pag, /fuera de la hospitalización/);
    const tHora = (await toasts(pag)).replace(/\s+/g, " ");
    est = leer();
    ok(/«2026-12-01» → «2026-12-01 22:30»/.test(confirma) && /1 dato corregido/.test(tHora) && /quedan 1 evaluación/.test(tHora)
       && est.camas["3"].ingreso === "2026-12-01|2026-12-01 22:30",
      "7.32: Coordinación corrige solo la hora de ingreso y la pantalla avisa `fueraDeRango` («" + tHora.slice(0, 150) + "…»)");
    await esperar(pag, () => { const h = document.getElementById("cf_FECHA_INGRESO_h"); return h && h.value === "22:30"; });
    ok(/✔ corregido/.test(await pag.innerText("#coordFicha")), "7.32: la ficha vuelve con la hora nueva y la marca «corregido»");

    // ── 7.32: `avisoIngreso` al guardar la evolución (guardar() de Diego) ────────────────────────────────────────
    const pidSinIng = paso("sin-ingreso:9").pid;   // sin fecha de ingreso y con una medición anterior
    await pag.evaluate(() => { setTab("G"); document.getElementById("gDate").value = hoy(); });
    await recargarHasta(pag, "9", pidSinIng);
    await pag.evaluate(() => abrirPanel("9", false));
    await pag.waitForTimeout(800);
    await limpiarToasts(pag);
    const obligatorios = await pag.evaluate(() => {   // lo que guardar() exige: firma, hemodinamia, DVA y vía aérea
      const elegir = (id, valor) => { const s = document.getElementById(id);
        const o = Array.from(s.options).find((x) => (valor ? x.value === valor : x.value.trim() !== ""));
        if (!o && valor) s.add(new Option(valor, valor));
        s.value = valor || o.value; s.dispatchEvent(new Event("change", { bubbles: true })); return id + "=" + s.value; };
      return [elegir("fFirma", "KESC"), elegir("fHEst"), elegir("fDVA"), elegir("fVA", "Natural")].join(" ");
    });
    await pag.evaluate(() => guardar());
    const tAviso = await esperarToast(pag, /La cama no tiene fecha de ingreso/).catch(async () => "NO: " + obligatorios + " " + (await toasts(pag)));
    ok(!/^NO/.test(tAviso), "7.32: al guardar la evolución la pantalla muestra `avisoIngreso` («" + tAviso + "»)");
    await cerrarModales(pag);

    // ── Ninguna carga se ejecutó: grilla, ficha y metas vueltas a pintar con los textos guardados ──────────────
    await pag.evaluate(() => { renderGrid(); identAbrir("2"); });
    await pag.waitForTimeout(300);
    const enInput = await pag.inputValue("#idNombre");
    ok(!/[<"'`\\]/.test(enInput) && /^OʼRyan ＂Toto＂ ‹img/.test(enInput),
      "(b) la ficha muestra el NOMBRE neutralizado: «" + enInput + "»");
    await cerrarModales(pag);
    await pag.evaluate(() => metasAbrir("3"));
    const marcas = await marcasXss(pag);
    ok(marcas.length === 0, "(b) ninguna carga se ejecuta en la pantalla" + (marcas.length ? ": " + marcas.join(", ") : ""));

    // ── «Cambiar de persona» cierra también el modo Coordinación: quien entra después no lo hereda ────────────────
    await cerrarModales(pag);
    const salidas = auditDe(leer(), "COORD_SALIDA").length;
    const estabaAbierta = await abierta();
    await pag.evaluate(() => document.getElementById("rceCambiar").click());
    await pag.waitForSelector("#rceIng.on");
    ok(estabaAbierta === "CESC" && auditDe(leer(), "COORD_SALIDA").length === salidas + 1
       && await pag.evaluate(() => !COORD_TK && !localStorage.getItem("rce_coord_v1")),
      "«Cambiar de persona» cierra la sesión de coordinación en el servidor y la olvida en el navegador");
    await pag.fill("#rceCorreo", CORREO); await pag.fill("#rcePin", PIN); await pag.click("#rceEntrar");
    await pantallaLista(pag);
    await pag.waitForTimeout(800);
    ok(!(await abierta()), "al volver a entrar, Coordinación sigue cerrada");

    // ── Coordinación en un PC compartido (revisión de la 7.32) ──────────────────────────────────────────────────
    const camasListas = pantallaLista;
    const poner = async (p, correo) => { await p.fill("#rceCorreo", correo); await p.fill("#rcePin", PIN); await p.click("#rceEntrar"); };
    const otraPersona = async (p) => {   // desde «Sesión en pausa»: «Soy otra persona» y entra KBBB; la página se recarga
      await p.click("#rceOtraPersona");
      await Promise.all([p.waitForEvent("load"), poner(p, CORREO_B)]);
      await camasListas(p); await p.waitForTimeout(600);
    };
    const abrirPestana = async (c) => {
      const p = await c.newPage(); p.alServidor = [];
      p.on("pageerror", (e) => errores.push(String(e)));
      p.on("request", (q) => { if (q.url() === BASE + "/rce/api") p.alServidor.push(JSON.parse(q.postData())); });
      await p.goto(BASE + "/rce/");
      return p;
    };
    const llenarCoord = async (p, codigo) => {
      await p.evaluate(() => { COORD_TK = null; setTab("C"); coordInit(); }); await p.waitForTimeout(150);
      await p.fill("#coordUsuario", COORD); await p.fill("#coordClave", CLAVE); await p.fill("#rceCoordCodigo", codigo);
    };
    const abrirCoord = async (p) => {
      await llenarCoord(p, paso("totp").codigo); await p.click("#coordPuerta button.btn-p");
      await esperar(p, () => !!COORD_TK);
      return p.evaluate(() => COORD_TK);
    };
    const bolsillo = (p) => p.evaluate(() => (JSON.parse(localStorage.getItem("rce_coord_v1") || "{}")).token || "");
    const llevan = (p, tk) => p.alServidor.filter((c) => JSON.stringify(c).includes(tk)).map((c) => c.accion);
    const dejarSinUso = async (p) => {   // pasaron más de 15 minutos: la siguiente petición encuentra la sesión cerrada
      paso("inactiva");
      await p.evaluate(() => { recargar(); });
      await p.waitForSelector("#rceOtraPersona", { state: "visible" });
    };
    const correcciones = () => leer().audit.filter((a) => /CORR/.test(a.accion)).length;

    // PC ocupado: el ingreso pone el foco en el correo con un temporizador. Si corre tarde, cuando la persona ya pasó al
    // PIN, no debe llevarse lo que escribe al campo del correo (era la falla intermitente: «Correo o PIN incorrecto» y
    // al servidor llegaba «correo1357»). El reloj del navegador se detiene para que el temporizador corra justo ahí.
    {
      const c = await navegador.newContext({ timezoneId: "America/Santiago" });
      await c.clock.install({ time: new Date(HORA) });
      await c.clock.pauseAt(new Date(HORA).getTime() + 1000);
      const p = await c.newPage();
      await p.goto(BASE + "/rce/"); await p.waitForSelector("#rceIng.on");
      await p.fill("#rceCorreo", CORREO); await p.click("#rcePin");
      await c.clock.runFor(100);   // el temporizador del foco corre ahora, tarde
      await p.keyboard.type(PIN);
      const enCorreo = await p.inputValue("#rceCorreo"), enPin = await p.inputValue("#rcePin");
      await c.clock.resume();
      await p.click("#rceEntrar");
      const entro = await pantallaLista(p).then(() => true, () => false);
      ok(enCorreo === CORREO && enPin === PIN && entro,
        "PC lento: el foco tardío del ingreso no se lleva el PIN al campo del correo (correo «" + enCorreo + "», PIN de "
        + enPin.length + " caracteres)");
      await c.close();
    }

    // Una pestaña: Coordinación abierta, 15 minutos sin uso, entra OTRA persona en la misma página.
    let pc = await equipo(), p1 = await abrirPestana(pc);
    await p1.waitForSelector("#rceIng.on"); await poner(p1, CORREO); await camasListas(p1);
    let tk = await abrirCoord(p1);
    await dejarSinUso(p1);
    p1.alServidor.length = 0;
    await otraPersona(p1);
    ok(await p1.evaluate(() => YO.firma) === "KBBB" && !(await p1.evaluate(() => COORD_TK)) && (await bolsillo(p1)) === "" && llevan(p1, tk).length === 0,
      "cierre por inactividad y entra otra persona: la pantalla olvida Coordinación y su token no vuelve a salir");
    await pc.close();


    // Lo mismo, pero la página se recargó antes de entrar: el token estaba solo en el bolsillo de Diego (localStorage).
    pc = await equipo(); p1 = await abrirPestana(pc);
    await p1.waitForSelector("#rceIng.on"); await poner(p1, CORREO); await camasListas(p1);
    tk = await abrirCoord(p1);
    paso("inactiva");
    await p1.reload(); await p1.waitForSelector("#rceIng.on");
    const quedaba = await bolsillo(p1);
    p1.alServidor.length = 0;
    await poner(p1, CORREO_B); await camasListas(p1); await p1.waitForTimeout(600);
    ok(quedaba === tk && (await bolsillo(p1)) === "" && llevan(p1, tk).length === 0 && !(await p1.evaluate(() => COORD_TK)),
      "página recargada sin sesión y entra otra persona: tampoco hereda el token del navegador");
    await pc.close();

    // Dos pestañas: en la segunda (que no tiene el token en memoria) se cambia de persona.
    const dosPestanas = async () => {
      const c = await equipo(), a = await abrirPestana(c);
      await a.waitForSelector("#rceIng.on"); await poner(a, CORREO); await camasListas(a);
      const b = await abrirPestana(c); await camasListas(b);
      const t = await abrirCoord(a);
      return { c, a, b, t };
    };
    let dos = await dosPestanas();
    let salidas0 = auditDe(leer(), "COORD_SALIDA").length;
    await dos.b.click("#rceCambiar"); await dos.b.waitForSelector("#rceIng.on");
    ok(auditDe(leer(), "COORD_SALIDA").length === salidas0 + 1 && (await bolsillo(dos.b)) === "",
      "dos pestañas: «Cambiar de persona» en la otra pestaña también cierra en el servidor la Coordinación abierta");
    await dos.c.close();

    // Dos pestañas y cierre por inactividad: nadie pudo mandar COORD_SALIR; la pestaña vieja devuelve el token al bolsillo.
    dos = await dosPestanas();
    await dejarSinUso(dos.b); await otraPersona(dos.b);
    await dos.c.clock.fastForward(20000);
    await dos.a.bringToFront(); await dos.a.keyboard.press("Shift");
    ok((await bolsillo(dos.b)) === dos.t, "dos pestañas: la pestaña vieja devuelve su token al navegador (así lo hace Diego)");
    await dos.b.reload(); await camasListas(dos.b); await dos.b.waitForTimeout(600);
    ok(await dos.b.evaluate(() => YO.firma) === "KBBB" && !(await dos.b.evaluate(() => COORD_TK)),
      "dos pestañas: quien entró después recarga y Coordinación sigue cerrada");
    const c0 = correcciones(), edad0 = leer().camas["3"].edad;
    const ajena = await dos.b.evaluate((t) => api("COORD_CORREGIR", { token: t, patientId: "pid-esc-3b", cambios: { EDAD: "99" } })
      .then(() => "corrigió", (e) => e.message), dos.t);
    ok(/expiró/.test(ajena) && correcciones() === c0 && leer().camas["3"].edad === edad0,
      "dos pestañas: con el token de otra persona COORD_CORREGIR se rechaza sin escribir («" + ajena + "»)");
    await dos.b.evaluate((t) => { COORD_TK = t; COORD_FIRMA = "CESC"; setTab("C"); coordInit();   // aunque quedara en memoria
      document.getElementById("coordAvisoTxt").value = "Aviso inventado"; coordAvisoEnviar(); }, dos.t);
    await esperar(dos.b, () => !COORD_TK).catch(() => {});
    ok(await dos.b.isVisible("#coordClave") && await dos.b.isVisible("#rceCoordCodigo") && !(await dos.b.evaluate(() => COORD_TK)),
      "al rechazarla como vencida, la pantalla vuelve a pedir clave y código");
    const tkB = await abrirCoord(dos.b);
    ok(tkB !== dos.t && (await dos.b.evaluate((t) => api("COORD_CORREGIR", { token: t, patientId: "pid-esc-3b", cambios: { EDAD: "66" } })
      .then(() => "corrigió", (e) => e.message), tkB)) === "corrigió" && leer().audit.some((a) => /CORR/.test(a.accion) && a.email === CORREO_B),
      "con su propia clave y código, la segunda persona sí corrige, y queda a su nombre");
    await dos.c.close();

    // ── COORD_ENTRAR no se reenvía solo tras pedir el PIN, y no quedan ni la clave ni el código ──────────────────────
    pc = await equipo(); p1 = await abrirPestana(pc);
    await p1.waitForSelector("#rceIng.on"); await poner(p1, CORREO); await camasListas(p1);
    const entradas = (p) => p.alServidor.filter((c) => c.accion === "COORD_ENTRAR").length;
    const casos = [
      { nombre: "sesión cerrada por inactividad (pestaña 🔐)", boton: "#coordPuerta button.btn-p", clave: "#coordClave", cod: "#rceCoordCodigo", err: "#coordErr",
        preparar: async () => { await llenarCoord(p1, paso("totp").codigo); paso("inactiva"); } },
      { nombre: "otra persona entró en otra pestaña (llave del ➕)", boton: "#evLlaveGo", clave: "#evLlaveClave", cod: "#rceEvCodigo", err: "#evLlaveErr",
        preparar: async () => {
          await p1.evaluate(() => { COORD_TK = null; setTab("G"); document.getElementById("gDate").value = "2026-12-01"; evAbrir("3", null, "pid-esc-3b"); });
          await p1.waitForTimeout(150);
          await p1.fill("#evLlaveUsr", COORD); await p1.fill("#evLlaveClave", CLAVE); await p1.fill("#rceEvCodigo", paso("totp").codigo);
          const p2 = await abrirPestana(pc); await camasListas(p2);
          await p2.click("#rceCambiar"); await p2.waitForSelector("#rceIng.on"); await Promise.all([p2.waitForEvent("load"), poner(p2, CORREO_B)]); await camasListas(p2); await p2.close();
        } },
    ];
    for (const k of casos) {
      await k.preparar();
      const n0 = entradas(p1), f0 = fallidos();
      await p1.click(k.boton);
      await p1.waitForSelector("#rceIng.on"); await p1.waitForTimeout(200);
      const vacios = (await p1.inputValue(k.clave)) === "" && (await p1.inputValue(k.cod)) === "";
      await p1.fill("#rcePin", PIN); await p1.click("#rceEntrar");
      await esperar(p1, () => !document.querySelector("#rceIng.on")); await p1.waitForTimeout(1200);
      ok(entradas(p1) === n0 + 1 && fallidos() === f0 && vacios && !(await p1.evaluate(() => COORD_TK)) && !(await p1.isDisabled(k.boton))
         && /clave y el código/.test(await p1.textContent(k.err)),
        k.nombre + ": COORD_ENTRAR salió una sola vez, se borraron clave y código, y los pide de nuevo («" + (await p1.textContent(k.err)) + "»)");
    }
    await p1.evaluate(() => evCerrar());

    // ── Dos entradas a la vez: una sola petición, y el botón de la llave no queda trabado ─────────────────────────
    await pc.route(BASE + "/rce/api", async (ruta) => {
      if (JSON.parse(ruta.request().postData()).accion === "COORD_ENTRAR") await new Promise((r) => setTimeout(r, 2500));
      await ruta.continue();
    });
    await llenarCoord(p1, paso("totp").codigo);
    const n1 = entradas(p1);
    await p1.click("#coordPuerta button.btn-p");
    await p1.fill("#rceCoordCodigo", "123456"); await p1.press("#rceCoordCodigo", "Enter");   // doble intento en la misma puerta
    await p1.evaluate(() => { setTab("G"); document.getElementById("gDate").value = "2026-12-01"; evAbrir("3", null, "pid-esc-3b"); });
    await p1.waitForTimeout(150);
    await p1.fill("#evLlaveUsr", COORD); await p1.fill("#evLlaveClave", CLAVE); await p1.fill("#rceEvCodigo", "123456");
    await p1.click("#evLlaveGo"); await p1.waitForTimeout(200);
    const enCurso = await p1.textContent("#evLlaveErr"), trabado = await p1.isDisabled("#evLlaveGo");
    await esperar(p1, () => !!COORD_TK); await p1.waitForTimeout(200);
    ok(!trabado && /en curso/.test(enCurso) && entradas(p1) === n1 + 1 && !(await p1.isDisabled("#evLlaveGo")) && await p1.isVisible("#evLista")
       && (await p1.textContent("#coordErr")) === "",
      "una entrada en curso: las demás no salen, el botón de la llave sigue activo («" + enCurso + "») y al entrar el ➕ sigue");
    await pc.close();

    // ── N1 (2ª revisión de la 7.32): el anexo pasado del ➕ no se pierde si Coordinación vence o la cierra otra pestaña ──
    // Nunca se reenvía solo: al volver a entrar con clave y código, el formulario vuelve con lo escrito y un aviso de que NO
    // se guardó; guarda la persona con 💾 Guardar, y queda a su nombre.
    const anexos = (p) => p.alServidor.filter((c) => c.accion === "ANEXAR_EVENTO").length;
    const hitos = (texto) => paso("hitos:" + texto);
    const aviso = async (p) => (await p.isVisible("#rceEvAviso")) ? (await p.textContent("#rceEvAviso")) : "";
    const anexoEscrito = async (p, texto) => {   // ➕ de un turno pasado (1-dic), «📌 Otro» con texto y firma
      await p.evaluate(() => { setTab("G"); document.getElementById("gDate").value = "2026-12-01"; evAbrir("3", null, "pid-esc-3b"); });
      await p.waitForTimeout(150);
      await p.click('#evLista button:has-text("Otro")');
      await p.fill("#evDet", texto);
      await p.evaluate(() => {   // la firma de la sesión (el servidor no acepta otra); el rol de Diego no la trae
        const f = document.getElementById("evFirma");
        if (!Array.from(f.options).some((o) => o.value === "KESC")) f.add(new Option("KESC — Kine Escrituras Inventada", "KESC"));
        f.value = "KESC";
      });
    };
    const volverAEntrarYGuardar = async (p, texto, caso) => {
      const n0 = anexos(p);
      await p.fill("#evLlaveUsr", COORD); await p.fill("#evLlaveClave", CLAVE); await p.fill("#rceEvCodigo", paso("totp").codigo);
      await p.click("#evLlaveGo");
      await esperar(p, () => !!COORD_TK); await p.waitForTimeout(500);
      const av = await aviso(p);
      ok(await p.isVisible("#evForm") && !(await p.isVisible("#evLista")) && (await p.inputValue("#evDet")) === texto
         && /todavía NO se guardó/.test(av) && anexos(p) === n0 && hitos(texto).n === 0,
        caso + ": al volver a entrar con clave y código, el formulario vuelve con lo escrito, avisa que no se guardó («" + av
        + "») y nada se reenvió solo");
      if (!(await p.isVisible("#evGo"))) { ok(false, caso + ": no volvió el formulario, no hay qué guardar"); return; }
      await limpiarToasts(p); await p.click("#evGo"); await esperarToast(p, /✅/);
      const h = hitos(texto);
      ok(h.n === 1 && h.autores.join() === "KESC" && anexos(p) === n0 + 1 && !(await p.isVisible("#evPop")) && (await aviso(p)) === "",
        caso + ": con 💾 Guardar se anota una sola vez, a nombre de quien lo escribió (" + h.autores.join() + ")");
    };
    // S1: la sesión de Coordinación vence en el servidor mientras se escribe.
    pc = await equipo(); p1 = await abrirPestana(pc);
    await p1.waitForSelector("#rceIng.on"); await poner(p1, CORREO); await camasListas(p1);
    await abrirCoord(p1);
    await anexoEscrito(p1, "Texto inventado S1");
    paso("coord-vencida"); await limpiarToasts(p1);
    await p1.click("#evGo");
    const tS1 = await esperarToast(p1, /expiró/); await p1.waitForTimeout(300);
    ok(hitos("Texto inventado S1").n === 0 && await p1.isVisible("#evLlaveUsr") && await p1.isVisible("#rceEvCodigo")
       && /NO se guardó/.test(await aviso(p1)) && /No se guardó/.test(tS1),
      "S1: con Coordinación vencida el anexo pasado no se guarda, se piden clave y código y se avisa que NO se guardó («" + tS1 + "»)");
    await volverAEntrarYGuardar(p1, "Texto inventado S1", "S1");
    await pc.close();

    // S6: en otra pestaña, «Cambiar de persona» (cierra la Coordinación) y entra KBBB; la primera guarda, pide el PIN y
    // KESC vuelve a entrar.
    pc = await equipo(); p1 = await abrirPestana(pc);
    await p1.waitForSelector("#rceIng.on"); await poner(p1, CORREO); await camasListas(p1);
    await abrirCoord(p1);
    await anexoEscrito(p1, "Texto inventado S6");
    let p2 = await abrirPestana(pc); await camasListas(p2);
    await p2.click("#rceCambiar"); await p2.waitForSelector("#rceIng.on");
    await Promise.all([p2.waitForEvent("load"), poner(p2, CORREO_B)]); await camasListas(p2); await p2.close();
    await p1.bringToFront(); await limpiarToasts(p1);
    // Un sondeo de Diego en segundo plano puede haber pedido ya el ingreso («otra persona», o «sesión terminada» si cayó
    // entre la salida y la entrada de la otra pestaña): el clic va igual al botón, y se entra con correo y PIN.
    await p1.evaluate(() => document.getElementById("evGo").click());
    await p1.waitForSelector("#rceIng.on");
    await poner(p1, CORREO);
    const tS6 = await esperarToast(p1, /expiró/); await p1.waitForTimeout(300);
    ok(hitos("Texto inventado S6").n === 0 && await p1.isVisible("#evLlaveUsr") && /NO se guardó/.test(await aviso(p1))
       && (await p1.inputValue("#evDet")) === "Texto inventado S6",
      "S6: tras «Cambiar de persona» en otra pestaña, el anexo no se guarda, lo escrito sigue y se avisa que NO se guardó («" + tS6 + "»)");
    await volverAEntrarYGuardar(p1, "Texto inventado S6", "S6");
    await pc.close();

    // S6 con otra persona: si en la pestaña que pide el PIN entra KBBB, la página se recarga y nada sale a su nombre.
    pc = await equipo(); p1 = await abrirPestana(pc);
    await p1.waitForSelector("#rceIng.on"); await poner(p1, CORREO); await camasListas(p1);
    await abrirCoord(p1);
    await anexoEscrito(p1, "Texto inventado S6b");
    p2 = await abrirPestana(pc); await camasListas(p2);
    await p2.click("#rceCambiar"); await p2.waitForSelector("#rceIng.on");
    await Promise.all([p2.waitForEvent("load"), poner(p2, CORREO_B)]); await camasListas(p2); await p2.close();
    await p1.bringToFront(); p1.alServidor.length = 0;
    // Un sondeo de Diego en segundo plano puede haber abierto ya la pausa del PIN: el clic va igual al botón.
    await p1.evaluate(() => document.getElementById("evGo").click());
    await p1.waitForSelector("#rceIng.on");
    if (await p1.isVisible("#rceOtraPersona")) await p1.click("#rceOtraPersona");
    await Promise.all([p1.waitForEvent("load"), poner(p1, CORREO_B)]);
    await camasListas(p1); await p1.waitForTimeout(600);
    ok(hitos("Texto inventado S6b").n === 0 && anexos(p1) === 1 && await p1.evaluate(() => YO.firma) === "KBBB"
       && !(await p1.isVisible("#evPop")),
      "S6 y entra otra persona: el único envío (el rechazado) no se repite, la página se recarga y el anexo no queda a nombre de nadie");
    await pc.close();

    // N2: un «expiró» de un token que ya no es el de esta pestaña (una respuesta atrasada) no cierra la sesión nueva.
    pc = await equipo(); p1 = await abrirPestana(pc);
    await p1.waitForSelector("#rceIng.on"); await poner(p1, CORREO); await camasListas(p1);
    const tkNuevo = await abrirCoord(p1);
    await p1.evaluate(() => { setTab("G"); document.getElementById("gDate").value = "2026-12-01"; evAbrir("3", null, "pid-esc-3b"); });
    await p1.waitForTimeout(150);
    const atrasada = await p1.evaluate(() => api("COORD_CORREGIR", { token: "0".repeat(64), patientId: "pid-esc-3b", cambios: { EDAD: "55" } })
      .then(() => "corrigió", (e) => e.message));
    await p1.waitForTimeout(300);
    ok(/expiró/.test(atrasada) && await p1.evaluate(() => COORD_TK) === tkNuevo && (await bolsillo(p1)) === tkNuevo
       && await p1.isVisible("#evLista") && !(await p1.isVisible("#evLlaveUsr")),
      "una respuesta «expiró» de otro token no cierra la Coordinación vigente ni tapa el ➕ con la llave");
    await pc.close();

    ok(errores.length === 0, "sin errores de JS en la página" + (errores.length ? ": " + errores.slice(0, 2).join(" | ") : ""));
  } finally {
    await navegador.close();
    srv.kill();
    fs.rmSync(TMP, { recursive: true, force: true });
  }
  if (fallas) { console.log(`\n${fallas} comprobación(es) fallaron.\n` + log.split("\n").filter((l) => /Error|Traceback/.test(l)).slice(0, 10).join("\n")); process.exit(1); }
  console.log("\nTodo bien.");
})().catch((e) => { console.error(e); process.exit(1); });
