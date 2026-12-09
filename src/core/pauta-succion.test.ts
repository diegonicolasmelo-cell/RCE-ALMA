import { describe, expect, it } from "vitest";
import { unEpisodio, unEvento } from "./fixtures";
import { cumpleSuccion, N_REQUISITOS_SUCCION, PAUTA_SUCCION, respuestasATexto, respuestasDeTexto, resumenSuccion } from "./pauta-succion";
import { eventoParaRce } from "./para-rce";
import type { EventoClinico } from "./tipos";

describe("pauta 22 de succión (1-dic-2026)", () => {
  it("tiene los 7 requisitos de la hoja original", () => {
    expect(N_REQUISITOS_SUCCION).toBe(7);
    expect(PAUTA_SUCCION.requisitos[0]).toBe("Realiza higiene de manos.");
    expect(PAUTA_SUCCION.requisitos[6]).toBe("Se higieniza las manos.");
  });
  it("cumple solo con todos los Sí; sin responder no hay veredicto", () => {
    expect(cumpleSuccion(Array(7).fill(true))).toBe(true);
    expect(cumpleSuccion([true, true, false, true, true, true, true])).toBe(false);
    expect(cumpleSuccion([true, true, null, true, true, true, true])).toBeNull();
  });
  it("el cuadro final: total, cumplen, no cumplen y % (b/a×100)", () => {
    expect(resumenSuccion([true, true, false, true])).toEqual({ total: 4, cumplen: 3, noCumplen: 1, porcentaje: 75 });
    expect(resumenSuccion([])).toEqual({ total: 0, cumplen: 0, noCumplen: 0, porcentaje: null });
  });
  it("las respuestas viajan como texto y vuelven iguales", () => {
    expect(respuestasATexto([true, false, true, true, true, true, true])).toBe("1,0,1,1,1,1,1");
    expect(respuestasDeTexto("1,0,1,1,1,1,1")).toEqual([true, false, true, true, true, true, true]);
  });
  it("llega al RCE como evento con el supervisado, las respuestas y el veredicto", () => {
    const ev = unEvento<EventoClinico>({ tipo: "SUPERVISION_SUCCION", supervisado: "MCC", respuestas: [true, true, true, true, true, true, false], cumple: false } as never);
    expect(eventoParaRce(ev, unEpisodio({ cama: "UCI-04" }))).toMatchObject({ evento: "SUPERVISION_SUCCION", datos: { supervisado: "MCC", resp: "1,1,1,1,1,1,0", cumple: false } });
  });
});
