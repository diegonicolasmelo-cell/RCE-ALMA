#!/usr/bin/env node
/**
 * Servidor de ensayo de Kaptus TENS: el mismo Logica.gs del servicio, sobre un almacén en memoria.
 * Solo para desarrollo y pruebas; nada sale de esta máquina y todos los datos son ficticios.
 *
 *   npm run tens:servidor          (puerto 8791, o PUERTO=...; escucha en 127.0.0.1, o HOST=...)
 *   RELOJ_INICIAL=<ISO con zona>   arranca con esa hora (el censo inicial y la siembra se calculan con ella)
 *
 * Llave de la unidad: «ensayo». Personas: tens1@ensayo.cl, tens2@ensayo.cl y tens3@ensayo.cl, PIN 1234, ya activadas.
 * Censo: 6 camas ocupadas, pid-01 … pid-06.
 *
 * Rutas de control (solo ensayo):
 *   POST /_ensayo/censo         {filas:[{pid,cama,ingreso,sexo,edad}]}  reemplaza el censo de origen
 *   POST /_ensayo/reloj         {iso:"..."} fija la hora del servidor (sigue corriendo desde ahí); {iso:null} vuelve a la real
 *   POST /_ensayo/apagar-censo  {apagado?:boolean} simula el RCE caído (por defecto true)
 *   GET  /_ensayo/registros     la hoja REGISTROS
 *   GET  /_ensayo/pertenencias  la hoja PERTENENCIAS (con el correo del autor, que no va a los teléfonos)
 */

const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const crypto = require("node:crypto");

// Logica.gs se carga igual que en las pruebas (src/tens/servicio/cargar.ts): fs + node:vm.
const contexto = vm.createContext({});
vm.runInContext(
  fs.readFileSync(path.join(__dirname, "..", "backend", "tens-apps-script", "Logica.gs"), "utf8"),
  contexto,
  { filename: "Logica.gs" }
);
const L = contexto;
const clonar = (v) => (v === undefined ? v : JSON.parse(JSON.stringify(v)));

const util = {
  sha256: (t) => crypto.createHash("sha256").update(String(t), "utf8").digest("hex"),
  uuid: () => crypto.randomUUID()
};

function almacenMemoria(props) {
  const hojas = {};
  return {
    hojas,
    leer: (h) => clonar(hojas[h] || []),
    agregar: (h, filas) => { hojas[h] = (hojas[h] || []).concat(clonar(filas)); },
    reemplazar: (h, filas) => { hojas[h] = clonar(filas); },
    prop: (k) => (Object.prototype.hasOwnProperty.call(props, k) ? props[k] : null),
    ponerProp: (k, v) => { props[k] = String(v); }
  };
}

// Reloj: desfase respecto del real, para que la hora fijada siga corriendo.
let desfaseMs = 0;
if (process.env.RELOJ_INICIAL) {
  const t = Date.parse(process.env.RELOJ_INICIAL);
  if (Number.isNaN(t)) throw new Error("RELOJ_INICIAL no es una fecha");
  desfaseMs = t - Date.now();
}
const ahora = () => new Date(Date.now() + desfaseMs);
let censoApagado = false;

const almacen = almacenMemoria({ LLAVE_HASH: util.sha256("ensayo"), PIMIENTA: "pimienta-de-ensayo" });

function censoInicial() {
  const t = ahora();
  const dia = (n, h) => new Date(t.getFullYear(), t.getMonth(), t.getDate() - n, h, 0).toISOString();
  return [
    { pid: "pid-01", cama: 1, ingreso: dia(3, 10), sexo: "F", edad: 67 },
    { pid: "pid-02", cama: 2, ingreso: dia(2, 15), sexo: "M", edad: 54 },
    { pid: "pid-03", cama: 3, ingreso: dia(5, 9), sexo: "M", edad: 71 },
    { pid: "pid-04", cama: 4, ingreso: dia(1, 22), sexo: "F", edad: 38 },
    { pid: "pid-05", cama: 5, ingreso: dia(7, 11), sexo: "F", edad: 82 },
    { pid: "pid-06", cama: 6, ingreso: dia(0, 3), sexo: "M", edad: 45 }
  ];
}

function refrescarCenso() {
  if (censoApagado) return { ok: false, error: "CENSO_APAGADO" };
  return clonar(L.tensRefrescarCenso(almacen, ahora(), almacen.leer("CENSO_ENSAYO")));
}

