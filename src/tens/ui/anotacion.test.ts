import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO } from "../core";
import { PACIENTE, f, iso, reg } from "../core/prueba-util";
import type { EntradaAnotacion } from "./anotacion";
import { OTRAS_PERDIDAS, armarBorrador, revisarBorrador, textoDoble } from "./anotacion";

const AHORA = f(8, 10, 0);
const base = (p: Partial<EntradaAnotacion>): EntradaAnotacion => ({
  paciente: PACIENTE, tipo: "TEMPERATURA", valor: "", clase: "DIURESIS", medida: true, noMedida: "",
  hora: AHORA, obs: null, corrige: null, ...p
});
const datos = (registros = [reg({ id: "x", autor: "tens2@ensayo.cl", horaControl: iso(8, 9, 50), ml: 250 })]) =>
  ({ registros, config: CONFIG_POR_DEFECTO });

describe("armarBorrador (casilla directa y Anotar)", () => {
  it("temperatura con coma o con punto da el mismo número", () => {
    const a = armarBorrador(base({ valor: "37,5" }));
    const b = armarBorrador(base({ valor: "37.5" }));
    expect(a).toMatchObject({ tipo: "TEMPERATURA", tempC: 37.5, clase: null, ml: null, horaControl: AHORA.toISOString() });
    expect(b).toMatchObject({ tempC: 37.5 });
  });
  it("sin valor devuelve el mismo texto que Anotar", () => {
    expect(armarBorrador(base({ valor: " " }))).toBe("Anota la temperatura.");
    expect(armarBorrador(base({ tipo: "PERDIDA", valor: "" }))).toBe("Anota los mL.");
    expect(armarBorrador(base({ tipo: "PERDIDA", medida: false }))).toBe("Describe la cantidad o el aspecto.");
  });
  it("diuresis medida y vómito sin medir", () => {
    expect(armarBorrador(base({ tipo: "PERDIDA", valor: "300" }))).toMatchObject({ tipo: "PERDIDA", clase: "DIURESIS", ml: 300, noMedida: null });
    expect(armarBorrador(base({ tipo: "PERDIDA", clase: "VOMITO", medida: false, noMedida: " Escasa " })))
      .toMatchObject({ clase: "VOMITO", ml: null, noMedida: "Escasa" });
  });
  it("observación vacía queda null", () => {
    expect(armarBorrador(base({ valor: "37", obs: "  " }))).toMatchObject({ obs: null });
  });
});

describe("revisarBorrador", () => {
  const armar = (p: Partial<EntradaAnotacion>) => {
    const b = armarBorrador(base(p));
    if (typeof b === "string") throw new Error(b);
    return b;
  };
  it("temperatura normal se guarda directo", () => {
    expect(revisarBorrador(armar({ valor: "37,2" }), datos(), "tens1@ensayo.cl", AHORA).tipo).toBe("GUARDAR");
  });
  it("temperatura fuera de rango físico se rechaza con el texto del núcleo", () => {
    expect(revisarBorrador(armar({ valor: "50" }), datos(), null, AHORA))
      .toEqual({ tipo: "ERROR", motivo: "La temperatura debe estar entre 25 y 45 °C." });
  });
  it("temperatura sobre tempMax pide confirmar", () => {
    const r = revisarBorrador(armar({ valor: "41,5" }), datos(), null, AHORA);
    expect(r.tipo).toBe("CONFIRMAR");
    if (r.tipo === "CONFIRMAR") expect(r.avisos).toEqual(["Temperatura sobre 41 °C. ¿Confirmas el valor?"]);
  });
  it("mL no numéricos se rechazan", () => {
    expect(revisarBorrador(armar({ tipo: "PERDIDA", valor: "abc" }), datos(), null, AHORA).tipo).toBe("ERROR");
  });
  it("diuresis de otra persona a menos de 30 min pide confirmar (R24) con el texto de siempre", () => {
    const r = revisarBorrador(armar({ tipo: "PERDIDA", valor: "100" }), datos(), "tens1@ensayo.cl", AHORA);
    expect(r.tipo).toBe("CONFIRMAR");
    if (r.tipo !== "CONFIRMAR" || !r.doble) throw new Error("sin doble");
    expect(r.doble.id).toBe("x");
    expect(textoDoble(r.doble, "tens1@ensayo.cl")).toMatch(/^tens2 anotó Diuresis 250 mL a las \d\d:\d\d en este paciente\. ¿Es otra pérdida\?$/);
  });
  it("una corrección no avisa doble anotación, y otra clase tampoco", () => {
    expect(revisarBorrador(armar({ tipo: "PERDIDA", valor: "100", corrige: "y" }), datos(), "tens1@ensayo.cl", AHORA).tipo).toBe("GUARDAR");
    expect(revisarBorrador(armar({ tipo: "PERDIDA", clase: "VOMITO", valor: "100" }), datos(), "tens1@ensayo.cl", AHORA).tipo).toBe("GUARDAR");
  });
});

describe("Otras pérdidas", () => {
  it("son las clases sin la diuresis, en el orden de siempre", () => {
    expect(OTRAS_PERDIDAS).toEqual(["VOMITO", "DEPOSICION", "DRENAJE", "SNG", "OTRA"]);
  });
});
