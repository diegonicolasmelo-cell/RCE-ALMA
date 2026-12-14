import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { fijarDotacion } from "@core/index";
import type { CamaCensoRce } from "@core/index";
import { unControl, unEpisodio } from "@core/fixtures";
import { crearApiLocal } from "./api";
import type { ClienteApi, LoteSync } from "./api";
import { BaseLocal, guardarMeta } from "./db";
import { Repositorio } from "./repositorio";
import { Sincronizador } from "./sync";
import { aplicarReflejoRce } from "../celular/reflejoRce";

/** Teléfono compartido con sesión exigida (M1 y G1 de la segunda revisión del PR #115). Todo inventado. */
const A = "kine.a@inventado.test";
const B = "kine.b@inventado.test";
const MED = "medico@inventado.test";
let n = 0;

/** Como Django con la sesión exigida: rechaza el lote entero si algo firmado no es de la sesión o le falta autor. */
function armar() {
  const estado = { sesion: null as string | null, lotes: [] as LoteSync[] };
  const api: ClienteApi = {
    ...crearApiLocal(), local: false, correoSesion: () => estado.sesion,
    async sincronizar(lote) {
      const firmados = [...lote.controles, ...lote.apk, ...lote.eventos.filter((e) => e["origen"] !== "RCE")].map((f) => f["rutAutor"]);
      const autores = [...firmados, ...(lote.paraRce ?? []).map((i) => i.autor)];
      if (estado.sesion === null || autores.some((a) => a !== estado.sesion)) return { ok: false, error: "SESION_INVALIDA" };
      if (estado.sesion === MED && lote.episodios.length) return { ok: false, error: "SOLO_LECTURA" };
      estado.lotes.push(lote);
      return { ok: true, servidorEn: "2026-12-12T12:00:00.000Z", rce: { estado: "entregado" } };
    },
    async leer() {
      return { ok: true, datos: { episodios: [], controles: [], eventos: [], apk: [], servidorEn: "2026-12-12T12:00:00.000Z" } };
    }
  };
  const db = new BaseLocal(`compartido-${++n}-${Math.random()}`);
  const sync = new Sincronizador(db, api);
  const ids = (k: "controles" | "episodios" | "eventos") => estado.lotes.flatMap((l) => l[k].map((f) => String(f["id"])));
  return { estado, db, sync, repo: new Repositorio(db, sync), ids };
}

beforeEach(() => void fijarDotacion([
  { correo: A, nombre: "Kine A Inventada", turno: "T1", rol: "KINE_CLINICO" },
  { correo: B, nombre: "Kine B Inventada", turno: "T1", rol: "KINE_CLINICO" },
  { correo: MED, nombre: "Medico Inventado", turno: "", rol: "MEDICO" }
]));

