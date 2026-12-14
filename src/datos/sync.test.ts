import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { BaseLocal } from "./db";
import { CLAVE_ERROR_SYNC, Sincronizador, esperaReintentoMs, textoErrorSync } from "./sync";
import { Repositorio } from "./repositorio";
import type { ClienteApi, DatosNube, LoteSync, RespuestaSync } from "./api";
import { crearApiLocal } from "./api";
import { filaDeControl, filaDeEpisodio } from "./nube";
import { unControl, unEpisodio, unEvento } from "@core/fixtures";
import type { EventoClinico } from "@core/index";

let n = 0;
const nuevaDb = () => new BaseLocal(`test-${++n}-${Math.random()}`);

/** API de mentira con un "servidor" que deduplica por id, como Apps Script. */
function servidorFalso() {
  type Tabla = Exclude<keyof LoteSync, "paraRce">;
  const paraRce: unknown[] = [];
  const guardado: Record<Tabla, Map<string, Record<string, unknown>>> = {
    episodios: new Map(),
    controles: new Map(),
    eventos: new Map(),
    apk: new Map()
  };
  const estado = { falla: null as string | null, llamadas: 0, llaves: [] as string[], epoca: "", borrados: [] as string[], rce: null as string | null };
  const api: ClienteApi = {
    ...crearApiLocal(),
    local: false,
    async sincronizar(lote): Promise<RespuestaSync> {
      estado.llamadas += 1;
      if (estado.falla) return { ok: false, error: estado.falla, ...(estado.llaves.length ? { llaves: estado.llaves } : {}) };
      if (lote.paraRce) paraRce.push(...lote.paraRce);
      for (const k of Object.keys(guardado) as Tabla[]) {
        for (const fila of lote[k]) if (!guardado[k].has(String(fila["id"]))) guardado[k].set(String(fila["id"]), fila);
      }
      return { ok: true, servidorEn: new Date(2026, 10, 4, 12, 0).toISOString(), ...(estado.rce ? { rce: { estado: estado.rce } } : {}) };
    },
    async leer() {
      const datos: DatosNube = {
        episodios: [...guardado.episodios.values()],
        controles: [...guardado.controles.values()],
        eventos: [...guardado.eventos.values()],
        apk: [...guardado.apk.values()],
        servidorEn: new Date(2026, 10, 4, 12, 0).toISOString(),
        epoca: estado.epoca,
        borrados: estado.borrados
      };
      return { ok: true, datos };
    }
  };
  return { api, guardado, estado, paraRce };
}

describe("esperaReintentoMs", () => {
  it("crece de forma exponencial y se topa en 5 minutos", () => {
    expect(esperaReintentoMs(1)).toBe(2000);
    expect(esperaReintentoMs(2)).toBe(4000);
    expect(esperaReintentoMs(3)).toBe(8000);
    expect(esperaReintentoMs(20)).toBe(300_000);
  });
});

