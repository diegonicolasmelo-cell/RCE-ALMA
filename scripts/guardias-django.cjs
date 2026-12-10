#!/usr/bin/env node
/*
 * Puente de guardias (bloque 4b de la etapa 4): corre las guardias de NAVEGADOR de Diego (las de
 * `build/checks/*.js` que lanzan Chromium) contra la pantalla servida por Django, SIN editar sus archivos.
 *
 *   NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs [opciones]
 *     --rce-kine <dir>   repo de Diego (por defecto $RCE_KINE_DIR o ~/Developer/RCE-KINE). SOLO LECTURA.
 *     --modo django|file django (por defecto): la página la sirve Django. file: como Diego (línea de base).
 *     --solo a,b,c       solo esas guardias (nombre sin .js)
 *     --paralelo N       guardias a la vez (por defecto 4)
 *     --sin-csp          diagnóstico: Chromium ignora la CSP de /rce/
 *     --sin-espejo       no hace la tercera vuelta
 *     --config K=V,…     diagnóstico: filas de CONFIG antes que las de Django (p. ej. TEXTO_CONCISO=FALSE)
 *     --sin-siembra      diagnóstico: no usa e2e/guardias-siembra/<guardia>.json (solo kinesióloga y camas libres)
 *     --traza            imprime el espía de cada guardia: por cada POST /rce/api, acción, NOMBRES de los campos y forma de
 *                        la respuesta (claves y largos) u código de error; nunca valores (también va en --json, campo `espia`)
 *     --sin-espia        diagnóstico: el gancho no anota los POST /rce/api en el google.script.run de la guardia
 *     --json <archivo>   resultado por guardia
 *     --servir [--guardia G | --camas N] [--firma X]  depuración: deja un Django sembrado arriba e imprime las variables del gancho
 *
 * Por cada guardia (modo django): copia una base SQLite sembrada (e2e/guardias-sembrar.py: kinesióloga de ensayo con
 * PIN y doce camas libres; datos INVENTADOS), levanta `manage.py runserver` sobre esa copia y corre la guardia con
 * `node -r scripts/guardias-django-gancho.cjs`: el gancho abre la sesión de pantalla y cambia el
 * `file://…/v2/index.html` de Diego por `http://…/rce/`. El `api()` de la página va entonces a `/rce/api` (el
 * adaptador), no al `google.script.run` simulado de la guardia. Lo que la guardia evalúa en Node (sus `.gs` y su
 * `sim/sim_srv.js`) sigue siendo el código de Diego: la paridad del servidor la cubre `scripts/rce-oraculo.cjs`.
 * «Sembrar la base en vez de DB»: cada guardia parte con las camas de su GET_CONFIG_UI simulado (NUM_CAMAS) y, si
 * existe, con su siembra propia versionada `e2e/guardias-siembra/<guardia>.json` (camas ocupadas, historia, celular,
 * stock, plantillas, CONFIG, firma; todo inventado; formato en e2e/guardias-sembrar.py). La firma de la sesión es la
 * de la siembra, o la única que la guardia escribe en su formulario (`fFirma…value = 'X'`), o la que Django rechazó.
 * Espía en paralelo (gancho): cada POST /rce/api también se anota en el google.script.run simulado de la guardia.
 * Vueltas: 1) Django tal cual. 2) firma: si Django rechazó «No puedes firmar como X» (la firma la pone la sesión), se
 * repite con la sesión de una kinesióloga de firma X. 3) espejo: lo que aún no pasa se repite con la página de Django
 * (adaptador, filtro, CSP, sesión) pero contestando cada POST /rce/api con el servidor simulado de la guardia; si así
 * pasa, faltaban los datos o el espía de ese servidor simulado; si no, la diferencia está en la página servida.
 * Necesita la copia congelada: `cd servidor && .venv/bin/python manage.py rce_pantalla_traer`.
 */
"use strict";
const { spawn, execFileSync } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const RAIZ = path.resolve(__dirname, "..");
const SRV = path.join(RAIZ, "servidor");
const PY = path.join(SRV, ".venv", "bin", "python");
const GANCHO = path.join(__dirname, "guardias-django-gancho.cjs");

