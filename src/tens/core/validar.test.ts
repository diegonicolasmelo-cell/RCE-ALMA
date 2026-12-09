import { describe, expect, it } from "vitest";
import { f, iso, reg } from "./prueba-util";
import { posibleDoble, relojDesfasado, validar } from "./validar";
import { CONFIG_POR_DEFECTO } from "./tipos";
import type { RegistroTens } from "./tipos";

const c = CONFIG_POR_DEFECTO;
const ahora = f(8, 15);

type Borrador = Omit<RegistroTens, "id" | "autor" | "recibidoEn" | "revisar">;
function temp(tempC: number | null, horaControl = iso(8, 14, 50)): Borrador {
  return {
    pid: "pid-01", cama: 7, tipo: "TEMPERATURA", horaControl, tempC, clase: null, ml: null,
    noMedida: null, obs: null, corrige: null, anulado: false, motivo: null
  };
}
function perdida(p: Partial<Borrador> = {}): Borrador {
  return {
    pid: "pid-01", cama: 7, tipo: "PERDIDA", horaControl: iso(8, 14, 50), tempC: null, clase: "DIURESIS", ml: 300,
    noMedida: null, obs: null, corrige: null, anulado: false, motivo: null, ...p
  };
}

describe("validar · temperatura", () => {
  it("33,9 pide confirmar", () => expect(validar(temp(33.9), ahora, c).tipo).toBe("CONFIRMAR"));
  it("34,0 es OK", () => expect(validar(temp(34.0), ahora, c)).toEqual({ tipo: "OK" }));
  it("41,0 es OK", () => expect(validar(temp(41.0), ahora, c)).toEqual({ tipo: "OK" }));
  it("41,1 pide confirmar", () => expect(validar(temp(41.1), ahora, c).tipo).toBe("CONFIRMAR"));
  it("46 se rechaza", () => expect(validar(temp(46), ahora, c).tipo).toBe("RECHAZO"));
  it("24,9 se rechaza", () => expect(validar(temp(24.9), ahora, c).tipo).toBe("RECHAZO"));
  it("sin valor se rechaza", () => expect(validar(temp(null), ahora, c).tipo).toBe("RECHAZO"));
  it("con dos decimales se rechaza", () => expect(validar(temp(37.25), ahora, c).tipo).toBe("RECHAZO"));
});

describe("validar · perdida", () => {
  it("300 mL es OK", () => expect(validar(perdida(), ahora, c)).toEqual({ tipo: "OK" }));
  it("2.000 mL es OK", () => expect(validar(perdida({ ml: 2000 }), ahora, c)).toEqual({ tipo: "OK" }));
  it("2.001 mL pide confirmar", () => expect(validar(perdida({ ml: 2001 }), ahora, c).tipo).toBe("CONFIRMAR"));
  it("sin ml ni noMedida se rechaza", () => expect(validar(perdida({ ml: null }), ahora, c).tipo).toBe("RECHAZO"));
  it("sin medir con texto es OK", () =>
    expect(validar(perdida({ ml: null, noMedida: "abundante", clase: "DEPOSICION" }), ahora, c)).toEqual({ tipo: "OK" }));
  it("ml no entero se rechaza", () => expect(validar(perdida({ ml: 12.5 }), ahora, c).tipo).toBe("RECHAZO"));
  it("ml 0 se rechaza", () => expect(validar(perdida({ ml: 0 }), ahora, c).tipo).toBe("RECHAZO"));
  it("ml negativo se rechaza", () => expect(validar(perdida({ ml: -5 }), ahora, c).tipo).toBe("RECHAZO"));
  it("ml y noMedida a la vez se rechaza", () =>
    expect(validar(perdida({ ml: 100, noMedida: "aprox" }), ahora, c).tipo).toBe("RECHAZO"));
  it("sin clase se rechaza", () => expect(validar(perdida({ clase: null }), ahora, c).tipo).toBe("RECHAZO"));
  it("noMedida de mas de 60 caracteres se rechaza", () =>
    expect(validar(perdida({ ml: null, noMedida: "x".repeat(61) }), ahora, c).tipo).toBe("RECHAZO"));
  it("obs de mas de 140 caracteres se rechaza", () =>
    expect(validar(perdida({ obs: "x".repeat(141) }), ahora, c).tipo).toBe("RECHAZO"));
});

