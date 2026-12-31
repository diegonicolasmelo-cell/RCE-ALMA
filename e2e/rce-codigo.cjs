#!/usr/bin/env node
/*
 * e2e de «Olvidé mi contraseña» en la pantalla del RCE (/rce/, MOVIL_CODIGO_CORREO). Datos INVENTADOS; no envía correos:
 * la tanda del cron se corre aquí con una casilla simulada que imprime el código.
 *
 *   NODE_PATH=<carpeta con playwright> node e2e/rce-codigo.cjs      (CAPTURAS=<carpeta> guarda las pantallas)
 *
 * Con el ajuste apagado, la opción no está. Encendido: pedir, escribir mal el código, crear la contraseña y entrar; el PC
 * no guarda nada; volver, la pausa por inactividad y los 30 minutos limpian lo escrito; apagarlo con la página abierta.
 * Necesita la copia congelada: `cd servidor && .venv/bin/python manage.py rce_pantalla_traer`.
 */
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { chromium } = require("playwright");

const SRV = path.resolve(__dirname, "..", "servidor");
const PY = path.join(SRV, ".venv", "bin", "python");
const PUERTO = 8000 + Math.floor(Math.random() * 900);
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "rce-codigo-e2e-"));
const APAGADO = {
  ...process.env, DEBUG: "true", SECRET_KEY: "e2e-no-secreto", KAPTUS_LLAVE_HASH: "", KAPTUS_PIMIENTA: "e2e-no-secreto",
  DATABASE_URL: `sqlite:///${TMP}/default.sqlite3`, DATABASE_RCE_URL: `sqlite:///${TMP}/rce.sqlite3`,
  RCE_LLAVE_IDENTIDAD: "e2e-no-secreto-identidad", RCE_LLAVE_HUELLA_RUT: "e2e-no-secreto-huella",
  MOVIL_PIMIENTA: "e2e-no-secreto-pimienta", RCE_API_TOKEN_CUERPO: "false", MOVIL_SIN_LLAVE: "1", MOVIL_CODIGO_CORREO: "",
};
const ENCENDIDO = {
  ...APAGADO, MOVIL_CODIGO_CORREO: "1", MOVIL_SMTP_HOST: "smtp.inventado.test", MOVIL_SMTP_PUERTO: "587",
  MOVIL_SMTP_USUARIO: "casilla@inventado.test", MOVIL_SMTP_CLAVE: "inventada", MOVIL_CORREO_REMITENTE: "casilla@inventado.test",
};
const CORREO = "kine.e2e@inventado.test", PIN = "2468", NUEVA = "clave-inventada-2";
const CARTERO = `
from movil import codigo, correo
from tens import reloj
class Simulada:
    def enviar(self, para, clave): print("CODIGO", para, clave)
    def viva(self): return True
    def cerrar(self): pass
correo.Conexion = Simulada
codigo.despachar(reloj.ahora())
`;
let fallas = 0;
function ok(cond, texto) { console.log((cond ? "  ✓ " : "  ✗ ") + texto); if (!cond) fallas++; }
const manage = (args, env = ENCENDIDO) => execFileSync(PY, ["manage.py", ...args], { cwd: SRV, env, encoding: "utf8" });
const espera = (ms) => new Promise((r) => setTimeout(r, ms));
async function hasta(fn, que, ms = 20000) {
  const fin = Date.now() + ms;
  while (Date.now() < fin) { if (await fn().catch(() => false)) return; await espera(100); }
  throw new Error("No llegó a tiempo: " + que);
}
function servir(env, puerto) {
  const p = spawn(PY, ["manage.py", "runserver", `127.0.0.1:${puerto}`, "--noreload"], { cwd: SRV, env, stdio: "ignore" });
  return { p, base: `http://127.0.0.1:${puerto}`, parar: () => new Promise((r) => { p.once("exit", r); p.kill(); }) };
}
const arriba = (s) => hasta(async () => (await fetch(s.base + "/salud")).ok, "el servidor");

