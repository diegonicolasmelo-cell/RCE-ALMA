import { describe, expect, it } from "vitest";
import { unEvento } from "./fixtures";
import { vigenciaFiltros } from "./filtros";
import { exigeRevision, fechasCorregidas, filtrosPorRevisar, hallazgosNoSeVe, hallazgosPendientes, hallazgosSugeridos, problemaRespuesta, rondaDelTurno } from "./ronda";
import type { EventoClinico } from "./tipos";

const en = (d: number, h: number) => new Date(2026, 10, d, h, 0).toISOString();
const ev = (tipo: string, cuando: string, extra: object = {}) => unEvento<EventoClinico>({ tipo, registradoEn: cuando, ...extra } as never);
const ahora = new Date(2026, 10, 23, 15, 0);   // turno día del 23-nov

describe("ronda de equipos", () => {
  it("manda la ÚLTIMA anotación: la ronda corrige la etiqueta aunque sea a un día anterior", () => {
    const eventos = [ev("CAMBIO_HMEF", en(23, 8)), ev("CAMBIO_HMEF", en(23, 11), { fechaEtiqueta: "2026-11-21" })];
    const hme = vigenciaFiltros(eventos, ahora).find((f) => f.elemento === "HME")!;
    expect([hme.cambiadoEn, hme.estado]).toEqual(["2026-11-21", "VENCE_HOY"]);
  });

  it("sugiere los filtros vencidos o que vencen hoy", () => {
    const eventos = [ev("CAMBIO_FILTRO", en(19, 10), { elemento: "TRACHCARE" })];
    expect(hallazgosSugeridos(eventos, ahora).map((h) => h.texto)).toEqual(["TrachCare vencido (etiqueta 19-11)"]);
  });

  it("los hallazgos quedan abiertos hasta que alguien cambia ese filtro después de la ronda", () => {
    const ronda = ev("RONDA_EQUIPOS", en(23, 10), { hallazgos: [{ elemento: "HME", texto: "Filtro HME vencido" }, { texto: "Falta el V60" }] });
    expect(hallazgosPendientes([ronda], ahora)?.hallazgos.length).toBe(2);
    const cambio = ev("CAMBIO_HMEF", en(23, 12));
    expect(hallazgosPendientes([ronda, cambio], ahora)?.hallazgos.map((h) => h.texto)).toEqual(["Falta el V60"]);
  });

  it("una ronda de otro turno no cuenta", () => {
    expect(rondaDelTurno([ev("RONDA_EQUIPOS", en(22, 10), { hallazgos: [] })], ahora)).toBeNull();
  });
});

describe("revisión obligatoria de la noche", () => {
  const noche = new Date(2026, 10, 23, 21, 0);
  const completa = (cuando: string) => ev("RONDA_EQUIPOS", cuando, { hallazgos: [], completa: true });
  const ctx = (over: object = {}) => ({ ep: { viaAereaActual: "TET", equipos: [], ingresadoEn: en(20, 10), ...over } }) as never;
  const elementos = (c: never) => filtrosPorRevisar([], noche, c).map((v) => v.elemento);
  const servo = { tipo: "VENTILADOR", modelo: "Servo U", enUso: true };

  it("se exige de 20:00 a 07:59 y no de día", () => {
    expect([[23, 19], [23, 20], [24, 7], [24, 8]].map(([d, h]) => exigeRevision([], new Date(2026, 10, d!, h!)))).toEqual([false, true, true, false]);
  });
  it("vale toda la noche, también pasada la medianoche, y no la noche siguiente", () => {
    const e = [completa(en(23, 21))];
    expect(exigeRevision(e, new Date(2026, 10, 24, 2))).toBe(false);
    expect(exigeRevision(e, new Date(2026, 10, 24, 21))).toBe(true);
  });
  it("la ronda de un toque no cuenta, ni anula una completa", () => {
    const rapida = (h: number) => ev("RONDA_EQUIPOS", en(23, h), { hallazgos: [] });
    expect(exigeRevision([rapida(20)], noche)).toBe(true);
    expect(exigeRevision([completa(en(23, 20)), rapida(21)], new Date(2026, 10, 23, 22))).toBe(false);
  });
  it("pide solo los filtros que corresponden", () => {
    expect(elementos(ctx({ viaAereaActual: "NATURAL" }))).toEqual([]);
    expect(elementos(ctx()).slice().sort()).toEqual(["HME", "TRACHCARE"]);
    expect(elementos(ctx({ equipos: [servo] })).slice().sort()).toEqual(["HEPA", "HME", "TRACHCARE"]);
    expect(elementos(ctx({ equipos: [{ ...servo, modelo: "PB 840" }] }))).not.toContain("HEPA");
  });
  it("exige respuesta y no acepta una fecha futura; a las 20:30 acepta la del día siguiente", () => {
    const v = filtrosPorRevisar([], noche, ctx())[0]!;
    const a = new Date(2026, 10, 23, 20, 30);
    expect(problemaRespuesta(v, undefined, a)).not.toBeNull();
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "" }, a)).not.toBeNull();
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "2026-11-24" }, a)).toBeNull();
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "2026-11-25" }, a)).not.toBeNull();
    expect(problemaRespuesta({ ...v, cambiadoEn: null }, { tipo: "COINCIDE" }, a)).not.toBeNull();
    expect(problemaRespuesta(v, { tipo: "NO_SE_VE" }, a)).toBeNull();
  });
  it("solo una fecha distinta genera cambio; «No se ve» deja un hallazgo", () => {
    const vig = [{ elemento: "HME", cambiadoEn: "2026-11-22" }, { elemento: "TRACHCARE", cambiadoEn: "2026-11-22" }] as never;
    expect(fechasCorregidas(vig, { HME: { tipo: "FECHA", fecha: "2026-11-23" }, TRACHCARE: { tipo: "FECHA", fecha: "2026-11-22" } }))
      .toEqual([{ elemento: "HME", fecha: "2026-11-23" }]);
    expect(hallazgosNoSeVe({ HME: { tipo: "NO_SE_VE" }, TRACHCARE: { tipo: "COINCIDE" } }))
      .toEqual([{ elemento: "HME", texto: "Filtro HME: no se ve la fecha, revisar o cambiar" }]);
  });
  it("«Sigue igual» después de la revisión no borra lo que quedó por resolver", () => {
    const noSeVe = { elemento: "HME", texto: "Filtro HME: no se ve la fecha, revisar o cambiar" };
    const e = [ev("RONDA_EQUIPOS", en(23, 20), { hallazgos: [noSeVe, { texto: "Falta el V60" }], completa: true }), ev("RONDA_EQUIPOS", en(23, 21), { hallazgos: [{ elemento: "HME", texto: "Filtro HME vencido" }] })];
    const a = new Date(2026, 10, 23, 23);
    expect(hallazgosPendientes(e, a)?.hallazgos.map((h) => h.texto)).toEqual([noSeVe.texto, "Falta el V60"]);
    expect(hallazgosPendientes([...e, ev("CAMBIO_HMEF", en(23, 22))], a)?.hallazgos.map((h) => h.texto)).toEqual(["Falta el V60"]);
  });
  it("no acepta un año mal escrito", () => {
    const v = filtrosPorRevisar([], noche, ctx())[0]!;
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "0202-11-23" }, noche)).not.toBeNull();
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "2025-11-23" }, noche)).not.toBeNull();
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "2026-11-10" }, noche)).toBeNull();
  });
});
