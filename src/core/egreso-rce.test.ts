import { describe, expect, it } from "vitest";
import { ALTA_DESDE_RCE, egresoParaRce } from "./para-rce";
import { unEpisodio } from "./fixtures";

describe("el alta del celular va al RCE (2-dic-2026)", () => {
  const ep = unEpisodio({ cama: "UCI-07" });
  it("un episodio activo no manda nada", () => expect(egresoParaRce(ep)).toBeNull());
  it("dado de alta en el celular manda EGRESO con el motivo y el destino", () => {
    const it2 = egresoParaRce({ ...ep, activo: false, egreso: { motivo: "ALTA", en: "2026-12-02T12:00:00.000Z", destino: "Medicina" } });
    expect(it2?.evento).toBe("EGRESO");
    expect(it2?.cama).toBe(7);
    expect(it2?.datos).toEqual({ motivo: "ALTA", destino: "Medicina" });
  });
  it("si el alta vino del RCE, no se devuelve", () =>
    expect(egresoParaRce({ ...ep, activo: false, egreso: { motivo: "ALTA", en: "2026-12-02T12:00:00.000Z", destino: ALTA_DESDE_RCE } })).toBeNull());
});
