import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";

/**
 * Servidor más rápido (7-dic-2026): Codigo.gs REAL sobre el Google de mentira de e2e/gas-simulado.cjs.
 * Cada prueba compara contra el algoritmo de antes (leer la hoja entera), escrito aquí como oráculo:
 * la descarga devuelve EXACTAMENTE lo mismo y la subida nunca duplica ni pierde un registro.
 * Todos los datos son inventados (ids y fechas de prueba, sin pacientes).
 */

type Fila = unknown[];
type Hoja = { filas: Fila[]; deleteRows: (desde: number, n: number) => void };
type Sim = {
  llamar: (fn: string, ...a: unknown[]) => any;
  hojas: Map<string, Hoja>;
  propiedades: Map<string, string>;
  cache: Map<string, string>;
  lecturas: { celdas: Map<string, number>; llamadas: Map<string, number> };
  ctx: Record<string, unknown>;
};
const require = createRequire(import.meta.url);
const { crearAppsScriptSimulado } = require("../../e2e/gas-simulado.cjs") as { crearAppsScriptSimulado: () => Sim };

const HOJAS_CLINICAS = ["episodios", "controles", "eventos", "apk"] as const;

function nuevoServidor(): Sim {
  const g = crearAppsScriptSimulado();
  g.llamar("inicializarLibro");
  return g;
}

/** Generador pseudoaleatorio con semilla: la prueba falla igual cada vez que falla. */
function azar(semilla: number) {
  let s = semilla >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 2 ** 32;
  };
}

const T0 = Date.parse("2026-11-01T00:00:00.000Z");
const iso = (min: number) => new Date(T0 + min * 60000).toISOString();
const reg = (id: string, en: string, ep = "ep-prueba-1") => ({ id, episodioId: ep, registradoEn: en, tipo: "PRUEBA", valor: 1 });
const fila = (r: ReturnType<typeof reg>): Fila => [r.id, r.episodioId, r.registradoEn, JSON.stringify(r)];

/** El leerHoja de antes: toda la hoja, mismo filtro. Es el oráculo de la descarga. */
function leerHojaAntes(h: Hoja, desde: string): unknown[] {
  const out: unknown[] = [];
  for (const f of h.filas.slice(1)) {
    const en = String(f[2] ?? "");
    if (desde && en && en < desde) continue;
    try {
      out.push(JSON.parse(String(f[3] ?? "")));
    } catch {
      /* celda editada a mano */
    }
  }
  return out;
}

/** Una hoja grande con lo que pasa en la vida real: orden de llegada, celulares que suben tarde, celdas raras. */
function llenar(g: Sim, nombre: string, n: number, semilla: number) {
  const r = azar(semilla);
  const h = g.hojas.get(nombre)!;
  for (let i = 0; i < n; i++) {
    let en = iso(i * 10);
    const x = r();
    if (x < 0.03) en = iso(Math.floor(r() * i * 10)); // un celular sin señal sube horas o días tarde
    else if (x < 0.035) en = ""; // fila sin fecha (siempre se devuelve)
    const f = fila(reg(`${nombre}-${i}`, en, `ep-${i % 25}`));
    if (x > 0.998) f[3] = "{no es json"; // celda editada a mano
    h.filas.push(f);
  }
}

describe("descarga: leerHoja lee solo la columna de fecha y trae el JSON de lo que pasa", () => {
  it("devuelve exactamente lo mismo que leer la hoja entera, para muchos «desde»", () => {
    const g = nuevoServidor();
    llenar(g, "eventos", 3000, 7);
    const h = g.hojas.get("eventos")!;
    const fechas = h.filas.slice(1).map((f) => String(f[2]));
    const r = azar(99);
    const casos = ["", iso(-1), iso(3000 * 10 + 5), fechas[1500]!, fechas[2999]!, fechas[10]!, "2026", "zzz"];
    for (let i = 0; i < 40; i++) casos.push(iso(Math.floor(r() * 3000 * 10)));
    for (const desde of casos) expect(g.llamar("leerHoja", "eventos", desde)).toEqual(leerHojaAntes(h, desde));
  });

  it("filas sin fecha o subidas tarde en cualquier parte de la hoja se siguen devolviendo", () => {
    const g = nuevoServidor();
    const h = g.hojas.get("controles")!;
    for (let i = 0; i < 1200; i++) h.filas.push(fila(reg(`c-${i}`, iso(i))));
    h.filas[3]![2] = ""; // arriba, sin fecha
    h.filas[600]![2] = iso(5000); // al medio, con fecha futura
    const desde = iso(1150);
    const antes = leerHojaAntes(h, desde);
    expect(antes.length).toBe(2 + 50);
    expect(g.llamar("leerHoja", "controles", desde)).toEqual(antes);
  });

  it("con el día de ventana del celular lee una columna entera y solo el JSON del final", () => {
    const g = nuevoServidor();
    for (const n of HOJAS_CLINICAS) for (let i = 0; i < 2000; i++) g.hojas.get(n)!.filas.push(fila(reg(`${n}-${i}`, iso(i * 10))));
    g.lecturas.celdas.clear();
    const desde = iso(2000 * 10 - 24 * 60); // las últimas 24 h: 144 filas por hoja
    const r = g.llamar("leer", desde);
    expect(r.eventos.length).toBe(144);
    for (const n of HOJAS_CLINICAS) expect(g.lecturas.celdas.get(n)).toBe(2000 + 144); // antes: 2000 × 4 = 8000
  });

  it("la referencia (sin «desde») se sigue leyendo entera", () => {
    const g = nuevoServidor();
    const h = g.hojas.get("referencia")!;
    h.filas.push(["ep-1", "ep-1", "", JSON.stringify({ episodioId: "ep-1", registradoEn: "", dato: "v1.AAAA.BBBB" })]);
    expect(g.llamar("leerHoja", "referencia", "")).toEqual(leerHojaAntes(h, ""));
  });
});