function arg(nombre, defecto) {
  const i = process.argv.indexOf("--" + nombre);
  if (i < 0) return defecto;
  const v = process.argv[i + 1];
  return v === undefined || v.startsWith("--") ? true : v;
}
const DIEGO = path.resolve(String(arg("rce-kine", process.env.RCE_KINE_DIR || path.join(os.homedir(), "Developer", "RCE-KINE"))));
const MODO = String(arg("modo", "django"));
const SOLO = arg("solo", "") ? String(arg("solo")).split(",").map((s) => s.trim().replace(/\.js$/, "")).filter(Boolean) : null;
const PARALELO = Math.max(1, Number(arg("paralelo", 4)) || 4);
const SIN_CSP = !!arg("sin-csp", false);
const JSON_SALIDA = arg("json", "");
const CONFIG_EXTRA = arg("config", "") ? String(arg("config")) : "";
const SIN_SIEMBRA = !!arg("sin-siembra", false);
const SIN_ESPIA = !!arg("sin-espia", false);
const TRAZA = !!arg("traza", false);
const SIEMBRAS = path.join(RAIZ, "e2e", "guardias-siembra");
const TIEMPO_GUARDIA = Number(process.env.PUENTE_TIEMPO_MS || 240000);
const CORREO = "kine.guardias@inventado.test", PIN = "1357";
const CHECKS = path.join(DIEGO, "build", "checks");
const INDEX = path.join(DIEGO, "v2", "index.html");

/** Las guardias de navegador: las que lanzan Chromium. */
function guardiasDeNavegador(dir) {
  return fs.readdirSync(dir).filter((f) => f.endsWith(".js")).sort()
    .filter((f) => /\bchromium\b/.test(fs.readFileSync(path.join(dir, f), "utf8")))
    .map((f) => f.replace(/\.js$/, ""));
}

function puertoLibre() {
  return new Promise((res, rej) => {
    const s = net.createServer();
    s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => res(p)); });
    s.on("error", rej);
  });
}

function entorno(tmp) {
  return {
    ...process.env, DEBUG: "true", SECRET_KEY: "guardias-no-secreto", KAPTUS_LLAVE_HASH: "", KAPTUS_PIMIENTA: "guardias-no-secreto",
    DATABASE_URL: `sqlite:///${tmp}/default.sqlite3`, DATABASE_RCE_URL: `sqlite:///${tmp}/rce.sqlite3`,
    RCE_LLAVE_IDENTIDAD: "guardias-no-secreto-identidad", RCE_LLAVE_HUELLA_RUT: "guardias-no-secreto-huella",
    MOVIL_PIMIENTA: "guardias-no-secreto-pimienta", RCE_API_TOKEN_CUERPO: "false",
    PUENTE_CORREO: CORREO, PUENTE_PIN: PIN,
  };
}

async function levantarDjango(tmp) {
  const puerto = await puertoLibre();
  const base = `http://127.0.0.1:${puerto}`;
  const srv = spawn(PY, ["manage.py", "runserver", `127.0.0.1:${puerto}`, "--noreload"],
    { cwd: SRV, env: entorno(tmp), stdio: ["ignore", "ignore", "pipe"] });
  let log = ""; srv.stderr.on("data", (d) => { log += d; });
  for (let i = 0; i < 150; i++) {
    try { if ((await fetch(base + "/salud")).ok) return { srv, base, log: () => log }; } catch (_) { /* aún no */ }
    await new Promise((r) => setTimeout(r, 100));
  }
  srv.kill();
  throw new Error("Django no levantó: " + log.slice(-500));
}

function correrGuardia(nombre, extraEnv) {
  return new Promise((res) => {
    const t0 = Date.now();
    const hijo = spawn(process.execPath, ["-r", GANCHO, path.join(CHECKS, nombre + ".js")], {
      cwd: os.tmpdir(), env: { ...process.env, ...extraEnv }, stdio: ["ignore", "pipe", "pipe"],
    });
    let salida = "";
    hijo.stdout.on("data", (d) => { salida += d; });
    hijo.stderr.on("data", (d) => { salida += d; });
    const reloj = setTimeout(() => { salida += "\n[puente] TIEMPO AGOTADO\n"; hijo.kill("SIGKILL"); }, TIEMPO_GUARDIA);
    hijo.on("close", (codigo) => {
      clearTimeout(reloj);
      const lineas = salida.split("\n");
      res({
        nombre, codigo, ms: Date.now() - t0,
        django: (salida.match(/\[puente\] pantalla servida por Django/g) || []).length,
        ok: lineas.filter((l) => /^\s*(✅|✓)/.test(l)).length,
        fallos: lineas.filter((l) => /^\s*(❌|✗)/.test(l)).map((l) => l.trim().slice(0, 300)),
        rechazos: [...new Set(lineas.filter((l) => l.startsWith("[puente] /rce/api ")).map((l) => l.slice(9)))],
        espia: lineas.filter((l) => l.startsWith("[espia] ")).map((l) => l.slice(8)),
        cola: lineas.filter(Boolean).slice(-8).join("\n").slice(-1500),
      });
    });
  });
}

