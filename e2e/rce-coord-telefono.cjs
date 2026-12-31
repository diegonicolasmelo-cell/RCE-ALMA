#!/usr/bin/env node
/*
 * e2e de «Entrar a Coordinación confirmando en el teléfono» (punto 9 del adaptador; Manuel, 17-dic-2026). Datos INVENTADOS.
 *
 *   NODE_PATH=<carpeta con playwright> node e2e/rce-coord-telefono.cjs
 *
 * Levanta Django como e2e/rce-pantalla.cjs (misma siembra, más una cuenta de Coordinación para el kine), entra a /rce/ con
 * correo + PIN, abre la pestaña 🔐 y toca «📱 Confirmar en mi teléfono». El «teléfono» es `movil/coord_telefono.py`
 * llamado desde `manage.py shell` con una sesión del celular de la misma persona y una llave de huella real
 * (`movil/pruebas/autenticador.Telefono`, firmas ES256): primero «No fui yo» (la pantalla dice que se rechazó), después
 * el número correcto firmado con la huella (la pantalla queda en modo Coordinación con la firma, como al entrar con
 * clave, y el bolsillo de Diego guardado). Solo huella (Manuel, 18-dic-2026): un PIN no aprueba. Con un segundo
 * servidor SIN MOVIL_HUELLA, el botón responde al tiro que se entra con clave y código.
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
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "rce-coord-tel-e2e-"));
const ENV = {
  ...process.env, DEBUG: "true", SECRET_KEY: "e2e-no-secreto", KAPTUS_LLAVE_HASH: "", KAPTUS_PIMIENTA: "e2e-no-secreto",
  DATABASE_URL: `sqlite:///${TMP}/default.sqlite3`, DATABASE_RCE_URL: `sqlite:///${TMP}/rce.sqlite3`,
  RCE_LLAVE_IDENTIDAD: "e2e-no-secreto-identidad", RCE_LLAVE_HUELLA_RUT: "e2e-no-secreto-huella",
  MOVIL_PIMIENTA: "e2e-no-secreto-pimienta", RCE_API_TOKEN_CUERPO: "false",
  MOVIL_SIN_LLAVE: "1", MOVIL_HUELLA: "1", MOVIL_HUELLA_ORIGEN: "https://kaptus.inventado.test",
};
const CORREO = "kine.e2e@inventado.test", PIN = "2468";
let fallas = 0;
function ok(cond, texto) { console.log((cond ? "  ✓ " : "  ✗ ") + texto); if (!cond) fallas++; }
function manage(args, extra) { return execFileSync(PY, ["manage.py", ...args], { cwd: SRV, env: { ...ENV, ...extra }, encoding: "utf8" }); }
const shell = (codigo) => manage(["shell", "-c", codigo]);
async function esperar(pag, fn, arg, ms = 20000) {
  const fin = Date.now() + ms;
  while (Date.now() < fin) { if (await pag.evaluate(fn, arg).catch(() => false)) return; await new Promise((r) => setTimeout(r, 150)); }
  throw new Error("No llegó a tiempo: " + String(fn).slice(0, 80));
}
// El teléfono de la persona: activa una llave de huella (como «Activar» en Mi cuenta), mira la pendiente y responde con
// `accion`: «rechazar», «pin» (el camino que ya no existe) o «aprobar» (el número firmado con la huella).
function telefono(accion, numero) {
  return JSON.parse(shell(`
import json
from django.utils import timezone
from movil import coord_telefono, huella, ingreso
from movil.pruebas.autenticador import Telefono
ahora = timezone.now()
s = ingreso.abrir_sesion(${JSON.stringify(CORREO)}, ahora)[0]
t = Telefono()
o = huella.opciones_registro({"sesion": s, "pin": ${JSON.stringify(PIN)}}, ahora)
assert huella.registrar({"sesion": s, "flujo": o["flujo"], "respuesta": t.crear(o["opciones"]), "equipo": "iPhone"}, ahora)["ok"]
p = coord_telefono.pendiente({"sesion": s}, ahora)
sol = p["solicitud"]
accion = ${JSON.stringify(accion)}
if accion == "rechazar":
    r = coord_telefono.rechazar({"sesion": s, "id": sol["id"]}, ahora)
elif accion == "pin":
    r = coord_telefono.aprobar({"sesion": s, "id": sol["id"], "numero": ${JSON.stringify(numero || "")}, "pin": ${JSON.stringify(PIN)}}, ahora)
else:
    op = coord_telefono.opciones_huella({"sesion": s, "id": sol["id"]}, ahora)
    r = coord_telefono.aprobar({"sesion": s, "id": sol["id"], "numero": ${JSON.stringify(numero || "")}, "flujo": op["flujo"],
                                "respuesta": t.firmar(op["opciones"])}, ahora)
print(json.dumps({"numeros": sol["numeros"], "r": r}))
`).split("\n").find((l) => l.startsWith("{")));
}

(async () => {
  manage(["migrate", "-v0"]);
  manage(["migrate", "--database", "rce", "-v0"]);
  shell(fs.readFileSync(path.join(__dirname, "rce-pantalla-sembrar.py"), "utf8"));
  shell(`
from django.contrib.auth import get_user_model
from django_otp.plugins.otp_totp.models import TOTPDevice
from coordinacion.cuentas import permiso_administrar
u = get_user_model().objects.create_user(username=${JSON.stringify(CORREO)}, email=${JSON.stringify(CORREO)})
u.set_unusable_password(); u.save(); u.user_permissions.add(permiso_administrar())
TOTPDevice.objects.create(user=u, name="principal", confirmed=True)
`);
  const srv = spawn(PY, ["manage.py", "runserver", `127.0.0.1:${PUERTO}`, "--noreload"], { cwd: SRV, env: ENV, stdio: ["ignore", "ignore", "pipe"] });
  let log = ""; srv.stderr.on("data", (d) => { log += d; });
  const navegador = await chromium.launch();
  let srvSH = null;
  try {
    for (let i = 0; i < 50; i++) { try { if ((await fetch(BASE + "/salud")).ok) break; } catch (_) {} await new Promise((r) => setTimeout(r, 200)); }
    const pagina = await (await navegador.newContext()).newPage();
    const errores = []; pagina.on("pageerror", (e) => errores.push(String(e)));
    await pagina.goto(BASE + "/rce/");
    await pagina.waitForSelector("#rceIng.on", { timeout: 10000 });
    await pagina.fill("#rceCorreo", CORREO); await pagina.fill("#rcePin", PIN); await pagina.click("#rceEntrar");
    await esperar(pagina, () => typeof DB !== "undefined" && DB.length === 4);
    await pagina.evaluate(() => setTab("C"));
    await pagina.waitForSelector("#rceCoordTelefono", { state: "visible" });
    ok(true, "la pestaña 🔐 muestra «📱 Confirmar en mi teléfono» bajo «Entrar»");

    // 1. «No fui yo»
    await pagina.click("#rceCoordTelefono");
    await esperar(pagina, () => /^[1-9][0-9]$/.test(document.querySelector("#rceCoordTel .rceCoordTelNumero").textContent));
    const n1 = await pagina.innerText("#rceCoordTel .rceCoordTelNumero");
    ok(await pagina.isDisabled("#rceCoordTelefono"), `número grande a la vista (${n1}) y el botón queda en espera`);
    const t1 = telefono("rechazar");
    ok(t1.r.ok === true && t1.numeros.includes(n1) && t1.numeros.length === 3,
      "el teléfono ve tres números (uno es el de la pantalla) y toca «No fui yo»");
    await esperar(pagina, () => /rechazó en el teléfono/.test(document.querySelector("#rceCoordTel").textContent));
    ok(await pagina.evaluate(() => !COORD_TK), "«No fui yo»: la pantalla lo dice y no entra");

    // 2. Número correcto + PIN
    await pagina.click("#rceCoordTelefono");
    await esperar(pagina, () => /^[1-9][0-9]$/.test(document.querySelector("#rceCoordTel .rceCoordTelNumero").textContent));
    const n2 = await pagina.innerText("#rceCoordTel .rceCoordTelNumero");
    const tp = telefono("pin", n2);
    ok(tp.r.ok === false && tp.r.error === "HUELLA_NO_RECONOCIDA", "con el PIN (sin firma) no se aprueba");
    const t2 = telefono("aprobar", n2);
    ok(t2.r.ok === true, "el teléfono aprueba con el número correcto firmado con la huella");
    await esperar(pagina, () => typeof COORD_TK === "string" && /^[0-9a-f]{64}$/.test(COORD_TK), null, 10000);
    const estado = await pagina.evaluate(() => ({ firma: COORD_FIRMA, panel: !document.getElementById("coordPanel").classList.contains("hidden"),
      puerta: document.getElementById("coordPuerta").classList.contains("hidden"), bolsillo: (_coordBolsilloLeer() || {}).token === COORD_TK,
      caja: document.getElementById("rceCoordTel").classList.contains("on") }));
    ok(estado.firma === "KE2E" && estado.panel && estado.puerta && estado.bolsillo && !estado.caja,
      "aprobado: modo Coordinación abierto con la firma, panel a la vista y el bolsillo de Diego guardado");
    const viva = await pagina.evaluate(() => new Promise((res, rej) => api("COORD_ESTADO", { token: COORD_TK }).then(res, rej)));
    ok(viva && viva.viva === true && viva.firma === "KE2E", "COORD_ESTADO: la sesión de Coordinación está viva");
    ok(errores.length === 0, "sin errores de JavaScript" + (errores.length ? ": " + errores.join(" | ") : ""));

    // 3. Sin MOVIL_HUELLA: otro servidor sobre las mismas bases
    const PUERTO_SH = PUERTO + 1000;
    srvSH = spawn(PY, ["manage.py", "runserver", `127.0.0.1:${PUERTO_SH}`, "--noreload"], { cwd: SRV, env: { ...ENV, MOVIL_HUELLA: "" }, stdio: ["ignore", "ignore", "pipe"] });
    for (let i = 0; i < 50; i++) { try { if ((await fetch(`http://127.0.0.1:${PUERTO_SH}/salud`)).ok) break; } catch (_) {} await new Promise((r) => setTimeout(r, 200)); }
    const sh = await (await navegador.newContext()).newPage();
    await sh.goto(`http://127.0.0.1:${PUERTO_SH}/rce/`);
    await sh.waitForSelector("#rceIng.on", { timeout: 10000 });
    await sh.fill("#rceCorreo", CORREO); await sh.fill("#rcePin", PIN); await sh.click("#rceEntrar");
    await esperar(sh, () => typeof DB !== "undefined" && DB.length === 4);
    await sh.evaluate(() => setTab("C"));
    await sh.click("#rceCoordTelefono");
    await esperar(sh, () => /clave y el código/.test(document.querySelector("#rceCoordTel").textContent));
    ok(await sh.evaluate(() => !COORD_TK && !/[0-9]/.test(document.querySelector("#rceCoordTel .rceCoordTelNumero").textContent)),
      "sin huella en el servidor: no hay número y dice que se entra con clave y código");
  } finally {
    await navegador.close();
    srv.kill();
    if (srvSH) srvSH.kill();
    fs.rmSync(TMP, { recursive: true, force: true });
  }
  if (fallas) { console.log(`\n${fallas} comprobación(es) fallaron.\n` + log.split("\n").filter((l) => /Error|Traceback/.test(l)).slice(0, 10).join("\n")); process.exit(1); }
  console.log("\nTodo bien.");
})().catch((e) => { console.error(e); process.exit(1); });
