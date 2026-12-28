import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { BaseLocal } from "../datos/db";
import { Sincronizador } from "../datos/sync";
import { Repositorio } from "../datos/repositorio";
import { crearApiLocal } from "../datos/api";
import type { ClienteApi, DatosNube } from "../datos/api";
import { filaDeControl, filaDeEpisodio } from "../datos/nube";
import { unControl, unEpisodio } from "@core/fixtures";
import { DUPLICADO_CERRADO, isoDeLocal } from "@core/index";
import type { CamaCensoRce, Episodio } from "@core/index";
import { aplicarReflejoRce, traerDeVuelta, useReflejoRce } from "./reflejoRce";

/**
 * 6-dic-2026, «están todos los pacientes duplicados y sale que no está vinculado»: el vínculo con el RCE no viajaba
 * al servidor y un celular recién instalado reflejaba el censo antes de bajar los episodios. Esto lo reproduce.
 */
let n = 0;
const censo: CamaCensoRce[] = [{ cama: 4, ocupada: true, pid: "pid-4-aaaa", ingreso: "2026-11-28 08:00", va: "TOT", vaDesde: "2026-11-28 08:00" }];
const orig = unEpisodio({ id: "local-1", cama: "UCI-04", ingresadoEn: isoDeLocal("2026-11-28 09:00")!, viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
const rep = unEpisodio({ id: "rce-pid-4-aaaa", cama: "UCI-04", ingresadoEn: isoDeLocal("2026-11-28 08:00")!, viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });

function celular(episodios: Episodio[], controles: ReturnType<typeof unControl>[]) {
  const reloj = new Date(2026, 11, 6, 12, 0).getTime();
  const datos: DatosNube = {
    episodios: episodios.map((e) => filaDeEpisodio(e, 1, new Date(reloj - 3600_000)).payload), controles: controles.map((c) => filaDeControl(c).payload),
    eventos: [], apk: [], servidorEn: new Date(reloj).toISOString(), epoca: "", borrados: []
  };
  const api: ClienteApi = { ...crearApiLocal(), local: false, async sincronizar() { return { ok: true, servidorEn: new Date(reloj).toISOString() }; }, async leer() { return { ok: true, datos }; } };
  const db = new BaseLocal(`reflejo-${++n}-${Math.random()}`);
  const sync = new Sincronizador(db, api, () => reloj);
  return { db, sync, repo: new Repositorio(db, sync, () => new Date(reloj)), ahora: new Date(reloj) };
}
const activos = async (db: BaseLocal) => (await db.episodios.toArray()).filter((e) => e.activo);

describe("Duplicados por el vínculo perdido (6-dic-2026)", () => {
  it("un celular recién instalado no refleja nada antes de su primera bajada (no crea rce-<pid>)", async () => {
    const t = celular([orig], [unControl({ id: "c1", episodioId: "local-1" })]);
    expect(await aplicarReflejoRce(censo, t.repo, t.db, t.ahora)).toBe(0);
    expect(await t.db.episodios.count()).toBe(0);
    await t.sync.traer();
    await aplicarReflejoRce(censo, t.repo, t.db, t.ahora);
    expect((await activos(t.db)).map((e) => [e.id, e.pidRce])).toEqual([["local-1", undefined]]);
    // 13-dic-2026: sin vínculo no se une por la hora; queda la pregunta y no se crea un repetido.
    expect(useReflejoRce.getState().dudas.get("local-1")?.pid).toBe("pid-4-aaaa");
    for (let i = 0; i < 3; i++) await aplicarReflejoRce(censo, t.repo, t.db, t.ahora);
    expect((await activos(t.db)).map((e) => [e.id, e.pidRce])).toEqual([["local-1", undefined]]);
  });
  it("el repetido vacío se cierra (no es egreso para el RCE) y el original queda vinculado", async () => {
    const t = celular([{ ...orig, pidRce: "pid-4-aaaa" }, rep], [unControl({ id: "c1", episodioId: "local-1" })]);
    await t.sync.traer();
    await aplicarReflejoRce(censo, t.repo, t.db, t.ahora);
    expect((await activos(t.db)).map((e) => [e.id, e.pidRce])).toEqual([["local-1", "pid-4-aaaa"]]);
    expect((await t.db.episodios.get("rce-pid-4-aaaa"))?.egreso?.destino).toBe(DUPLICADO_CERRADO);
  });
  it("si los dos tienen registros no se cierra ninguno (se une a mano)", async () => {
    const t = celular([orig, rep], [unControl({ id: "c1", episodioId: "local-1" }), unControl({ id: "c2", episodioId: "rce-pid-4-aaaa" })]);
    await t.sync.traer();
    await aplicarReflejoRce(censo, t.repo, t.db, t.ahora);
    expect((await activos(t.db)).map((e) => e.id).sort()).toEqual(["local-1", "rce-pid-4-aaaa"]);
  });
});

describe("Egreso deshecho en el RCE (27-dic-2026)", () => {
  const vacia: CamaCensoRce[] = [{ cama: 4, ocupada: false }];
  const en = (t: ReturnType<typeof celular>, min: number) => new Repositorio(t.db, t.sync, () => new Date(t.ahora.getTime() + min * 60_000));
  it("vuelve el mismo episodio con sus controles, y el cambio sale hacia los demás teléfonos", async () => {
    const t = celular([{ ...orig, pidRce: "pid-4-aaaa" }], [unControl({ id: "c1", episodioId: "local-1" })]);
    await t.sync.traer();
    await aplicarReflejoRce(vacia, t.repo, t.db, t.ahora);
    expect(await activos(t.db)).toEqual([]);
    const luego = new Date(t.ahora.getTime() + 10 * 60_000);
    await aplicarReflejoRce(censo, en(t, 10), t.db, luego);
    const a = await activos(t.db);
    expect(a.map((e) => [e.id, e.cama, e.egreso])).toEqual([["local-1", "UCI-04", undefined]]);
    expect(await t.db.controles.where("episodioId").equals("local-1").count()).toBe(1);
    expect((await t.db.cola.toArray()).at(-1)?.payload).toMatchObject({ activo: true, cama: "UCI-04" });
    for (let i = 0; i < 3; i++) await aplicarReflejoRce(censo, en(t, 11 + i), t.db, new Date(luego.getTime() + (1 + i) * 60_000));
    expect((await activos(t.db)).map((e) => e.id)).toEqual(["local-1"]);
  });
  it("si alguien ya lo ingresó de nuevo en la app: sigue ese y no se repite", async () => {
    const t = celular([{ ...orig, pidRce: "pid-4-aaaa" }], [unControl({ id: "c1", episodioId: "local-1" })]);
    await t.sync.traer();
    await aplicarReflejoRce(vacia, t.repo, t.db, t.ahora);
    await en(t, 5).guardarEpisodio({ ...orig, id: "nuevo", pidRce: "pid-4-aaaa" });
    for (let i = 0; i < 4; i++) await aplicarReflejoRce(censo, en(t, 10 + i), t.db, new Date(t.ahora.getTime() + (10 + i) * 60_000));
    expect((await activos(t.db)).map((e) => e.id)).toEqual(["nuevo"]);
  });
});

describe("Egreso deshecho: lo que encontró la revisión del PR 211 (27-dic-2026)", () => {
  const MIN = 60_000;
  const T0 = new Date(2026, 11, 6, 12, 0).getTime();
  const ocupa = (cama: number): CamaCensoRce[] => [4, 6].map((c) => (c === cama ? { cama: c, ocupada: true, pid: "p4", va: "TOT" } : { cama: c, ocupada: false }));
  const A = unEpisodio({ id: "A", cama: "UCI-04", pidRce: "p4", viaAereaActual: "TET" });
  /** Un teléfono con reloj propio y una nube a la que «los demás» le agregan versiones. */
  function telefono() {
    let reloj = T0;
    let sinRed = false;
    const datos = { episodios: [filaDeEpisodio(A, 1, new Date(T0 - 60 * MIN)).payload], controles: [filaDeControl(unControl({ id: "c1", episodioId: "A" })).payload], eventos: [], apk: [], servidorEn: new Date(T0).toISOString(), epoca: "", borrados: [] } as DatosNube;
    const api: ClienteApi = { ...crearApiLocal(), local: false, async sincronizar() { return { ok: true, servidorEn: new Date(reloj).toISOString() }; }, async leer() { return sinRed ? { ok: false, error: "SIN_CONEXION" } : { ok: true, datos }; } };
    const db = new BaseLocal(`vuelta-${Math.random()}`);
    const sync = new Sincronizador(db, api, () => reloj);
    const repo = new Repositorio(db, sync, () => new Date(reloj));
    return {
      db, sync, repo, a: (m: number) => { reloj = T0 + m * MIN; }, red: (hay: boolean) => { sinRed = !hay; },
      otro: (e: Episodio, m: number) => { (datos.episodios as unknown[]).push(filaDeEpisodio(e, 9, new Date(T0 + m * MIN)).payload); },
      censo: (c: CamaCensoRce[], pedidoMin?: number) => aplicarReflejoRce(c, repo, db, new Date(reloj), pedidoMin === undefined ? undefined : new Date(T0 + pedidoMin * MIN))
    };
  }
  const donde = async (db: BaseLocal) => (await activos(db)).map((e) => `${e.id}@${e.cama}`).sort();
  const egresado = async () => { const t = telefono(); await t.sync.traer(); await t.censo(ocupa(0)); expect(await donde(t.db)).toEqual([]); return t; };
  const alta = (m: number, destino = "Domicilio"): Episodio => ({ ...A, activo: false, egreso: { motivo: "ALTA", en: new Date(T0 + m * MIN).toISOString(), destino } });

  it("si el reingresado ya tiene controles sigue ese, solo, y sigue los cambios de cama del RCE", async () => {
    const t = await egresado();
    t.a(5); await t.repo.guardarEpisodio({ ...A, id: "B" });
    await t.db.controles.add(unControl({ id: "c2", episodioId: "B" }));
    for (const m of [10, 13, 16]) { t.a(m); await t.censo(ocupa(4)); }
    expect(await donde(t.db)).toEqual(["B@UCI-04"]);
    t.a(20); await t.censo(ocupa(6));
    expect(await donde(t.db)).toEqual(["B@UCI-06"]);
  });
  it("si el reingresado recibe su primer control después de deshacerse el egreso, tampoco quedan dos", async () => {
    const t = await egresado();
    t.a(5); await t.repo.guardarEpisodio({ ...A, id: "B" });
    t.a(10); await t.censo(ocupa(4));
    await t.db.controles.add(unControl({ id: "c2", episodioId: "B" }));
    t.a(13); await t.censo(ocupa(4));
    expect(await donde(t.db)).toEqual(["B@UCI-04"]);
    t.a(20); await t.censo(ocupa(6));
    expect(await donde(t.db)).toEqual(["B@UCI-06"]);
  });
  it("un censo viejo no egresa a quien ingresó después de pedirlo", async () => {
    const t = telefono(); await t.sync.traer();
    t.a(10); await t.censo(ocupa(0), 5);
    expect(await donde(t.db)).toEqual(["A@UCI-04"]);
  });
  it("un teléfono que estuvo dormido no pisa lo que otro cambió después de reabrirlo", async () => {
    const t = await egresado();
    t.otro({ ...A, rutTitular: "NUEVO" }, 60);
    const enCola = await t.db.cola.count();
    t.a(180); await t.censo(ocupa(4));
    expect(await t.db.episodios.get("A")).toMatchObject({ activo: true, rutTitular: "NUEVO" });
    expect(await t.db.cola.count()).toBe(enCola);
  });
  it("ni revive a quien otro dio de alta después en su celular", async () => {
    const t = await egresado();
    t.otro(alta(60), 60);
    t.a(180); await t.censo(ocupa(4));
    expect(await donde(t.db)).toEqual([]);
  });
  it("sin conexión no reabre; al volver la red, sí", async () => {
    const t = await egresado();
    t.red(false); t.a(10); await t.censo(ocupa(4));
    expect(await donde(t.db)).toEqual([]);
    t.red(true); t.a(13); await t.censo(ocupa(4));
    expect(await donde(t.db)).toEqual(["A@UCI-04"]);
  });
  it("un censo pedido antes del egreso y procesado tarde no revive a nadie", async () => {
    const t = await egresado();
    t.a(30); await t.censo(ocupa(4), -1);
    expect(await donde(t.db)).toEqual([]);
    await t.censo(ocupa(4), 29);
    expect(await donde(t.db)).toEqual(["A@UCI-04"]);
  });
  it("deshacerAlta no toca un alta distinta de la que se quiso deshacer", async () => {
    const t = await egresado();
    expect(await t.repo.deshacerAlta("A", "UCI-04", "otra hora")).toBe(false);
    expect(await donde(t.db)).toEqual([]);
  });

  describe("«Traer de vuelta»", () => {
    const MOSTRADA = new Date(T0).toISOString();
    const dadoDeAlta = async () => { const t = telefono(); await t.sync.traer(); await t.repo.darAlta("A", "ALTA", "Domicilio"); t.a(30); return t; };
    it("vuelve el mismo episodio, en la cama del RCE", async () => {
      const t = await dadoDeAlta();
      expect(await traerDeVuelta(t.repo, t.db, "p4", "UCI-06", MOSTRADA)).toBe("OK");
      expect(await donde(t.db)).toEqual(["A@UCI-06"]);
    });
    it("si mientras se leía la pregunta otro teléfono le dio un alta nueva, esa no se deshace", async () => {
      const t = await dadoDeAlta();
      t.otro({ ...A, activo: true }, 10);
      t.otro(alta(20, "Traslado"), 20);
      const enCola = await t.db.cola.count();
      expect(await traerDeVuelta(t.repo, t.db, "p4", "UCI-04", MOSTRADA)).toBe("NO_ESTA");
      expect(await t.db.episodios.get("A")).toMatchObject({ activo: false, egreso: { destino: "Traslado" } });
      expect(await t.db.cola.count()).toBe(enCola);
      expect(await traerDeVuelta(t.repo, t.db, "p4", "UCI-04", new Date(T0 + 20 * MIN).toISOString())).toBe("OK");
    });
    it("dice por qué no pudo: sin conexión, otro en la cama, ya activo o no está", async () => {
      const t = await dadoDeAlta();
      expect(await traerDeVuelta(t.repo, t.db, "", "UCI-04", MOSTRADA)).toBe("NO_ESTA");
      expect(await traerDeVuelta(t.repo, t.db, "desconocido", "UCI-04", MOSTRADA)).toBe("NO_ESTA");
      t.red(false);
      expect(await traerDeVuelta(t.repo, t.db, "p4", "UCI-04", MOSTRADA)).toBe("SIN_CONEXION");
      t.red(true);
      await t.repo.guardarEpisodio(unEpisodio({ id: "Z", cama: "UCI-04", pidRce: "otro" }));
      expect(await traerDeVuelta(t.repo, t.db, "p4", "UCI-04", MOSTRADA)).toBe("CAMA_OCUPADA");
      expect(await donde(t.db)).toEqual(["Z@UCI-04"]);
      await t.repo.guardarEpisodio({ ...A, id: "B", cama: "UCI-06" });
      expect(await traerDeVuelta(t.repo, t.db, "p4", "UCI-06", MOSTRADA)).toBe("YA_ACTIVO");
    });
  });
});