describe("M1: registros de dos personas en la cola", () => {
  it("con la sesión de B sube lo de B; lo de A espera, se cuenta y sube cuando entra A", async () => {
    const t = armar();
    const ep = unEpisodio({ rutTitular: A });
    await t.db.episodios.put(ep);
    t.estado.sesion = A;
    await t.repo.guardarControl(unControl({ id: "de-a", episodioId: ep.id, rutAutor: A, hora: "08:00", registradoEn: "2026-12-12T11:00:00.000Z" }));
    t.estado.sesion = B;
    await t.repo.guardarControl(unControl({ id: "de-b", episodioId: ep.id, rutAutor: B, hora: "10:00", registradoEn: "2026-12-12T13:00:00.000Z" }));
    const r = await t.sync.empujar({ forzar: true });
    expect(r.error).toBeNull();
    expect(t.ids("controles")).toEqual(["de-b"]);
    expect(await t.sync.deOtraPersona()).toBe(1);
    expect((await t.sync.ciclo({ forzar: true })).empuje.error).toBeNull();
    expect(await t.sync.pendientes()).toBe(1);
    t.estado.sesion = A;
    expect(await t.sync.deOtraPersona()).toBe(0);
    await t.sync.empujar({ forzar: true });
    expect(t.ids("controles")).toEqual(["de-b", "de-a"]);
    expect(await t.sync.pendientes()).toBe(0);
  });

  it("muchos registros de A no tapan los de B", async () => {
    const t = armar();
    await t.sync.encolar(Array.from({ length: 60 }, (_, i) => ({ tipo: "control" as const, registroId: `a${i}`, payload: { id: `a${i}`, rutAutor: A } })));
    await t.sync.encolar([{ tipo: "control", registroId: "b", payload: { id: "b", rutAutor: B } }]);
    t.estado.sesion = B;
    await t.sync.empujar();
    expect(t.ids("controles")).toEqual(["b"]);
  });

  it("un cambio de la ficha o un alta los sube cualquiera que escriba, sin cambiar el titular; con el médico esperan", async () => {
    const t = armar();
    const ep = unEpisodio({ id: "ep-alta", pidRce: "pid-inventado", rutTitular: A });
    await t.db.episodios.put(ep);
    await t.repo.guardarEpisodio({ ...ep, tallaCm: 171 });
    await t.repo.darAlta(ep.id, "ALTA");
    t.estado.sesion = MED;
    await t.sync.empujar({ forzar: true });
    expect(t.estado.lotes).toEqual([]);
    expect(await t.sync.bloqueadas()).toEqual([]);
    t.estado.sesion = B;
    await t.sync.empujar({ forzar: true });
    expect(t.estado.lotes[0]?.episodios.map((e) => [e["rutTitular"], e["activo"]])).toEqual([[A, true], [A, false]]);
    expect(await t.sync.pendientes()).toBe(0);
  });

  it("sin sesión en el servidor (Apps Script) va todo junto, como siempre", async () => {
    const t = armar();
    await t.sync.encolar([{ tipo: "control", registroId: "a", payload: { id: "a", rutAutor: A } }, { tipo: "control", registroId: "b", payload: { id: "b", rutAutor: B } }]);
    await t.sync.empujar();
    expect((await t.db.cola.toArray()).map((e) => e.intentos)).toEqual([1, 1]);
    expect(await t.sync.deOtraPersona()).toBe(0);
  });

  it("el relleno hacia el RCE manda solo lo propio, una vez por persona", async () => {
    const t = armar();
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-inventado-04" });
    await t.db.episodios.put(ep);
    await t.db.controles.bulkPut([unControl({ id: "ra", episodioId: ep.id, rutAutor: A }), unControl({ id: "rb", episodioId: ep.id, rutAutor: B })]);
    for (const [quien, id] of [[A, "ra"], [B, "rb"]] as const) {
      t.estado.sesion = quien;
      await t.db.meta.delete("rellenoRce:intento:v2");
      expect(await t.sync.rellenarRce()).toBe(1);
      expect(t.estado.lotes.at(-1)?.paraRce?.map((i) => i.id)).toEqual([id]);
    }
  });
});

it("G1: cama ocupada en el RCE reflejada sola (con su filtro) y un control propio: todo sube", async () => {
  const t = armar();
  t.estado.sesion = A;
  await guardarMeta(t.db, "ultimaLectura", 1);
  const censo = [{ cama: 5, ocupada: true, pid: "pid-inventado", ingreso: "2026-12-11T10:00", va: "TOT", calibre: "7.5", cm: "22", vaDesde: "2026-12-11T10:00", sexo: "F", talla: 160, edad: 50, filtros: { hme: "2026-12-11", tc: "", hepa: "2026-12-11" } }] as unknown as CamaCensoRce[];
  const ahora = new Date("2026-12-12T12:00:00.000Z");
  await aplicarReflejoRce(censo, t.repo, t.db, ahora);
  await aplicarReflejoRce(censo, t.repo, t.db, ahora); // la segunda lectura trae los filtros del episodio ya creado
  expect((await t.db.episodios.get("rce-pid-inventado"))?.rutTitular).toBe("");
  expect((await t.db.eventos.toArray()).length).toBeGreaterThan(0);
  await t.repo.guardarControl(unControl({ id: "propio", episodioId: "rce-pid-inventado", rutAutor: A }));
  expect((await t.sync.empujar({ forzar: true })).error).toBeNull();
  expect(t.ids("controles")).toEqual(["propio"]);
  expect(await t.sync.pendientes()).toBe(0);
});
