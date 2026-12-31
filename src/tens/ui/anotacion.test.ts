import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO } from "../core";
import { PACIENTE, f, iso, reg } from "../core/prueba-util";
import type { RegistroTens } from "../core";
import { nombreDe, valorRegistro } from "./formato";
import type { EntradaAnotacion } from "./anotacion";
import { CONTROL_VACIO, armarAnulacion, armarBorrador, armarControl, horaNoPermitida, horaVencida, resolverControl, resolverCorreccion, resolverHora, revisarBorrador, revisarControl, textoDoble } from "./anotacion";

const AHORA = f(8, 10, 0);
const base = (p: Partial<EntradaAnotacion>): EntradaAnotacion => ({
  paciente: PACIENTE, tipo: "TEMPERATURA", valor: "", clase: "DIURESIS", medida: true, noMedida: "", detalle: "",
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
    expect(revisarBorrador(armar({ tipo: "PERDIDA", valor: "100", corrige: reg({ id: "y" }) }), datos(), "tens1@ensayo.cl", AHORA).tipo).toBe("GUARDAR");
    expect(revisarBorrador(armar({ tipo: "PERDIDA", clase: "VOMITO", valor: "100" }), datos(), "tens1@ensayo.cl", AHORA).tipo).toBe("GUARDAR");
  });
});

describe("Otra pérdida con nombre", () => {
  const otra = (p: Partial<EntradaAnotacion> = {}) =>
    armarBorrador(base({ tipo: "PERDIDA", clase: "OTRA", valor: "120", detalle: " Vómito ", ...p }));
  it("lleva el nombre recortado y los mL", () => {
    expect(otra()).toMatchObject({ clase: "OTRA", detalle: "Vómito", ml: 120, noMedida: null });
  });
  it("nunca queda sin medir, aunque la pantalla venga de otra clase sin medir", () => {
    expect(otra({ medida: false, noMedida: "Escasa" })).toMatchObject({ ml: 120, noMedida: null });
    expect(otra({ medida: false, noMedida: "Escasa", valor: "" })).toBe("Anota la cantidad en mL");
  });
  it("sin nombre no se guarda", () => {
    const b = otra({ detalle: "  " });
    if (typeof b === "string") throw new Error(b);
    expect(revisarBorrador(b, datos([]), null, AHORA)).toEqual({ tipo: "ERROR", motivo: "Escribe qué pérdida es" });
  });
  it("con otra clase el nombre tecleado no viaja", () => {
    expect(otra({ clase: "VOMITO" })).toMatchObject({ clase: "VOMITO", detalle: null });
    expect(armarBorrador(base({ valor: "37", detalle: "x" }))).toMatchObject({ detalle: null });
  });
  it("se muestra con su nombre; sin él, como «Otra»", () => {
    const r = reg({ id: "o", clase: "OTRA", detalle: "Vómito", ml: 120 });
    expect(valorRegistro(r)).toBe("Vómito 120 mL");
    expect(valorRegistro({ ...r, detalle: null })).toBe("Otra 120 mL");
    const { detalle: _d, ...viejo } = r;
    expect(valorRegistro(viejo as RegistroTens)).toBe("Otra 120 mL");
  });
});

describe("corregir o anular después de un traslado (R5)", () => {
  const trasladado = { ...PACIENTE, cama: 9 };
  const corregir = (p: Partial<RegistroTens>) =>
    armarBorrador(base({ tipo: "PERDIDA", valor: "350", paciente: trasladado, corrige: reg({ id: "o", ...p }) }));
  it("va con la cama del registro original: a esa hora el paciente estaba ahí", () => {
    expect(corregir({})).toMatchObject({ cama: 7, corrige: "o", ml: 350 });
    expect(armarAnulacion(reg({ id: "o" }), 9, "x").cama).toBe(7);
  });
  it("si el original está por revisar, su cama no sirvió: va la de ahora", () => {
    expect(corregir({ revisar: true })).toMatchObject({ cama: 9 });
    expect(armarAnulacion(reg({ id: "o", revisar: true }), 9, "x").cama).toBe(9);
  });
  it("una anotación nueva va con la cama de ahora", () => {
    expect(armarBorrador(base({ valor: "37", paciente: trasladado }))).toMatchObject({ cama: 9, corrige: null });
  });
});

