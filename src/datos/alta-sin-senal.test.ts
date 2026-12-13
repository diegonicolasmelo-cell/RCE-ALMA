import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { fijarDotacion } from "@core/index";
import type { ItemParaRce } from "@core/index";
import { unControl, unEpisodio } from "@core/fixtures";
import { serializarControlParaNube } from "@core/index";
import { altaEnRce } from "../celular/avisoAltaRce";
import { crearApiLocal } from "./api";
import type { ClienteApi, LoteSync } from "./api";
import { BaseLocal, leerMeta } from "./db";
import { filaDeEpisodio } from "./nube";
import { Repositorio } from "./repositorio";
import { CLAVE_ALTA_NO_ENVIADA, Sincronizador } from "./sync";

/** El alta dada sin señal llega al RCE cuando vuelve la red (13-dic-2026). Todo inventado. */
const A = "kine.a@inventado.test";
const B = "kine.b@inventado.test";
const MED = "medico@inventado.test";
const PID = "pid-inventado-07";
let n = 0;

function armar() {
  const estado = { red: true, sesion: null as string | null, lotes: [] as LoteSync[], deOtros: [] as Record<string, unknown>[], episodios: [] as Record<string, unknown>[], relojServidor: null as number | null, reloj: Date.parse("2026-12-13T12:00:00.000Z") };
  const api: ClienteApi = {
    ...crearApiLocal(), local: false, correoSesion: () => estado.sesion,
    async sincronizar(lote) {
      if (!estado.red) return { ok: false, error: "SIN_CONEXION" };
      // Como Django con la sesión exigida: un ítem para el RCE sin autor, o de otra persona, tumba el lote entero.
      if (estado.sesion !== null && (lote.paraRce ?? []).some((i) => i.autor !== estado.sesion)) return { ok: false, error: "SESION_INVALIDA" };
      estado.lotes.push(lote);
      return { ok: true, servidorEn: "2026-12-13T12:00:00.000Z", rce: { estado: "entregado" } };
    },
    async leer() {
      if (!estado.red) return { ok: false, error: "SIN_CONEXION" };
      return { ok: true, datos: { episodios: estado.episodios, controles: estado.deOtros, eventos: [], apk: [], servidorEn: new Date(estado.relojServidor ?? estado.reloj).toISOString() } };
    }
  };
  const db = new BaseLocal(`alta-${++n}-${Math.random()}`);
  const sync = new Sincronizador(db, api, () => estado.reloj);
  const repo = new Repositorio(db, sync, () => new Date(estado.reloj));
  const egresos = (): ItemParaRce[] => estado.lotes.flatMap((l) => l.paraRce ?? []).filter((i) => i.evento === "EGRESO");
  return { estado, db, sync, repo, egresos };
}