/** Lo que haría el agregarRegistros de antes con la hoja tal como está ahora: el oráculo de la subida. */
function esperadoAntes(h: Hoja, lote: { id: string }[]) {
  const ya = new Set(h.filas.slice(1).map((f) => String(f[0])));
  let insertados = 0;
  let duplicados = 0;
  const nuevas: string[] = [];
  for (const x of lote) {
    if (ya.has(String(x.id))) duplicados++;
    else {
      ya.add(String(x.id));
      insertados++;
      nuevas.push(String(x.id));
    }
  }
  return { insertados, duplicados, nuevas };
}

function subir(g: Sim, nombre: string, lote: ReturnType<typeof reg>[]) {
  const h = g.hojas.get(nombre)!;
  const esperado = esperadoAntes(h, lote);
  const largo = h.filas.length;
  const r = g.llamar("sincronizar", { [nombre]: lote });
  expect(r.ok).toBe(true);
  expect(r[nombre]).toEqual({ insertados: esperado.insertados, duplicados: esperado.duplicados });
  expect(h.filas.slice(largo).map((f) => String(f[0]))).toEqual(esperado.nuevas);
  const ids = h.filas.slice(1).map((f) => String(f[0]));
  expect(new Set(ids).size).toBe(ids.length);
}

describe("subida: la deduplicación usa un índice en caché y sigue siendo exacta", () => {
  it("reintentos, repetidos dentro del lote y lotes mezclados", () => {
    const g = nuevoServidor();
    llenar(g, "eventos", 2500, 3);
    subir(g, "eventos", [reg("n-1", iso(1)), reg("eventos-10", iso(1)), reg("n-1", iso(1)), reg("n-2", iso(2))]);
    subir(g, "eventos", [reg("n-1", iso(1)), reg("n-2", iso(2))]); // el celular reintenta
    subir(g, "eventos", [reg("n-3", iso(3)), reg("eventos-2499", iso(3)), reg("eventos-0", iso(3))]);
  });

  it("después del primer lote, la subida ya no relee la columna de ids entera", () => {
    const g = nuevoServidor();
    llenar(g, "controles", 5000, 4);
    subir(g, "controles", [reg("m-1", iso(1))]); // arma el índice
    g.lecturas.celdas.clear();
    subir(g, "controles", [reg("m-2", iso(2)), reg("m-1", iso(1))]);
    expect(g.lecturas.celdas.get("controles")).toBeLessThan(10); // antes: 5002
  });

  it("un índice vencido, incompleto o que no cuadra con la hoja se descarta y se relee la hoja", () => {
    const g = nuevoServidor();
    llenar(g, "apk", 2300, 5);
    const h = g.hojas.get("apk")!;
    subir(g, "apk", [reg("a-1", iso(1))]);
    // Google borró un trozo del caché.
    const trozo = [...g.cache.keys()].find((k) => k.includes("apk:"))!;
    g.cache.delete(trozo);
    subir(g, "apk", [reg("a-1", iso(1)), reg("a-2", iso(2))]);
    // Alguien borró filas a mano en la hoja (sin pasar por el script) y después hubo más subidas.
    h.filas.splice(10, 3);
    subir(g, "apk", [reg("a-3", iso(3)), reg("apk-9", iso(3)), reg("apk-10", iso(3))]);
    h.filas.splice(5, 1);
    h.filas.push(fila(reg("manual-1", iso(4))));
    subir(g, "apk", [reg("manual-1", iso(4)), reg("apk-4", iso(4)), reg("a-4", iso(4))]);
    // Alguien agregó una fila a mano al final: el índice la ve.
    h.filas.push(fila(reg("manual-2", iso(5))));
    subir(g, "apk", [reg("manual-2", iso(5))]);
  });

  it("un paciente borrado con limpiarPaciente puede volver a subirse, igual que antes", () => {
    const g = nuevoServidor();
    subir(g, "episodios", [{ ...reg("ep-x-v1", iso(1), "ep-x"), cama: "UCI-05", activo: true } as ReturnType<typeof reg>]);
    subir(g, "controles", [reg("cx-1", iso(2), "ep-x"), reg("cx-2", iso(3), "ep-x"), reg("cy-1", iso(3), "ep-y")]);
    g.llamar("limpiarPaciente_", "ep-x", true);
    expect(g.hojas.get("controles")!.filas.slice(1).map((f) => f[0])).toEqual(["cy-1"]);
    subir(g, "controles", [reg("cx-1", iso(2), "ep-x"), reg("cy-1", iso(3), "ep-y")]);
    g.llamar("limpiarTodo_", true);
    subir(g, "controles", [reg("cy-1", iso(3), "ep-y")]);
  });

  it("al azar: 300 lotes con reintentos, borrados a mano y caché que se pierde", () => {
    const g = nuevoServidor();
    const r = azar(2026);
    const usados: string[] = [];
    let n = 0;
    for (let paso = 0; paso < 300; paso++) {
      const nombre = HOJAS_CLINICAS[Math.floor(r() * 4)]!;
      const h = g.hojas.get(nombre)!;
      const lote: ReturnType<typeof reg>[] = [];
      const largo = 1 + Math.floor(r() * 30);
      for (let i = 0; i < largo; i++) {
        const viejo = usados.length > 0 && r() < 0.35;
        const id = viejo ? usados[Math.floor(r() * usados.length)]! : `z-${n++}`;
        if (!viejo) usados.push(id);
        lote.push(reg(id, iso(paso)));
      }
      subir(g, nombre, lote);
      const x = r();
      if (x < 0.05 && h.filas.length > 3) h.filas.splice(1 + Math.floor(r() * (h.filas.length - 1)), 1);
      else if (x < 0.08) g.cache.clear();
      else if (x < 0.1) h.filas.push(fila(reg(`z-${n++}`, iso(paso))));
    }
  });

  it("si el caché no está (o no alcanza) la subida funciona igual", () => {
    const g = nuevoServidor();
    llenar(g, "eventos", 1500, 8);
    g.ctx["CacheService"] = { getScriptCache: () => { throw new Error("sin caché"); } };
    subir(g, "eventos", [reg("s-1", iso(1)), reg("eventos-3", iso(1))]);
    // Ids enormes: el trozo no cabe en los 100 KB de un valor del caché.
    const g2 = nuevoServidor();
    const largo = "x".repeat(400);
    for (let i = 0; i < 1000; i++) g2.hojas.get("eventos")!.filas.push(fila(reg(`${largo}-${i}`, iso(i))));
    subir(g2, "eventos", [reg("s-1", iso(1)), reg(`${largo}-7`, iso(1))]);
    subir(g2, "eventos", [reg("s-1", iso(1)), reg("s-2", iso(1))]);
  });
});

