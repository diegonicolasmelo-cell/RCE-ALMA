#!/usr/bin/env node
/**
 * Ensayo del corte y de la vuelta atrás (diseño de la mudanza, 7.1; bloque 6 de la etapa 4) sobre una copia
 * INVENTADA, en este equipo. Nada toca el hosting, la planilla real ni Apps Script en la nube.
 *
 *   node scripts/ensayo-corte.cjs            recorre los pasos y comprueba cada uno; código 1 si alguno FALLA
 *
 * La «planilla» es el Apps Script de Diego ejecutado aquí en Node (el mismo de scripts/meta7-guion.cjs) con el turno
 * inventado de servidor/paridad/meta7/escenarios/turno.json; Django es `manage.py ensayo_corte` (bases SQLite
 * temporales, se niega sin DEBUG). Cada paso termina en uno de estos estados:
 *
 *   OK            se hizo y se comprobó aquí
 *   SUSTITUTO     se comprobó con un reemplazo local (dice cuál) porque la pieza real no existe todavía
 *   PENDIENTE     depende de otro bloque de este repo que aún no llega a develop (dice cuál)
 *   FALTA         lo exige Diego, el hosting, datos reales o una pieza por construir: NO se simula como hecho
 *   FALLA         se intentó y no dio lo esperado
 */
"use strict";

process.env.TZ = "America/Santiago";

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const crypto = require("node:crypto");
const { spawnSync } = require("node:child_process");

const RAIZ = path.join(__dirname, "..");
const DIR = path.join(RAIZ, "servidor", "paridad", "meta7");
const PYTHON = process.env.PYTHON || path.join(RAIZ, "servidor", ".venv", "bin", "python");
const ESQUEMAS = ["esquema_rce.json", "esquema_extra.json"].map((f) => path.join(RAIZ, "servidor", "rce", "esquema", f));
const SERVIDOR_JSON = path.join(RAIZ, "public", "servidor.json");

const G = require("./meta7-guion.cjs");
const O = require("./movil-oraculo.cjs");

const PASOS = [];
function anotar(paso, titulo, estado, evidencia) {
  PASOS.push({ paso, titulo, estado, evidencia: [].concat(evidencia || []) });
  process.stdout.write(`${paso.padEnd(4)} ${estado.padEnd(10)} ${titulo}\n` +
    [].concat(evidencia || []).map((e) => "               " + e + "\n").join(""));
}
function sha256(texto) { return crypto.createHash("sha256").update(texto).digest("hex"); }

// ─────────────────────────────────────────────────────────────────────────────
// La planilla del Apps Script de ensayo: respaldo y exportación
// ─────────────────────────────────────────────────────────────────────────────
function libroComoMatrices() {
  const L = O.libro();
  const out = {};
  L.getSheets().forEach((h) => { out[h.getName()] = JSON.parse(JSON.stringify(h.filas)); });
  return out;
}
function estadoPlanilla(ctx) {
  const P = global.PropertiesService.getScriptProperties();
  const props = {};
  P.getKeys().sort().forEach((k) => { props[k] = P.getProperty(k); });
  return { DB: JSON.parse(JSON.stringify(ctx.S.DB)), CONFIG: Object.assign({}, ctx.S.CONFIG), libro: libroComoMatrices(), propiedades: props };
}

function celda(v) {
  const x = O.valorCelda(v);
  return typeof x === "number" || typeof x === "boolean" || typeof x === "string" ? x : String(x);
}
function recortar(fila) { while (fila.length && (fila[fila.length - 1] === "" || fila[fila.length - 1] === null)) fila.pop(); return fila; }

/** La copia de la planilla en el formato del traslado (`rce-exportacion/1`, servidor/LEEME.md): todas las hojas del
 *  esquema con sus filas de encabezado, celdas como las da la API de Sheets (texto, número o booleano). */