describe("armarAnulacion", () => {
  const anular = (p: Partial<RegistroTens>) => armarAnulacion(reg({ id: "o", clase: "OTRA", ...p }), 9, " otra cama ");
  it("copia los valores y el nombre válido, con la cama donde se anotó", () => {
    expect(anular({ detalle: "Vómito", ml: 120, obs: "x" }))
      .toMatchObject({ cama: 7, clase: "OTRA", detalle: "Vómito", ml: 120, obs: null, corrige: "o", anulado: true, motivo: "otra cama" });
  });
  it("no copia un nombre que el servidor rechazaría", () => {
    expect(anular({ detalle: "x".repeat(41) }).detalle).toBeNull();
    expect(anular({ detalle: "drenaje 11.111.111-1" }).detalle).toBeNull();
    expect(anular({ clase: "VOMITO", detalle: "Vómito" }).detalle).toBeNull();
    const { detalle: _d, ...viejo } = reg({ id: "o", clase: "OTRA" });
    expect(armarAnulacion(viejo as RegistroTens, 7, "x").detalle).toBeNull();
  });
});

describe("el nombre del paciente en pantalla (R4)", () => {
  it("sale por pid; sin nombre lo dice con la cama; la entrada suelta no muestra ninguno", () => {
    const nombres = new Map([["pid-a", "Inventado Uno"]]);
    expect(nombreDe({ nombres }, { pid: "pid-a", cama: 1 })).toBe("Inventado Uno");
    expect(nombreDe({ nombres }, { pid: "pid-b", cama: 1 })).toBe("Sin nombre · cama 1");
    expect(nombreDe({ nombres: null }, { pid: "pid-a", cama: 1 })).toBeNull();
  });
});

