import "fake-indexeddb/auto";
import Dexie from "dexie";
import { describe, expect, it } from "vitest";
import { BaseTens, anotar, guardarPertenencia, leerMetaTens } from "./db";
import type { BorradorTens } from "./db";
import { SincronizadorTens, esperaReintentoMs, estadoSync, leerRechazados } from "./sync";
import type { OpcionesSincronizador } from "./sync";
import { registroAjeno, servidorFalso } from "./prueba-falsa";
import { CONFIG_POR_DEFECTO } from "../core";

let n = 0;
const nuevaDb = (): BaseTens => new BaseTens(`kaptus-tens-prueba-sync-${++n}-${Math.random()}`);

const borrador = (p: Partial<BorradorTens> = {}): BorradorTens => ({
  pid: "pid-01",
  cama: 1,
  tipo: "PERDIDA",
  horaControl: new Date(2026, 11, 8, 9, 0).toISOString(),
  tempC: null,
  clase: "DIURESIS",
  ml: 150,
  noMedida: null, detalle: null,
  obs: null,
  corrige: null,
  anulado: false,
  motivo: null,
  ...p
});

/** Programador manual: guarda lo programado para dispararlo a mano en la prueba. */
function programadorManual() {
  const pendientes: { fn: () => void; ms: number; cancelado: boolean }[] = [];
  const programar: NonNullable<OpcionesSincronizador["programar"]> = (fn, ms) => {
    // Disparado, deja de estar vivo (como un setTimeout que ya corrio).
    const p = { fn: () => ((p.cancelado = true), fn()), ms, cancelado: false };
    pendientes.push(p);
    return () => {
      p.cancelado = true;
    };
  };
  const vivos = () => pendientes.filter((p) => !p.cancelado);
  return { programar, vivos };
}

function armar(token: string | null = "token-bueno") {
  const db = nuevaDb();
  const srv = servidorFalso();
  const prog = programadorManual();
  let cambios = 0;
  const sync = new SincronizadorTens(db, srv.api, () => (cambios += 1), {
    leerToken: () => token,
    programar: prog.programar,
    ahora: () => new Date(2026, 11, 8, 10, 5).getTime()
  });
  return { db, srv, prog, sync, cambios: () => cambios };
}

describe("esperaReintentoMs", () => {
  it("crece y se topa en 60 s", () => {
    expect(esperaReintentoMs(1)).toBe(2000);
    expect(esperaReintentoMs(2)).toBe(4000);
    expect(esperaReintentoMs(5)).toBe(32000);
    expect(esperaReintentoMs(6)).toBe(60000);
    expect(esperaReintentoMs(40)).toBe(60000);
  });
});

