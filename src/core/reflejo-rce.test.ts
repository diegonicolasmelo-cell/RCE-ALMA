import { describe, expect, it } from "vitest";
import { unEpisodio, unEvento } from "./fixtures";
import { ALTA_DESDE_RCE, DUPLICADO_CERRADO, camaRce } from "./para-rce";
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
  it("6-dic: un paciente con dos episodios activos (los dos con su vínculo) se avisa como DUPLICADOS y no se toca más", () => {
    const orig = unEpisodio({ id: "local-1", cama: "UCI-04", pidRce: "pid-4-aaaa", ingresadoEn: isoDeLocal("2026-11-28 09:00")!, viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    const rep = unEpisodio({ id: "rce-pid-4-aaaa", cama: "UCI-04", viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    const r = reflejoDelRce([c(4)], [orig, rep], camaRce);
    expect(r.map((a) => a.tipo)).toEqual(["DUPLICADOS"]);
    expect(r[0]).toMatchObject({ pid: "pid-4-aaaa", eps: [{ id: "local-1" }, { id: "rce-pid-4-aaaa" }] });
    // Uno sin vínculo puede ser otro paciente: no entra al grupo, se pregunta (el VINCULAR es el del propio rce-<pid>).
    const { pidRce: _, ...otro } = orig;
    expect(reflejoDelRce([c(4)], [otro, rep], camaRce)).toMatchObject([{ tipo: "VINCULAR", ep: { id: "rce-pid-4-aaaa" } }, { tipo: "PREGUNTAR", ep: { id: "local-1" } }]);
  });
  it("6-dic: un rce-<pid> que llegó sin vínculo lo recupera de su id; cerrado el repetido, no se recrea y por el original se pregunta", () => {
    const rep = unEpisodio({ id: "rce-pid-4-aaaa", cama: "UCI-04", viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    expect(reflejoDelRce([c(4)], [rep], camaRce)).toMatchObject([{ tipo: "VINCULAR", ep: { id: "rce-pid-4-aaaa" }, pid: "pid-4-aaaa" }]);
    const orig = unEpisodio({ id: "local-1", cama: "UCI-04", ingresadoEn: isoDeLocal("2026-11-28 09:00")! });
    expect(reflejoDelRce([c(4)], [orig, { ...rep, activo: false }], camaRce)).toMatchObject([{ tipo: "PREGUNTAR", ep: { id: "local-1" } }]);
    expect(tipos(reflejoDelRce([c(4)], [{ ...rep, activo: false }], camaRce))).toEqual([]);
  });
  it("vinculado: si el RCE lo dio de alta, se da de alta aquí; si lo cambió de cama, se mueve", () => {
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-4-aaaa", viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    expect(tipos(reflejoDelRce([libre(4)], [ep], camaRce))).toEqual(["EGRESAR"]);
    expect(reflejoDelRce([libre(4), c(9, { pid: "pid-4-aaaa" })], [ep], camaRce)).toMatchObject([{ tipo: "MOVER", cama: "UCI-09" }]);
    // Una lectura que no cubrió su cama no lo da de alta.
    expect(reflejoDelRce([libre(7)], [ep], camaRce)).toEqual([]);
  });
  it("1-dic: intercambio de camas en el RCE (3↔5): se mueven los dos; si el ocupante se queda, no", () => {
    const x = unEpisodio({ id: "x", cama: "UCI-03", pidRce: "pid-X", viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    const y = unEpisodio({ id: "y", cama: "UCI-05", pidRce: "pid-Y", viaAereaActual: "TET", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    const swap = reflejoDelRce([c(3, { pid: "pid-Y" }), c(5, { pid: "pid-X" })], [x, y], camaRce).filter((a) => a.tipo === "MOVER");
    expect(swap.map((a) => [(a as { ep: { id: string } }).ep.id, (a as { cama: string }).cama])).toEqual([["x", "UCI-05"], ["y", "UCI-03"]]);
    // Y sigue en la 5 según el RCE: X no se mete encima.
    expect(reflejoDelRce([c(5, { pid: "pid-Y" }), c(3, { pid: "pid-X" }), c(7, { pid: "pid-X" })].slice(0, 2), [x, y], camaRce).filter((a) => a.tipo === "MOVER")).toEqual([]);
  });
  it("vía aérea: manda el cambio más reciente; uno viejo del RCE no pisa al celular", () => {
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-4-aaaa", viaAereaActual: "NATURAL", viaDesde: isoDeLocal("2026-11-28 10:00")! });
    expect(reflejoDelRce([c(4, { va: "TOT", vaDesde: "2026-11-28 08:00" })], [ep], camaRce)).toEqual([]);
    expect(reflejoDelRce([c(4, { va: "TQT", calibre: "8", vaDesde: "2026-11-28 11:00" })], [ep], camaRce)).toMatchObject([{ tipo: "VIA", via: "TQT", calibre: "8" }]);
  });
  it("30-nov: tubo corregido en el PC vuelve al celular solo si es más nuevo que su último evento de tubo; los días previos siempre", () => {
    const ep = unEpisodio({ cama: "UCI-04", pidRce: "pid-4-aaaa", viaAereaActual: "TET", calibreVia: "7,5", fijacionCm: "22", viaDesde: isoDeLocal("2026-11-28 08:00")! });
    // El PC corrigió a las 12:00: vuelve al celular.
    expect(reflejoDelRce([c(4, { calibre: "8.0", cm: "24", tsDatosVa: "2026-11-28 12:00" })], [ep], camaRce)).toMatchObject([{ tipo: "DATOS_VIA", calibre: "8.0", cm: "24" }]);
    // Pero si el celular cambió el tubo después (13:00), la corrección vieja del PC no lo pisa.
    const cambio = unEvento({ tipo: "CAMBIO_TUBO", episodioId: ep.id, registradoEn: isoDeLocal("2026-11-28 13:00")!, calibre: "7,5", fijacionCm: "22", motivo: "OTRO" } as never);
    expect(reflejoDelRce([c(4, { calibre: "8.0", cm: "24", tsDatosVa: "2026-11-28 12:00" })], [ep], camaRce, () => [cambio])).toEqual([]);
    // Mismo valor con coma o punto: no hay nada que corregir.
    expect(reflejoDelRce([c(4, { calibre: "7.5", cm: "22", tsDatosVa: "2026-11-28 12:00" })], [ep], camaRce)).toEqual([]);
    // Los días previos a la UCI vienen del PC.
    expect(reflejoDelRce([c(4, { vaPrevDias: 3 })], [ep], camaRce)).toMatchObject([{ tipo: "DATOS_VIA", diasPrevios: 3, calibre: "7,5" }]);
  });
  it("27-dic: egreso deshecho en el RCE: vuelve el mismo episodio, en la cama que tiene hoy", () => {
    const AHORA = new Date(2026, 11, 27, 18, 0);
    const alta = (min: number, destino?: string) => ({ activo: false, egreso: { motivo: "ALTA" as const, en: new Date(AHORA.getTime() - min * 60_000).toISOString(), ...(destino ? { destino } : {}) } });
    const ep = (extra: object) => unEpisodio({ id: "x", cama: "UCI-04", pidRce: "pid-4-aaaa", ...extra });
    const r = (censo: CamaCensoRce[], eps: ReturnType<typeof unEpisodio>[]) => reflejoDelRce(censo, eps, camaRce, () => [], AHORA);
    expect(r([c(4)], [ep(alta(30, ALTA_DESDE_RCE))])).toMatchObject([{ tipo: "REACTIVAR", ep: { id: "x" }, cama: "UCI-04" }]);
    expect(r([libre(4), c(6, { pid: "pid-4-aaaa" })], [ep(alta(30, ALTA_DESDE_RCE))])).toMatchObject([{ tipo: "REACTIVAR", cama: "UCI-06" }]);
    // Recién egresado (censo que pudo leerse antes), alta dada en el celular, repetido cerrado, o la cama libre: no vuelve solo.
    expect(r([c(4)], [ep(alta(1, ALTA_DESDE_RCE))])).toEqual([]);
    expect(r([c(4)], [ep(alta(30, "Domicilio"))])).toEqual([]);
    expect(r([c(4)], [ep(alta(30, DUPLICADO_CERRADO))])).toEqual([]);
    expect(r([libre(4)], [ep(alta(30, ALTA_DESDE_RCE))])).toEqual([]);
    // Manda la última alta: si después se dio en el celular, no.
    expect(r([c(4)], [ep(alta(90, ALTA_DESDE_RCE)), ep({ id: "y", ...alta(30, "Domicilio") })])).toEqual([]);
    // La cama tiene aquí a otro: no se le pone encima. Si es el mismo, ingresado de nuevo mientras tanto (en esa cama o en otra), sigue el nuevo.
    expect(tipos(r([c(4)], [ep(alta(30, ALTA_DESDE_RCE)), unEpisodio({ id: "z", cama: "UCI-04" })]))).toEqual(["PREGUNTAR"]);
    expect(tipos(r([c(4)], [ep(alta(30, ALTA_DESDE_RCE)), ep({ id: "z", viaAereaActual: "TET" })]))).not.toContain("REACTIVAR");
    expect(tipos(r([c(4)], [ep(alta(30, ALTA_DESDE_RCE)), ep({ id: "z", cama: "UCI-06" })]))).not.toContain("REACTIVAR");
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
