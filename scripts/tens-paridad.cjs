#!/usr/bin/env node
/**
 * Comparador de paridad: el servidor de ensayo de Node (Logica.gs) contra el servidor Django (servidor/).
 *
 *   npm run tens:paridad            (todos los escenarios de servidor/paridad/escenarios)
 *   npm run tens:paridad -- censo   (solo los que se nombren)
 *
 * Por cada escenario levanta los dos servidores en puertos libres, con una base nueva, y reproduce los pasos
 * contra ambos. Antes de cada paso fija el mismo reloj en los dos (el `reloj` del escenario + 1 s por paso;
 * un paso de control /_ensayo/reloj mueve esa base). Antes de comparar reemplaza por marcadores estables, por
 * orden de aparición, los tokens de sesión y las horas que genera el servidor (servidorEn, vence, recibidoEn,
 * hasta, censoEn, vistoEn y el `en` de las pertenencias). Las claves se recorren en orden alfabético, así el
 * orden de las claves de cada servidor no cambia los marcadores.
 *
 * Escenario: {"nombre", "reloj"?, "pasos": [{"control"?: ruta, "cuerpo": {...}, "guardar"?: {"campo": "S1"}}],
 *             "difiere"?: {"paso": n, "esperadoDjango": {...}} | [...]}
 *  - sin `control` el paso va a POST /exec; `control` "/_ensayo/registros" o "/_ensayo/pertenencias" va por GET.
 *  - `guardar` toma un campo de la respuesta (la de Node y la de Django, cada una la suya) y "$NOMBRE" en un
 *    cuerpo posterior lo sustituye.
 *  - `difiere` (pasos contados desde 1) declara una diferencia deliberada: en ese paso las claves de
 *    `esperadoDjango` deben valer eso en Django (ya normalizado) y el resto debe ser igual entre los dos.
 *  - `detalle` (qué fue una pérdida OTRA, R6) solo existe en Django: en `registros` y `novedades` un `detalle: null`
 *    de Django se compara como clave ausente. Un detalle con valor no se quita y sale como diferencia.
 * Sale con código 1 si hay una diferencia no declarada (o una declarada que no se cumple), e imprime el paso y
 * las dos respuestas. Solo datos de ensayo.
 */
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");

const RAIZ = path.join(__dirname, "..");
const SERVIDOR = path.join(RAIZ, "servidor");
const ESCENARIOS = path.join(SERVIDOR, "paridad", "escenarios");
const PYTHON = path.join(SERVIDOR, ".venv", "bin", "python");
// Claves con hora del servidor: se comparan por patrón de igualdad (marcadores), no por valor. `en` hoy solo
// sale en pertenencias; si otra respuesta la usa para algo que no sea la hora de recepción, sacarla de aquí.
const HORAS = new Set(["servidorEn", "vence", "recibidoEn", "hasta", "censoEn", "vistoEn", "en"]);
const RUTAS_GET = new Set(["/_ensayo/registros", "/_ensayo/pertenencias"]);
const ZONA = "America/Santiago";
const RELOJ_POR_DEFECTO = "2026-12-10T15:00:00.000Z";

const VER = process.argv.includes("--ver"); // un resumen por paso
const procesos = new Set();

function resumen(r) {
  const c = r.cuerpo || {};
  if (c.ok === false) return `${r.estado} ${c.error}`;
  const partes = [String(r.estado)];
  for (const k of ["aceptados", "rechazados", "novedades", "pacientes", "registros"]) {
    if (Array.isArray(c[k])) partes.push(`${k}:${c[k].length}`);
  }
  if (Array.isArray(c.rechazados) && c.rechazados.length) partes.push(JSON.stringify(c.rechazados));
  if (Array.isArray(c.novedades)) partes.push("revisar:" + c.novedades.filter((x) => x.revisar).map((x) => x.id).join(","));
  if (Array.isArray(c.pacientes)) partes.push("sinCama:" + c.pacientes.filter((x) => !x.ocupando).map((x) => x.pid).join(","));
  const p = c.pertenencias;
  if (Array.isArray(p)) partes.push(`pertenencias:${p.length}`);
  else if (p && typeof p === "object") {
    partes.push(`pert+:${(p.aceptados || []).join(",")}`);
    partes.push("pert-:" + (p.rechazados || []).map((x) => `${x.id}=${x.motivo}`).join(","));
    partes.push(`pertFilas:${(p.filas || []).length}`);
  }
  for (const k of ["ocupadas", "apagado", "censoEn", "hasta"]) if (c[k] !== undefined) partes.push(`${k}=${c[k]}`);
  return partes.join(" ");
}