function exportar(ctx, carpeta) {
  const S = ctx.S;
  S.DB.CONFIG = Object.keys(S.CONFIG).map((k) => ({ CLAVE: k, VALOR: S.CONFIG[k] }));
  fs.mkdirSync(carpeta, { recursive: true });
  const manifiesto = { formato: "rce-exportacion/1", generado_en: new Date().toISOString(),
    origen: "Apps Script de ensayo (RCE-KINE " + O.commitKine().slice(0, 10) + ") con el turno INVENTADO de la meta 7", hojas: {} };
  const avisos = [];
  const escribirHoja = (nombre, valores) => {
    fs.writeFileSync(path.join(carpeta, nombre + ".json"), JSON.stringify({ hoja: nombre, valores }));
    manifiesto.hojas[nombre] = { archivo: nombre + ".json", filas: valores.length };
  };
  const exportadas = new Set();
  for (const archivo of ESQUEMAS) {
    const hojas = JSON.parse(fs.readFileSync(archivo, "utf8")).hojas;
    for (const nombre of Object.keys(hojas)) {
      const def = hojas[nombre];
      const cols = def.columnas.map((c) => c[0]);
      const h = O.libro().getSheetByName(nombre);
      let valores;
      if (h) {   // hojas MOVIL_* del Apps Script del celular: la matriz tal cual, con su encabezado
        valores = h.filas.slice(0, h.getLastRow()).map((f) => recortar(f.map(celda)));
      } else {
        valores = def.filas_encabezado === 1 ? [cols] : [[nombre], cols];
        while (valores.length < def.filas_encabezado) valores.push([]);
        (S.DB[nombre] || []).forEach((f) => valores.push(recortar(cols.map((c) => celda(f[c])))));
      }
      escribirHoja(nombre, valores);
      exportadas.add(nombre);
    }
  }
  const cola = O.libro().getSheetByName("MOVIL_PENDIENTES_RCE");
  if (cola) { escribirHoja("MOVIL_PENDIENTES_RCE", cola.filas.slice(0, cola.getLastRow()).map((f) => recortar(f.map(celda)))); }
  Object.keys(S.DB).forEach((h) => { if (!exportadas.has(h) && (S.DB[h] || []).length) avisos.push(h); });
  const P = global.PropertiesService.getScriptProperties();
  const propiedades = {};
  P.getKeys().sort().forEach((k) => { propiedades[k] = String(P.getProperty(k)); });
  fs.writeFileSync(path.join(carpeta, "PROPIEDADES.json"), JSON.stringify({ propiedades }));
  fs.writeFileSync(path.join(carpeta, "manifiesto.json"), JSON.stringify(manifiesto, null, 2));
  return { hojas: Object.keys(manifiesto.hojas).length, avisos };
}

// ─────────────────────────────────────────────────────────────────────────────
// servidor.json con el validador real de la app (src/datos/servidorJson.ts, armado con el esbuild de vite)
// ─────────────────────────────────────────────────────────────────────────────
function validadorDeLaApp() {
  let esbuild;
  try { esbuild = require(path.join(RAIZ, "node_modules", "esbuild")); } catch (e) { return null; }
  const r = esbuild.buildSync({ entryPoints: [path.join(RAIZ, "src", "datos", "servidorJson.ts")], bundle: true,
    format: "cjs", platform: "node", write: false, logLevel: "silent" });
  const m = { exports: {} };
  new Function("module", "exports", "require", r.outputFiles[0].text)(m, m.exports, require);
  return m.exports;
}

// ─────────────────────────────────────────────────────────────────────────────
// El ensayo
// ─────────────────────────────────────────────────────────────────────────────
function respuestaDice(r, codigo) { return !!r && r.ok === false && (r.error === codigo || r.codigo === codigo); }