/** El alta como la da la pantalla cuando la vía directa no llega: queda a cargo de la cola. */
async function darSinDirecta(t: ReturnType<typeof armar>, destino = "Medicina", pid = PID): Promise<void> {
  await t.repo.darAlta(ep.id, "ALTA", destino, { pid, autor: A });
  await t.sync.altaPorLaCola(ep.id);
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
    await darSinDirecta(t);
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
    await darSinDirecta(t);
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
    await darSinDirecta(t);
    t.estado.reloj += 1000;
    await t.repo.deshacerAlta(ep.id);
    t.estado.reloj += 1000;
    await darSinDirecta(t, "UTI");
    await t.sync.empujar();
    expect(t.egresos().map((e) => e.datos)).toEqual([{ motivo: "ALTA", destino: "UTI" }]);

    const u = armar();
    await u.db.episodios.put(ep);
    await darSinDirecta(u);
    await u.repo.deshacerAlta(ep.id);
    await u.sync.empujar();
    expect(u.egresos()).toEqual([]);
  });

  it("sin el paciente del RCE no se manda (con solo el número de cama egresaría a quien la ocupe)", async () => {
    const t = armar();
    const { pidRce: _p, ...sinVinculo } = ep;
    await t.db.episodios.put(sinVinculo);
    await darSinDirecta(t, "Medicina", "");
    await t.sync.empujar();
    expect(t.estado.lotes).toHaveLength(1);
    expect(t.egresos()).toEqual([]);
  });

  it("manda el paciente que se tenía a la vista aunque la ficha guardada diga otro", async () => {
    const t = armar();
    await t.db.episodios.put({ ...ep, pidRce: "pid-inventado-99" });
    await darSinDirecta(t);
    await t.sync.empujar();
    expect(t.egresos().map((e) => e["pid" as keyof ItemParaRce])).toEqual([PID]);
  });

  it("los controles que esperaban su reintento van antes que el alta: después el RCE los rechazaría", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await t.repo.guardarControl(unControl({ id: "c-antes", episodioId: ep.id, rutAutor: A }));
    t.estado.red = false;
    for (let i = 0; i < 6; i++) await t.sync.empujar({ forzar: true });
    await darSinDirecta(t);
    t.estado.red = true;
    await t.sync.empujar();
    expect(t.estado.lotes[0]?.paraRce?.map((i) => i.id)).toEqual(["c-antes", "alta-ep-alta"]);
  });
});

describe("cuándo no sale sola", () => {
  it("no sale si pasó más de un turno", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await darSinDirecta(t);
    t.estado.reloj += 12 * 3600_000 + 1000;
    await t.sync.empujar();
    expect(t.estado.lotes).toHaveLength(1);
    expect(t.egresos()).toEqual([]);
  });

  it("no sale si otro equipo siguió registrando a ese paciente después del alta", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await darSinDirecta(t);
    t.estado.reloj += 3600_000;
    t.estado.deOtros = [serializarControlParaNube(unControl({ id: "c-despues", episodioId: ep.id, rutAutor: B, registradoEn: "2026-12-13T12:30:00.000Z" }))];
    await t.sync.empujar();
    expect(await t.db.controles.get("c-despues")).toBeDefined();
    expect(t.estado.lotes.flatMap((l) => l.episodios)).toEqual([]);   // tampoco se cierra en los demás teléfonos
    expect(await t.db.episodios.get(ep.id)).toMatchObject({ activo: true });
    expect(await leerMeta(t.db, CLAVE_ALTA_NO_ENVIADA + ep.id)).toBe("2026-12-13T12:00:00.000Z");
    // Al darla de nuevo el aviso se va, y esta sí sale.
    await darSinDirecta(t);
    expect(await leerMeta(t.db, CLAVE_ALTA_NO_ENVIADA + ep.id)).toBeUndefined();
    await t.sync.empujar();
    expect(t.egresos()).toHaveLength(1);
  });

  it("si otro equipo guardó la ficha después, no sale y queda el aviso; deshacerla aquí no avisa", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await darSinDirecta(t);
    t.estado.episodios = [filaDeEpisodio({ ...ep, tallaCm: 171 }, 9, new Date(t.estado.reloj + 60_000)).payload];
    await t.sync.empujar();
    expect(t.egresos()).toEqual([]);
    expect(await leerMeta(t.db, CLAVE_ALTA_NO_ENVIADA + ep.id)).toBe("2026-12-13T12:00:00.000Z");

    const u = armar();
    await u.db.episodios.put(ep);
    await darSinDirecta(u);
    await u.repo.deshacerAlta(ep.id);
    await u.sync.empujar();
    expect(await leerMeta(u.db, CLAVE_ALTA_NO_ENVIADA + ep.id)).toBeUndefined();
  });

  it("si no se pudo leer el servidor, espera en la cola", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await darSinDirecta(t);
    t.estado.red = false;
    expect((await t.sync.empujar()).error).toBe("SIN_CONEXION");
    expect(await t.sync.pendientes()).toBe(1);
  });

  it("con la hora del teléfono adelantada, va con la del servidor (el RCE rechaza horas futuras)", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    t.estado.relojServidor = t.estado.reloj - 3 * 3600_000;
    await darSinDirecta(t);
    await t.sync.empujar();
    const h = new Date(t.estado.relojServidor);
    expect(t.egresos()[0]?.horaToma.slice(11)).toBe(`${String(h.getHours()).padStart(2, "0")}:${String(h.getMinutes()).padStart(2, "0")}`);
  });
});