function preparar() {
  almacen.reemplazar("DOTACION", [
    { correo: "tens1@ensayo.cl", nombre: "TENS Uno (ensayo)", turno: "T1", rol: "TENS", estado: "ACTIVA" },
    { correo: "tens2@ensayo.cl", nombre: "TENS Dos (ensayo)", turno: "T2", rol: "TENS", estado: "ACTIVA" },
    { correo: "tens3@ensayo.cl", nombre: "TENS Tres (ensayo)", turno: "T3", rol: "TENS", estado: "ACTIVA" }
  ]);
  almacen.reemplazar("CENSO_ENSAYO", censoInicial());
  refrescarCenso();
  for (const correo of ["tens1@ensayo.cl", "tens2@ensayo.cl", "tens3@ensayo.cl"]) {
    const codigo = L.tensCodigoActivacion(almacen, correo, util, ahora());
    const r = L.tensProcesar({ llave: "ensayo", accion: "activar", correo, codigo, pin: "1234" }, almacen, ahora(), util);
    if (!r.ok) throw new Error("No se pudo activar " + correo + ": " + r.error);
  }
}

function leerCuerpo(req) {
  return new Promise((resolve, reject) => {
    let texto = "";
    req.setEncoding("utf8");
    req.on("data", (c) => {
      texto += c;
      if (texto.length > 5e6) req.destroy();
    });
    req.on("end", () => resolve(texto));
    req.on("error", reject);
  });
}

function enviar(res, estado, obj) {
  res.writeHead(estado, {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type"
  });
  res.end(obj === undefined ? "" : JSON.stringify(obj));
}

function json(texto) {
  try {
    return texto ? JSON.parse(texto) : {};
  } catch {
    return undefined;
  }
}

const servidor = http.createServer(async (req, res) => {
  try {
    const ruta = new URL(req.url, "http://x").pathname;
    if (req.method === "OPTIONS") return enviar(res, 204);

    if (req.method === "GET" && ruta === "/_ensayo/registros") {
      return enviar(res, 200, { ok: true, registros: almacen.leer("REGISTROS") });
    }
    if (req.method === "GET" && ruta === "/_ensayo/pertenencias") {
      return enviar(res, 200, { ok: true, pertenencias: almacen.leer("PERTENENCIAS") });
    }
    if (req.method !== "POST") return enviar(res, 404, { ok: false, error: "RUTA" });

    const cuerpo = json(await leerCuerpo(req));
    if (cuerpo === undefined || cuerpo === null || typeof cuerpo !== "object") return enviar(res, 200, { ok: false, error: "FORMATO" });

    switch (ruta) {
      case "/_ensayo/censo":
        if (!Array.isArray(cuerpo.filas)) return enviar(res, 400, { ok: false, error: "FORMATO" });
        almacen.reemplazar("CENSO_ENSAYO", cuerpo.filas);
        return enviar(res, 200, refrescarCenso());
      case "/_ensayo/reloj":
        if (cuerpo.iso === null || cuerpo.iso === undefined) desfaseMs = 0;
        else if (Number.isFinite(Date.parse(cuerpo.iso))) desfaseMs = Date.parse(cuerpo.iso) - Date.now();
        else return enviar(res, 400, { ok: false, error: "FORMATO" });
        return enviar(res, 200, { ok: true, servidorEn: ahora().toISOString() });
      case "/_ensayo/apagar-censo":
        censoApagado = cuerpo.apagado !== false;
        if (!censoApagado) refrescarCenso();
        return enviar(res, 200, { ok: true, apagado: censoApagado });
      case "/":
      case "/exec":
        // Mismo contrato que doPost de Codigo.gs.
        return enviar(res, 200, clonar(L.tensProcesar(cuerpo, almacen, ahora(), util)));
      default:
        return enviar(res, 404, { ok: false, error: "RUTA" });
    }
  } catch (err) {
    console.error("[tens-ensayo]", err);
    return enviar(res, 200, { ok: false, error: "INTERNO" });
  }
});

preparar();
// Como el disparador de un minuto de Apps Script.
setInterval(refrescarCenso, 60_000).unref();

const PUERTO = Number(process.env.PUERTO) || 8791;
const HOST = process.env.HOST || "127.0.0.1";
servidor.listen(PUERTO, HOST, () => {
  console.log(`[tens-ensayo] http://${HOST === "0.0.0.0" ? "localhost" : HOST}:${PUERTO}  llave «ensayo» · tens1@ensayo.cl / tens2@ensayo.cl / tens3@ensayo.cl, PIN 1234 · 6 camas`);
});