describe("control completo", () => {
  const pac = { pid: "p1", cama: 4 };
  const hora = new Date(2026, 11, 8, 10, 0);
  const ahora = new Date(2026, 11, 8, 10, 5);
  const vacios = { registros: [], config: CONFIG_POR_DEFECTO };

  it("arma un registro por dato, todos con la misma hora; la observación va en el primero", () => {
    const b = armarControl(pac, { ...CONTROL_VACIO, temp: "37,5", diuresis: "200", otra: "Vómito", otraMl: "50", obs: "nota" }, hora);
    if (typeof b === "string") throw new Error(b);
    expect(b.map((x) => [x.pid, x.tempC, x.clase, x.ml, x.obs])).toEqual([["p1", 37.5, null, null, "nota"], ["p1", null, "DIURESIS", 200, null], ["p1", null, "OTRA", 50, null]]);
    expect(new Set(b.map((x) => x.horaControl)).size).toBe(1);
    expect(revisarControl(b, vacios, "yo", ahora)).toEqual({ tipo: "GUARDAR" });
  });

  it("un dato malo frena el control entero y solo la observación no alcanza", () => {
    const b = armarControl(pac, { ...CONTROL_VACIO, temp: "37", otraMl: "50" }, hora);
    if (typeof b === "string") throw new Error(b);
    expect(revisarControl(b, vacios, "yo", ahora).tipo).toBe("ERROR");
    expect(typeof armarControl(pac, { ...CONTROL_VACIO, obs: "nota" }, hora)).toBe("string");
  });

  it("una hora que aún no llega es la de ayer", () => {
    expect(resolverHora("23:30", ahora, ahora)).toEqual(new Date(2026, 11, 7, 23, 30));
    expect(resolverHora("", ahora, ahora)).toBeNull();
  });

  it("se cambia la hora, no el día, y nunca antes del ingreso a la UCI", () => {
    const motivo = (h: Date | null, ref: Date, ingreso = iso(5, 9, 0), ya = f(9, 9, 0)) => {
      if (!h) throw new Error("sin hora");
      return horaNoPermitida(h, ref, ya, ingreso, CONFIG_POR_DEFECTO);
    };
    // Caso real del 30-dic-2026: a las 11:32 se escribió 12:00 y quedó con fecha de ayer.
    const ref = f(8, 11, 32);
    expect(motivo(resolverHora("12:00", ref, ref), ref)).toMatch(/no el día/);
    expect(motivo(resolverHora("06:00", ref, ref), ref), "otra hora de hoy").toBeNull();
    expect(motivo(f(8, 23, 50), f(9, 0, 10)), "mismo turno de noche").toBeNull();
    expect(motivo(resolverHora("12:00", f(9, 0, 10), f(9, 0, 10)), f(9, 0, 10)), "de noche, el turno anterior ya es otro día").not.toBeNull();
    // Al corregir, el día es el del registro.
    expect(motivo(resolverCorreccion("12:00", f(8, 11, 0), ref, CONFIG_POR_DEFECTO), f(8, 11, 0), undefined, ref)).not.toBeNull();
    expect(motivo(f(8, 14, 0), f(8, 15, 0)), "corregir un registro de ayer en su mismo día").toBeNull();
    expect(motivo(resolverCorreccion("00:10", f(8, 23, 50), f(9, 1, 0), CONFIG_POR_DEFECTO), f(8, 23, 50))).toBeNull();
    // De noche, corregir 23:50 a una hora que aún no llega no la manda a la noche anterior.
    const noche = f(8, 23, 50);
    const antes = resolverCorreccion("00:10", noche, f(9, 0, 5), CONFIG_POR_DEFECTO);
    expect(antes).toEqual(f(9, 0, 10));
    expect(motivo(antes, noche, undefined, f(9, 0, 5))).not.toBeNull();
    // Se escribió 12:00 a las 11:58: a las 12:03 ya pasó y se guarda en el mismo día.
    expect(motivo(resolverControl("12:00", f(8, 11, 58), f(8, 11, 59), CONFIG_POR_DEFECTO), f(8, 11, 58), undefined, f(8, 11, 59))).not.toBeNull();
    expect(resolverControl("12:00", f(8, 11, 58), f(8, 12, 3), CONFIG_POR_DEFECTO)).toEqual(f(8, 12, 0));
    expect(resolverControl("23:50", f(9, 0, 10), f(9, 0, 30), CONFIG_POR_DEFECTO)).toEqual(f(8, 23, 50));
    // Al anotar de noche, «00:00» a las 23:58 es la que viene: se frena, y a las 00:02 ya se puede.
    const cero = resolverControl("00:00", f(8, 23, 58), f(8, 23, 58), CONFIG_POR_DEFECTO);
    expect(cero).toEqual(f(9, 0, 0));
    expect(motivo(cero, f(8, 23, 58), undefined, f(8, 23, 58))).not.toBeNull();
    expect(motivo(cero, f(8, 23, 58), undefined, f(9, 0, 2))).toBeNull();
    // Ingreso: vale desde su mismo minuto.
    expect(motivo(f(8, 9, 0), ref, iso(8, 10, 0))).toMatch(/ingreso a la UCI/);
    expect(motivo(f(8, 10, 0), ref, new Date(2026, 11, 8, 10, 0, 40).toISOString())).toBeNull();
  });

  it("sin datos la hora vence; con datos, no", () => {
    const c = { ...CONTROL_VACIO, hora: "09:00", base: hora.toISOString() };
    const tarde = new Date(2026, 11, 8, 14, 0);
    expect(horaVencida(c, ahora)).toBe(false);
    expect(horaVencida(c, tarde)).toBe(true);
    expect(horaVencida({ ...c, temp: "37" }, tarde)).toBe(false);
    expect(horaVencida(c, tarde, tarde.getTime()), "recién borrado para corregirlo").toBe(false);
    expect(horaVencida({ ...c, sinMedir: true, diuresis: "350" }, tarde), "lo oculto también cuenta").toBe(false);
  });

  it("«sin medir» sin descripción y un RUT en la observación no se guardan en silencio", () => {
    expect(armarControl(pac, { ...CONTROL_VACIO, temp: "37", sinMedir: true }, hora)).toBe("Describe la cantidad o el aspecto.");
    expect(armarControl(pac, { ...CONTROL_VACIO, temp: "37", obs: "12.345.678-5" }, hora)).toMatch(/RUT/);
    expect(armarBorrador(base({ valor: "37", obs: "12.345.678-5" })), "también al corregir").toMatch(/RUT/);
    expect(armarControl(pac, { ...CONTROL_VACIO, sinMedir: true, noMedida: "12.345.678-5" }, hora), "ni en la cantidad o aspecto").toMatch(/RUT/);
  });
});

describe("resolverCorreccion", () => {
  const f = (dia: number, h: number, m = 0) => new Date(2026, 11, dia, h, m);
  it("de 23:50 a 00:10 pasa al día siguiente", () => {
    expect(resolverCorreccion("00:10", f(8, 23, 50), f(9, 1), CONFIG_POR_DEFECTO)).toEqual(f(9, 0, 10));
  });
  it("un registro antiguo no cambia de día, con o sin otra hora", () => {
    expect(resolverCorreccion("08:00", f(8, 8), f(9, 10), CONFIG_POR_DEFECTO)).toEqual(f(8, 8));
    expect(resolverCorreccion("07:30", f(8, 8), f(9, 10), CONFIG_POR_DEFECTO)).toEqual(f(8, 7, 30));
  });
  it("si la hora se acepta, queda en la fecha del registro", () => {
    expect(resolverCorreccion("22:00", f(8, 23, 50), f(9, 1), CONFIG_POR_DEFECTO)).toEqual(f(8, 22));
  });
});
