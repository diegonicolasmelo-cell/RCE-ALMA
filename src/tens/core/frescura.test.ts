import { describe, expect, it } from "vitest";
import { f, iso } from "./prueba-util";
import { frescura } from "./frescura";

describe("frescura", () => {
  it("con registros propios sin subir: incompleto por PENDIENTES", () => {
    expect(frescura(1, iso(8, 10), f(8, 10, 1))).toEqual({ hasta: iso(8, 10), incompleto: true, motivo: "PENDIENTES" });
  });

  it("sin novedades hace 6 min: incompleto por SIN_NOVEDADES", () => {
    expect(frescura(0, iso(8, 10), f(8, 10, 6))).toEqual({ hasta: iso(8, 10), incompleto: true, motivo: "SIN_NOVEDADES" });
  });

  it("sincronizado hace 2 min y sin pendientes: completo", () => {
    expect(frescura(0, iso(8, 10), f(8, 10, 2))).toEqual({ hasta: iso(8, 10), incompleto: false, motivo: null });
  });

  it("nunca sincronizado: incompleto y sin hora", () => {
    expect(frescura(0, null, f(8, 10))).toEqual({ hasta: null, incompleto: true, motivo: "SIN_NOVEDADES" });
  });

  it("la tolerancia se puede ajustar", () => {
    expect(frescura(0, iso(8, 10), f(8, 10, 6), 10).incompleto).toBe(false);
  });

  it("PENDIENTES manda sobre SIN_NOVEDADES", () => {
    expect(frescura(3, iso(8, 10), f(8, 11)).motivo).toBe("PENDIENTES");
  });
});
