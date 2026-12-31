import "fake-indexeddb/auto";
import Dexie from "dexie";
import { describe, expect, it } from "vitest";
import { BaseLocal, guardarMeta } from "./db";
import { contarPorSubir, contarTens, enDireccionAntigua, pasoDelCambio } from "./cambioDireccion";

const ANA = "ana@inventado.test", BETO = "beto@inventado.test";
const fila = (autor: string, estado: "pendiente" | "bloqueada" = "pendiente") => ({
  tipo: "control" as const, registroId: crypto.randomUUID(), payload: { rutAutor: autor }, intentos: 0, creadoEn: 1, proximoIntento: 0, ultimoError: null, estado
});

describe("Kaptus cambió de dirección", () => {
  it("solo en la página de GitHub", () => {
    expect([enDireccionAntigua("diegonicolasmelo-cell.github.io"), enDireccionAntigua("kaptus.kaironda.com"), enDireccionAntigua("localhost")]).toEqual([true, false, false]);
  });
  it("separa lo propio, lo de otra persona, lo rechazado y los ingresos que esperan señal", async () => {
    const db = new BaseLocal("cambio-1");
    await db.cola.bulkAdd([fila(ANA), fila(ANA), fila(BETO), fila(ANA, "bloqueada")]);
    await guardarMeta(db, "ingresoRcePendiente:e1", { autor: ANA });
    await guardarMeta(db, "ingresoRcePendiente:e2", { autor: BETO });
    expect(await contarPorSubir(db, ANA)).toEqual({ mios: 3, deOtros: 2, rechazados: 1 });
    expect(await contarPorSubir(db, null)).toEqual({ mios: 0, deOtros: 5, rechazados: 1 });
  });
  it("cuenta lo de TENS sin crear su base", async () => {
    expect(await contarTens()).toBe(0);
    expect(await Dexie.exists("kaptus-tens")).toBe(false);
    const t = new Dexie("kaptus-tens"); t.version(1).stores({ cola: "++n,id" });
    await t.table("cola").add({ id: "x" }); t.close();
    expect(await contarTens()).toBe(1);
  });
  it("nadie se cambia con algo suyo sin subir o a medio escribir", () => {
    const nada = { mios: 0, deOtros: 0, rechazados: 0 };
    expect(pasoDelCambio({ ...nada, mios: 1 }, false, true)).toBe("subiendo");
    expect(pasoDelCambio({ ...nada, mios: 1 }, false, false)).toBe("sin-senal");
    expect(pasoDelCambio(nada, true, true)).toBe("guardar");
    expect(pasoDelCambio({ ...nada, deOtros: 1 }, false, true)).toBe("otros");
    expect(pasoDelCambio({ ...nada, rechazados: 1 }, false, true)).toBe("otros");
    expect(pasoDelCambio(nada, false, false)).toBe("listo");
  });
});
