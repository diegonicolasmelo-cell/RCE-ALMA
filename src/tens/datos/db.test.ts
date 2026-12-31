import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { BaseTens, anotar, anotarVarios, cambiarMio, leerMetaTens, leerMios } from "./db";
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
  noMedida: null, detalle: null,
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

it("«Mis pacientes» es de cada persona y se agrega o quita por paciente", async () => {
  const db = nuevaDb();
  await cambiarMio(db, "Uno@ensayo.test", "p1");
  await cambiarMio(db, "uno@ensayo.test", "p2");
  await cambiarMio(db, "uno@ensayo.test", "p1");
  expect(await leerMios(db, "uno@ensayo.test")).toEqual(["p2"]);
  expect(await leerMios(db, "dos@ensayo.test")).toEqual([]);
  await db.delete();
});

it("un control se guarda entero o no se guarda", async () => {
  const db = nuevaDb();
  await anotarVarios(db, [borrador(), borrador({ ml: 80 })], "uno@ensayo.test");
  expect([await db.registros.count(), await db.cola.count()]).toEqual([2, 2]);
  const add = db.registros.add.bind(db.registros);
  let n = 0;
  db.registros.add = ((x: never) => (++n === 2 ? Promise.reject(new Error("sin espacio")) : add(x))) as typeof db.registros.add;
  await expect(anotarVarios(db, [borrador(), borrador()], "uno@ensayo.test")).rejects.toThrow();
  expect([await db.registros.count(), await db.cola.count()]).toEqual([2, 2]);
});
