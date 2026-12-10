/* Prueba unitaria del filtro de la pantalla (rce/pantalla/filtro.js; revisión de seguridad del PR #64, GRAVE 1).
 *   node --test servidor/rce/pantalla/pruebas/filtro_prueba.cjs
 * (la corre también pytest: rce/pantalla/pruebas/test_pantalla.py::test_filtro_en_node). Sin dependencias.
 *
 * Recorre un catálogo de cargas en los cuatro contextos donde la pantalla de Diego mete datos sin escapar: texto,
 * atributo entre comillas dobles, cadena JS dentro de un manejador (el HTML decodifica las entidades antes de correr
 * el JS) y URL. La cadena JS se EJECUTA en un contexto aislado (node:vm) para ver si la carga corre. También comprueba
 * que con el filtro anterior (solo «<» de etiqueta) las cargas con comillas, entidades o barra invertida SÍ corren, y
 * que la ida y vuelta (neutralizar → restaurar) devuelve el dato exacto. Todo inventado. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const path = require('node:path');

const fs = require('node:fs');

// filtro.js es un script de navegador (el package.json de la raíz declara "type": "module"): se carga tal cual en
// un contexto aislado con `module`, como lo cargaría un <script>.
const F = (() => {
  const caja = { module: { exports: {} } };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'filtro.js'), 'utf8'), caja);
  return caja.module.exports;
})();

// El filtro del commit 709a3ee (antes de este arreglo): solo «<» que abre etiqueta.
const ANTERIOR = (s) => s.replace(/<(?!\/?b>)(?=[A-Za-z\/!?])/g, '‹');

const CARGAS = [
  '" onmouseover="window.__xss=1" style="position:fixed;inset:0" x="',
  "');window.__xss=1;//",
  "x\\');window.__xss=1;//",
  '&#39;);window.__xss=1;//',
  '&#x27;);window.__xss=1;//',
  '&#39);window.__xss=1;//',
  '&#0000039;);window.__xss=1;//',
  '&apos;);window.__xss=1;//',
  '&quot; onmouseover=&quot;window.__xss=1',
  '`);window.__xss=1;//',
  '${window.__xss=1}',
  'javascript:window.__xss=1',
  ' JaVa\tScRiPt:window.__xss=1',
  'java&#115;cript:window.__xss=1',
  'javascript&colon;window.__xss=1',
  '<b onmouseover=window.__xss=1>x</b>',
  '<B onmouseover=window.__xss=1>',
  '<b/onmouseover=window.__xss=1>',
  '<svg onload=window.__xss=1>',
  '<img src=x onerror=window.__xss=1>',
  '</b ><img src=x onerror=window.__xss=1>',
  '<!--<img src=x onerror=window.__xss=1>-->',
  '&lt;img src=x onerror=window.__xss=1&gt;',
  '</pre><img src=x onerror=window.__xss=1>',
];

// Decodificador mínimo de referencias de carácter, como el del HTML al leer un atributo.
const NOMBRES = { quot: '"', apos: "'", amp: '&', lt: '<', gt: '>', grave: '`', bsol: '\\', colon: ':', lpar: '(', rpar: ')', semi: ';' };
function decodificar(s) {
  return s.replace(/&#x([0-9a-f]+);?/gi, (_, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#(\d+);?/g, (_, d) => String.fromCodePoint(parseInt(d, 10)))
    .replace(/&([a-z]+);?/gi, (m, n) => (n.toLowerCase() in NOMBRES ? NOMBRES[n.toLowerCase()] : m));
}
// onclick="f('VALOR')" y onclick="f('A','B')": ¿corre la carga?
function correEnManejador(codigo) {
  const ctx = { window: {}, f() {} };
  try { vm.runInNewContext(decodificar(codigo), ctx, { timeout: 200 }); } catch (e) { /* sintaxis rota: no corrió */ }
  return ctx.window.__xss === 1;
}
const enCadena = (v) => correEnManejador(`f('${v}')`);
const enDosCadenas = (a, b) => correEnManejador(`f('${a}','${b}')`);
const abreEtiqueta = (s) => /<(?!\/?b>)[A-Za-z\/!?]/.test(s);
const esquemaJs = (s) => /^javascript:/i.test(decodificar(s).replace(/[\t\n\r]/g, '').trim());

test('ninguna carga corre en una cadena JS dentro de un manejador', () => {
  for (const c of CARGAS) assert.equal(enCadena(F.neutralizarTexto(c)), false, c);
  assert.equal(enDosCadenas(F.neutralizarTexto('x\\'), F.neutralizarTexto(');window.__xss=1;//')), false);
});

test('sin el arreglo (filtro anterior) las cargas de comillas, entidades y barra invertida SÍ corren', () => {
  const corren = CARGAS.filter((c) => enCadena(ANTERIOR(c)));
  for (const c of ["');window.__xss=1;//", '&#39;);window.__xss=1;//',
    '&#x27;);window.__xss=1;//', '&#39);window.__xss=1;//', '&apos;);window.__xss=1;//']) assert.ok(corren.includes(c), c);
  assert.equal(enDosCadenas(ANTERIOR('x\\'), ANTERIOR(');window.__xss=1;//')), true);
  // y la de comilla doble sale intacta: rompe title="…"
  assert.equal(ANTERIOR(CARGAS[0]), CARGAS[0]);
});

