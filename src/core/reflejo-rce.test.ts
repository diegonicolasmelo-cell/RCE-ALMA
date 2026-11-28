import { describe, expect, it } from "vitest";
import { unEpisodio, unEvento } from "./fixtures";
import { camaRce } from "./para-rce";
import { isoDeLocal, reflejoDelRce } from "./reflejo-rce";
import type { CamaCensoRce } from "./entrega";
import type { EventoClinico } from "./tipos";

const c = (cama: number, extra: Partial<CamaCensoRce> = {}): CamaCensoRce => ({ cama, ocupada: true, pid: `pid-${cama}-aaaa`, ingreso: "2026-11-28 08:00", va: "TOT", vaDesde: "2026-11-28 08:00", ...extra });
const libre = (cama: number): CamaCensoRce => ({ cama, ocupada: false });
const tipos = (a: { tipo: string }[]) => a.map((x) => x.tipo);

describe("Lo hecho en el RCE se refleja en Kaptus (28-nov-2026)", () => {
  it("un ingreso del RCE que aquí no está se crea, una sola vez", () => {
    expect(tipos(reflejoDelRce([c(4)], [], camaRce))).toEqual(["CREAR"]);
    const ya = unEpisodio({ id: "rce-pid-4-aaaa", cama: "UCI-04", activo: false });
    expect(reflejoDelRce([c(4)], [ya], camaRce)).toEqual([]);
  });
  it("un episodio de aquí en esa cama se vincula si las horas calzan; si no, se pregunta", () => {
    const ep = unEpisodio({ cama: "UCI-04", ingresadoEn: isoDeLocal("2026-11-28 09:00")! });
    expect(reflejoDelRce([c(4)], [ep], camaRce)).toMatchObject([{ tipo: "VINCULAR", pid: "pid-4-aaaa" }]);
    const viejo = c(4, { ingreso: "2026-11-20 08:00" });
    expect(tipos(reflejoDelRce([viejo], [ep], camaRce))).toEqual(["PREGUNTAR"]);
  });
  it("vinculado: si el RCE lo dio de alta, se da de alta aquí; si lo cambió de cama, se mueve", () => {
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-4-aaaa", viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    expect(tipos(reflejoDelRce([libre(4)], [ep], camaRce))).toEqual(["EGRESAR"]);
    expect(reflejoDelRce([libre(4), c(9, { pid: "pid-4-aaaa" })], [ep], camaRce)).toMatchObject([{ tipo: "MOVER", cama: "UCI-09" }]);
    // Una lectura que no cubrió su cama no lo da de alta.
    expect(reflejoDelRce([libre(7)], [ep], camaRce)).toEqual([]);
  });
  it("vía aérea: manda el cambio más reciente; uno viejo del RCE no pisa al celular", () => {
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-4-aaaa", viaAereaActual: "NATURAL", viaDesde: isoDeLocal("2026-11-28 10:00")! });
    expect(reflejoDelRce([c(4, { va: "TOT", vaDesde: "2026-11-28 08:00" })], [ep], camaRce)).toEqual([]);
    expect(reflejoDelRce([c(4, { va: "TQT", calibre: "8", vaDesde: "2026-11-28 11:00" })], [ep], camaRce)).toMatchObject([{ tipo: "VIA", via: "TQT", calibre: "8" }]);
  });
  it("sin censo no se hace nada", () => {
    expect(reflejoDelRce([], [unEpisodio({ pidRce: "x" })], camaRce)).toEqual([]);
  });
  it("filtros: una fecha de etiqueta del RCE más nueva se anota aquí; una igual o más vieja, no", () => {
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-4-aaaa", viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    const hme = unEvento<EventoClinico>({ tipo: "CAMBIO_HMEF", episodioId: ep.id, fechaEtiqueta: "2026-11-27" } as never);
    const censo = [c(4, { filtros: { hme: "2026-11-28", tc: "2026-11-26", hepa: "" } })];
    expect(reflejoDelRce(censo, [ep], camaRce, () => [hme])).toMatchObject([{ tipo: "FILTRO", elemento: "HME", fecha: "2026-11-28" }, { tipo: "FILTRO", elemento: "TRACHCARE", fecha: "2026-11-26" }]);
    const igual = [c(4, { filtros: { hme: "2026-11-27" } })];
    expect(reflejoDelRce(igual, [ep], camaRce, () => [hme])).toEqual([]);
  });
});
