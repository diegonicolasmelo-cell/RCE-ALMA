// Pruebas del gancho del puente de guardias (bloque 4b): corren sin Django ni el repo de Diego.
//   node --test scripts/guardias-django-gancho.prueba.cjs
"use strict";
process.env.PUENTE_SOLO_FUNCIONES = "1";
const test = require("node:test");
const assert = require("node:assert");
const { traducir, opcionesLanzar } = require("./guardias-django-gancho.cjs");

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
