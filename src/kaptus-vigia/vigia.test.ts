/**
 * Pruebas de la lógica pura del vigía (`backend/kaptus-vigia/Logica.gs`).
 * Se carga igual que `src/tens/servicio/cargar.ts` carga la lógica de TENS: `node:vm`, sin Apps Script.
 */
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { describe, expect, it } from "vitest";

interface Estado {
  estado: "ARRIBA" | "ABAJO";
  desde: string;
  fallosSeguidos: number;
}
interface Sonda {
  ok: boolean;
  ms: number;
  codigo: number | null;
  error: string | null;
}
interface Resultado extends Estado {
  evento: null | { tipo: "CAIDA" | "VUELTA"; inicio: string; fin: string | null; minutos: number | null };
}
type Evaluar = (anterior: Estado | null, sonda: Sonda, ahora: string) => Resultado;

function cargar(): Evaluar {
  const contexto = vm.createContext({});
  const ruta = new URL("../../backend/kaptus-vigia/Logica.gs", import.meta.url);
  vm.runInContext(readFileSync(ruta, "utf8"), contexto, { filename: "Logica.gs" });
  const fn: unknown = (contexto as Record<string, unknown>).vigiaEvaluar;
  if (typeof fn !== "function") throw new Error("Logica.gs no define vigiaEvaluar");
  return (a, s, h) => JSON.parse(JSON.stringify((fn as Evaluar)(a, s, h))) as Resultado;
}

const evaluar = cargar();
const buena: Sonda = { ok: true, ms: 120, codigo: 200, error: null };
const T0 = "2026-12-09T10:00:00.000Z";
const T5 = "2026-12-09T10:05:00.000Z";
const T10 = "2026-12-09T10:10:00.000Z";
const T25 = "2026-12-09T10:25:00.000Z";

describe("vigiaEvaluar", () => {
  it("una sonda buena sin estado previo arranca ARRIBA sin evento", () => {
    const r = evaluar(null, buena, T0);
    expect(r).toEqual({ estado: "ARRIBA", desde: T0, fallosSeguidos: 0, evento: null });
  });

  it("una sonda fallida no declara caída", () => {
    const r = evaluar(null, { ok: false, ms: 50, codigo: 500, error: "HTTP 500" }, T0);
    expect(r.estado).toBe("ARRIBA");
    expect(r.fallosSeguidos).toBe(1);
    expect(r.evento).toBeNull();
  });

  it("dos fallidas seguidas declaran CAIDA con inicio en la primera", () => {
    const mala: Sonda = { ok: false, ms: 50, codigo: 500, error: "HTTP 500" };
    const a = evaluar(null, mala, T0);
    const b = evaluar(a, mala, T5);
    expect(b.estado).toBe("ABAJO");
    expect(b.desde).toBe(T0);
    expect(b.fallosSeguidos).toBe(2);
    expect(b.evento).toEqual({ tipo: "CAIDA", inicio: T0, fin: null, minutos: null });
    // una tercera no repite el evento
    const c = evaluar(b, mala, T10);
    expect(c.estado).toBe("ABAJO");
    expect(c.evento).toBeNull();
    expect(c.desde).toBe(T0);
  });

  it("una buena entre dos fallidas reinicia la cuenta", () => {
    const mala: Sonda = { ok: false, ms: 50, codigo: 500, error: "HTTP 500" };
    const a = evaluar(null, mala, T0);
    const b = evaluar(a, buena, T5);
    expect(b).toEqual({ estado: "ARRIBA", desde: T5, fallosSeguidos: 0, evento: null });
    const c = evaluar(b, mala, T10);
    expect(c.estado).toBe("ARRIBA");
    expect(c.fallosSeguidos).toBe(1);
    expect(c.evento).toBeNull();
  });

  it("una buena tras caída da VUELTA con minutos", () => {
    const abajo: Estado = { estado: "ABAJO", desde: T0, fallosSeguidos: 4 };
    const r = evaluar(abajo, buena, T25);
    expect(r.estado).toBe("ARRIBA");
    expect(r.desde).toBe(T25);
    expect(r.fallosSeguidos).toBe(0);
    expect(r.evento).toEqual({ tipo: "VUELTA", inicio: T0, fin: T25, minutos: 25 });
  });

  it("timeout cuenta como fallida", () => {
    const timeout: Sonda = { ok: false, ms: 20000, codigo: null, error: "Timeout" };
    const a = evaluar(null, timeout, T0);
    const b = evaluar(a, timeout, T5);
    expect(a.fallosSeguidos).toBe(1);
    expect(b.evento?.tipo).toBe("CAIDA");
  });

  it("503 con ok:false cuenta como fallida", () => {
    const s503: Sonda = { ok: false, ms: 90, codigo: 503, error: "HTTP 503" };
    const a = evaluar(null, s503, T0);
    const b = evaluar(a, s503, T5);
    expect(a.fallosSeguidos).toBe(1);
    expect(b.evento?.tipo).toBe("CAIDA");
  });

  it("respuesta 200 sin ok:true cuenta como fallida", () => {
    const sinOk: Sonda = { ok: false, ms: 80, codigo: 200, error: "200 sin ok:true" };
    const a = evaluar(null, sinOk, T0);
    const b = evaluar(a, sinOk, T5);
    expect(b.estado).toBe("ABAJO");
    expect(b.evento?.tipo).toBe("CAIDA");
  });

  it("una sonda con ok distinto de true (p. ej. indefinido) cuenta como fallida", () => {
    const rara = { ms: 1, codigo: 200, error: null } as unknown as Sonda;
    expect(evaluar(null, rara, T0).fallosSeguidos).toBe(1);
  });
});
