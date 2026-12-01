import { describe, expect, it } from "vitest";
import { unControl, unEpisodio, unEvento, unaVentilacion } from "./fixtures";
import { calcularDerivados, calcularPbw } from "./fisiologia";
import { chipsMetas, fueraDeMeta, metasADatos, metasDesdeDatos, metasVigentes } from "./metas";
import { eventoParaRce } from "./para-rce";
import type { EventoClinico } from "./tipos";

const M = { pamMin: 65, spo2Min: 88, spo2Max: 92, sasMin: 3, sasMax: 4, protPulm: true, otra: "No sentar", en: "2026-11-30T12:00:00.000Z" };

describe("metas por paciente", () => {
  it("los chips comparan con el último control (rojo = no cumple)", () => {
    const ep = unEpisodio();
    const c = unControl({ spo2: 97, sas: 3, ventilacion: unaVentilacion({ modalidad: "ACVC" }) } as never);
    const chips = chipsMetas(M, c, calcularDerivados(c, calcularPbw(ep.tallaCm, ep.sexo)));
    expect(chips.find((x) => x.clave === "spo2")).toMatchObject({ valor: 97, cumple: false });
    expect(chips.find((x) => x.clave === "sas")).toMatchObject({ valor: 3, cumple: true });
  });
  it("la casilla cambia de color fuera de meta, nunca sin metas", () => {
    expect([fueraDeMeta(M, "spo2", "97"), fueraDeMeta(M, "spo2", "90"), fueraDeMeta(M, "pplat", 31), fueraDeMeta(null, "spo2", 50)]).toEqual([true, false, true, false]);
  });
  it("manda la más nueva: el engranaje del celular o las del RCE", () => {
    const ep = unEpisodio({ metas: { ...M, pamMin: 80, en: "2026-11-30T10:00:00.000Z" } } as never);
    const ev = unEvento<EventoClinico>({ tipo: "METAS", metas: M } as never);
    expect(metasVigentes(ep, [ev])?.pamMin).toBe(65);
    expect(metasVigentes({ metas: { ...M, pamMin: 80, en: "2026-11-30T13:00:00.000Z" } }, [ev])?.pamMin).toBe(80);
  });
  it("viajan al RCE como evento METAS y vuelven iguales", () => {
    const r = eventoParaRce(unEvento<EventoClinico>({ tipo: "METAS", metas: M } as never), unEpisodio({ cama: "UCI-04" }))!;
    expect(r.evento).toBe("METAS");
    expect(metasDesdeDatos(metasADatos(M), M.en)).toMatchObject({ pamMin: 65, spo2Max: 92, protPulm: true, otra: "No sentar" });
    // 1-dic-2026: fase y plan viajan con las metas.
    expect(metasDesdeDatos(metasADatos({ ...M, fase: "Weaning", plan: "PVE mañana" }), M.en)).toMatchObject({ fase: "Weaning", plan: "PVE mañana" });
  });
});