function main() {
  if (!fs.existsSync(O.SIM_PATH)) { process.stdout.write("No encuentro el simulador de Diego (RCE_KINE_DIR).\n"); process.exit(2); }
  const corte = JSON.parse(fs.readFileSync(path.join(DIR, "escenarios", "corte.json"), "utf8"));
  const esc = G.leerEscenario();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "ensayo-corte-"));
  const consola = { log: console.log, warn: console.warn, error: console.error, info: console.info };
  const callar = () => { console.log = console.warn = console.error = console.info = () => {}; };
  const hablar = () => Object.assign(console, consola);
  process.stdout.write("ENSAYO DEL CORTE Y DE LA VUELTA ATRÁS (diseño 7.1) — copia INVENTADA, en este equipo\n\n");
  try {
    // 0. La copia inventada del RCE: el turno de la meta 7 hasta la historia de la 4.
    callar();
    const ctx = G.prepararAppsScript(esc);
    const malos = [];
    for (let i = 0; i < corte.pasosDelTurno; i++) {
      const r = G.pasoAppsScript(esc.pasos[i], ctx);
      if (!r || r.ok === false || r._excepcion) malos.push(i);
    }
    hablar();
    anotar("0", "Copia inventada del RCE: el turno de la meta 7, pasos 0 a " + (corte.pasosDelTurno - 1) + ", en el Apps Script de Diego",
      malos.length ? "FALLA" : "OK", malos.length ? "pasos que no respondieron ok: " + malos.join(", ") :
        `KAPTUS_CONTROLES=${ctx.S.DB.KAPTUS_CONTROLES.length} KAPTUS_EVENTOS=${ctx.S.DB.KAPTUS_EVENTOS.length} camas ocupadas=` +
        ctx.S.DB.CAMAS_ESTADO.filter((c) => global.esVerdadero(c.OCUPADA)).length);

    // 1. Día anterior: respaldo de la planilla (y de la base).
    const respaldo = JSON.stringify(estadoPlanilla(ctx));
    const archivoRespaldo = path.join(tmp, "respaldo-planilla.json");
    fs.writeFileSync(archivoRespaldo, respaldo);
    const huella = sha256(respaldo);
    const releido = fs.readFileSync(archivoRespaldo, "utf8");
    anotar("1", "Respaldo de la copia de la planilla", sha256(releido) === huella ? "OK" : "FALLA",
      `respaldo de ${respaldo.length} bytes, sha256 ${huella.slice(0, 16)}…, releído igual`);
    anotar("1b", "Respaldo real: copia de Google de la planilla y respaldo de la base del hosting", "FALTA",
      "lo hacen Diego (copia de la planilla) y el guion de respaldo del hosting (servidor/despliegue): no se simula aquí");

    // 2. Hora H: solo lectura del RCE. Desde Diego 7.31 existe el interruptor (svc_solo_lectura.gs, Propiedades del
    // script): se enciende como el día del corte (soloLecturaEncender, desde el editor) y se apaga en V4. En 499358a no
    // existe y se sustituye por el candado tomado (el código real de Diego responde OCUPADO_REINTENTAR).
    O.fijarReloj(corte.soloLecturaRce.reloj);
    const interruptor = typeof global.rceSoloLectura === "function" && typeof global.soloLecturaEncender === "function";
    callar();
    if (interruptor) global.soloLecturaEncender();
    const antes = JSON.stringify(estadoPlanilla(ctx));
    const fallas = Array.from({ length: 200 }, (_, i) => i + 1);
    const rTel = G.pasoAppsScript(interruptor ? { post: corte.soloLecturaRce.telefono }
      : { post: corte.soloLecturaRce.telefono, candadoFalla: fallas }, ctx);
    const rPan = interruptor ? G.pasoAppsScript(corte.soloLecturaRce.pantalla, ctx) : null;
    const despues = JSON.stringify(estadoPlanilla(ctx));
    const rLect = G.pasoAppsScript(corte.soloLecturaRce.lectura, ctx);
    hablar();
    const cola = respuestaDice(rTel, "OCUPADO_REINTENTAR") ? O.sustituir(corte.soloLecturaRce.telefono.paraRce, ctx) : [];
    const sinEscribir = antes === despues;
    const base = respuestaDice(rTel, "OCUPADO_REINTENTAR") && sinEscribir && rLect.ok;
    const comunes = [`planilla sin cambios: ${sinEscribir ? "sí" : "NO"} · GET_TODAS_CAMAS ok: ${rLect.ok === true} · cola del teléfono: ${cola.length} registro(s)`,
      "la app deja el registro en su cola y reintenta (bloque 5, src/datos/sync.ts; probado con la e2e contra Django)"];
    if (interruptor) {
      anotar("2", "Solo lectura del RCE: el teléfono recibe OCUPADO_REINTENTAR, nada se escribe, la pantalla sigue leyendo",
        base && respuestaDice(rPan, "SOLO_LECTURA") ? "OK" : "FALLA",
        [`interruptor de Diego (svc_solo_lectura.gs, RCE-KINE ${O.commitKine().slice(0, 7)}) encendido → teléfono ${JSON.stringify(rTel).slice(0, 80)}; ` +
          `pantalla ${corte.soloLecturaRce.pantalla.api} → ${JSON.stringify(rPan && { ok: rPan.ok, codigo: rPan.codigo })}`].concat(comunes));
    } else {
      anotar("2", "Solo lectura del RCE: el teléfono recibe OCUPADO_REINTENTAR, nada se escribe, la pantalla sigue leyendo",
        base ? "SUSTITUTO" : "FALLA",
        [`sustituto local: el candado de Apps Script tomado (código real de Diego) → teléfono ${JSON.stringify(rTel).slice(0, 80)}`].concat(comunes));
      anotar("2b", "Interruptor de solo lectura del Apps Script (pantalla, svc_movil.gs y svc_kaptus.gs)", "FALTA",
        `Diego: no existe en RCE-KINE ${O.commitKine().slice(0, 7)} (llega en 7.31, svc_solo_lectura.gs). Debe responder OCUPADO_REINTENTAR a los teléfonos`);
    }

    // 3. Traslado final y comprobaciones (Django).
    const exp = exportar(ctx, path.join(tmp, "exportacion"));
    const censo = O.enmascarar(rLect);
    const entrada = { llaves: esc.llaves, correoRce: corte.sesionRce, censoAppsScript: censo, cola,
      trasCorte: corte.trasCorte, soloLecturaDjango: corte.soloLecturaDjango };
    fs.writeFileSync(path.join(tmp, "corte.json"), JSON.stringify(entrada));
    if (exp.avisos.length) anotar("3a", "Hojas del simulador que no son del esquema (no se exportan)", "OK", exp.avisos.join(", "));
    const py = spawnSync(PYTHON, ["manage.py", "ensayo_corte", tmp], { cwd: path.join(RAIZ, "servidor"), encoding: "utf8",
      env: Object.assign({}, process.env, { DEBUG: "true", TZ: "America/Santiago" }) });
    let django = null;
    try { django = JSON.parse(fs.readFileSync(path.join(tmp, "resultado.json"), "utf8")); } catch (e) { django = null; }
    if (!django) {
      anotar("3", "Traslado final a Django", "FALLA", ("manage.py ensayo_corte no dejó resultado: " + (py.stderr || py.stdout || "")).slice(-600));
      return terminar(tmp);
    }
    // Los de la vuelta atrás (V…) se muestran en su lugar, después de servidor.json.
    django.pasos.filter((p) => p.paso[0] !== "V").forEach((p) => anotar(p.paso, p.titulo, p.estado, p.evidencia));

    // 4. servidor.json con Django (el PR del corte) y su vuelta.
    const V = validadorDeLaApp();
    // El corte ya se hizo y el archivo dice «django»: aquí se vuelve al de antes para ensayar el cambio completo.
    const publicado = JSON.stringify(Object.assign(JSON.parse(fs.readFileSync(SERVIDOR_JSON, "utf8")), { usar: "enlace" }));
    const delCorte = JSON.stringify(Object.assign(JSON.parse(publicado), { usar: "django" }));
    if (!V) {
      anotar("4", "servidor.json → django (el PR del corte), revisado con el validador de la app", "FALLA", "falta node_modules/esbuild: corre npm ci");
    } else {
      const a = V.validarServidorJson(publicado), b = V.validarServidorJson(delCorte);
      const okA = a.ok && a.eleccion.tipo === "enlace";
      // Host propio de Kaptus desde el 11-dic-2026 (PR #83/#85); la misma dirección que fija la app (DIRECCION_DJANGO).
      const DJANGO_URL = "https://kaptus.kaironda.com/movil/exec";
      const okB = b.ok && b.eleccion.tipo === "direccion" && b.eleccion.url === DJANGO_URL && V.DIRECCION_DJANGO === DJANGO_URL;
      anotar("4", "servidor.json → django (el PR del corte), revisado con el validador real de la app", okA && okB ? "OK" : "FALLA",
        [`antes del corte: ${JSON.stringify(a.ok ? a.eleccion : a)}`, `el del corte: ${JSON.stringify(b.ok ? b.eleccion : b)}`,
          "el PR que lo cambia y su publicación en GitHub Pages son del día del corte: no se hacen aquí"]);
    }
    anotar("4b", "Versión del Apps Script que redirige los PC a Django", "FALTA",
      "Diego: publicar en la implementación de hoy una versión cuya página redirija a Django (6.10). Ver también el bloque 4a (pantalla servida por Django)");
    anotar("4c", "Llave de la app en Django", "FALTA",
      "Manuel y Diego: el ensayo usa en Django la huella de la llave de hoy (sin ella los teléfonos no entran tras el corte por servidor.json). 6.6 pide una llave nueva: decidir (LEEME, hallazgos del bloque 5)");
    anotar("5b", "Un kinesiólogo guarda una evolución real y un teléfono real sincroniza; se ve en la sábana y en la planilla", "FALTA",
      "datos reales y teléfono real, el día del corte (meta 7 con la app de hoy); la planilla además exige el espejo (V2)");
    anotar("6", "Avisar al equipo", "FALTA", "Manuel y Diego, el día del corte");

    // Vuelta atrás.
    process.stdout.write("\nVUELTA ATRÁS\n");
    django.pasos.filter((p) => p.paso[0] === "V").forEach((p) => anotar(p.paso, p.titulo, p.estado, p.evidencia));
    O.fijarReloj(corte.vueltaAtras.reloj);
    const revertido = publicado;
    if (V) {
      const r = V.validarServidorJson(revertido);
      anotar("V3", "Reponer servidor.json (revertir el PR del corte)", r.ok && r.eleccion.tipo === "enlace" ? "OK" : "FALLA",
        `revertido: ${JSON.stringify(r.ok ? r.eleccion : r)}; los teléfonos vuelven al enlace (Apps Script) en ≤10 minutos o al abrir la app`);
    }
    // Apagar el solo lectura del RCE: el teléfono vacía su cola en el Apps Script.
    callar();
    if (interruptor) global.soloLecturaApagar();   // desde el editor, como el día del corte (svc_solo_lectura.gs)
    const colaVuelta = django.colaTelefono || [];
    const rVuelta = colaVuelta.length ? G.pasoAppsScript({ post: { accion: "sincronizar", token: "@app", paraRce: colaVuelta } }, ctx) : null;
    hablar();
    const idsPlanilla = new Set((ctx.S.DB.KAPTUS_CONTROLES || []).map((f) => String(f.ID_CONTROL)).concat(
      (ctx.S.DB.KAPTUS_EVENTOS || []).map((f) => String(f.ID_EVENTO))));
    const llegaron = colaVuelta.filter((x) => idsPlanilla.has(String(x.id))).length;
    anotar("V4", "Apagar el solo lectura del RCE: lo que el teléfono guardó en su cola llega al Apps Script",
      !colaVuelta.length ? (django.soloLecturaDjango === "PENDIENTE" ? "PENDIENTE" : "OK") :
        (rVuelta && rVuelta.ok && llegaron === colaVuelta.length ? "OK" : "FALLA"),
      colaVuelta.length ? `${llegaron}/${colaVuelta.length} registro(s) de la cola llegaron (${colaVuelta.map((x) => x.id).join(", ")}); respuesta ${JSON.stringify(rVuelta && rVuelta.rce || rVuelta).slice(0, 100)}`
        : "sin cola: Django no estuvo en solo lectura (bloque 4a pendiente), así que lo último quedó en Django");
    // Lo que Django guardó después del corte y no está en la planilla: es lo que el espejo debe devolver.
    const tras = django.escritoTrasCorte || {};
    const perdidos = (tras.ids || []).filter((id) => !idsPlanilla.has(String(id)));
    const filas = Object.keys(tras.filas || {}).filter((h) => tras.filas[h] > 0).map((h) => `${h}+${tras.filas[h]}`);
    anotar("V2", "Cola del espejo vacía antes de volver (lo escrito en Django vuelve a la planilla)", "FALTA",
      ["el espejo hacia la planilla (6.8) está construido pero apagado y sin probar contra Google (falta la credencial de edición y su ensayo): este ensayo no lo corre, y sin él la vuelta atrás PIERDE lo escrito en Django después del corte",
        `en este ensayo: filas nuevas en Django ${filas.join(" ") || "ninguna"}; registros de Kaptus que no están en la planilla: ${perdidos.join(", ") || "ninguno"}`,
        "esto BLOQUEA el corte real: «una evolución perdida» es criterio para volver sin discutir (7.1)"]);
    const props = django.propiedadesTrasCorte || [];
    anotar("V5", "Lo que vive en Propiedades del script no vuelve solo (turnos asignados, claves de coordinación, llaves)", "FALTA",
      [`en este ensayo Django dejó: ${props.join(", ") || "nada"}`,
        "va en el guion de vuelta atrás: coordinación reasigna los turnos del día; las claves cambiadas después del corte vuelven a ser las de antes (7.1)"]);
    // La planilla no perdió nada de lo que tenía antes del corte.
    const r0 = JSON.parse(respaldo);
    const conservado = ["KAPTUS_CONTROLES", "KAPTUS_EVENTOS", "ARCHIVO_PACIENTES", "TIMELINE"].every((h) =>
      (r0.DB[h] || []).every((f) => JSON.stringify(ctx.S.DB[h]).includes(JSON.stringify(f))));
    anotar("V6", "La planilla conserva todo lo que tenía antes del corte", conservado ? "OK" : "FALLA",
      "cada fila de KAPTUS_CONTROLES, KAPTUS_EVENTOS, ARCHIVO_PACIENTES y TIMELINE del respaldo sigue igual");
    return terminar(tmp);
  } finally {
    hablar();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

function terminar(tmp) {
  const cuenta = {};
  PASOS.forEach((p) => { cuenta[p.estado] = (cuenta[p.estado] || 0) + 1; });
  process.stdout.write("\nRESUMEN: " + Object.keys(cuenta).sort().map((k) => `${k} ${cuenta[k]}`).join(" · ") + "\n");
  process.stdout.write("Copias del ensayo (respaldo, exportación, bases) borradas al terminar: " + tmp + "\n");
  if (PASOS.some((p) => p.estado === "FALLA")) process.exitCode = 1;
}

main();