describe("cola de subida", () => {
  let db: BaseLocal;
  let reloj: number;
  beforeEach(() => {
    db = nuevaDb();
    reloj = 1_000_000;
  });

  it("guardar un control lo deja en la base local Y en la cola, juntos", async () => {
    const { api } = servidorFalso();
    const sync = new Sincronizador(db, api, () => reloj);
    const repo = new Repositorio(db, sync);
    await repo.guardarControl(unControl());
    expect(await db.controles.count()).toBe(1);
    expect(await sync.pendientes()).toBe(1);
  });

  it("empujar sube lo pendiente y vacía la cola", async () => {
    const { api, guardado } = servidorFalso();
    const sync = new Sincronizador(db, api, () => reloj);
    await new Repositorio(db, sync).guardarControl(unControl());
    const r = await sync.empujar();
    expect(r.enviados).toBe(1);
    expect(r.pendientes).toBe(0);
    expect(guardado.controles.has("ct-1")).toBe(true);
  });

  it("RCE by Kaptus: el lote lleva el control ya traducido para el RCE, con la cama y sin nombre", async () => {
    const { api, paraRce } = servidorFalso();
    const sync = new Sincronizador(db, api, () => reloj);
    const ep = unEpisodio({ cama: "UCI-05", pidRce: "pid-cinco-0005" });
    await db.episodios.put(ep);
    await new Repositorio(db, sync).guardarControl(unControl({ episodioId: ep.id, fc: 90 }));
    await sync.empujar();
    expect(paraRce).toHaveLength(1);
    expect(paraRce[0]).toMatchObject({ tipo: "CONTROL", cama: 5, datos: { KAP_FC: 90 } });
    expect(JSON.stringify(paraRce)).not.toMatch(/nombre|rut"/i);
  });

  it("RCE by Kaptus: la pauta APK también va traducida para el RCE (evento APK con sus marcas)", async () => {
    const { api, paraRce } = servidorFalso();
    const sync = new Sincronizador(db, api, () => reloj);
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-cuatro-0004" });
    await db.episodios.put(ep);
    await new Repositorio(db, sync).firmarApk({
      id: "apk-sync-1", episodioId: ep.id, turno: "DIA" as never, fecha: "2026-11-28", hora: "09:40",
      registradoEn: new Date(2026, 10, 28, 9, 41).toISOString(), rutAutor: "kine@hsp.cl", siglas: "DM",
      versionPauta: "HSP-APK-1.2-2017", marcas: ["1", "1", "1", "1", "1", "1", "1", "1"], resultado: "CUMPLE", observacion: ""
    });
    await sync.empujar();
    expect(paraRce).toHaveLength(1);
    expect(paraRce[0]).toMatchObject({ tipo: "EVENTO", evento: "APK", cama: 4, datos: { resultado: "CUMPLE", marcas: "1,1,1,1,1,1,1,1" } });
  });

  it("sin conexión conserva todo y reintenta más tarde con espera creciente", async () => {
    const { api, estado } = servidorFalso();
    estado.falla = "SIN_CONEXION";
    const sync = new Sincronizador(db, api, () => reloj);
    await new Repositorio(db, sync).guardarControl(unControl());

    const r1 = await sync.empujar();
    expect(r1.enviados).toBe(0);
    expect(r1.pendientes).toBe(1);
    expect(r1.error).toBe("SIN_CONEXION");

    // Todavía dentro de la espera: no vuelve a llamar al servidor.
    estado.llamadas = 0;
    await sync.empujar();
    expect(estado.llamadas).toBe(0);

    // Pasada la espera, reintenta y esta vez funciona.
    estado.falla = null;
    reloj += esperaReintentoMs(1) + 1;
    const r2 = await sync.empujar();
    expect(r2.enviados).toBe(1);
    expect(r2.pendientes).toBe(0);
  });

  it.each(["OCUPADO_REINTENTAR", "SESION_INVALIDA"])("%s (corte a Django, 7.1 paso 2) no descarta ni bloquea: reintenta con espera creciente hasta que sube", async (codigo) => {
    const { api, estado, guardado } = servidorFalso();
    estado.falla = codigo;
    const sync = new Sincronizador(db, api, () => reloj);
    await new Repositorio(db, sync).guardarControl(unControl());

    // Tres respuestas seguidas del servidor en solo lectura: el registro sigue en la cola, pendiente.
    for (let intento = 1; intento <= 3; intento++) {
      const r = await sync.empujar({ forzar: true });
      expect(r).toMatchObject({ enviados: 0, pendientes: 1, bloqueadas: 0, error: codigo });
      const [e] = await db.cola.toArray();
      expect(e).toMatchObject({ estado: "pendiente", intentos: intento, ultimoError: codigo, proximoIntento: reloj + esperaReintentoMs(intento) });
    }
    expect(esperaReintentoMs(3)).toBeGreaterThan(esperaReintentoMs(1));
    // Mientras espera no insiste.
    estado.llamadas = 0;
    await sync.empujar();
    expect(estado.llamadas).toBe(0);

    // El servidor vuelve (ya en Django): sube y la cola queda vacía.
    estado.falla = null;
    reloj += esperaReintentoMs(3) + 1;
    expect(await sync.empujar()).toMatchObject({ enviados: 1, pendientes: 0, bloqueadas: 0 });
    expect(guardado.controles.size).toBe(1);
    expect(await db.cola.count()).toBe(0);
  });

  it("es idempotente: reenviar lo ya subido no duplica en el servidor", async () => {
    const { api, guardado } = servidorFalso();
    const sync = new Sincronizador(db, api, () => reloj);
    const fila = filaDeControl(unControl());
    await sync.encolar([fila]);
    await sync.empujar();
    await sync.encolar([fila]);
    await sync.empujar();
    expect(guardado.controles.size).toBe(1);
  });

  it("sube en lotes sin perder nada", async () => {
    const { api, guardado } = servidorFalso();
    const sync = new Sincronizador(db, api, () => reloj, 2);
    const repo = new Repositorio(db, sync);
    for (let i = 1; i <= 5; i++) await repo.guardarControl(unControl({ id: `ct-${i}`, numero: i, fc: 80 + i }));
    let r = await sync.empujar();
    expect(r.enviados).toBe(2);
    expect(r.pendientes).toBe(3);
    while (r.pendientes > 0) r = await sync.empujar();
    expect(guardado.controles.size).toBe(5);
  });

  it("si el servidor rechaza por identidad, bloquea y no reintenta (es un defecto, no la red)", async () => {
    const { api, estado } = servidorFalso();
    estado.falla = "PAYLOAD_CON_IDENTIDAD";
    estado.llaves = ["nombre"];
    const sync = new Sincronizador(db, api, () => reloj);
    await new Repositorio(db, sync).guardarControl(unControl());
    const r = await sync.empujar();
    expect(r.bloqueadas).toBe(1);
    expect(r.pendientes).toBe(0);
    expect((await sync.bloqueadas())[0]?.ultimoError).toContain("nombre");
  });
});

describe("episodios por versión (la hoja es append-only)", () => {
  it("guardar un episodio dos veces genera dos versiones con ids distintos", () => {
    const e = unEpisodio();
    const a = filaDeEpisodio(e, 1, new Date(2026, 10, 4, 9));
    const b = filaDeEpisodio(e, 2, new Date(2026, 10, 4, 10));
    expect(a.registroId).not.toBe(b.registroId);
    expect(a.payload["episodioId"]).toBe("ep-1");
  });

  it("al leer, gana la versión más reciente", async () => {
    const db = nuevaDb();
    const { api } = servidorFalso();
    const sync = new Sincronizador(db, api, () => 1);
    const repo = new Repositorio(db, sync, () => new Date(2026, 10, 4, 9));
    await repo.guardarEpisodio(unEpisodio({ viaAereaActual: "TET" }));
    await sync.empujar();

    const db2 = nuevaDb();
    const sync2 = new Sincronizador(db2, api, () => 1);
    const repo2 = new Repositorio(db2, sync2, () => new Date(2026, 10, 4, 10));
    await sync2.traer({ todo: true });
    await repo2.guardarEpisodio({ ...(await db2.episodios.get("ep-1"))!, viaAereaActual: "NATURAL" });
    await sync2.empujar();

    const db3 = nuevaDb();
    await new Sincronizador(db3, api, () => 1).traer({ todo: true });
    expect((await db3.episodios.get("ep-1"))?.viaAereaActual).toBe("NATURAL");
  });

  it("un cambio local todavía sin subir no se pisa al leer una versión más vieja", async () => {
    const db = nuevaDb();
    const { api } = servidorFalso();
    const sync = new Sincronizador(db, api, () => 1);
    const repoViejo = new Repositorio(db, sync, () => new Date(2026, 10, 4, 9));
    await repoViejo.guardarEpisodio(unEpisodio({ transcritoAlma: false }));
    await sync.empujar();

    // Cambio local posterior que aún no se sube.
    const repoNuevo = new Repositorio(db, sync, () => new Date(2026, 10, 4, 11));
    await repoNuevo.marcarTranscrito("ep-1", "11:00");
    await sync.traer({ todo: true });
    expect((await db.episodios.get("ep-1"))?.transcritoAlma).toBe(true);
  });
});

describe("leer lo que subieron los demás", () => {
  it("fusiona controles, eventos y APK sin duplicar y descarta filas corruptas", async () => {
    const { api, guardado } = servidorFalso();
    const dbA = nuevaDb();
    const syncA = new Sincronizador(dbA, api, () => 1);
    const repoA = new Repositorio(dbA, syncA);
    await repoA.guardarControl(unControl());
    await syncA.empujar();
    // Una celda editada a mano que no tiene la forma esperada.
    guardado.controles.set("basura", { id: "basura", episodioId: "ep-1", registradoEn: "x" });

    const dbB = nuevaDb();
    const syncB = new Sincronizador(dbB, api, () => 1);
    const r1 = await syncB.traer({ todo: true });
    expect(r1.controles).toBe(1);
    const r2 = await syncB.traer({ todo: true });
    expect(r2.controles).toBe(0);
    expect(await dbB.controles.count()).toBe(1);
  });
});

describe("sincronizar ahora y el motivo del error", () => {
  it("forzar no espera el reintento; el motivo queda guardado hasta que todo sube", async () => {
    const { api, estado } = servidorFalso();
    const db = nuevaDb();
    let reloj = 1_000;
    const sync = new Sincronizador(db, api, () => reloj);
    await new Repositorio(db, sync).guardarControl(unControl());
    estado.falla = "TOKEN_INVALIDO";
    await sync.ciclo();
    expect(estado.llamadas).toBe(1);
    expect((await db.meta.get(CLAVE_ERROR_SYNC))?.valor).toMatchObject({ error: "TOKEN_INVALIDO" });
    reloj += 500;
    await sync.ciclo();
    expect(estado.llamadas).toBe(1);
    // El error sigue a la vista aunque esta vuelta no intento enviar.
    expect(await db.meta.get(CLAVE_ERROR_SYNC)).toBeDefined();
    await sync.ciclo({ forzar: true });
    expect(estado.llamadas).toBe(2);
    estado.falla = null;
    const r = await sync.ciclo({ forzar: true });
    expect(r.empuje.enviados).toBe(1);
    expect(await sync.pendientes()).toBe(0);
    expect(await db.meta.get(CLAVE_ERROR_SYNC)).toBeUndefined();
  });

  it("el motivo se dice en palabras", () => {
    expect(textoErrorSync("TOKEN_INVALIDO")).toMatch(/llaves nuevas/);
    expect(textoErrorSync("SIN_CONEXION")).toMatch(/servidor/);
    expect(textoErrorSync("RARO")).toBe("Error del servidor (RARO).");
    expect(textoErrorSync("SESION_INVALIDA")).toMatch(/contraseña/);
  });
});

describe("limpiezas hechas en el servidor", () => {
  it("si se limpio todo (cambia la epoca) el equipo vacia su copia y baja de nuevo", async () => {
    const { api, guardado, estado } = servidorFalso();
    const db = nuevaDb();
    const sync = new Sincronizador(db, api, () => 1);
    const repo = new Repositorio(db, sync);
    await repo.guardarEpisodio(unEpisodio());
    await repo.guardarControl(unControl());
    await sync.empujar();
    estado.epoca = "2026-11-01T00:00:00.000Z";
    await sync.traer();
    expect(await db.controles.count()).toBe(1);
    // Se limpio la planilla: el servidor ya no tiene nada y la epoca cambia.
    for (const m of Object.values(guardado)) m.clear();
    estado.epoca = "2026-11-12T10:00:00.000Z";
    await sync.traer();
    expect(await db.episodios.count()).toBe(0);
    expect(await db.controles.count()).toBe(0);
    await sync.traer();
    expect(await db.controles.count()).toBe(0);
  });

  it("un equipo que ya tenia datos y llega despues de la limpieza tambien se vacia", async () => {
    const { api, estado } = servidorFalso();
    const db = nuevaDb();
    const sync = new Sincronizador(db, api, () => 1);
    await new Repositorio(db, sync).guardarEpisodio(unEpisodio());
    await db.cola.clear();
    estado.epoca = "2026-11-12T10:00:00.000Z";
    await sync.traer();
    expect(await db.episodios.count()).toBe(0);
  });

  it("un paciente borrado en el servidor se quita de la copia local y de la cola", async () => {
    const { api, estado } = servidorFalso();
    const db = nuevaDb();
    const sync = new Sincronizador(db, api, () => 1);
    const repo = new Repositorio(db, sync);
    await repo.guardarEpisodio(unEpisodio({ id: "ep-1" }));
    await repo.guardarEpisodio(unEpisodio({ id: "ep-2", cama: "UCI-02" }));
    await repo.guardarControl(unControl({ id: "c1", episodioId: "ep-1" }));
    await repo.guardarControl(unControl({ id: "c2", episodioId: "ep-2" }));
    estado.borrados = ["ep-1"];
    await sync.traer();
    expect((await db.episodios.toArray()).map((e) => e.id)).toEqual(["ep-2"]);
    expect((await db.controles.toArray()).map((c) => c.id)).toEqual(["c2"]);
    expect((await db.cola.toArray()).every((e) => e.payload["episodioId"] !== "ep-1")).toBe(true);
  });
});

describe("eventos que mutan la vía aérea", () => {
  it("una autoextubación deja el episodio con vía natural y sube evento y episodio", async () => {
    const db = nuevaDb();
    const { api } = servidorFalso();
    const sync = new Sincronizador(db, api, () => 1);
    const repo = new Repositorio(db, sync);
    await repo.guardarEpisodio(unEpisodio());
    await sync.empujar();

    const ev = unEvento<Extract<EventoClinico, { tipo: "AUTOEXTUBACION" }>>({ tipo: "AUTOEXTUBACION", dispositivo: "CNAF" });
    const ep = await repo.registrarEvento(ev);
    expect(ep?.viaAereaActual).toBe("NATURAL");
    expect(ep?.calibreVia).toBeNull();
    expect(await sync.pendientes()).toBe(2);
  });

  it("un evento que no toca la vía aérea sube solo el evento", async () => {
    const db = nuevaDb();
    const { api } = servidorFalso();
    const sync = new Sincronizador(db, api, () => 1);
    const repo = new Repositorio(db, sync);
    await repo.guardarEpisodio(unEpisodio());
    await sync.empujar();
    await repo.registrarEvento(unEvento<Extract<EventoClinico, { tipo: "CAMBIO_HMEF" }>>({ tipo: "CAMBIO_HMEF" }));
    expect(await sync.pendientes()).toBe(1);
  });
});

describe("RCE by Kaptus: relleno de lo registrado antes del enlace", () => {
  it("el relleno lleva el episodio del RCE (9-dic-2026: sin él rebotaba como ANTES_DEL_INGRESO)", async () => {
    const { api, paraRce, estado } = servidorFalso();
    estado.rce = "entregado";
    const db = nuevaDb();
    const sync = new Sincronizador(db, api, () => 1_000_000);
    const vinc = unEpisodio({ id: "ep-v", cama: "UCI-02", pidRce: "pid-abc-123" });
    const delRce = unEpisodio({ id: "rce-pid-xyz-789", cama: "UCI-03" });
    await db.episodios.bulkPut([vinc, delRce]);
    await db.controles.bulkPut([unControl({ id: "c-v", episodioId: vinc.id }), unControl({ id: "c-r", episodioId: delRce.id })]);
    expect(await sync.rellenarRce()).toBe(2);
    expect((paraRce as { id: string }[]).find((x) => x.id === "c-v")).toMatchObject({ pid: "pid-abc-123", relleno: true });
    expect((paraRce as { id: string }[]).find((x) => x.id === "c-r")).toMatchObject({ pid: "pid-xyz-789", relleno: true });
  });

  it("una vez por equipo manda los controles y eventos de los pacientes en cama, marcados como relleno y sin equipos", async () => {
    const { api, paraRce, estado } = servidorFalso();
    estado.rce = "entregado";
    let reloj = 1_000_000;
    const db = nuevaDb();
    const sync = new Sincronizador(db, api, () => reloj);
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-cuatro-0004" });
    const alta = unEpisodio({ id: "ep-alta", cama: "UCI-06", activo: false });
    await db.episodios.bulkPut([ep, alta]);
    await db.controles.bulkPut([unControl({ id: "c-1", episodioId: ep.id, fc: 88 }), unControl({ id: "c-2", episodioId: alta.id, fc: 70 })]);
    expect(await sync.rellenarRce()).toBe(1);
    expect(paraRce).toHaveLength(1);
    expect(paraRce[0]).toMatchObject({ id: "c-1", cama: 4, relleno: true });
    expect(paraRce[0]).not.toHaveProperty("equipos");
    reloj += 10 * 3600 * 1000;
    expect(await sync.rellenarRce()).toBe(0);
    expect(paraRce).toHaveLength(1);
  });

  it("con el enlace apagado no se da por hecho, y no se insiste antes de 6 horas", async () => {
    const { api, estado } = servidorFalso();
    estado.rce = "apagado";
    let reloj = 1_000_000;
    const db = nuevaDb();
    const sync = new Sincronizador(db, api, () => reloj);
    const ep = unEpisodio({ pidRce: "pid-x-0001", cama: "UCI-04" });
    await db.episodios.put(ep);
    await db.controles.put(unControl({ id: "c-1", episodioId: ep.id }));
    expect(await sync.rellenarRce()).toBe(0);
    const llamadas = estado.llamadas;
    reloj += 3600 * 1000;
    expect(await sync.rellenarRce()).toBe(0);
    expect(estado.llamadas).toBe(llamadas);
    estado.rce = "entregado";
    reloj += 6 * 3600 * 1000;
    expect(await sync.rellenarRce()).toBe(1);
  });
});

describe("suspensión automática al guardar el control", () => {
  it("guardar un control sin sedantes, después de uno con sedantes, deja el evento y lo sube con el control", async () => {
    const { api } = servidorFalso();
    const db = nuevaDb();
    const sync = new Sincronizador(db, api, () => 1);
    const repo = new Repositorio(db, sync);
    await repo.guardarControl(unControl({ id: "ct-a", registradoEn: "2026-11-23T10:00:00.000Z", infusiones: { fentanilo: { dosis: 1.2, escalon: 2 } } }));
    await repo.guardarControl(unControl({ id: "ct-b", registradoEn: "2026-11-23T11:00:00.000Z", infusiones: {} }));
    const evs = await db.eventos.toArray();
    expect(evs.map((e) => e.tipo)).toEqual(["SUSPENSION_SEDACION"]);
    expect((await db.cola.toArray()).filter((e) => e.tipo === "evento")).toHaveLength(1);
  });
});

describe("la vía aérea no la pisa un teléfono desactualizado (Scarlett, cama 1, 25-nov-2026)", () => {
  it("A intuba; B, con la copia vieja, guarda otra cosa después; los tres teléfonos quedan con TET", async () => {
    const { api } = servidorFalso();
    let t = Date.UTC(2026, 10, 25, 8, 0);
    const reloj = () => t;
    const fecha = () => new Date(t);
    // Los tres teléfonos parten con el paciente en vía natural.
    const telefono = async () => { const db = nuevaDb(); const sync = new Sincronizador(db, api, reloj); return { db, sync, repo: new Repositorio(db, sync, fecha) }; };
    const A = await telefono(), B = await telefono();
    await A.repo.guardarEpisodio(unEpisodio({ id: "ep-1", cama: "UCI-01", viaAereaActual: "NATURAL", calibreVia: null, fijacionCm: null, equipos: [] }));
    await A.sync.empujar();
    await B.sync.traer({ todo: true });
    // A intuba a las 09:00.
    t += 3_600_000;
    await A.repo.registrarEvento(unEvento<EventoClinico>({ id: "ev-intub", episodioId: "ep-1", tipo: "REINTUBACION", via: "TET", calibre: "7.5", fijacionCm: "22", registradoEn: new Date(t).toISOString() } as never));
    await A.sync.empujar();
    // B, sin haber leído, anota a las 09:30 un cambio de equipos: su copia todavía dice «natural».
    t += 1_800_000;
    await B.repo.registrarEvento(unEvento<EventoClinico>({ id: "ev-eq", episodioId: "ep-1", tipo: "CAMBIO_EQUIPOS", equipos: [], registradoEn: new Date(t).toISOString() } as never));
    await B.sync.empujar();
    // Cada uno lee lo de los demás, y llega un tercero que no tenía nada.
    await A.sync.traer({ todo: true });
    await B.sync.traer({ todo: true });
    const C = await telefono(); await C.sync.traer({ todo: true });
    for (const [quien, x] of [["A", A], ["B", B], ["C", C]] as const) {
      expect([quien, (await x.db.episodios.get("ep-1"))?.viaAereaActual]).toEqual([quien, "TET"]);
    }
  });
});

describe("Estadías unidas en el RCE (7-dic-2026)", () => {
  it("los registros de la estadía unida pasan a la que queda, también lo que aún no subía, y la otra sale", async () => {
    const db = nuevaDb();
    const reloj = new Date(2026, 11, 7, 10).getTime();
    let reasignados: { de: string; a: string }[] = [];
    const api: ClienteApi = {
      ...crearApiLocal(), local: false,
      async sincronizar() { return { ok: false, error: "SIN_SENAL" }; },
      async leer() { return { ok: true, datos: { episodios: [], controles: [], eventos: [], apk: [], servidorEn: new Date(reloj).toISOString(), epoca: "", borrados: [], reasignados } }; }
    };
    const sync = new Sincronizador(db, api, () => reloj);
    const repo = new Repositorio(db, sync, () => new Date(reloj));
    await repo.guardarEpisodio(unEpisodio({ id: "orig" }));
    await repo.guardarEpisodio(unEpisodio({ id: "rce-x" }));
    await repo.guardarControl(unControl({ id: "c1", episodioId: "rce-x" }));
    await repo.registrarEvento(unEvento({ tipo: "ASPIRACION", id: "e1", episodioId: "rce-x" } as never));
    reasignados = [{ de: "rce-x", a: "orig" }];
    await sync.traer();
    expect(await db.episodios.get("rce-x")).toBeUndefined();
    expect((await db.controles.get("c1"))?.episodioId).toBe("orig");
    expect((await db.eventos.get("e1"))?.episodioId).toBe("orig");
    const cola = await db.cola.toArray();
    expect(cola.filter((e) => e.payload["episodioId"] === "rce-x")).toEqual([]);
    expect(cola.some((e) => e.registroId === "c1" && e.payload["episodioId"] === "orig")).toBe(true);
    // Se aplica una sola vez.
    await repo.guardarControl(unControl({ id: "c2", episodioId: "orig", fc: 99 }));
    await sync.traer();
    expect((await db.controles.get("c2"))?.episodioId).toBe("orig");
  });
});

describe("lo de un episodio sin vínculo no llega a otro paciente del RCE (13-dic-2026)", () => {
  it("ni controles ni traslados salen solo con la cama; al vincularse van todos, con su pid, una vez", async () => {
    const { api, paraRce, estado, guardado } = servidorFalso();
    estado.rce = "entregado";
    let reloj = 1_000_000;
    const db = nuevaDb();
    const sync = new Sincronizador(db, api, () => reloj);
    const repo = new Repositorio(db, sync);
    const ep = unEpisodio({ id: "ep-duda", cama: "UCI-04" });
    await db.episodios.put(ep);
    await repo.guardarControl(unControl({ id: "c-duda", episodioId: ep.id, fc: 91 }));
    await repo.registrarEvento({ id: "ev-tras", episodioId: ep.id, tipo: "TRASLADO_CAMA", desde: "UCI-04", hasta: "UCI-07", hora: "10:00", registradoEn: new Date(reloj).toISOString(), rutAutor: "kine@hsp.cl" } as never);
    for (let i = 0; i < 3; i++) { await sync.ciclo(); reloj += 3600_000; }
    expect(guardado.controles.has("c-duda")).toBe(true);   // en Kaptus sí queda
    expect(paraRce).toEqual([]);
    estado.rce = "apagado";
    await repo.guardarEpisodio({ ...(await db.episodios.get(ep.id))!, pidRce: "pid-suyo-0001" });
    await sync.ciclo();
    paraRce.length = 0;
    await sync.ciclo();
    expect(paraRce).toEqual([]);   // no insiste en cada ciclo
    estado.rce = "entregado"; reloj += 3600_000;
    await sync.ciclo();
    expect(paraRce).toMatchObject([{ id: "c-duda", pid: "pid-suyo-0001", relleno: true }]);
    paraRce.length = 0; reloj += 3600_000;
    await sync.ciclo();
    expect(paraRce).toEqual([]);
  });

  type Item = { id: string; evento?: string; pid?: string; autor?: string };
  const A = "a@inventado.test", B = "b@inventado.test";
  async function conRetenido(correo: string | null = null) {
    const f = servidorFalso();
    f.estado.rce = "entregado";
    const sesion = { correo };
    f.api.correoSesion = () => sesion.correo;
    const reloj = { t: Date.now() };
    const db = nuevaDb();
    const sync = new Sincronizador(db, f.api, () => reloj.t);
    const repo = new Repositorio(db, sync, () => new Date(reloj.t));
    const ep = unEpisodio({ id: "ep-duda", cama: "UCI-04" });
    await repo.guardarEpisodio(ep);
    await repo.guardarControl(unControl({ id: "c-a", episodioId: ep.id, rutAutor: A, registradoEn: new Date(reloj.t - 60_000).toISOString() }));
    await sync.empujar();
    expect(f.paraRce).toEqual([]);
    const vincular = async (id = ep.id): Promise<void> => repo.guardarEpisodio({ ...(await db.episodios.get(id))!, pidRce: "pid-suyo-0001" });
    return { ...f, sesion, reloj, db, sync, repo, ep, vincular, items: f.paraRce as Item[] };
  }
  const marcas = (db: ReturnType<typeof nuevaDb>) => db.meta.where("clave").startsWith("rceRetenido:").primaryKeys();

  it("vincular y dar el alta enseguida: lo retenido sale antes que el egreso; sin RCE, el alta espera", async () => {
    const s = await conRetenido();
    await s.vincular();
    s.estado.rce = "apagado";
    expect(await s.sync.subirAntesDelAlta(s.ep.id)).toBe("SIN_CONEXION");
    s.estado.rce = "entregado"; s.items.length = 0;
    expect(await s.sync.subirAntesDelAlta(s.ep.id)).toBeNull();
    expect(s.items.map((i) => i.id)).toEqual(["c-a"]);
    expect(await marcas(s.db)).toEqual([]);
  });
  it("también cuando el alta sale por la cola", async () => {
    const s = await conRetenido();
    await s.vincular();
    s.reloj.t += 1000;
    await s.repo.darAlta(s.ep.id, "ALTA", "Medicina", { pid: "pid-suyo-0001", autor: A });
    await s.sync.altaPorLaCola(s.ep.id);
    for (let i = 0; i < 3; i++) await s.sync.empujar({ forzar: true });
    expect(s.items.map((i) => i.evento ?? i.id)).toEqual(["c-a", "EGRESO"]);
  });
  it("lo retenido de otra persona en este teléfono frena el alta y sale cuando ella vuelve", async () => {
    const s = await conRetenido(A);
    s.sesion.correo = B;
    await s.vincular();
    await s.db.cola.clear();   // las fichas no son de nadie: aquí solo importa lo retenido
    expect(await s.sync.subirAntesDelAlta(s.ep.id)).toBe("FALTAN_REGISTROS");
    s.sesion.correo = A;
    expect(await s.sync.subirAntesDelAlta(s.ep.id)).toBeNull();
    expect(s.items).toMatchObject([{ id: "c-a", pid: "pid-suyo-0001" }]);
  });
  it("quien entra en el teléfono sin anotar nada no deja marca: no frena el alta de otro", async () => {
    const f = servidorFalso(); f.estado.rce = "entregado"; f.api.correoSesion = () => A;
    const db = nuevaDb();
    await db.episodios.put(unEpisodio({ id: "ep-duda", cama: "UCI-04" }));
    await db.controles.put(unControl({ id: "c-b", episodioId: "ep-duda", rutAutor: B }));
    await new Sincronizador(db, f.api).rellenarRce();
    expect(await marcas(db)).toEqual([]);
    expect(f.paraRce).toEqual([]);
  });
  it("un alta sin vínculo que se deshace conserva la marca", async () => {
    const s = await conRetenido();
    await s.db.episodios.update(s.ep.id, { activo: false });
    await s.sync.mandarRetenido();
    expect(await marcas(s.db)).toHaveLength(1);
    await s.vincular();
    await s.sync.mandarRetenido();
    expect(s.items.map((i) => i.id)).toEqual(["c-a"]);
  });
  it("una marca de antes de las sesiones: cada persona manda lo suyo", async () => {
    const s = await conRetenido();
    await s.db.controles.put(unControl({ id: "c-b", episodioId: s.ep.id, rutAutor: B }));
    await s.vincular();
    s.sesion.correo = A;
    await s.sync.mandarRetenido();
    expect(s.items.map((i) => i.id)).toEqual(["c-a"]);
    expect(await marcas(s.db)).toEqual([`rceRetenido:${B}:ep-duda`]);
    s.sesion.correo = B;
    await s.sync.mandarRetenido();
    expect(s.items.map((i) => i.id)).toEqual(["c-a", "c-b"]);
  });
  it("si Coordinación une las estadías, la marca pasa a la que queda", async () => {
    const s = await conRetenido();
    await s.repo.guardarEpisodio(unEpisodio({ id: "ep-queda", cama: "UCI-04", pidRce: "pid-suyo-0001" }));
    const leer = s.api.leer.bind(s.api);
    s.api.leer = async (d) => { const r = await leer(d); return r.ok ? { ...r, datos: { ...r.datos, reasignados: [{ de: "ep-duda", a: "ep-queda" }] } } : r; };
    await s.sync.traer();
    expect(await marcas(s.db)).toEqual(["rceRetenido::ep-queda"]);
    await s.sync.mandarRetenido();
    expect(s.items).toMatchObject([{ id: "c-a", pid: "pid-suyo-0001" }]);
  });
});
