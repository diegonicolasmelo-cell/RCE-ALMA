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
import { aplicarReflejoRce, useReflejoRce } from "./reflejoRce";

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
  it("si alguien ya lo ingresó de nuevo en la app: queda el que tiene registros y no se repite", async () => {
    const t = celular([{ ...orig, pidRce: "pid-4-aaaa" }], [unControl({ id: "c1", episodioId: "local-1" })]);
    await t.sync.traer();
    await aplicarReflejoRce(vacia, t.repo, t.db, t.ahora);
    await en(t, 5).guardarEpisodio({ ...orig, id: "nuevo", pidRce: "pid-4-aaaa" });
    for (let i = 0; i < 4; i++) await aplicarReflejoRce(censo, en(t, 10 + i), t.db, new Date(t.ahora.getTime() + (10 + i) * 60_000));
    expect((await activos(t.db)).map((e) => e.id)).toEqual(["local-1"]);
  });
});
