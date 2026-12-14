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
  bitacora?: string | null;
}
interface Resultado extends Estado {
  evento: null | { tipo: "CAIDA" | "VUELTA"; inicio: string; fin: string | null; minutos: number | null };
}
type Clasificar = (codigo: number | null, cuerpo: string | null, ms: number, error: string | null) => Sonda;
type Evaluar = (anterior: Estado | null, sonda: Sonda, ahora: string) => Resultado;

function cargarContexto(): Record<string, unknown> {
  const contexto = vm.createContext({});
  const ruta = new URL("../../backend/kaptus-vigia/Logica.gs", import.meta.url);
  vm.runInContext(readFileSync(ruta, "utf8"), contexto, { filename: "Logica.gs" });
  return contexto as Record<string, unknown>;
}

function tomar<T>(nombre: string): T {
  const fn: unknown = cargarContexto()[nombre];
  if (typeof fn !== "function") throw new Error(`Logica.gs no define ${nombre}`);
  return ((...args: unknown[]) => JSON.parse(JSON.stringify((fn as (...a: unknown[]) => unknown)(...args)))) as T;
}

const evaluarBitacora = tomar<
  (anterior: string | null | undefined, sonda: Sonda) => { bitacora: string | null; evento: { tipo: string } | null }
>("vigiaEvaluarBitacora");
const evaluar = tomar<Evaluar>("vigiaEvaluar");
const clasificar = tomar<Clasificar>("vigiaClasificar");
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

describe("vigiaClasificar (respuestas reales de /salud)", () => {
  it("200 con {ok:true} es buena", () => {
    expect(clasificar(200, '{"ok":true,"base":"ok"}', 120, null)).toEqual({ ok: true, ms: 120, codigo: 200, error: null, bitacora: null });
  });
  it("con el repuesto en uso la sonda es buena y lo dice", () => {
    const r = clasificar(200, '{"ok":true,"bitacora":"repuesto"}', 120, null);
    expect(r).toEqual({ ok: true, ms: 120, codigo: 200, error: null, bitacora: "repuesto" });
    expect(clasificar(200, '{"ok":true,"bitacora":"sin_repuesto"}', 120, null).bitacora).toBe("sin_repuesto");
    expect(clasificar(200, '{"ok":true,"bitacora":"por_traspasar"}', 120, null).bitacora).toBe("por_traspasar");
    expect(clasificar(200, '{"ok":true,"bitacora":"ok"}', 120, null).bitacora).toBe("ok");
  });
  it.each(["null", '"otra cosa"', "7"])("una bitacora %s no dice nada", (valor) => {
    expect(clasificar(200, `{"ok":true,"bitacora":${valor}}`, 120, null).bitacora).toBeNull();
  });
  it("200 con {ok:false} es fallida", () => {
    const r = clasificar(200, '{"ok":false}', 80, null);
    expect(r.ok).toBe(false);
    expect(r.codigo).toBe(200);
  });
  it("200 sin JSON es fallida", () => {
    expect(clasificar(200, "<html>Bienvenido</html>", 80, null).ok).toBe(false);
  });
  it("200 con JSON sin ok es fallida", () => {
    expect(clasificar(200, '{"base":"ok"}', 80, null).ok).toBe(false);
  });
  it("503 es fallida aunque traiga JSON", () => {
    const r = clasificar(503, '{"ok":false,"base":"falla"}', 90, null);
    expect(r).toEqual({ ok: false, ms: 90, codigo: 503, error: "HTTP 503" });
  });
  it("una redirección (301) es fallida", () => {
    expect(clasificar(301, "", 10, null).ok).toBe(false);
  });
  it("timeout o error de red: codigo null y error, fallida", () => {
    const r = clasificar(null, null, 20000, "Timeout: https://x/salud");
    expect(r).toEqual({ ok: false, ms: 20000, codigo: null, error: "Timeout: https://x/salud" });
  });
  it("una respuesta buena pero de más de 20 s es fallida", () => {
    expect(clasificar(200, '{"ok":true}', 25000, null).ok).toBe(false);
  });
  it("no guarda el cuerpo: el error es corto", () => {
    const r = clasificar(null, null, 1, "x".repeat(500));
    expect(r.error?.length).toBeLessThanOrEqual(120);
  });
});