describe("correcciones del RCE: por reloj, fuera del camino de la descarga", () => {
  function conRce(g: Sim) {
    g.propiedades.set("RCE_URL", "https://rce.invalid/exec");
    g.propiedades.set("RCE_TOKEN", "llave-de-prueba");
    const pedidos: string[] = [];
    g.ctx["UrlFetchApp"] = {
      fetch: (_u: string, o: { payload: string }) => {
        const c = JSON.parse(o.payload) as { accion: string };
        pedidos.push(c.accion);
        const cuerpo = { ok: true, correcciones: [{ id: "k1", corrige: "ev-1", en: "2026-11-02 10:00", anula: true, motivo: "prueba", recibido: "2026-11-02T13:00:00.000Z", firma: "XX" }] };
        return { getResponseCode: () => 200, getContentText: () => JSON.stringify(cuerpo) };
      }
    };
    return pedidos;
  }

  it("sin disparador, la descarga sigue trayéndolas como antes (no se pierde nada)", () => {
    const g = nuevoServidor();
    const pedidos = conRce(g);
    subir(g, "eventos", [reg("ev-1", iso(1))]);
    g.llamar("leer", "");
    expect(pedidos).toEqual(["correccionesEventos"]);
    expect(g.hojas.get("eventos")!.filas.map((f) => f[0])).toContain("anul-rce-k1");
  });

  it("con el disparador andando, la descarga no llama al RCE; el disparador sí", () => {
    const g = nuevoServidor();
    const pedidos = conRce(g);
    subir(g, "eventos", [reg("ev-1", iso(1))]);
    g.llamar("correccionesRcePorReloj");
    expect(pedidos).toEqual(["correccionesEventos"]);
    g.cache.delete("rce_corr_reciente"); // pasó el minuto
    g.llamar("leer", "");
    g.llamar("leer", iso(0));
    expect(pedidos).toEqual(["correccionesEventos"]);
    // El disparador corre aunque el minuto no haya pasado, y no duplica lo que ya entró.
    g.llamar("correccionesRcePorReloj");
    expect(pedidos.length).toBe(2);
    expect(g.hojas.get("eventos")!.filas.filter((f) => f[0] === "anul-rce-k1").length).toBe(1);
    // Si el disparador deja de correr, la marca vence y la descarga vuelve a traerlas.
    g.cache.delete("rce_corr_reloj");
    g.cache.delete("rce_corr_reciente");
    g.llamar("leer", "");
    expect(pedidos.length).toBe(3);
  });
});