describe("la vía directa y la cola, una a la vez", () => {
  it("primero sube los registros del paciente, luego va la directa, y la cola no la repite", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await t.repo.guardarControl(unControl({ id: "c-antes", episodioId: ep.id, rutAutor: A }));
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    let subidosAntes: unknown[] = [];
    const r = await altaEnRce(t.sync, ep.id, async () => {
      subidosAntes = t.estado.lotes.flatMap((l) => l.controles.map((c) => c["id"]));
      await t.sync.empujar({ forzar: true });   // el tic de 30 s en medio de la directa
      expect(t.egresos()).toEqual([]);
      return { ok: true, estado: "egresado" };
    });
    expect(r.ok).toBe(true);
    expect(subidosAntes).toEqual(["c-antes"]);
    await t.sync.empujar();
    expect(t.egresos()).toEqual([]);
    expect(await t.sync.pendientes()).toBe(0);
  });

  it("si la directa no llega, la cola la manda; si el RCE la rechaza, no insiste", async () => {
    for (const [error, veces] of [["SIN_CONEXION", 1], ["RCE_EN_OTRA_CAMA", 0]] as const) {
      const t = armar();
      await t.db.episodios.put(ep);
      await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
      await altaEnRce(t.sync, ep.id, async () => ({ ok: false, error }));
      await t.sync.empujar();
      expect(t.egresos()).toHaveLength(veces);
    }
  });

  it("si la app se cierra antes de que la directa responda, la cola la toma a los dos minutos", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await t.repo.darAlta(ep.id, "ALTA", "Medicina", { pid: PID, autor: A });
    await t.sync.empujar({ forzar: true });
    expect(t.egresos()).toEqual([]);
    t.estado.reloj += 120_000;
    await t.sync.empujar();
    expect(t.egresos()).toHaveLength(1);
  });
});

describe("el alta con sesión exigida (servidor nuevo)", () => {
  it("la sube quien tenga la sesión, firmada por esa sesión; con el médico espera", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await darSinDirecta(t);
    t.estado.sesion = MED;
    await t.sync.empujar({ forzar: true });
    expect(t.estado.lotes).toEqual([]);
    t.estado.sesion = B;
    expect((await t.sync.empujar({ forzar: true })).error).toBeNull();
    expect(t.egresos().map((e) => [e.autor, e["pid" as keyof ItemParaRce]])).toEqual([[B, PID]]);
  });

  it("espera a que suban los registros anteriores de otra persona: después del alta el RCE los rechazaría", async () => {
    const t = armar();
    await t.db.episodios.put(ep);
    await t.repo.guardarControl(unControl({ id: "de-a", episodioId: ep.id, rutAutor: A }));
    await darSinDirecta(t);
    t.estado.sesion = B;
    await t.sync.empujar({ forzar: true });
    expect(t.egresos()).toEqual([]);
    let directas = 0;
    expect(await altaEnRce(t.sync, ep.id, async () => { directas++; return { ok: true, estado: "egresado" }; })).toEqual({ ok: false, error: "FALTAN_REGISTROS" });
    expect(directas).toBe(0);
    t.estado.sesion = A;
    await t.sync.empujar({ forzar: true });
    expect(t.estado.lotes.at(-1)?.paraRce?.map((i) => i.id)).toEqual(["de-a", "alta-ep-alta"]);
  });
});