describe("SincronizadorTens", () => {
  it("sincronizar vacia la cola, guarda el cursor, la hora y lo que manda el servidor", async () => {
    const { db, srv, sync, cambios } = armar();
    await anotar(db, borrador(), "tens1@ensayo.cl");
    await anotar(db, borrador({ ml: 200 }), "tens1@ensayo.cl");
    await sync.ahora();
    expect(await db.cola.count()).toBe(0);
    expect(srv.guardados.size).toBe(2);
    const e = await estadoSync(db);
    expect(e.pendientes).toBe(0);
    expect(e.ultima).toBe(new Date(2026, 11, 8, 10, 5).toISOString());
    expect(e.servidorEn).not.toBeNull();
    expect(e.censoEn).not.toBeNull();
    expect(await leerMetaTens(db, "desde")).toBe([...srv.guardados.values()][1]?.recibidoEn);
    expect(await leerMetaTens(db, "config")).toEqual(CONFIG_POR_DEFECTO);
    expect(await leerMetaTens(db, "totales")).toEqual({});
    expect(await db.pacientes.count()).toBe(3);
    // Lo propio vuelve como novedad con su hora de recepcion.
    const propios = await db.registros.toArray();
    expect(propios.every((r) => r.recibidoEn !== null)).toBe(true);
    expect(sync.ultimoError()).toBeNull();
    expect(cambios()).toBeGreaterThan(0);
  });

  it("vacia la cola en lotes de 100", async () => {
    const { db, srv, sync } = armar();
    for (let i = 0; i < 230; i++) await anotar(db, borrador({ ml: i + 1 }), "x");
    await sync.ahora();
    expect(srv.estado.lotes.slice(0, 3)).toEqual([100, 100, 30]);
    expect(await db.cola.count()).toBe(0);
    expect(srv.guardados.size).toBe(230);
  });

  it("fallo de red: la cola sigue y se programa un reintento con espera creciente", async () => {
    const { db, srv, sync, prog } = armar();
    await anotar(db, borrador(), "x");
    srv.estado.falla = "RED";
    sync.iniciar(30_000);
    await sync.ahora();
    expect(await db.cola.count()).toBe(1);
    expect(sync.ultimoError()?.codigo).toBe("RED");
    expect(prog.vivos().map((p) => p.ms)).toEqual([2000]);

    // Segundo fallo: espera el doble.
    prog.vivos()[0]?.fn();
    await sync.ahora();
    expect(prog.vivos().map((p) => p.ms)).toEqual([4000]);

    // Vuelve la red: el reintento vacia la cola y se vuelve al intervalo normal.
    srv.estado.falla = null;
    prog.vivos()[0]?.fn();
    await sync.ahora();
    expect(await db.cola.count()).toBe(0);
    expect(sync.ultimoError()).toBeNull();
    expect(prog.vivos().map((p) => p.ms)).toEqual([30_000]);
    sync.detener();
    expect(prog.vivos()).toHaveLength(0);
  });

  it("OCUPADO_REINTENTAR tambien reintenta con espera", async () => {
    const { db, srv, sync, prog } = armar();
    await anotar(db, borrador(), "x");
    srv.estado.falla = "OCUPADO_REINTENTAR";
    sync.iniciar();
    await sync.ahora();
    expect(await db.cola.count()).toBe(1);
    expect(prog.vivos().map((p) => p.ms)).toEqual([2000]);
    sync.detener();
  });

  it("reenviar el mismo lote no duplica (el servidor responde aceptado otra vez)", async () => {
    const { db, srv, sync } = armar();
    const r = await anotar(db, borrador(), "x");
    // Primer envio llega al servidor, pero la respuesta se pierde: la cola no se vacio.
    await srv.api.sincronizar("token-bueno", [r], null);
    await sync.ahora();
    expect(srv.guardados.size).toBe(1);
    expect(await db.cola.count()).toBe(0);
    expect(await db.registros.count()).toBe(1);
  });

  it("SESION: se detiene, avisa y conserva la cola", async () => {
    const { db, srv, sync, prog } = armar("token-vencido");
    await anotar(db, borrador(), "x");
    sync.iniciar(30_000);
    await sync.ahora();
    expect(await db.cola.count()).toBe(1);
    expect(sync.ultimoError()?.codigo).toBe("SESION");
    expect(prog.vivos()).toHaveLength(0);
    expect(srv.guardados.size).toBe(0);
    expect((await estadoSync(db)).pendientes).toBe(1);
  });

  it("sin sesion guardada no llama al servidor y avisa SESION", async () => {
    const { db, srv, sync } = armar(null);
    await anotar(db, borrador(), "x");
    await sync.ahora();
    expect(srv.estado.llamadas).toBe(0);
    expect(sync.ultimoError()?.codigo).toBe("SESION");
    expect(await db.cola.count()).toBe(1);
  });

  it("SOLO_LECTURA conserva la cola, igual trae las novedades sin registros y expone el error", async () => {
    const { db, srv, sync, prog } = armar();
    await anotar(db, borrador(), "x");
    const ajeno = registroAjeno("ajeno-1", new Date(2026, 11, 8, 9, 59).toISOString());
    srv.guardados.set(ajeno.id, ajeno);
    srv.estado.soloLectura = true;
    sync.iniciar(30_000);
    await sync.ahora();
    expect(srv.estado.lotes).toEqual([1, 0]);
    expect(await db.cola.count()).toBe(1);
    expect(await db.registros.get("ajeno-1")).toEqual(ajeno);
    expect(await leerMetaTens(db, "desde")).toBe(ajeno.recibidoEn);
    expect(sync.ultimoError()?.codigo).toBe("SOLO_LECTURA");
    expect(await leerMetaTens(db, "error")).toMatchObject({ codigo: "SOLO_LECTURA" });
    expect(prog.vivos().map((p) => p.ms)).toEqual([30_000]);
    sync.detener();
  });

  it("las novedades de otro telefono aparecen en registros y desde avanza", async () => {
    const { db, srv, sync } = armar();
    const ajeno = registroAjeno("ajeno-1", new Date(2026, 11, 8, 9, 59).toISOString());
    srv.guardados.set(ajeno.id, ajeno);
    await sync.ahora();
    expect(await db.registros.get("ajeno-1")).toEqual(ajeno);
    expect(await leerMetaTens(db, "desde")).toBe(ajeno.recibidoEn);
    // La siguiente pide desde el cursor.
    let desdePedido: string | null | undefined;
    const original = srv.api.sincronizar;
    srv.api.sincronizar = async (s, r, d) => {
      desdePedido = d;
      return original(s, r, d);
    };
    await sync.ahora();
    expect(desdePedido).toBe(ajeno.recibidoEn);
  });

  it("si la bajada se corta entre páginas, queda dicho hasta que termina (caso A8)", async () => {
    const { db, srv, sync } = armar();
    for (let i = 0; i < 620; i++) {
      const r = registroAjeno(`aj-${i}`, new Date(Date.UTC(2026, 11, 8, 9, 0, 0, i)).toISOString());
      srv.guardados.set(r.id, r);
    }
    const original = srv.api.sincronizar;
    let llamada = 0;
    srv.api.sincronizar = async (...a) => (++llamada === 2 ? { ok: false, error: "RED" } : original(...a));
    await sync.ahora();
    expect(await db.registros.count()).toBe(500);
    expect(sync.ultimoError()?.codigo).toBe("RED");
    expect((await estadoSync(db)).bajadaAMedias).toBe(true);
    await sync.ahora();
    expect(await db.registros.count()).toBe(620);
    expect((await estadoSync(db)).bajadaAMedias).toBe(false);
  });

  it("una página que el servidor cortó antes de 500, para no partir un lote, también sigue", async () => {
    const { db, srv, sync } = armar();
    // 450 sueltos y un lote de 100 con la misma hora de recepción: el servidor manda 450 y deja el lote para después.
    for (let i = 0; i < 550; i++) {
      const r = registroAjeno(`aj-${i}`, new Date(Date.UTC(2026, 11, 8, 9, 0, 0, Math.min(i, 450))).toISOString());
      srv.guardados.set(r.id, r);
    }
    const original = srv.api.sincronizar;
    srv.api.sincronizar = async (s, r, desde) => {
      const x = await original(s, r, desde);
      if (!x.ok || x.novedades.length < 500) return x;
      const novedades = x.novedades.filter((y) => (y.recibidoEn ?? "") < (x.hasta ?? ""));
      return { ...x, novedades, hasta: novedades.at(-1)?.recibidoEn ?? null };
    };
    await sync.ahora();
    expect(await db.registros.count()).toBe(550);
    expect((await estadoSync(db)).bajadaAMedias).toBe(false);
  });

  it("al actualizar desde la versión anterior baja todo de nuevo y recupera el nombre de la pérdida (I3)", async () => {
    const nombre = `kaptus-tens-prueba-v2-${Math.random()}`;
    const srv = servidorFalso();
    const { detalle: _d, ...sinNombre } = registroAjeno("otra-1", new Date(2026, 11, 8, 9, 59).toISOString());
    srv.guardados.set("otra-1", { ...sinNombre, clase: "OTRA", detalle: "Vómito" });
    const propio = (id: string) => ({ ...sinNombre, id, clase: "DIURESIS", recibidoEn: null });

    const v2 = new Dexie(nombre);
    v2.version(2).stores({ registros: "id,pid,horaControl", pacientes: "pid,cama", cola: "++n,id", meta: "clave", pertenencias: "id,pid" });
    await v2.table("registros").bulkPut([{ ...sinNombre, clase: "OTRA" }, propio("por-subir"), propio("rechazado")]);
    await v2.table("cola").bulkAdd([
      { id: "por-subir", estado: "pendiente", motivo: null }, { id: "rechazado", estado: "rechazado", motivo: "PACIENTE" }
    ]);
    await v2.table("meta").bulkPut([{ clave: "desde", valor: sinNombre.recibidoEn }, { clave: "ultima", valor: "2026-12-08T13:00:00.000Z" }]);
    await v2.table("pertenencias").put({ id: "p1", pid: "pid-01", estadoLocal: "pendiente", texto: "Lentes" });
    v2.close();

    const db = new BaseTens(nombre);
    expect(await leerMetaTens(db, "desde")).toBeUndefined();
    expect(await estadoSync(db)).toMatchObject({ pendientes: 1, ultima: "2026-12-08T13:00:00.000Z", bajadaAMedias: true });
    expect(await leerRechazados(db)).toEqual([{ id: "rechazado", motivo: "PACIENTE" }]);
    expect(await db.registros.count()).toBe(3);
    expect(await db.pertenencias.get("p1")).toMatchObject({ estadoLocal: "pendiente", texto: "Lentes" });

    await new SincronizadorTens(db, srv.api, () => undefined, { leerToken: () => "token-bueno", programar: () => () => undefined }).ahora();
    expect(await db.registros.get("otra-1")).toMatchObject({ clase: "OTRA", detalle: "Vómito" });
    expect(srv.guardados.has("por-subir")).toBe(true);
    expect(await db.registros.get("rechazado")).toBeDefined();
    expect(await leerRechazados(db)).toEqual([{ id: "rechazado", motivo: "PACIENTE" }]);
    expect(await estadoSync(db)).toMatchObject({ pendientes: 0, bajadaAMedias: false });
  });

  it("una página grande que no avanza el cursor no se pide sin fin", async () => {
    const { db, srv, sync } = armar();
    const original = srv.api.sincronizar;
    const fila = await anotar(db, borrador(), "x");
    let llamadas = 0;
    srv.api.sincronizar = async (s, r, d, p) => {
      if (++llamadas > 5) throw new Error("bucle");
      const res = await original(s, r, d, p);
      return res.ok ? { ...res, novedades: Array.from({ length: 450 }, () => fila), hasta: "2026-12-08T13:00:00.000Z" } : res;
    };
    await sync.ahora();
    expect(llamadas).toBe(2); // la primera avanza el cursor; la segunda trae el mismo `hasta` y termina
    expect((await estadoSync(db)).bajadaAMedias).toBe(false);
  });

  it("un rechazado queda marcado con su motivo y no se reintenta", async () => {
    const { db, srv, sync } = armar();
    const malo = await anotar(db, borrador({ pid: "pid-99" }), "x");
    await anotar(db, borrador(), "x");
    srv.estado.rechazar.set(malo.id, "PACIENTE");
    await sync.ahora();
    expect(await leerRechazados(db)).toEqual([{ id: malo.id, motivo: "PACIENTE" }]);
    expect((await estadoSync(db)).pendientes).toBe(0);
    srv.estado.lotes = [];
    await sync.ahora();
    expect(srv.estado.lotes).toEqual([0]);
  });

  it("pacientes reemplaza la tabla", async () => {
    const { db, srv, sync } = armar();
    await db.pacientes.put({ pid: "viejo", cama: 9, ingreso: "2026-12-01T00:00:00.000Z", sexo: null, rangoEdad: "", ocupando: true, vistoEn: "2026-12-01T00:00:00.000Z" });
    srv.estado.pacientes = srv.estado.pacientes.slice(0, 2);
    await sync.ahora();
    expect((await db.pacientes.toArray()).map((p) => p.pid).sort()).toEqual(["pid-01", "pid-02"]);
  });

  it("una sola sincronizacion a la vez", async () => {
    const { db, srv, sync } = armar();
    await anotar(db, borrador(), "x");
    await Promise.all([sync.ahora(), sync.ahora(), sync.ahora()]);
    expect(srv.estado.llamadas).toBe(1);
    expect(srv.guardados.size).toBe(1);
  });

  it("pertenencias: sube las pendientes, guarda las del servidor y deja la rechazada con su motivo", async () => {
    const { db, srv, sync } = armar();
    const base = { pid: "pid-01", cama: 1, tipo: "VERSION" as const, entrega: [], recibe: null, anticipada: false };
    const buena = await guardarPertenencia(db, { ...base, texto: "Reloj", previo: null }, "TENS Uno");
    const mala = await guardarPertenencia(db, { ...base, texto: "Reloj\nAnillo", previo: "otro" }, "TENS Uno");
    let enviadas: unknown;
    const original = srv.api.sincronizar;
    srv.api.sincronizar = async (s, r, d, p) => {
      enviadas = p;
      const res = await original(s, r, d);
      if (!res.ok) return res;
      return {
        ...res,
        pertenencias: {
          aceptados: [buena.id],
          rechazados: [{ id: mala.id, motivo: "VERSION" }],
          filas: [{ ...buena, version: 1, en: "2026-12-08T13:00:00.000Z", autor: "TENS Uno" }].map(({ estadoLocal: _e, motivo: _m, ...f }) => f)
        }
      };
    };
    await sync.ahora();
    // Las dos se escriben en el mismo milisegundo: el orden entre ellas no está definido (el servidor las reconoce
    // por id), así que se compara sin orden. Con orden fijo esta prueba fallaba al azar en el CI.
    expect((enviadas as { id: string }[]).map((f) => f.id).sort()).toEqual([buena.id, mala.id].sort());
    expect(Object.keys((enviadas as object[])[0]!)).not.toContain("estadoLocal");
    expect(await db.pertenencias.get(buena.id)).toMatchObject({ estadoLocal: "subida", version: 1 });
    expect(await db.pertenencias.get(mala.id)).toMatchObject({ estadoLocal: "rechazada", motivo: "VERSION" });
    // Sin pendientes, la siguiente manda [] (el servidor igual devuelve las filas).
    await sync.ahora();
    expect(enviadas).toEqual([]);
  });
});
