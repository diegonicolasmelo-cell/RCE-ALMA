import { describe, expect, it } from "vitest";
import { iso, reg } from "./prueba-util";
import { vigentes } from "./vigentes";

const ids = (rs: readonly { id: string }[]): string[] => rs.map((r) => r.id).sort();

describe("vigentes", () => {
  it("sin correcciones deja todo", () => {
    expect(ids(vigentes([reg({ id: "a" }), reg({ id: "b" })]))).toEqual(["a", "b"]);
  });

  it("una correccion reemplaza al original", () => {
    const r = vigentes([reg({ id: "a", ml: 350 }), reg({ id: "a2", corrige: "a", ml: 150 })]);
    expect(ids(r)).toEqual(["a2"]);
  });

  it("una cadena de dos correcciones resuelve al ultimo eslabon", () => {
    const r = vigentes([
      reg({ id: "a", ml: 350 }),
      reg({ id: "a2", corrige: "a", ml: 150 }),
      reg({ id: "a3", corrige: "a2", ml: 250 })
    ]);
    expect(ids(r)).toEqual(["a3"]);
  });

  it("una anulacion hace desaparecer la cadena", () => {
    const r = vigentes([
      reg({ id: "a" }),
      reg({ id: "a2", corrige: "a", ml: 150 }),
      reg({ id: "x", corrige: "a2", anulado: true, ml: null, motivo: "error" })
    ]);
    expect(r).toEqual([]);
  });

  it("un registro anulado sin a quien anular no queda vigente", () => {
    expect(vigentes([reg({ id: "x", anulado: true, ml: null })])).toEqual([]);
  });

  it("dos correcciones rivales: vale la de recibidoEn mayor", () => {
    const r = vigentes([
      reg({ id: "a", recibidoEn: iso(8, 9) }),
      reg({ id: "b1", corrige: "a", ml: 111, recibidoEn: iso(8, 10, 5) }),
      reg({ id: "b2", corrige: "a", ml: 222, recibidoEn: iso(8, 10, 1) })
    ]);
    expect(ids(r)).toEqual(["b1"]);
  });

  it("una correccion sin recibidoEn gana a cualquiera recibida", () => {
    const r = vigentes([
      reg({ id: "a" }),
      reg({ id: "b1", corrige: "a", recibidoEn: iso(8, 23) }),
      reg({ id: "b2", corrige: "a", recibidoEn: null })
    ]);
    expect(ids(r)).toEqual(["b2"]);
  });

  it("empate de recibidoEn se decide por id", () => {
    const r = vigentes([
      reg({ id: "a" }),
      reg({ id: "z", corrige: "a", recibidoEn: iso(8, 10) }),
      reg({ id: "m", corrige: "a", recibidoEn: iso(8, 10) })
    ]);
    expect(ids(r)).toEqual(["z"]);
  });

  it("si la rival ganadora es una anulacion, la cadena desaparece", () => {
    const r = vigentes([
      reg({ id: "a" }),
      reg({ id: "b1", corrige: "a", ml: 50, recibidoEn: iso(8, 10) }),
      reg({ id: "b2", corrige: "a", anulado: true, ml: null, recibidoEn: iso(8, 11) })
    ]);
    expect(r).toEqual([]);
  });

  it("una correccion que apunta a un id ausente cuenta como raiz", () => {
    expect(ids(vigentes([reg({ id: "b", corrige: "no-esta" })]))).toEqual(["b"]);
  });

  it("un ciclo no cuelga ni suma", () => {
    expect(vigentes([reg({ id: "a", corrige: "b" }), reg({ id: "b", corrige: "a" })])).toEqual([]);
  });

  it("no muta la entrada", () => {
    const entrada = Object.freeze([reg({ id: "a" }), reg({ id: "a2", corrige: "a" })]);
    expect(() => vigentes(entrada)).not.toThrow();
  });
});
