#!/usr/bin/env node
/* Genera servidor/rce/esquema/esquema_rce.json evaluando el `v2/esquema.gs` del RCE-KINE de Diego (la fuente única
 * de verdad de hojas y columnas). No se copia nada a mano: si Diego agrega una columna, se vuelve a correr.
 *
 *   node scripts/rce-extraer-esquema.cjs <ruta a v2/esquema.gs> <commit de origen>
 *
 * Solo lee nombres de hojas, de columnas y tipos: ningún dato de la planilla. */
const fs = require('fs');
const path = require('path');

const [ruta, commit] = process.argv.slice(2);
if (!ruta || !commit) {
  console.error('Uso: node scripts/rce-extraer-esquema.cjs <ruta a v2/esquema.gs> <commit de origen>');
  process.exit(2);
}
const fuente = fs.readFileSync(ruta, 'utf8');
const corte = fuente.indexOf('const SH = {}');
if (corte < 0) throw new Error('No se encontró «const SH = {}» en esquema.gs: cambió su forma.');
// Hasta ese punto el archivo solo declara constantes (sin llamadas a Google): se puede evaluar en Node.
const { ESQUEMA } = new Function(fuente.slice(0, corte) + '; return { ESQUEMA };')();

const TIPOS = ['texto', 'entero', 'decimal', 'bool', 'fecha', 'ts', 'uuid', 'email', 'json'];
const hojas = {};
for (const [hoja, def] of Object.entries(ESQUEMA)) {
  const vistos = new Set();
  for (const col of def.cols) {
    if (col.length !== 2 || !TIPOS.includes(col[1])) throw new Error(`Columna rara en ${hoja}: ${JSON.stringify(col)}`);
    if (vistos.has(col[0])) throw new Error(`Columna repetida en ${hoja}: ${col[0]}`);
    vistos.add(col[0]);
  }
  hojas[hoja] = { filas_encabezado: def.headerRows, columnas: def.cols };
}
const salida = {
  origen: 'diegonicolasmelo-cell/RCE-KINE v2/esquema.gs',
  commit,
  hojas,
};
const destino = path.join(__dirname, '..', 'servidor', 'rce', 'esquema', 'esquema_rce.json');
// Una hoja por línea de columnas: legible en un diff sin ocupar 2.500 líneas.
let texto = '{\n  "origen": ' + JSON.stringify(salida.origen) + ',\n  "commit": ' + JSON.stringify(commit) + ',\n  "hojas": {\n';
texto += Object.entries(hojas).map(([hoja, def]) =>
  `    ${JSON.stringify(hoja)}: {"filas_encabezado": ${def.filas_encabezado}, "columnas": [\n` +
  def.columnas.map((c) => '      ' + JSON.stringify(c)).join(',\n') + '\n    ]}').join(',\n');
texto += '\n  }\n}\n';
fs.writeFileSync(destino, texto);
const total = Object.values(hojas).reduce((n, d) => n + d.columnas.length, 0);
console.log(`${Object.keys(hojas).length} hojas, ${total} columnas → ${destino}`);
