import { describe, expect, it } from "vitest";
import { unEpisodio, unEvento } from "./fixtures";
import { eventoParaRce, eventoRceDe } from "./para-rce";
import { validarBorrador, crearBorradorNuevoControl } from "./borrador";
import { MOTIVOS_ANULACION, motivoAnulacion } from "./catalogos";
import type { EventoClinico } from "./tipos";

// 10-dic-2026 (Diego): la PRIMERA intubación del episodio llega al RCE como «INTUBACION»; antes llegaba como
// «REINTUBACION» y el RCE la contaba como reintubación.
describe("intubación hacia el RCE", () => {
  const intub = unEvento<EventoClinico>({ tipo: "REINTUBACION", via: "TET", calibre: "7.5", fijacionCm: "22", registradoEn: "2026-12-10T12:00:00.000Z" } as never);
  const extub = unEvento<EventoClinico>({ tipo: "EXTUBACION_PROGRAMADA", dispositivo: "CNAF", registradoEn: "2026-12-11T12:00:00.000Z" } as never);
  const reint = unEvento<EventoClinico>({ tipo: "REINTUBACION", via: "TET", calibre: "7.5", fijacionCm: "22", registradoEn: "2026-12-11T18:00:00.000Z" } as never);

  it("sin extubación previa en el episodio: INTUBACION", () => {
    expect(eventoRceDe(intub, [intub, extub, reint])).toBe("INTUBACION");
    expect(eventoParaRce(intub, unEpisodio({ cama: "5" }), [intub])?.evento).toBe("INTUBACION");
  });
  it("después de una extubación: REINTUBACION", () => {
    expect(eventoRceDe(reint, [intub, extub, reint])).toBe("REINTUBACION");
  });
  it("sin la lista de eventos se manda como antes", () => {
    expect(eventoRceDe(intub)).toBe("REINTUBACION");
  });
});

describe("intubar desde el modo del control", () => {
  it("pide el N° del tubo", () => {
    const b = { ...crearBorradorNuevoControl(unEpisodio(), null, "x@demo"), intubar: { calibre: "", cm: "", hora: "" } };
    const p = validarBorrador(b as never, { apkVigente: null, viaAerea: "TET", modalidadAnterior: null, ahora: new Date() });
    expect(p.some((x) => x.campo === "intubar")).toBe(true);
    const ok = validarBorrador({ ...b, intubar: { calibre: "7.5", cm: "22", hora: "" } } as never, { apkVigente: null, viaAerea: "TET", modalidadAnterior: null, ahora: new Date() });
    expect(ok.some((x) => x.campo === "intubar")).toBe(false);
  });
});

describe("motivo de anulación tipificado", () => {
  it("la lista es la acordada", () => {
    expect(MOTIVOS_ANULACION).toEqual(["Error de digitación", "Paciente equivocado", "Duplicado", "No ocurrió (anotado por adelantado)", "Otro"]);
  });
  it("de la lista pasa tal cual; «Otro» exige texto; lo demás no vale", () => {
    expect(motivoAnulacion("Duplicado", "")).toBe("Duplicado");
    expect(motivoAnulacion("Otro", "")).toBeNull();
    expect(motivoAnulacion("Otro", "se anotó en la cama vecina")).toBe("Otro: se anotó en la cama vecina");
    expect(motivoAnulacion("porque sí", "")).toBeNull();
  });
});