describe("vigiaEvaluarBitacora", () => {
  const con = (bitacora: string | null): Sonda => ({ ...buena, bitacora });
  const mala: Sonda = { ok: false, ms: 50, codigo: 503, error: "HTTP 503" };

  it("avisa una vez al pasar al repuesto y otra al volver", () => {
    expect(evaluarBitacora(undefined, con("repuesto"))).toEqual({ bitacora: "repuesto", evento: { tipo: "REPUESTO" } });
    expect(evaluarBitacora("repuesto", con("repuesto")).evento).toBeNull();
    expect(evaluarBitacora("repuesto", con("ok"))).toEqual({ bitacora: "ok", evento: { tipo: "BITACORA_OK" } });
  });
  it("distingue la bitácora rota de las líneas que quedan, y una rotura nueva avisa otra vez", () => {
    expect(evaluarBitacora("repuesto", con("por_traspasar")).evento).toEqual({ tipo: "POR_TRASPASAR" });
    expect(evaluarBitacora("por_traspasar", con("repuesto")).evento).toEqual({ tipo: "REPUESTO" });
    expect(evaluarBitacora("por_traspasar", con("ok")).evento).toEqual({ tipo: "BITACORA_OK" });
  });
  it("sin saber cómo está, no dice que volvió a la normalidad", () => {
    expect(evaluarBitacora("repuesto", con(null))).toEqual({ bitacora: "repuesto", evento: null });
  });
  it("avisa si lo que falla es el repuesto", () => {
    expect(evaluarBitacora(null, con("sin_repuesto")).evento).toEqual({ tipo: "SIN_REPUESTO" });
  });
  it("sin novedad no avisa, ni con un estado guardado de antes de esta versión", () => {
    expect(evaluarBitacora(null, con("ok"))).toEqual({ bitacora: "ok", evento: null });
    expect(evaluarBitacora(undefined, buena)).toEqual({ bitacora: "ok", evento: null });
  });
  it("una caída no borra lo que se sabía: no repite el aviso al volver", () => {
    const caida = evaluarBitacora("repuesto", mala);
    expect(caida).toEqual({ bitacora: "repuesto", evento: null });
    expect(evaluarBitacora(caida.bitacora, con("repuesto")).evento).toBeNull();
  });
});

describe("vigiaSondear (con los servicios de Google de mentira)", () => {
  function montar(guardado: object, respuesta: object) {
    const props: Record<string, string> = { URL_SALUD: "https://kaptus.inventado.test/salud", ESTADO_VIGIA: JSON.stringify(guardado) };
    const correos: string[] = [];
    const falla = { asunto: "" };
    const hoja = { appendRow: () => undefined, getLastRow: () => 1, getRange: () => ({ getValues: () => [], getValue: () => "" }) };
    const contexto = vm.createContext({
      console: { error: () => undefined, warn: () => undefined },
      PropertiesService: {
        getScriptProperties: () => ({ getProperty: (k: string) => props[k] ?? null, setProperty: (k: string, v: string) => void (props[k] = v) })
      },
      SpreadsheetApp: { getActiveSpreadsheet: () => ({ getSheetByName: () => hoja }) },
      LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => undefined }) },
      UrlFetchApp: { fetch: () => ({ getResponseCode: () => 200, getContentText: () => JSON.stringify(respuesta) }) },
      Session: { getEffectiveUser: () => ({ getEmail: () => "alguien@inventado.test" }) },
      Utilities: { formatDate: () => "10:00" },
      MailApp: {
        sendEmail: (_a: string, asunto: string) => {
          if (falla.asunto && asunto.includes(falla.asunto)) throw new Error("sin cuota");
          correos.push(asunto);
        }
      }
    });
    for (const f of ["Logica.gs", "Vigia.gs"]) {
      vm.runInContext(readFileSync(new URL(`../../backend/kaptus-vigia/${f}`, import.meta.url), "utf8"), contexto, { filename: f });
    }
    const estado = () => JSON.parse(props["ESTADO_VIGIA"] ?? "{}") as Estado & { bitacora: string | null };
    return { sondear: () => vm.runInContext("vigiaSondear()", contexto) as void, correos, falla, estado };
  }

  it("si falla el correo de la bitácora, el de la caída no se repite y el de la bitácora se reintenta", () => {
    const v = montar({ estado: "ABAJO", desde: "2026-12-14T10:00:00.000Z", fallosSeguidos: 3 }, { ok: true, bitacora: "repuesto" });
    v.falla.asunto = "bitácora de repuesto";
    v.sondear();
    expect(v.correos).toHaveLength(1);
    expect(v.estado().estado).toBe("ARRIBA");
    v.falla.asunto = "";
    v.sondear();
    v.sondear();
    expect(v.correos).toHaveLength(2);
    expect(v.correos[1]).toContain("bitácora de repuesto");
    expect(v.estado().bitacora).toBe("repuesto");
  });

  it("si falla el correo, se conserva lo último avisado", () => {
    const v = montar({ estado: "ARRIBA", desde: "2026-12-14T10:00:00.000Z", fallosSeguidos: 0, bitacora: "repuesto" }, { ok: true, bitacora: "por_traspasar" });
    v.falla.asunto = "devolver";
    v.sondear();
    expect(v.correos).toEqual([]);
    expect(v.estado().bitacora).toBe("repuesto");
  });

  it.each([
    ["por_traspasar", "quedan anotaciones por devolver"],
    ["sin_repuesto", "no funciona"],
    ["ok", "volvió a la normalidad"]
  ])("cada paso tiene su correo: %s", (bitacora, asunto) => {
    const v = montar({ estado: "ARRIBA", desde: "2026-12-14T10:00:00.000Z", fallosSeguidos: 0, bitacora: "repuesto" }, { ok: true, bitacora });
    v.sondear();
    expect(v.correos).toEqual([expect.stringContaining(asunto)]);
  });
});
