// Pruebas del gancho del puente de guardias (bloque 4b): corren sin Django ni el repo de Diego.
//   node --test scripts/guardias-django-gancho.prueba.cjs
"use strict";
process.env.PUENTE_SOLO_FUNCIONES = "1";
const test = require("node:test");
const assert = require("node:assert");
const { traducir, opcionesLanzar, espiaEnPagina } = require("./guardias-django-gancho.cjs");

const BASE = "http://127.0.0.1:8123", IDX = "/repo/diego/v2/index.html";

test("el index de Diego por file:// va a /rce/ de Django", () => {
  assert.strictEqual(traducir("file://" + IDX, BASE, IDX), BASE + "/rce/");
  assert.strictEqual(traducir("file:///repo/diego/build/checks/../../v2/index.html", BASE, IDX), BASE + "/rce/");
  assert.strictEqual(traducir("file://" + IDX + "?modo=x#y", BASE, IDX), BASE + "/rce/?modo=x#y");
});

test("otras rutas, otros esquemas y sin base quedan igual", () => {
  assert.strictEqual(traducir("file:///repo/diego/v2/otro.html", BASE, IDX), "file:///repo/diego/v2/otro.html");
  assert.strictEqual(traducir("https://ejemplo.test/", BASE, IDX), "https://ejemplo.test/");
  assert.strictEqual(traducir("file://" + IDX, "", IDX), "file://" + IDX);
  assert.strictEqual(traducir("file://" + IDX, BASE, ""), "file://" + IDX);
});

test("la ruta de Chromium del contenedor de Diego se descarta si no existe", () => {
  assert.deepStrictEqual(opcionesLanzar({ executablePath: "/no/existe/chromium", headless: true }), { headless: true });
  assert.deepStrictEqual(opcionesLanzar({ executablePath: process.execPath }), { executablePath: process.execPath });
  assert.deepStrictEqual(opcionesLanzar(undefined), {});
});

test("espía en paralelo: el POST a /rce/api llega a Django Y al google.script.run de la guardia", async () => {
  const anotado = [], reales = [];
  const viejo = globalThis.window;
  globalThis.window = {
    fetch: (url, o) => { reales.push([url, o && o.method]); return Promise.resolve("respuesta-de-django"); },
    google: { script: { run: { withSuccessHandler: () => ({ withFailureHandler: () => ({ api: (a, d, t) => anotado.push({ a, d, t }) }) }) } } },
  };
  try {
    espiaEnPagina();
    const r = await window.fetch("/rce/api", { method: "POST", body: JSON.stringify({ accion: "GUARDAR_EVOLUCION", datos: { PAC_APACHE2: "25" }, token: "" }) });
    assert.strictEqual(r, "respuesta-de-django");
    assert.deepStrictEqual(anotado, [{ a: "GUARDAR_EVOLUCION", d: { PAC_APACHE2: "25" }, t: "" }]);
    await window.fetch("/rce/ingreso", { method: "POST", body: "{}" });
    await window.fetch("/rce/api", { method: "GET" });
    assert.strictEqual(anotado.length, 1, "solo los POST a /rce/api");
    assert.strictEqual(reales.length, 3, "todas las peticiones siguen yendo a la red");
    window.google = { script: { run: { withSuccessHandler: () => { throw new Error("simulado roto"); } } } };
    assert.strictEqual(await window.fetch("/rce/api", { method: "POST", body: "{}" }), "respuesta-de-django", "un simulado roto no corta la petición real");
    delete window.google;
    assert.strictEqual(await window.fetch("/rce/api", { method: "POST", body: "{}" }), "respuesta-de-django", "sin simulado, igual");
  } finally { globalThis.window = viejo; }
});

test("espía (traza): nombres de campos y forma de la respuesta, nunca valores", () => {
  const { camposDe, forma } = require("./guardias-django-gancho.cjs");
  assert.strictEqual(camposDe({ PAC_APACHE2: "25", ID_CAMA: "3" }), "ID_CAMA,PAC_APACHE2");
  assert.strictEqual(camposDe(["a", "b"]), "lista(2)");
  assert.strictEqual(camposDe(undefined), "");
  const f = forma({ actual: null, previa: { NOMBRE: "Ñandú Inventado", RUT: "11.111.111-1" }, kaptus: [1, 2], ok: true });
  assert.strictEqual(f, "{actual:nulo,previa:{2 claves},kaptus:lista(2),ok:true}");
  assert.ok(!/Ñandú|11\.111/.test(f), "ningún valor se escapa");
  assert.strictEqual(forma("texto clínico"), "valor");
});
