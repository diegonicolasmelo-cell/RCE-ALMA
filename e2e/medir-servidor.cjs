/**
 * Mide cuanto lee de la hoja cada llamada del servidor (celdas, caracteres y lecturas getValues), con una
 * hoja de tamano realista y datos inventados. Compara dos versiones de Codigo.gs:
 *
 *   git show upstream/main:backend/apps-script/Codigo.gs > /tmp/antes.gs
 *   node e2e/medir-servidor.cjs /tmp/antes.gs            (antes vs. el Codigo.gs del repo)
 */
const path = require("node:path");
const { crearAppsScriptSimulado } = require("./gas-simulado.cjs");

const FILAS = { episodios: 600, controles: 12000, eventos: 25000, apk: 3000 };
const T0 = Date.parse("2026-09-01T00:00:00.000Z");
const MIN_TOTAL = 97 * 24 * 60; // ~3 meses de datos
const iso = (min) => new Date(T0 + min * 60000).toISOString();

function preparar(codigo) {
  const g = crearAppsScriptSimulado({ codigo });
  g.llamar("inicializarLibro");
  for (const [hoja, n] of Object.entries(FILAS)) {
    const h = g.hojas.get(hoja);
    for (let i = 0; i < n; i++) {
      const r = { id: `${hoja}-${i}`, episodioId: `ep-${i % 40}`, registradoEn: iso(Math.floor((i * MIN_TOTAL) / n)), tipo: "PRUEBA", valores: { a: 1, b: 2, texto: "x".repeat(120) } };
      h.filas.push([r.id, r.episodioId, r.registradoEn, JSON.stringify(r)]);
    }
  }
  return g;
}

function medir(g, fn) {
  for (const m of Object.values(g.lecturas)) m.clear();
  const t = process.hrtime.bigint();
  fn();
  const ms = Number(process.hrtime.bigint() - t) / 1e6;
  const suma = (m) => [...m.entries()].filter(([k]) => k in FILAS).reduce((a, [, v]) => a + v, 0);
  return { celdas: suma(g.lecturas.celdas), caracteres: suma(g.lecturas.caracteres), lecturas: suma(g.lecturas.llamadas), ms: Math.round(ms) };
}

function correr(codigo) {
  const g = preparar(codigo);
  const desde = iso(MIN_TOTAL - 24 * 60); // la ventana de 24 h del celular
  const lote = (k) => ({
    eventos: Array.from({ length: 5 }, (_, i) => ({ id: `nuevo-ev-${k}-${i}`, episodioId: "ep-1", registradoEn: iso(MIN_TOTAL), tipo: "PRUEBA" })),
    controles: [{ id: `nuevo-c-${k}`, episodioId: "ep-1", registradoEn: iso(MIN_TOTAL), tipo: "PRUEBA" }, { id: "controles-11999", episodioId: "ep-1", registradoEn: iso(MIN_TOTAL), tipo: "PRUEBA" }]
  });
  g.llamar("sincronizar", lote(0)); // la primera subida tras desplegar arma el indice
  return {
    "descarga (24 h)": medir(g, () => g.llamar("leer", desde)),
    "subida (6 nuevos + 1 repetido)": medir(g, () => g.llamar("sincronizar", lote(1)))
  };
}

const antes = process.argv[2];
if (!antes) throw new Error("Uso: node e2e/medir-servidor.cjs <Codigo.gs de antes>");
const a = correr(path.resolve(antes));
const d = correr(undefined);
console.log(`Hoja de prueba: ${Object.entries(FILAS).map(([k, v]) => `${k} ${v}`).join(", ")} filas.\n`);
for (const k of Object.keys(a)) {
  console.log(k);
  for (const c of ["celdas", "caracteres", "lecturas", "ms"]) console.log(`  ${c.padEnd(11)} antes ${String(a[k][c]).padStart(10)}   despues ${String(d[k][c]).padStart(10)}`);
}