(async () => {
  manage(["migrate", "-v0"]);
  manage(["migrate", "--database", "rce", "-v0"]);
  manage(["shell", "-c", fs.readFileSync(path.join(__dirname, "rce-pantalla-sembrar.py"), "utf8")]);
  let srv = servir(APAGADO, PUERTO);
  const navegador = await chromium.launch();
  try {
    const contexto = await navegador.newContext();
    await contexto.clock.install();   // para adelantar los 2, 15 y 30 minutos; el reloj sigue corriendo solo
    const pag = await contexto.newPage();
    const errores = []; pag.on("pageerror", (e) => errores.push(String(e)));
    const mensaje = () => pag.innerText("#rceIngMsg");
    const dice = (re) => hasta(async () => re.test(await mensaje()), String(re));
    const foto = async (n) => { if (process.env.CAPTURAS) await pag.screenshot({ path: path.join(process.env.CAPTURAS, n + ".png") }); };
    const abierta = () => pag.waitForSelector("#rceIng.on");

    await arriba(srv);
    await pag.goto(srv.base + "/rce/"); await abierta();
    ok((await pag.locator("#rceOlvide, #rceCodigo, #rcePedirCodigo").count()) === 0, "apagado: la opción no existe en la página");
    ok((await pag.locator("#rceIng button:visible").allInnerTexts()).join("|") === "Entrar|Tengo un PIN temporal de coordinación", "apagado: los botones de siempre");
    await foto("0-apagado");
    await srv.parar();

    srv = servir(ENCENDIDO, PUERTO); await arriba(srv);
    await pag.goto(srv.base + "/rce/"); await abierta();
    ok((await pag.locator("#rceIng button:visible").allInnerTexts()).join("|") === "Entrar|Olvidé mi contraseña|Tengo un PIN temporal de coordinación", "encendido: aparece «Olvidé mi contraseña»");
    await foto("1-ingreso");
    await pag.click("#rceOlvide");
    ok((await pag.locator("#rceIng input:visible").count()) === 1, "paso 1: solo pide el correo");
    await pag.fill("#rceCorreo", "sin-arroba"); await pag.click("#rcePedirCodigo"); await dice(/correo completo/);
    await pag.fill("#rceCorreo", CORREO); await foto("2-pedir");
    await pag.press("#rceCorreo", "Enter");
    await pag.waitForSelector("#rceCodigo:visible");
    ok(/Si kine\.e2e@inventado\.test es de la unidad/.test(await pag.innerText("#rceCodigoNota")), "paso 2: no dice si el correo existe");
    ok(await pag.isDisabled("#rceOtroCodigo") && /en [12]:\d\d/.test(await pag.innerText("#rceOtroCodigo")), "otro código: hay que esperar 2 minutos");
    await foto("3-codigo");
    const codigo = /CODIGO \S+ (\d{8})/.exec(manage(["shell", "-c", CARTERO]))[1];
    const probar = async (c, n, n2 = n) => { await pag.fill("#rceCodigo", c); await pag.fill("#rceClaveNueva", n); await pag.fill("#rceClaveNueva2", n2); await pag.click("#rceGuardarClave"); };
    await probar("123", NUEVA); await dice(/8 números/);
    await probar(codigo, "corta"); await dice(/al menos 8 caracteres/);
    await probar(codigo, NUEVA, NUEVA + "x"); await dice(/no coinciden/);
    await probar(codigo, codigo); await dice(/no puede ser el código/);
    await probar(codigo === "00000000" ? "11111111" : "00000000", NUEVA); await dice(/no es correcto o ya venció/);
    ok(true, "los rechazos se explican"); await foto("4-rechazo");
    await probar(codigo.slice(0, 4) + " " + codigo.slice(4), NUEVA);
    await hasta(() => pag.evaluate(() => typeof DB !== "undefined" && DB.length === 4), "las camas");
    ok(!(await pag.isVisible("#rceIng")), "guarda la contraseña, entra y ve las camas");
    const restos = await pag.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie, location.href]) +
      ["rceCodigo", "rceClaveNueva", "rceClaveNueva2"].map((i) => document.getElementById(i).value).join(""));
    ok(!restos.includes(CORREO) && !restos.includes(codigo) && !restos.includes(NUEVA), "el PC no guarda ni el correo, ni el código, ni la contraseña");

    // Respuestas tardías y dobles clics (revisión independiente).
    await pag.clock.fastForward(16 * 60000); await abierta();
    await pag.evaluate(() => { window.__marca = 1; window.__estado = "espera"; window.__rcePedirIngreso("inactiva").then(() => { window.__estado = "siguió"; }); });
    await pag.dblclick("#rceOlvide");
    ok(await pag.isVisible("#rcePedirCodigo"), "un doble clic en «Olvidé mi contraseña» la abre igual");
    await pag.dblclick("#rceVolverCodigo");
    ok(await pag.isVisible("#rceEntrar") && !(await pag.isVisible("#rcePedirCodigo")), "y en «Volver» vuelve");
    const demorar = async (ruta) => { let soltar; const p = new Promise((r) => { soltar = r; }); await pag.route(srv.base + ruta, async (x) => { await p; await x.continue(); }); return async () => { soltar(); await espera(800); await pag.unroute(srv.base + ruta); }; };
    let soltar = await demorar("/rce/ingreso");
    await pag.fill("#rcePin", "0000"); await pag.click("#rceEntrar"); await pag.click("#rceOlvide"); await soltar();
    ok((await mensaje()) === "", "un «incorrecto» tardío no aparece en los pasos del código");
    soltar = await demorar("/rce/codigo");
    manage(["shell", "-c", "from tens.models import Intento; Intento.objects.filter(clave__startswith='mc:c:').delete()"]);
    await pag.click("#rcePedirCodigo"); await pag.click("#rceVolverCodigo"); await soltar();
    ok(await pag.isVisible("#rceEntrar") && !(await pag.isVisible("#rceCodigo")), "con el pedido en camino se puede volver, y la respuesta tardía no mueve la pantalla");
    const pedirCodigo = async () => {
      manage(["shell", "-c", "from tens.models import Intento; Intento.objects.filter(clave__startswith='mc:c:').delete()"]);   // sin esperar el minuto real
      await pag.click("#rceOlvide"); await pag.click("#rcePedirCodigo"); await pag.waitForSelector("#rceCodigo:visible");
      return /CODIGO \S+ (\d{8})/.exec(manage(["shell", "-c", CARTERO]))[1];
    };
    // La red se cuelga: a los 30 segundos se corta, y nunca queda la pantalla trabada con el código a la vista.
    const colgar = async (ruta) => { let llego; const p = new Promise((r) => { llego = r; }); await pag.route(srv.base + ruta, () => llego()); return { p }; };
    const escrito = async () => (await Promise.all(["#rceCodigo", "#rceClaveNueva", "#rceClaveNueva2"].map((i) => pag.inputValue(i)))).join("");
    let enviado = await colgar("/rce/codigo");
    await pag.click("#rceOlvide"); await pag.click("#rcePedirCodigo"); await enviado.p;
    await pag.clock.fastForward(31000); await dice(/tardó demasiado/);
    ok(await pag.isEnabled("#rcePedirCodigo"), "pedir el código con la red colgada: avisa y se puede reintentar");
    await pag.unroute(srv.base + "/rce/codigo"); await pag.click("#rceVolverCodigo");
    enviado = await colgar("/rce/ingreso");
    let envios = 0; const contar = (q) => { if (q.url().endsWith("/rce/ingreso")) envios++; }; pag.on("request", contar);
    await pag.fill("#rcePin", "0000"); await pag.click("#rceEntrar"); await enviado.p;
    await pag.press("#rcePin", "Enter"); await espera(300); pag.off("request", contar);
    ok(envios === 1, "con el envío en camino, Enter no manda otro");
    await pag.clock.fastForward(31000); await dice(/tardó demasiado/);
    ok(await pag.isEnabled("#rceEntrar") && (await pag.inputValue("#rcePin")) === "", "«Entrar» con la red colgada: avisa, borra el PIN y se puede reintentar");
    await pag.unroute(srv.base + "/rce/ingreso");
    enviado = await colgar("/rce/pin");
    await pag.click("#rceIng button:has-text('Tengo un PIN temporal')");
    for (const [i, v] of [[0, "temporal-1"], [1, NUEVA], [2, NUEVA]]) await pag.locator("#rceIng input[type=password]:visible").nth(i).fill(v);
    const definir = pag.locator("#rceIng button:visible").first();
    await definir.click(); await enviado.p;
    await pag.clock.fastForward(31000); await dice(/tardó demasiado.*puede que el nuevo se haya guardado/);
    ok(await definir.isEnabled() && (await Promise.all(["#rcePinTemporal", "#rcePinNuevo", "#rcePinNuevo2"].map((i) => pag.inputValue(i)))).join("") === "", "definir el PIN con la red colgada: avisa, borra los PIN y se puede reintentar");
    await pag.unroute(srv.base + "/rce/pin"); await pag.click("#rceIng button:visible:has-text('Volver')");
    const perdido = await pedirCodigo();
    enviado = await colgar("/rce/clave");
    await probar(perdido, NUEVA); await enviado.p;
    ok(await pag.isDisabled("#rceVolverCodigo"), "guardar con la red colgada: antes del tope no se puede volver");
    await pag.clock.fastForward(31000); await dice(/No sabemos si tu contraseña se guardó/);
    ok(await pag.isVisible("#rceEntrar") && await pag.isEnabled("#rceVolverCodigo") && (await escrito()) === "", "a los 30 segundos vuelve al ingreso, lo explica y borra lo escrito");
    await pag.unroute(srv.base + "/rce/clave");
    // El servidor la guarda, pero la respuesta se pierde.
    const cortado = await pedirCodigo();
    await pag.route(srv.base + "/rce/clave", async (x) => { await x.fetch(); await x.abort(); });
    await probar(cortado, NUEVA); await dice(/puede que la contraseña se haya guardado/);
    await pag.unroute(srv.base + "/rce/clave");
    await probar(cortado, NUEVA); await dice(/no es correcto o ya venció/);
    ok(await pag.isEnabled("#rceVolverCodigo"), "guardada pero sin respuesta: avisa que puede haberse guardado, y al reintentar se puede volver");
    await pag.click("#rceVolverCodigo");
    const gastado = await pedirCodigo();
    enviado = await colgar("/rce/ingreso");
    await probar(gastado, NUEVA); await enviado.p;
    await pag.clock.fastForward(31000); await dice(/Tu contraseña quedó guardada/);
    ok(await pag.isVisible("#rceEntrar") && await pag.isEnabled("#rceVolverCodigo") && (await escrito()) === "", "si se cuelga al entrar, dice que la contraseña quedó guardada y vuelve al ingreso");
    await pag.unroute(srv.base + "/rce/ingreso");
    const otro = await pedirCodigo();
    await pag.clock.fastForward(30 * 60000 - 20000);   // el código está por vencer
    soltar = await demorar("/rce/ingreso");
    await probar(otro, NUEVA); await dice(/Entrando/);
    ok(await pag.isDisabled("#rceVolverCodigo") && !(await pag.isVisible("#rceOlvide")), "mientras entra no se puede volver al ingreso");
    await pag.clock.fastForward(25000); await espera(300);   // pasa los 30 minutos, no el tope de 30 segundos
    ok(/Entrando/.test(await mensaje()), "los 30 minutos no borran la pantalla con la respuesta en camino");
    await soltar();
    await hasta(async () => !(await pag.isVisible("#rceIng")), "entrar");
    ok((await pag.evaluate(() => window.__estado)) === "siguió" && (await pag.evaluate(() => window.__marca)) === 1, "la misma persona vuelve de la pausa: lo pendiente sigue y la página no se recarga");

    // Sesión en pausa: la misma persona recupera ahí mismo; y lo escrito se borra solo.
    await pag.clock.fastForward(16 * 60000); await abierta();
    ok(/Sesión en pausa/.test(await pag.innerText("#rceIng h2")), "a los 15 minutos sin uso, la pausa de siempre");
    const pausa = await pag.innerText("#rceIng p >> nth=0");
    await pag.click("#rceOlvide");
    ok(!(await pag.isVisible("#rceOtraPersona")), "en los pasos del código no se ofrece «Soy otra persona»");
    await pag.click("#rceVolverCodigo");
    ok((await pag.innerText("#rceIng p >> nth=0")) === pausa && await pag.isVisible("#rceOtraPersona"), "«Volver» deja la pausa como estaba");
    await pag.click("#rceOtraPersona"); await pag.click("#rceOlvide");
    await pag.fill("#rceCorreo", "nadie@inventado.test"); await pag.click("#rcePedirCodigo"); await pag.waitForSelector("#rceCodigo:visible");
    ok(/Si nadie@inventado\.test es de la unidad/.test(await pag.innerText("#rceCodigoNota")), "un correo ajeno ve exactamente lo mismo");
    await pag.fill("#rceCodigo", "12345678"); await pag.fill("#rceClaveNueva", "a medio escribir");
    await pag.clock.fastForward(2 * 60000 + 1000);
    await hasta(() => pag.isEnabled("#rceOtroCodigo"), "otro código");
    ok((await pag.innerText("#rceOtroCodigo")) === "Enviar otro código", "a los 2 minutos se puede pedir otro");
    await pag.clock.fastForward(29 * 60000);
    await pag.waitForSelector("#rceEntrar:visible");
    ok((await pag.inputValue("#rceCorreo")) + (await pag.inputValue("#rceCodigo")) + (await pag.inputValue("#rceClaveNueva")) + (await pag.textContent("#rceCodigoNota")) === "",
      "a los 30 minutos vuelve al ingreso y no queda nada escrito");

    await pag.click("#rceOlvide"); await pag.fill("#rceCorreo", CORREO);
    await srv.parar(); srv = servir(APAGADO, PUERTO); await arriba(srv);
    await pag.click("#rcePedirCodigo"); await dice(/no está disponible: pide un PIN temporal/);
    ok(true, "apagado con la página abierta: manda a pedir el PIN temporal");
    await pag.click("#rceVolverCodigo"); await pag.fill("#rceCorreo", CORREO); await pag.fill("#rcePin", PIN); await pag.click("#rceEntrar"); await dice(/incorrecto/);
    await pag.fill("#rcePin", NUEVA); await pag.click("#rceEntrar");
    await hasta(async () => !(await pag.isVisible("#rceIng")), "entrar");
    ok(true, "la contraseña creada sigue sirviendo con el ajuste apagado; la antigua no");
    ok(errores.length === 0, "sin errores de JavaScript " + errores.join(" | "));
  } finally {
    await navegador.close(); await srv.parar(); fs.rmSync(TMP, { recursive: true, force: true });
  }
  console.log(fallas ? `\n${fallas} fallas` : "\nTodo bien"); process.exit(fallas ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
