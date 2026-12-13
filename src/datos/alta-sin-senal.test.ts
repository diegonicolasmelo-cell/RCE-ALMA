import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { fijarDotacion } from "@core/index";
import type { ItemParaRce } from "@core/index";
import { unControl, unEpisodio } from "@core/fixtures";
import { crearApiLocal } from "./api";
import type { ClienteApi, LoteSync } from "./api";
import { BaseLocal } from "./db";
import { Repositorio } from "./repositorio";
import { Sincronizador } from "./sync";

/** El alta dada sin señal llega al RCE cuando vuelve la red (13-dic-2026). Todo inventado. */
const A = "kine.a@inventado.test";
const B = "kine.b@inventado.test";
const MED = "medico@inventado.test";
const PID = "pid-inventado-07";
let n = 0;

function armar() {
  const estado = { red: true, sesion: null as string | null, lotes: [] as LoteSync[], reloj: Date.parse("2026-12-13T12:00:00.000Z") };
  const api: ClienteApi = {
    ...crearApiLocal(), local: false, correoSesion: () => estado.sesion,
    async sincronizar(lote) {
      if (!estado.red) return { ok: false, error: "SIN_CONEXION" };
      // Como Django con la sesión exigida: un ítem para el RCE sin autor, o de otra persona, tumba el lote entero.
      if (estado.sesion !== null && (lote.paraRce ?? []).some((i) => i.autor !== estado.sesion)) return { ok: false, error: "SESION_INVALIDA" };
      estado.lotes.push(lote);
      return { ok: true, servidorEn: "2026-12-13T12:00:00.000Z", rce: { estado: "entregado" } };
    }
  };
  const db = new BaseLocal(`alta-${++n}-${Math.random()}`);
  const sync = new Sincronizador(db, api, () => estado.reloj);
  const repo = new Repositorio(db, sync, () => new Date(estado.reloj));
  const egresos = (): ItemParaRce[] => estado.lotes.flatMap((l) => l.paraRce ?? []).filter((i) => i.evento === "EGRESO");
  return { estado, db, sync, repo, egresos };
}

const ep = unEpisodio({ id: "ep-alta", cama: "UCI-07", pidRce: PID, rutTitular: A });

beforeEach(() => void fijarDotacion([
  { correo: A, nombre: "Kine A Inventada", turno: "T1", rol: "KINE_CLINICO" },
  { correo: B, nombre: "Kine B Inventada", turno: "T1", rol: "KINE_CLINICO" },
  { correo: MED, nombre: "Medico Inventado", turno: "", rol: "MEDICO" }
]));

describe("el alta sin señal", () => {
  it("queda en la cola y, al volver la red, va al RCE una sola vez con el paciente que se tenía a la vista", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    t.estado.red = false;
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    expect((await t.sync.empujar()).error).toBe("SIN_CONEXION");
    t.estado.red = true;
    await t.sync.empujar({ forzar: true });
    await t.sync.empujar({ forzar: true });
    expect(t.egresos()).toEqual([expect.objectContaining({ id: "alta-ep-alta", cama: 7, pid: PID, autor: A, datos: { motivo: "ALTA", destino: "Medicina" } })]);
    expect(await t.sync.pendientes()).toBe(0);
  });

  it("los cambios de la ficha que esperaban junto al alta no la repiten", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await t.repo.guardarEpisodio({ ...ep, tallaCm: 171 });
    t.estado.reloj += 1000;
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    await t.sync.empujar();
    expect(t.egresos()).toHaveLength(1);
  });

  it("guardar después la ficha del paciente ya egresado (hoja APK archivada en el PC) no vuelve a pedir el alta", async () => {
    const t = armar();
    await t.db.episodios.put({ ...ep, activo: false, egreso: { motivo: "ALTA", en: "2026-12-13T11:00:00.000Z", destino: "Medicina" } });
    await t.repo.guardarEpisodio({ ...(await t.db.episodios.get(ep.id))!, apkArchivada: "firma" });
    await t.sync.empujar();
    expect(t.estado.lotes).toHaveLength(1);
    expect(t.egresos()).toEqual([]);
  });

  it("un alta deshecha antes de subir no egresa a nadie; si se vuelve a dar, va una sola", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    t.estado.reloj += 1000;
    await t.repo.deshacerAlta(ep.id);
    t.estado.reloj += 1000;
    await t.repo.darAlta(ep.id, "ALTA", "UTI", { pid: PID, autor: A });
    await t.sync.empujar();
    expect(t.egresos().map((e) => e.datos)).toEqual([{ motivo: "ALTA", destino: "UTI" }]);

    const u = armar();
    await u.db.episodios.put(ep);
    await u.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    await u.repo.deshacerAlta(ep.id);
    await u.sync.empujar();
    expect(u.egresos()).toEqual([]);
  });

  it("sin el paciente del RCE no se manda (con solo el número de cama egresaría a quien la ocupe)", async () => {
    const t = armar();
    const { pidRce: _p, ...sinVinculo } = ep;
    await t.db.episodios.put(sinVinculo);
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: "", autor: A });
    await t.sync.empujar();
    expect(t.estado.lotes).toHaveLength(1);
    expect(t.egresos()).toEqual([]);
  });

  it("manda el paciente que se tenía a la vista aunque la ficha guardada diga otro", async () => {
    const t = armar();
    await t.db.episodios.put({ ...ep, pidRce: "pid-inventado-99" });
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    await t.sync.empujar();
    expect(t.egresos().map((e) => e["pid" as keyof ItemParaRce])).toEqual([PID]);
  });

  it("los controles que esperaban su reintento van antes que el alta: después el RCE los rechazaría", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await t.repo.guardarControl(unControl({ id: "c-antes", episodioId: ep.id, rutAutor: A }));
    t.estado.red = false;
    for (let i = 0; i < 6; i++) await t.sync.empujar({ forzar: true });
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    t.estado.red = true;
    await t.sync.empujar();
    expect(t.estado.lotes[0]?.paraRce?.map((i) => i.id)).toEqual(["c-antes", "alta-ep-alta"]);
  });
});

it("si el RCE ya la confirmó por la vía directa, la cola sube la ficha y no la pide de nuevo", async () => {
  const t = armar();
  await t.db.episodios.put(ep);
  await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
  await t.sync.altaConfirmada(ep.id);
  await t.sync.empujar();
  expect(t.estado.lotes[0]?.episodios).toHaveLength(1);
  expect(t.egresos()).toEqual([]);
});

describe("el alta con sesión exigida (servidor nuevo)", () => {
  it("la sube quien tenga la sesión, firmada por esa sesión; con el médico espera", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    t.estado.sesion = MED;
    await t.sync.empujar({ forzar: true });
    expect(t.estado.lotes).toEqual([]);
    t.estado.sesion = B;
    expect((await t.sync.empujar({ forzar: true })).error).toBeNull();
    expect(t.egresos().map((e) => [e.autor, e["pid" as keyof ItemParaRce]])).toEqual([[B, PID]]);
  });
});
