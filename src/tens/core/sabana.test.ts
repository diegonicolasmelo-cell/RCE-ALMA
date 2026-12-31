import { describe, expect, it } from "vitest";
import { PACIENTE, f, iso, reg } from "./prueba-util";
import { resumenAlma } from "./resumen";
import { sabana } from "./sabana";
import { CONFIG_POR_DEFECTO } from "./tipos";

const T = (id: string, h: number, m: number, tempC: number) => reg({ id, tipo: "TEMPERATURA", horaControl: iso(8, h, m), tempC, clase: null, ml: null });
const P = (id: string, h: number, m: number, p: Parameters<typeof reg>[0] | object) => reg({ id, tipo: "PERDIDA", horaControl: iso(8, h, m), tempC: null, ...p });

describe("sabana", () => {
  it("pone las horas en columnas, en orden, y los ítems en filas con su total", () => {
    const regs = [
      T("t2", 14, 30, 38.2), T("t1", 10, 0, 37),
      P("d1", 10, 0, { clase: "DIURESIS", ml: 300 }), P("d2", 14, 30, { clase: "DIURESIS", ml: 200 }),
      P("d3", 16, 0, { clase: "DIURESIS", ml: null, noMedida: "Abundante" }),
      P("o1", 14, 30, { clase: "OTRA", ml: 80, detalle: "Vómito" })
    ].map((r) => ({ ...r, pid: PACIENTE.pid }));
    const s = sabana(resumenAlma(regs, [], { ...PACIENTE, ingreso: iso(7, 9) }, f(8, 18), CONFIG_POR_DEFECTO).actual, [{ t: f(8, 14, 30), texto: "Se avisó" }]);
    expect(s.horas).toEqual([f(8, 10), f(8, 14, 30), f(8, 16)]);
    expect(s.filas.map((x) => [x.nombre, x.resumen, ...x.celdas])).toEqual([
      ["Temperatura", "Máx 38,2 · mín 37,0", "37,0", "38,2", ""],
      ["Diuresis", "Total 500", "300", "200", "Abundante"],
      ["Vómito", "Total 80", "", "80", ""],
      ["Observación", null, "", "Se avisó", ""]
    ]);
  });

  it("dos valores del mismo ítem en el mismo minuto se ven los dos", () => {
    const regs = [P("a", 10, 0, { clase: "DIURESIS", ml: 100 }), P("b", 10, 0, { clase: "DIURESIS", ml: 50 })].map((r) => ({ ...r, pid: PACIENTE.pid }));
    const s = sabana(resumenAlma(regs, [], { ...PACIENTE, ingreso: iso(7, 9) }, f(8, 18), CONFIG_POR_DEFECTO).actual);
    expect(s.filas[1]).toMatchObject({ resumen: "Total 150", celdas: ["100 / 50"] });
  });
});
