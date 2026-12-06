import { describe, expect, it } from "vitest";
import { camasDuplicadas, unEpisodioPorCama } from "./camas";

const ep = (id: string, cama: string, ingresadoEn?: string) => ({ id, cama, ...(ingresadoEn ? { ingresadoEn } : {}) });

describe("un paciente por cama", () => {
  it("sin duplicados deja todo igual y en el mismo orden", () => {
    const l = [ep("a", "UCI-01"), ep("b", "UCI-02"), ep("c", "UCI-03")];
    expect(unEpisodioPorCama(l).map((e) => e.id)).toEqual(["a", "b", "c"]);
    expect(camasDuplicadas(l)).toEqual([]);
  });

  it("con dos ingresos activos en la misma cama queda el mas reciente", () => {
    const l = [ep("a", "UCI-01"), ep("nuevo", "UCI-02", "2026-12-06T10:00:00Z"), ep("viejo", "UCI-02", "2026-12-01T10:00:00Z"), ep("c", "UCI-03")];
    expect(unEpisodioPorCama(l).map((e) => e.id)).toEqual(["a", "nuevo", "c"]);
    expect(camasDuplicadas(l)).toEqual(["UCI-02"]);
  });

  it("«siguiente» desde la cama duplicada pasa a otra cama, no al mismo paciente", () => {
    const l = unEpisodioPorCama([ep("a", "UCI-05"), ep("a-dup", "UCI-05"), ep("b", "UCI-06")]);
    const i = l.findIndex((e) => e.cama === "UCI-05");
    expect(l[i + 1]?.cama).toBe("UCI-06");
  });

  it("a igual ingreso queda el ultimo de la lista (como la tarjeta de la cama)", () => {
    expect(unEpisodioPorCama([ep("x", "UCI-04"), ep("y", "UCI-04")]).map((e) => e.id)).toEqual(["y"]);
  });
});