test('en atributo, texto y URL no queda nada que cierre, abra etiqueta ni forme javascript:', () => {
  for (const c of CARGAS) {
    const n = F.neutralizarTexto(c);
    assert.ok(!/["'`\\]/.test(n), 'comilla o barra: ' + n);
    assert.ok(!/["'`\\]/.test(decodificar(n)), 'comilla tras decodificar: ' + n);
    assert.ok(!abreEtiqueta(n) && !abreEtiqueta(decodificar(n)), 'etiqueta: ' + n);
    assert.ok(!esquemaJs(n), 'javascript: ' + n);
    assert.ok(!/&(#|[a-z][a-z0-9]*;|quot|lt|gt|amp)/i.test(n), 'entidad: ' + n);
  }
});

test('lo que Django manda a propósito y el texto clínico corriente no cambian', () => {
  for (const s of ['<b>✂️ Extubación</b> 10:30', 'SatO2 >92%', 'PaFi <200', 'PEEP < 8', 'A & B', 'https://x.test/f?a=1&b=2',
    'María José Núñez', '12:30', 'Dx: neumonía', 'R&D 100%']) assert.equal(F.neutralizarTexto(s), s, s);
});

test('ida y vuelta exacta: lo que la pantalla vuelve a guardar queda igual en la base', () => {
  const datos = ["O'Ryan", "D'Angelo", 'Neumonía "grave"', 'C:\\ruta', 'R&B', '&#39;', '`x`', 'javascript:', 'PaFi <200',
    '<b>ok</b>', '<img src=x>', '{"NOMBRE":"O\'Ryan \\"Toto\\"","n":[1,"a&b"]}', '[1,2,"x\'y"]', '{no es json', ...CARGAS];
  for (const d of datos) assert.equal(F.restaurarTexto(F.neutralizarTexto(d)), d, d);
  assert.equal(F.neutralizarTexto("O'Ryan"), 'OʼRyan');
});

test('un texto JSON se filtra por dentro y sigue siendo JSON', () => {
  const j = F.neutralizarTexto(JSON.stringify({ nota: '" onmouseover="window.__xss=1', '<img src=x onerror=1>': 1 }));
  const v = JSON.parse(j);
  assert.equal(v.nota, '＂ onmouseover=＂window.__xss=1');
  assert.deepEqual(Object.keys(v), ['nota', '‹img src=x onerror=1>']);
  assert.equal(F.neutralizarTexto('{"a": 1}'), '{"a": 1}');   // sin cambios, no se reescribe
});

test('recorre objetos y listas sin mutar la entrada; los nombres de columna no cambian', () => {
  const r = { ok: true, data: [{ ID_CAMA: "1');window.__xss=1;//", NOMBRE: "O'Ryan", N: 3, B: true, Z: null }] };
  const copia = JSON.parse(JSON.stringify(r));
  const n = F.neutralizar(r);
  assert.deepEqual(r, copia);
  assert.equal(n.data[0].NOMBRE, 'OʼRyan');
  assert.equal(n.data[0].N, 3); assert.equal(n.data[0].B, true); assert.equal(n.data[0].Z, null);
  assert.deepEqual(JSON.parse(JSON.stringify(F.restaurar(n))), r);   // (otro contexto de vm: se compara por JSON)
});

// Segunda revisión del PR #64 (GRAVE 1): GET_INDICADORES usa el texto libre EXT_MOTIVO como CLAVE de `motivosFuera`
// y Diego pinta `<span>${mo}</span>` con Object.keys (index.html:21776-21783). Las claves se filtran en todo nivel.
test('las claves de objeto se filtran en todos los niveles y vuelven exactas', () => {
  const r = { ok: true, data: { motivosFuera: { '<img src=x onerror=window.__xss=1>': { total: 1, noche: 0 },
    '" onmouseover="window.__xss=1': { total: 2, noche: 1 }, "Sedación — O'Ryan": { total: 1, noche: 1 } },
  asignacion: { "1');window.__xss=1;//": 2 } } };
  const n = JSON.parse(JSON.stringify(F.neutralizar(r)));
  const claves = Object.keys(n.data.motivosFuera);
  assert.deepEqual(claves, ['‹img src=x onerror=window.__xss=1>', '＂ onmouseover=＂window.__xss=1', 'Sedación — OʼRyan']);
  for (const k of claves) { assert.ok(!abreEtiqueta(k) && !/["'`\\]/.test(k), k); assert.equal(enCadena(k), false, k); }
  assert.deepEqual(Object.keys(n.data.asignacion), ['1ʼ);window.__xss=1;//']);
  assert.equal(n.data.motivosFuera['Sedación — OʼRyan'].total, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(F.restaurar(n))), r);   // lo que sale vuelve con sus claves originales
  assert.deepEqual(Object.keys(F.neutralizar({ ID_CAMA: 1, PATIENT_ID: 2, motivosFuera: 3 })), ['ID_CAMA', 'PATIENT_ID', 'motivosFuera']);
});