describe("validar · hora del control", () => {
  it("+1 min se rechaza", () => expect(validar(perdida({ horaControl: iso(8, 15, 1) }), ahora, c).tipo).toBe("RECHAZO"));
  it("-25 h se rechaza", () => expect(validar(perdida({ horaControl: iso(7, 14) }), ahora, c).tipo).toBe("RECHAZO"));
  it("ilegible se rechaza", () => expect(validar(perdida({ horaControl: "ayer" }), ahora, c).tipo).toBe("RECHAZO"));
  it("antes del turno en curso pide confirmar", () => {
    const v = validar(perdida({ horaControl: iso(8, 7, 50) }), f(8, 8, 10), c);
    expect(v.tipo).toBe("CONFIRMAR");
  });
  it("junta varios avisos", () => {
    const v = validar(perdida({ horaControl: iso(8, 7, 50), ml: 2500 }), f(8, 8, 10), c);
    expect(v.tipo === "CONFIRMAR" && v.avisos.length).toBe(2);
  });
});

describe("validar · anulacion", () => {
  it("una anulacion con motivo y a quien anular es OK sin valores", () => {
    expect(validar(perdida({ ml: null, corrige: "a", anulado: true, motivo: "otra cama" }), ahora, c)).toEqual({ tipo: "OK" });
  });
  it("una anulacion sin motivo se rechaza", () => {
    expect(validar(perdida({ ml: null, corrige: "a", anulado: true }), ahora, c).tipo).toBe("RECHAZO");
  });
  it("una anulacion sin corrige se rechaza", () => {
    expect(validar(perdida({ ml: null, anulado: true, motivo: "x" }), ahora, c).tipo).toBe("RECHAZO");
  });
});

describe("posibleDoble", () => {
  const yo = "tens1@ensayo.cl";
  const nuevo = { pid: "pid-01", clase: "DIURESIS" as const, horaControl: iso(8, 14, 50) };

  it("una diuresis de otra persona hace 10 min se devuelve", () => {
    const otra = reg({ id: "o", autor: "tens2@ensayo.cl", horaControl: iso(8, 14, 40) });
    expect(posibleDoble([otra], nuevo, yo, c)?.id).toBe("o");
  });
  it("la mia no", () => {
    expect(posibleDoble([reg({ id: "m", autor: yo, horaControl: iso(8, 14, 40) })], nuevo, yo, c)).toBeNull();
  });
  it("hace 31 min no", () => {
    expect(posibleDoble([reg({ id: "o", autor: "tens2@ensayo.cl", horaControl: iso(8, 14, 19) })], nuevo, yo, c)).toBeNull();
  });
  it("otra clase u otro paciente no", () => {
    expect(posibleDoble([
      reg({ id: "v", autor: "tens2@ensayo.cl", clase: "VOMITO", horaControl: iso(8, 14, 40) }),
      reg({ id: "p", autor: "tens2@ensayo.cl", pid: "pid-02", horaControl: iso(8, 14, 40) })
    ], nuevo, yo, c)).toBeNull();
  });
  it("una anotacion anulada no cuenta como doble", () => {
    expect(posibleDoble([
      reg({ id: "o", autor: "tens2@ensayo.cl", horaControl: iso(8, 14, 40) }),
      reg({ id: "x", autor: "tens2@ensayo.cl", corrige: "o", anulado: true, ml: null, motivo: "error" })
    ], nuevo, yo, c)).toBeNull();
  });
});

describe("relojDesfasado · FOCO 5", () => {
  it("telefono 20 min atrasado → true", () => expect(relojDesfasado(iso(8, 15, 20), f(8, 15), c)).toBe(true));
  it("4 min → false", () => expect(relojDesfasado(iso(8, 15, 4), f(8, 15), c)).toBe(false));
  it("telefono 20 min adelantado → true", () => expect(relojDesfasado(iso(8, 14, 40), f(8, 15), c)).toBe(true));
  it("hora del servidor ilegible → true (no se puede comprobar)", () =>
    expect(relojDesfasado("x", f(8, 15), c)).toBe(true));
});
