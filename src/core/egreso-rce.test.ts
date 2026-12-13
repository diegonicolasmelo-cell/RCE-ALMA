import { describe, expect, it } from "vitest";
import { ALTA_DESDE_RCE, egresoParaRce } from "./para-rce";
import { altasSinReflejo } from "./reflejo-rce";
import type { CamaCensoRce } from "./entrega";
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

describe("altas que el RCE todavía no refleja (13-dic-2026)", () => {
  const en = "2026-12-13T12:00:00.000Z";
  const ahora = new Date("2026-12-13T12:30:00.000Z");
  const censo = [{ cama: 7, ocupada: true, pid: "pid-inventado" }] as unknown as CamaCensoRce[];
  const dado = unEpisodio({ id: "e7", cama: "UCI-07", pidRce: "pid-inventado", activo: false, egreso: { motivo: "ALTA", en, destino: "Medicina" } });
  it("avisa en la cama donde el RCE lo tiene", () => expect([...altasSinReflejo(censo, [dado], ahora)]).toEqual([["UCI-07", en]]));
  it("no avisa recién dada, con otro paciente en la cama, si sigue activo aquí o si el alta vino del RCE", () => {
    expect(altasSinReflejo(censo, [dado], new Date("2026-12-13T12:01:00.000Z")).size).toBe(0);
    expect(altasSinReflejo([{ ...censo[0]!, pid: "otro-inventado" }], [dado], ahora).size).toBe(0);
    expect(altasSinReflejo(censo, [dado, unEpisodio({ id: "e8", pidRce: "pid-inventado" })], ahora).size).toBe(0);
    expect(altasSinReflejo(censo, [{ ...dado, egreso: { ...dado.egreso!, destino: ALTA_DESDE_RCE } }], ahora).size).toBe(0);
  });
});