/** «Sembrar la base en vez de DB»: cuántas camas trae la guardia en su GET_CONFIG_UI simulado (12 si no dice). */
function camasDeGuardia(nombre) {
  const m = /NUM_CAMAS:\s*'?(\d+)/.exec(fs.readFileSync(path.join(CHECKS, nombre + ".js"), "utf8"));
  return m ? Number(m[1]) : 12;
}

/** La siembra versionada de la guardia (e2e/guardias-siembra/<guardia>.json), o "" si no tiene. */
function siembraDe(nombre) {
  const f = path.join(SIEMBRAS, nombre + ".json");
  return !SIN_SIEMBRA && fs.existsSync(f) ? f : "";
}

/** La firma con que la guardia guarda: la de su siembra o, si escribe UNA sola firma en el formulario, esa. */
function firmaDeGuardia(nombre) {
  const siembra = siembraDe(nombre);
  if (siembra) { const f = JSON.parse(fs.readFileSync(siembra, "utf8")).firma; if (f) return f; }
  const src = fs.readFileSync(path.join(CHECKS, nombre + ".js"), "utf8");
  const firmas = new Set([...src.matchAll(/fFirma'\)\.value\s*=\s*'([^']+)'/g)].map((m) => m[1]));
  return firmas.size === 1 ? [...firmas][0] : "";
}

function plantilla(tmp, camas, firma, siembra) {
  fs.mkdirSync(tmp, { recursive: true });
  const env = { ...entorno(tmp), PUENTE_CAMAS: String(camas), PUENTE_FIRMA: firma || "", PUENTE_CONFIG: CONFIG_EXTRA, PUENTE_SIEMBRA: siembra || "" };
  const manage = (a) => execFileSync(PY, ["manage.py", ...a], { cwd: SRV, env, encoding: "utf8" });
  manage(["migrate", "-v0"]);
  manage(["migrate", "--database", "rce", "-v0"]);
  manage(["shell", "-c", fs.readFileSync(path.join(RAIZ, "e2e", "guardias-sembrar.py"), "utf8")]);
  return tmp;
}
const PLANTILLAS = new Map();
function plantillaPara(camas, firma, siembra) {
  const clave = camas + "|" + (firma || "") + "|" + (siembra || "");
  if (!PLANTILLAS.has(clave)) PLANTILLAS.set(clave, plantilla(fs.mkdtempSync(path.join(os.tmpdir(), "guardias-plantilla-")), camas, firma, siembra));
  return PLANTILLAS.get(clave);
}

async function unaGuardia(nombre, espejo, firma) {
  if (MODO === "file") return correrGuardia(nombre, { PUENTE_SIN_CSP: "" });
  const camas = camasDeGuardia(nombre);
  const siembra = siembraDe(nombre);
  const base = plantillaPara(camas, firma || firmaDeGuardia(nombre), siembra);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "guardia-" + nombre + "-"));
  for (const f of ["default.sqlite3", "rce.sqlite3"]) fs.copyFileSync(path.join(base, f), path.join(tmp, f));
  const dj = await levantarDjango(tmp);
  try {
    const r = await correrGuardia(nombre, { PUENTE_BASE: dj.base, PUENTE_INDEX: INDEX, PUENTE_CORREO: CORREO, PUENTE_PIN: PIN,
      PUENTE_SIN_CSP: SIN_CSP ? "1" : "", PUENTE_ESPEJO: espejo ? "1" : "", PUENTE_ESPIA: SIN_ESPIA ? "0" : "1" });
    r.camas = camas;
    r.siembra = siembra ? path.relative(RAIZ, siembra) : "";
    r.apiDjango = (dj.log().match(/"POST \/rce\/api HTTP/g) || []).length;
    r.logDjango = dj.log().split("\n").filter((l) => /Traceback|Error|"\s5\d\d\s/.test(l)).slice(0, 6).join("\n");
    return r;
  } finally {
    dj.srv.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

async function enParalelo(lista, fn) {
  const cola = lista.slice(), salida = [];
  await Promise.all(Array.from({ length: PARALELO }, async () => {
    while (cola.length) {
      const g = cola.shift();
      let r;
      try { r = await fn(g); } catch (e) { r = { nombre: g, codigo: -1, ok: 0, fallos: [String(e.message || e)], cola: "" }; }
      salida.push(r);
    }
  }));
  return salida.sort((a, b) => a.nombre.localeCompare(b.nombre));
}

function linea(r, etiqueta) {
  const via = MODO === "django" ? (r.django ? `, ${r.django} carga(s) desde Django, ${r.apiDjango} POST /rce/api` : ", NO abrió la pantalla de Django") : "";
  console.log(`${etiqueta} ${r.nombre} (${r.ok} ✅, ${r.fallos.length} ❌, ${Math.round((r.ms || 0) / 1000)} s${via})`);
  if (r.codigo !== 0) for (const f of r.fallos.slice(0, 4)) console.log("          " + f);
  // Los rechazos de Django se muestran también cuando la guardia pasa: con el espía en paralelo una guardia que solo
  // mira el sobre pasa aunque Django lo haya rechazado, y eso no se puede esconder.
  for (const f of (r.rechazos || []).slice(0, r.codigo !== 0 ? 4 : 8)) console.log("          Django rechazó: " + f);
  if (TRAZA) for (const f of r.espia || []) console.log("          espía: " + f);
}

(async () => {
  if (!fs.existsSync(CHECKS)) throw new Error("No está el repo de Diego en " + DIEGO + " (usa --rce-kine).");
  if (MODO === "django") {
    const copia = path.join(SRV, "rce", "pantalla", "diego", "index.html");
    if (!fs.existsSync(copia)) throw new Error("Falta la copia congelada: cd servidor && .venv/bin/python manage.py rce_pantalla_traer");
    const huella = fs.readFileSync(path.join(SRV, "rce", "pantalla", "diego", "HUELLA"), "utf8").trim().split(/\s+/).pop();
    const deDiego = crypto.createHash("sha256").update(fs.readFileSync(INDEX)).digest("hex");
    if (deDiego !== huella) console.log(`⚠️  ${INDEX} (${deDiego.slice(0, 12)}…) no es la versión congelada (${huella.slice(0, 12)}…): las comprobaciones estáticas de las guardias leen ese archivo.`);
  } else if (MODO !== "file") throw new Error("--modo django|file");

  if (arg("servir", false)) {
    // Depuración: deja un Django sembrado arriba para correr a mano `PUENTE_BASE=… node -r <gancho> <guardia o script>`.
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "guardias-servir-"));
    const g = arg("guardia", "") ? String(arg("guardia")) : "";
    const base = g ? plantillaPara(camasDeGuardia(g), arg("firma", "") || firmaDeGuardia(g), siembraDe(g))
      : plantillaPara(Number(arg("camas", 12)) || 12, arg("firma", "") || "");
    for (const f of ["default.sqlite3", "rce.sqlite3"]) fs.copyFileSync(path.join(base, f), path.join(tmp, f));
    const dj = await levantarDjango(tmp);
    console.log(`PUENTE_BASE=${dj.base} PUENTE_INDEX=${INDEX} PUENTE_CORREO=${CORREO} PUENTE_PIN=${PIN}`);
    const fin = () => { dj.srv.kill(); fs.rmSync(tmp, { recursive: true, force: true }); for (const t of PLANTILLAS.values()) fs.rmSync(t, { recursive: true, force: true }); process.exit(0); };
    process.on("SIGINT", fin); process.on("SIGTERM", fin);
    return;
  }
  const todas = guardiasDeNavegador(CHECKS);
  const lista = SOLO ? todas.filter((g) => SOLO.includes(g)) : todas;
  console.log(`${todas.length} guardias de navegador en ${CHECKS}; corren ${lista.length} en modo ${MODO}${SIN_CSP ? " (sin CSP)" : ""}, ${PARALELO} a la vez.`);
  const resultados = await enParalelo(lista, (g) => unaGuardia(g, false));
  for (const r of resultados) {
    r.estado = r.codigo === 0 ? (MODO === "django" && !r.django ? "no aplica" : "pasa") : "no pasa";
    if (r.estado === "pasa" && (r.rechazos || []).length) r.conRechazos = true;
    linea(r, r.estado === "pasa" ? (r.conRechazos ? "PASA (*) " : "PASA     ") : r.estado === "no aplica" ? "NO APLICA" : "NO PASA  ");
  }
  // Segunda vuelta (firma): el servidor exige que la firma sea la de la sesión (regla de la casa); si Django rechazó
  // «No puedes firmar como X» con una sola X, se vuelve a correr con la sesión de una kinesióloga de firma X.
  const conFirma = MODO === "django" ? resultados.filter((r) => r.estado === "no pasa" && r.django)
    .map((r) => ({ r, firmas: [...new Set((r.rechazos || []).map((x) => (/No puedes firmar como (.+?): tu firma/.exec(x) || [])[1]).filter(Boolean))] }))
    .filter((x) => x.firmas.length === 1) : [];
  if (conFirma.length) {
    console.log(`\nSegunda vuelta, firma (la sesión con la firma que usa la guardia): ${conFirma.length}`);
    const segunda = await enParalelo(conFirma.map((x) => x.r.nombre), (g) => unaGuardia(g, false, conFirma.find((x) => x.r.nombre === g).firmas[0]));
    for (const e of segunda) {
      const r = resultados.find((x) => x.nombre === e.nombre);
      r.firma = { firma: conFirma.find((x) => x.r.nombre === e.nombre).firmas[0], codigo: e.codigo, ok: e.ok, fallos: e.fallos, rechazos: e.rechazos };
      if (e.codigo === 0) r.estado = "pasa con la firma de la guardia";
      linea(e, e.codigo === 0 ? "FIRMA PASA    " : "FIRMA NO PASA ");
    }
  }
  // Tercera vuelta (espejo), para lo que sigue sin pasar: la página sigue servida por Django, con adaptador, filtro, CSP y sesión, pero cada
  // POST /rce/api lo contesta el google.script.run simulado DE LA GUARDIA. Si así pasa, lo que faltó en la primera
  // vuelta fueron los datos o el espía de su servidor simulado; si tampoco pasa, el problema está en la página que
  // sirve Django (adaptador, filtro, CSP, sesión, origen http).
  const reintentar = MODO === "django" && !arg("sin-espejo", false) ? resultados.filter((r) => r.estado === "no pasa" && r.django) : [];
  if (reintentar.length) {
    console.log(`\nTercera vuelta, espejo (POST /rce/api lo contesta el servidor simulado de la guardia): ${reintentar.length}`);
    const espejo = await enParalelo(reintentar.map((r) => r.nombre), (g) => unaGuardia(g, true));
    for (const e of espejo) {
      const r = resultados.find((x) => x.nombre === e.nombre);
      r.espejo = { codigo: e.codigo, ok: e.ok, fallos: e.fallos };
      linea(e, e.codigo === 0 ? "ESPEJO PASA   " : "ESPEJO NO PASA");
    }
  }
  for (const t of PLANTILLAS.values()) fs.rmSync(t, { recursive: true, force: true });
  const n = (f) => resultados.filter(f).length;
  console.log(`\n${n((r) => r.estado === "pasa")} pasan (${n((r) => r.estado === "pasa" && r.conRechazos)} con algún rechazo de Django, marcadas (*): revisar si es el que la guardia provoca), ${n((r) => r.estado === "pasa con la firma de la guardia")} pasan con la firma de la guardia en la sesión, ${n((r) => r.estado === "no pasa")} no pasan` +
    (reintentar.length ? ` (${n((r) => r.espejo && r.espejo.codigo === 0)} de ellas pasan en espejo)` : "") +
    `, ${n((r) => r.estado === "no aplica")} no aplican (de ${resultados.length}).`);
  if (JSON_SALIDA) fs.writeFileSync(String(JSON_SALIDA), JSON.stringify({ modo: MODO, sinCsp: SIN_CSP, resultados }, null, 1));
  process.exit(n((r) => r.estado === "no pasa") ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
