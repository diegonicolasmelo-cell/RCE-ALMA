import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { BaseTens, anotar, leerMetaTens } from "./db";
import type { BorradorTens } from "./db";

let n = 0;
const nuevaDb = (): BaseTens => new BaseTens(`kaptus-tens-prueba-db-${++n}-${Math.random()}`);

const borrador = (p: Partial<BorradorTens> = {}): BorradorTens => ({
  pid: "pid-01",
  cama: 1,
  tipo: "PERDIDA",
  horaControl: new Date(2026, 11, 8, 9, 0).toISOString(),
  tempC: null,
  clase: "DIURESIS",
  ml: 150,
  noMedida: null,
  obs: null,
  corrige: null,
  anulado: false,
  motivo: null,
  ...p
});

describe("BaseTens", () => {
  it("se llama kaptus-tens por defecto, nunca upc-pulse", () => {
    const db = new BaseTens();
    expect(db.name).toBe("kaptus-tens");
    db.close();
  });
});

describe("anotar", () => {
  it("deja el registro y su entrada de cola, con id nuevo, sin recepcion y sin revisar", async () => {
    const db = nuevaDb();
    const r = await anotar(db, borrador(), "tens1@ensayo.cl");
    expect(r.id).toMatch(/^[0-9a-f-]{36}$/);
    expect(r.recibidoEn).toBeNull();
    expect(r.revisar).toBe(false);
    expect(r.autor).toBe("tens1@ensayo.cl");
    expect(await db.registros.get(r.id)).toEqual(r);
    const cola = await db.cola.toArray();
    expect(cola).toHaveLength(1);
    expect(cola[0]).toMatchObject({ id: r.id, estado: "pendiente", motivo: null });
  });

  it("guarda registro y cola en una sola transaccion: si la cola falla, no queda el registro", async () => {
    const db = nuevaDb();
    db.cola.hook("creating", () => {
      throw new Error("cola rota");
    });
    await expect(anotar(db, borrador(), "tens1@ensayo.cl")).rejects.toThrow();
    expect(await db.registros.count()).toBe(0);
    expect(await db.cola.count()).toBe(0);
  });

  it("dos anotaciones dan dos ids distintos", async () => {
    const db = nuevaDb();
    const a = await anotar(db, borrador(), "x");
    const b = await anotar(db, borrador(), "x");
    expect(a.id).not.toBe(b.id);
    expect(await leerMetaTens(db, "desde")).toBeUndefined();
  });
});