function puertoLibre() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on("error", reject);
    s.listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });
}

function levantar(nombre, comando, args, opciones) {
  const p = spawn(comando, args, { ...opciones, stdio: ["ignore", "pipe", "pipe"] });
  let salida = "";
  p.stdout.on("data", (c) => { salida += c; });
  p.stderr.on("data", (c) => { salida += c; });
  p.nombre = nombre;
  p.salida = () => salida;
  procesos.add(p);
  p.on("exit", () => procesos.delete(p));
  return p;
}

function apagar(p) {
  return new Promise((resolve) => {
    if (p.exitCode !== null || p.signalCode !== null) return resolve();
    const plazo = setTimeout(() => p.kill("SIGKILL"), 5000);
    p.once("exit", () => { clearTimeout(plazo); resolve(); });
    p.kill("SIGTERM");
  });
}

async function apagarTodo() {
  await Promise.all([...procesos].map(apagar));
}

async function esperar(base, p) {
  const limite = Date.now() + 60_000;
  while (Date.now() < limite) {
    if (p.exitCode !== null) throw new Error(`${p.nombre} terminó al arrancar:\n${p.salida()}`);
    try {
      const r = await fetch(base + "/_ensayo/registros");
      if (r.ok) return;
    } catch { /* aún no escucha */ }
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`${p.nombre} no respondió a tiempo:\n${p.salida()}`);
}

async function levantarPar(relojInicial) {
  const [pn, pd] = [await puertoLibre(), await puertoLibre()];
  // Los dos arrancan (y siembran el censo) con la hora del escenario, no con la real: las estadías del censo de
  // Django (R5) dependen de esa hora, y con la real el resultado cambiaría según el día en que se corre.
  const env = { ...process.env, HOST: "127.0.0.1", TZ: ZONA, RELOJ_INICIAL: relojInicial };
  const node = levantar("Node", process.execPath, [path.join(__dirname, "tens-servidor-ensayo.cjs")],
    { cwd: RAIZ, env: { ...env, PUERTO: String(pn) } });
  const django = levantar("Django", PYTHON, ["manage.py", "tens_ensayo"],
    { cwd: SERVIDOR, env: { ...env, PUERTO: String(pd), KAPTUS_ZONA: ZONA, PYTHONUNBUFFERED: "1" } });
  const par = { node: { base: `http://127.0.0.1:${pn}`, p: node }, django: { base: `http://127.0.0.1:${pd}`, p: django } };
  await Promise.all([esperar(par.node.base, node), esperar(par.django.base, django)]);
  return par;
}

async function pedir(base, ruta, cuerpo) {
  const get = RUTAS_GET.has(ruta);
  const r = await fetch(base + ruta, get ? {} : {
    method: "POST", headers: { "Content-Type": "text/plain;charset=utf-8" }, body: JSON.stringify(cuerpo)
  });
  const texto = await r.text();
  let json;
  try { json = texto ? JSON.parse(texto) : null; } catch { json = { _texto: texto }; }
  return { estado: r.status, cuerpo: json };
}

function sustituir(v, guardado) {
  if (typeof v === "string" && v.startsWith("$") && Object.prototype.hasOwnProperty.call(guardado, v.slice(1))) {
    return guardado[v.slice(1)];
  }
  if (Array.isArray(v)) return v.map((x) => sustituir(x, guardado));
  if (v && typeof v === "object") {
    const o = {};
    for (const k of Object.keys(v)) o[k] = sustituir(v[k], guardado);
    return o;
  }
  return v;
}

/** Django sin los `detalle: null` de sus registros: Logica.gs no tiene esa clave. Con valor se deja, para que se vea. */
function sinDetalleNulo(c) {
  if (!c || typeof c !== "object") return c;
  const o = { ...c };
  for (const k of ["registros", "novedades"]) {
    if (!Array.isArray(o[k])) continue;
    o[k] = o[k].map((x) => {
      if (!x || typeof x !== "object" || x.detalle !== null) return x;
      const { detalle, ...resto } = x;
      return resto;
    });
  }
  return o;
}

