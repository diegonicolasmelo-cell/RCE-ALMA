import { describe, expect, it } from "vitest";
import { fijarDotacion, DOTACION_DEMO } from "@core/index";
import { accionEnPalabras, agruparClaves, fechaCorta, motivoEnPalabras, queEra } from "./textos";

describe("auditoría · textos", () => {
  it("dice el motivo del rechazo en palabras, y no inventa uno desconocido", () => {
    expect(motivoEnPalabras("PACIENTE_YA_NO_ESTA")).toMatch(/ya no estaba/);
    expect(motivoEnPalabras("VENCIDO")).toMatch(/7 días/);
    expect(motivoEnPalabras("OTRO_CODIGO")).toContain("OTRO_CODIGO");
  });
  it("qué era: control o el evento con su nombre", () => {
    expect(queEra({ tipo: "CONTROL", evento: "" })).toBe("Control");
    expect(queEra({ tipo: "EVENTO", evento: "DESVINCULACION" })).toBe("Desvinculación de VM");
    expect(queEra({ tipo: "EVENTO", evento: "COSA_NUEVA" })).toBe("Cosa nueva");
  });
  it("fecha corta: hora local tal cual; vacío si no se entiende", () => {
    expect(fechaCorta("2026-12-07T14:32")).toBe("07-12 14:32");
    expect(fechaCorta("2026-12-07 14:32:10")).toBe("07-12 14:32");
    expect(fechaCorta("basura")).toBe("");
  });
  it("acciones: las de Coordinación se nombran como tales", () => {
    expect(accionEnPalabras("login_fallido")).toBe("Clave mal escrita");
    expect(accionEnPalabras("login_huella")).toBe("Entró con huella o Face ID");
    expect(accionEnPalabras("COORD_ANULAR_CONTROL")).toBe("Coordinación · anular control");
  });
  it("claves mal escritas: por cuenta, la que más primero", () => {
    const g = agruparClaves([{ ts: "2026-12-09T10:00", quien: "a" }, { ts: "2026-12-09T11:00", quien: "b" }, { ts: "2026-12-09T12:00", quien: "b" }]);
    expect(g[0]).toEqual({ quien: "b", n: 2, ultima: "2026-12-09T12:00" });
  });
  it("la dotación lee «admin» de la hoja (SÍ/TRUE), y nadie más lo tiene por defecto", () => {
    const d = fijarDotacion([{ correo: "a@x.cl", nombre: "A", admin: "SÍ" }, { correo: "b@x.cl", nombre: "B", admin: "" }, { correo: "c@x.cl", nombre: "C" }]);
    expect(d.map((p) => p.admin === true)).toEqual([true, false, false]);
    fijarDotacion(DOTACION_DEMO);
  });
});
