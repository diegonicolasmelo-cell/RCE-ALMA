#!/usr/bin/env node
/**
 * La prueba de carga completa contra el servidor de verdad, con un solo comando: crea 80 cuentas inventadas por SSH, corre
 * `carga-kaptus.cjs` con 10, 40 y 80 personas (para si un escalón tiene errores) y al final SIEMPRE borra las cuentas.
 * No escribe datos clínicos y se niega a partir si ya hay pacientes. Solo con el OK de Manuel.
 *
 *   node servidor/carga/prueba-80.cjs            la prueba
 *   node servidor/carga/prueba-80.cjs pacientes-inventados     lo mismo, si una persona confirmó que los que hay son inventados
 *   node servidor/carga/prueba-80.cjs borrar     solo borra las cuentas (si algo se cortó a la mitad)
 */
"use strict";
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const URL_SERVIDOR = "https://kaptus.kaironda.com";
const CODIGO = fs.readFileSync(path.join(__dirname, "cuentas_prueba.py"), "utf8");
const REMOTO = `cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py shell -c "import sys; exec(compile(sys.stdin.read(), 'cuentas_prueba', 'exec'), dict(globals()))"`;
const ESCALONES = [[8, 2, 2, 20], [30, 10, 3, 45], [60, 20, 8, 120]]; // celulares, PC, minutos, segundos en que entran
const CARPETA = path.join(os.tmpdir(), "kaptus-carga-80");
fs.mkdirSync(CARPETA, { recursive: true });
// Lo que sale en la ventana queda también en registro.txt (sin claves): si se cierra, se sabe hasta dónde llegó.
for (const que of ["log", "error"]) {
  const original = console[que].bind(console);
  console[que] = (t) => { original(t); fs.appendFileSync(path.join(CARPETA, "registro.txt"), `${new Date().toISOString()} ${String(t).trim()}\n`); };
}
const decir = (t) => console.log(`\n${t}`);

function enServidor(modo, cuantas = 0) {
  const r = spawnSync("ssh", ["-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "kaptus-hosting", REMOTO],
    { input: `MODO = ${JSON.stringify(modo)}\nCUANTAS = ${cuantas}\n${CODIGO}`, encoding: "utf8", timeout: 300_000 });
  const linea = (p) => { const l = (r.stdout || "").split(/\r?\n/).find((x) => x.startsWith(p + " ")); return l ? JSON.parse(l.slice(p.length + 1)) : null; };
  const conteo = linea("CONTEO");
  if (r.status !== 0 || !conteo) throw new Error(`El servidor no respondió bien al «${modo}»: ${(r.stderr || "").trim().split("\n").at(-1) || "sin detalle"}`);
  return { conteo, cuentas: linea("CUENTAS") };
}

const correr = (archivo, [cel, pc, min, rampa], salida) => new Promise((ok) => {
  const h = spawn(process.execPath, [path.join(__dirname, "carga-kaptus.cjs"), "--url", URL_SERVIDOR, "--cuentas", archivo, "--celulares", cel,
    "--pc", pc, "--minutos", min, "--rampa", rampa, "--salida", salida].map(String), { stdio: ["ignore", "ignore", "inherit"] });
  h.on("close", () => ok(fs.existsSync(salida) ? JSON.parse(fs.readFileSync(salida, "utf8")) : null));
});

function limpiar() {
  decir("Borrando las cuentas de prueba…");
  for (let i = 1; i <= 3; i++) {
    try {
      const { conteo } = enServidor("borrar");
      const quedan = conteo.MOVIL_USUARIOS[1] + conteo.KINESIOLOGOS[1] + conteo.claves[1] + conteo.sesiones[1];
      if (quedan === 0) { console.log("Listo: no queda ninguna cuenta de prueba."); return conteo; }
    } catch (e) { console.log(`Intento ${i}: ${e.message}`); }
  }
  console.log("ATENCIÓN: no se pudieron borrar. Avísale a Claude.");
  process.exitCode = 1;
  return null;
}

async function main() {
  if (process.argv[2] === "borrar") return void limpiar();
  const carpeta = CARPETA;
  decir("Revisando el servidor…");
  const archivo = path.join(carpeta, "cuentas.json");
  const informe = { inicio: new Date().toISOString(), antes: enServidor("contar").conteo, escalones: [] };
  if (informe.antes.camasOcupadas > 0 && process.argv[2] !== "pacientes-inventados") throw new Error(`Hay ${informe.antes.camasOcupadas} pacientes en el servidor: la prueba no parte sin confirmar que son inventados.`);
  process.on("SIGINT", () => console.log("\nCortando… espera a que se borren las cuentas."));
  try {
    decir("Creando 80 cuentas inventadas (cerca de un minuto)…");
    fs.writeFileSync(archivo, JSON.stringify(enServidor("crear", 80).cuentas));
    for (const e of ESCALONES) {
      decir(`=== ${e[0] + e[1]} personas, ${e[2]} minutos ===`);
      const salida = path.join(carpeta, `resultado-${e[0] + e[1]}.json`);
      fs.rmSync(salida, { force: true });
      const r = await correr(archivo, e, salida);
      informe.escalones.push(r);
      if (!r) { console.log("Se cortó."); break; }
      console.log(`Entraron ${r.entraron} de ${e[0] + e[1]} · ${r.total.peticiones} peticiones · errores ${r.total.errores} · el 95 % bajo ${r.total.p95} ms`);
      if (r.corte || r.total.errores > 0) { console.log("No se sube al siguiente escalón."); break; }
    }
  } finally {
    fs.rmSync(archivo, { force: true });
    informe.despues = limpiar();
    fs.writeFileSync(path.join(carpeta, "informe.json"), JSON.stringify(informe, null, 2));
  }
  decir("Terminó. Escríbele «listo» a Claude.");
}

main().catch((e) => { console.error(`\nNo se pudo: ${e.message}`); process.exitCode = 1; });