/** Marcadores por orden de aparición: tokens de sesión y horas generadas por el servidor. */
function normalizador() {
  const horas = new Map();
  const tokens = new Map();
  const marca = (mapa, prefijo, v) => {
    if (!mapa.has(v)) mapa.set(v, `<${prefijo}${mapa.size + 1}>`);
    return mapa.get(v);
  };
  const recorrer = (v, clave) => {
    if (typeof v === "string") {
      if (tokens.has(v)) return tokens.get(v);
      if (clave === "sesion") return marca(tokens, "sesion", v);
      if (HORAS.has(clave)) return marca(horas, "hora", v);
      return v;
    }
    if (Array.isArray(v)) return v.map((x) => recorrer(x, clave));
    if (v && typeof v === "object") {
      const o = {};
      for (const k of Object.keys(v).sort()) o[k] = recorrer(v[k], k);
      return o;
    }
    return v;
  };
  return (v) => recorrer(v, null);
}

const igual = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const mostrar = (v) => JSON.stringify(v, null, 2);

/** Rutas donde difieren dos valores ya normalizados (para leer rápido qué cambió). */
function diferencias(a, b, ruta = "", salida = []) {
  if (igual(a, b)) return salida;
  const objeto = (v) => v && typeof v === "object";
  if (objeto(a) && objeto(b) && Array.isArray(a) === Array.isArray(b)) {
    const claves = new Set([...Object.keys(a), ...Object.keys(b)]);
    for (const k of claves) diferencias(a[k], b[k], ruta + (Array.isArray(a) ? `[${k}]` : `.${k}`), salida);
  } else {
    salida.push(`${ruta || "(raíz)"}: Node ${JSON.stringify(a)} · Django ${JSON.stringify(b)}`);
  }
  return salida;
}

function declaradas(esc) {
  const d = esc.difiere;
  return d === undefined ? [] : Array.isArray(d) ? d : [d];
}

async function correrEscenario(esc) {
  // Dos minutos antes del primer paso: la siembra cae en una hora que no usa ningún paso (como antes con la real) y
  // el censo sembrado sigue dentro de MARGEN_CENSO (5 min) para los primeros pasos.
  const par = await levantarPar(new Date(Date.parse(esc.reloj || RELOJ_POR_DEFECTO) - 120_000).toISOString());
  const norm = { node: normalizador(), django: normalizador() };
  const guardado = { node: {}, django: {} };
  const difiere = new Map(declaradas(esc).map((d) => [d.paso, d]));
  const problemas = [];
  const avisos = [];
  let base = Date.parse(esc.reloj || RELOJ_POR_DEFECTO);
  let desdeBase = 0;
  try {
    for (let i = 0; i < esc.pasos.length; i++) {
      const paso = esc.pasos[i];
      const n = i + 1;
      const ruta = paso.control || "/exec";
      if (ruta === "/_ensayo/reloj" && paso.cuerpo && typeof paso.cuerpo.iso === "string") {
        base = Date.parse(paso.cuerpo.iso);
        desdeBase = 0;
      } else {
        const iso = new Date(base + desdeBase * 1000).toISOString();
        await Promise.all([par.node, par.django].map((s) => pedir(s.base, "/_ensayo/reloj", { iso })));
      }
      desdeBase++;
      const r = {};
      for (const lado of ["node", "django"]) {
        const cuerpo = sustituir(paso.cuerpo || {}, guardado[lado]);
        r[lado] = await pedir(par[lado].base, ruta, cuerpo);
        for (const [campo, nombre] of Object.entries(paso.guardar || {})) {
          if (r[lado].cuerpo && r[lado].cuerpo[campo] !== undefined) guardado[lado][nombre] = r[lado].cuerpo[campo];
        }
        const recibido = lado === "django" ? sinDetalleNulo(r[lado].cuerpo) : r[lado].cuerpo;
        r[lado] = { estado: r[lado].estado, cuerpo: norm[lado](recibido) };
      }
      const d = difiere.get(n);
      if (!d && VER) console.log(`  [${esc.nombre} ${n}] ${resumen(r.django)}`);
      if (!d) {
        if (!igual(r.node, r.django)) problemas.push({ n, ruta, node: r.node, django: r.django });
        continue;
      }
      if (VER) console.log(`  [${esc.nombre} ${n}] ${resumen(r.node)} | ${resumen(r.django)}`);
      difiere.delete(n);
      const esperado = d.esperadoDjango;
      const resto = (c) => {
        const o = { ...c };
        for (const k of Object.keys(esperado)) delete o[k];
        return o;
      };
      const cumple = r.django.estado === r.node.estado &&
        Object.keys(esperado).every((k) => r.django.cuerpo && igual(r.django.cuerpo[k], normOrden(esperado[k]))) &&
        igual(resto(r.node.cuerpo || {}), resto(r.django.cuerpo || {}));
      if (cumple) {
        avisos.push({ n, ruta, motivo: d.motivo || "", node: pick(r.node.cuerpo, esperado), django: pick(r.django.cuerpo, esperado) });
      } else {
        problemas.push({ n, ruta, declarada: true, esperadoDjango: esperado, node: r.node, django: r.django });
      }
    }
    for (const n of difiere.keys()) problemas.push({ n, declarada: true, noExiste: true });
  } finally {
    await apagarTodo();
  }
  return { problemas, avisos };
}

