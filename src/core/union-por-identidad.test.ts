import { describe, expect, it } from "vitest";
import { unEpisodio } from "./fixtures";
import { camaRce } from "./para-rce";
import { isoDeLocal, reflejoDelRce } from "./reflejo-rce";
import { juntarPorCama, mismoPaciente } from "./camas";
import type { CamaCensoRce } from "./entrega";

/** 13-dic-2026 (Manuel): la hora de ingreso deja de decir que dos pacientes son el mismo. */
const c = (extra: Partial<CamaCensoRce> = {}): CamaCensoRce => ({ cama: 4, ocupada: true, pid: "pid-4-aaaa", ingreso: "2026-12-13 08:00", va: "Natural", vaDesde: "2026-12-13 08:00", ...extra });
const deAqui = unEpisodio({ id: "local-1", cama: "UCI-04", viaAereaActual: "NATURAL", ingresadoEn: isoDeLocal("2026-12-13 09:00")!, viaDesde: isoDeLocal("2026-12-13 09:00")! });
const delRce = unEpisodio({ id: "rce-pid-4-aaaa", pidRce: "pid-4-aaaa", cama: "UCI-04", viaAereaActual: "NATURAL", ingresadoEn: isoDeLocal("2026-12-13 08:00")!, viaDesde: isoDeLocal("2026-12-13 08:00")! });

describe("la hora de ingreso no une pacientes", () => {
  it.each([["1 hora", "2026-12-13 08:00"], ["el mismo minuto", "2026-12-13 09:00"], ["20 días", "2026-11-23 08:00"], ["sin hora", undefined]])("sin vínculo y a %s: se pregunta", (_n, ingreso) => {
    const { ingreso: _, ...sinHora } = c();
    const r = reflejoDelRce([ingreso ? c({ ingreso }) : sinHora], [deAqui], camaRce);
    expect(r).toMatchObject([{ tipo: "PREGUNTAR", ep: { id: "local-1" }, cama: { pid: "pid-4-aaaa" } }]);
  });
  it("sin vínculo junto al vinculado de esa cama: se pregunta por él, no se arma un duplicado", () => {
    expect(reflejoDelRce([c()], [deAqui, delRce], camaRce)).toMatchObject([{ tipo: "PREGUNTAR", ep: { id: "local-1" } }]);
  });
  it("tras el «Sí» (mismo vínculo) son duplicados y se resuelven como siempre", () => {
    expect(reflejoDelRce([c()], [{ ...deAqui, pidRce: "pid-4-aaaa" }, delRce], camaRce)).toMatchObject([{ tipo: "DUPLICADOS" }]);
  });
  it("dos sin vínculo en la cama: se pregunta por cada uno", () => {
    const r = reflejoDelRce([c()], [deAqui, { ...deAqui, id: "local-2" }], camaRce);
    expect(r.map((a) => a.tipo)).toEqual(["PREGUNTAR", "PREGUNTAR"]);
  });
  it("mismoPaciente exige el mismo vínculo", () => {
    expect(mismoPaciente(deAqui, { ...deAqui, id: "local-2" })).toBe(false);
    expect(mismoPaciente(deAqui, delRce)).toBe(false);
    expect(mismoPaciente({ ...deAqui, pidRce: "pid-4-aaaa" }, delRce)).toBe(true);
  });
  it("mientras no se sepa, los registros no se mezclan y ninguno desaparece de la pantalla", () => {
    const fila = (ep: typeof deAqui, h: string) => ({ ep, controles: [{ registradoEn: h }], eventos: [] });
    const r = juntarPorCama([fila(delRce, "2026-12-13T12:00:00Z"), fila(deAqui, "2026-12-13T13:00:00Z")]);
    expect(r.map((x) => [x.ep.id, x.controles.length])).toEqual([["rce-pid-4-aaaa", 1], ["local-1", 1]]);
  });
});