/** Ordena las claves como lo hace el normalizador, para comparar lo esperado con lo recibido. */
function normOrden(v) {
  if (Array.isArray(v)) return v.map(normOrden);
  if (v && typeof v === "object") {
    const o = {};
    for (const k of Object.keys(v).sort()) o[k] = normOrden(v[k]);
    return o;
  }
  return v;
}

function pick(c, esperado) {
  const o = {};
  for (const k of Object.keys(esperado)) o[k] = c ? c[k] : undefined;
  return o;
}

async function main() {
  if (!fs.existsSync(PYTHON)) {
    console.error(`Falta el entorno de Python: cd servidor && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`);
    process.exit(2);
  }
  const pedidos = process.argv.slice(2).filter((a) => !a.startsWith("--"));
  const archivos = fs.readdirSync(ESCENARIOS).filter((f) => f.endsWith(".json")).sort()
    .filter((f) => !pedidos.length || pedidos.includes(path.basename(f, ".json")));
  let fallas = 0;
  let declaradasVistas = 0;
  for (const archivo of archivos) {
    const esc = JSON.parse(fs.readFileSync(path.join(ESCENARIOS, archivo), "utf8"));
    const { problemas, avisos } = await correrEscenario(esc);
    if (problemas.length) {
      fallas++;
      console.log(`✗ ${esc.nombre}: DIFIERE`);
      for (const p of problemas) {
        if (p.noExiste) { console.log(`  paso ${p.n}: diferencia declarada para un paso que no existe`); continue; }
        console.log(`  paso ${p.n} (${p.ruta})${p.declarada ? " — la diferencia declarada no se cumple" : ""}`);
        if (p.declarada) console.log("  esperadoDjango:\n" + mostrar(p.esperadoDjango));
        if (!p.declarada) for (const d of diferencias(p.node, p.django)) console.log("  ≠ " + d);
        console.log("  Node:\n" + mostrar(p.node));
        console.log("  Django:\n" + mostrar(p.django));
      }
    } else {
      console.log(`✓ ${esc.nombre}: IGUAL (${esc.pasos.length} pasos${avisos.length ? `, ${avisos.length} diferencia(s) declarada(s)` : ""})`);
    }
    for (const a of avisos) {
      declaradasVistas++;
      console.log(`  · diferencia declarada, paso ${a.n}${a.motivo ? ": " + a.motivo : ""}`);
      for (const d of diferencias(a.node, a.django)) console.log("    ≠ " + d);
    }
  }
  console.log(`\n${archivos.length - fallas}/${archivos.length} escenarios iguales · ${declaradasVistas} diferencia(s) declarada(s)`);
  process.exitCode = fallas ? 1 : 0;
}

for (const senal of ["SIGINT", "SIGTERM"]) {
  process.on(senal, () => { apagarTodo().finally(() => process.exit(130)); });
}
process.on("exit", () => { for (const p of procesos) { try { p.kill("SIGKILL"); } catch { /* ya terminó */ } } });

main().catch(async (e) => {
  console.error("[tens-paridad]", e.message || e);
  await apagarTodo();
  process.exit(1);
});
