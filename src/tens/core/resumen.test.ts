import { describe, expect, it } from "vitest";
import { PACIENTE, f, iso, reg } from "./prueba-util";
import type { PertenenciaTens } from "./pertenencias";
import type { BloqueAlma } from "./resumen";
import { bloqueAlma, resumenAlma, textoAlma } from "./resumen";
import { totales } from "./sumas";
import { CONFIG_POR_DEFECTO } from "./tipos";
import type { RegistroTens } from "./tipos";

const c = CONFIG_POR_DEFECTO;
/** Martes 8, 15:00: turno día en curso (08:00–20:00); el anterior es la noche del 7. */
const AHORA = f(8, 15);
const resumen = (regs: RegistroTens[], pert: PertenenciaTens[] = [], ahora = AHORA) => resumenAlma(regs, pert, PACIENTE, ahora, c);
const temp = (id: string, tempC: number, horaControl: string, p: Partial<RegistroTens> = {}) =>
  reg({ id, tipo: "TEMPERATURA", tempC, clase: null, ml: null, horaControl, ...p });
const otra = (id: string, detalle: string | null, ml: number, horaControl: string) => reg({ id, clase: "OTRA", detalle, ml, horaControl });

let nPert = 0;
const pert = (texto: string, escritoEn: string, p: Partial<PertenenciaTens> = {}): PertenenciaTens => ({
  id: `p${++nPert}`, pid: "pid-01", cama: 7, version: nPert, tipo: "VERSION", texto, entrega: [], recibe: null, anticipada: false,
  cerrada: false, previo: null, autor: "Tens Uno Inventada", escritoEn, en: escritoEn, ...p
});

const TITULOS = ["Temperatura", "Diuresis", "Otras pérdidas", "Pertenencias"];
const titulosDe = (texto: string) => texto.split("\n").filter((l) => TITULOS.includes(l));
/** Las líneas de una sección del texto. */
const seccion = (b: BloqueAlma, titulo: string): string[] => {
  const lineas = textoAlma(b).split("\n");
  const i = lineas.indexOf(titulo);
  const fin = lineas.findIndex((l, k) => k > i && TITULOS.includes(l));
  return lineas.slice(i + 1, fin === -1 ? undefined : fin);
};

describe("resumenAlma · temperatura", () => {
  it("test_max_min: en orden de hora, con la máxima y la mínima", () => {
    const { actual } = resumen([temp("b", 38.4, iso(8, 14)), temp("a", 36.5, iso(8, 9)), temp("c", 37, iso(8, 11))]);
    expect(actual.temperaturas.map((x) => x.tempC)).toEqual([36.5, 37, 38.4]);
    expect([actual.tMax, actual.tMin]).toEqual([38.4, 36.5]);
    expect(seccion(actual, "Temperatura")).toEqual(["09:00 36,5 °C", "11:00 37,0 °C", "14:00 38,4 °C", "Máxima 38,4 °C · mínima 36,5 °C"]);
  });
  it("sin controles no hay máxima ni mínima", () => {
    const { actual } = resumen([]);
    expect([actual.tMax, actual.tMin]).toEqual([null, null]);
    expect(seccion(actual, "Temperatura")).toEqual(["Sin controles"]);
  });
});

describe("resumenAlma · pérdidas", () => {
  it("test_diuresis_suma_turno", () => {
    const { actual } = resumen([
      reg({ id: "b", ml: 250, horaControl: iso(8, 12) }), reg({ id: "a", ml: 1000, horaControl: iso(8, 9) }),
      reg({ id: "x", ml: 999, horaControl: iso(7, 12) }), reg({ id: "y", ml: 999, pid: "pid-02" })
    ]);
    expect(actual.diuresis.total).toBe(1250);
    expect(actual.diuresis.mediciones.map((m) => m.ml)).toEqual([1000, 250]);
    expect(seccion(actual, "Diuresis")).toEqual(["Total 1.250 mL", "09:00 1.000 mL", "12:00 250 mL"]);
  });
  it("test_otras_agrupa_vomito_y_Vómito: mayúsculas, tildes y espacios repetidos no separan; se muestra la primera forma escrita", () => {
    const { actual } = resumen([
      otra("c", "VÓMITO", 30, iso(8, 13)), otra("a", " vomito ", 100, iso(8, 9)), otra("b", "Vómito", 50, iso(8, 11)),
      otra("d", "Drenaje  izquierdo", 5, iso(8, 10)), otra("e", "drenaje izquierdo", 6, iso(8, 12))
    ]);
    expect(actual.otras.map((g) => [g.nombre, g.total])).toEqual([["vomito", 180], ["Drenaje izquierdo", 11]]);
    expect(actual.otras[0]?.mediciones.map((m) => m.ml)).toEqual([100, 50, 30]);
  });
  it("la ñ sí distingue palabras", () => {
    expect(resumen([otra("a", "pano", 1, iso(8, 9)), otra("b", "paño", 2, iso(8, 10))]).actual.otras).toHaveLength(2);
  });
  it("test_vomito_viejo_va_a_otras, junto a la «Otra» con el mismo nombre", () => {
    const { actual } = resumen([
      reg({ id: "v", clase: "VOMITO", ml: 80, horaControl: iso(8, 9) }), otra("o", "vómito", 20, iso(8, 10)),
      reg({ id: "s", clase: "SNG", ml: 40, horaControl: iso(8, 8, 30) })
    ]);
    expect(actual.otras.map((g) => [g.nombre, g.total])).toEqual([["SNG", 40], ["Vómito", 100]]);
    expect(actual.diuresis.mediciones).toEqual([]);
  });
  it("una «Otra» guardada antes, sin nombre (null o undefined), sale como «Otra»", () => {
    const { detalle: _d, ...viejo } = otra("a", null, 10, iso(8, 9));
    const { actual } = resumen([viejo as RegistroTens, otra("b", null, 5, iso(8, 10))]);
    expect(actual.otras.map((g) => [g.nombre, g.total])).toEqual([["Otra", 15]]);
  });
  it("lo sin medir no se pierde ni se suma", () => {
    const { actual } = resumen([
      reg({ id: "d", clase: "DEPOSICION", ml: null, noMedida: "abundante", horaControl: iso(8, 10) }),
      reg({ id: "p", ml: null, noMedida: "pañal mojado", horaControl: iso(8, 11) }),
      reg({ id: "q", ml: 200, horaControl: iso(8, 9) })
    ]);
    expect(actual.diuresis).toMatchObject({ total: 200, sinMedir: [{ t: f(8, 11), texto: "pañal mojado" }] });
    expect(actual.otras).toEqual([{ nombre: "Deposición", total: 0, mediciones: [], sinMedir: [{ t: f(8, 10), texto: "abundante" }] }]);
    expect(seccion(actual, "Diuresis")).toEqual(["Total 200 mL", "09:00 200 mL", "Sin medir (no está en el total): 11:00 pañal mojado"]);
    expect(seccion(actual, "Otras pérdidas")).toEqual(["Deposición", "Sin medir (no está en el total): 10:00 abundante"]);
  });
  it("sin registro lo dice, sin un 0 que parezca medido", () => {
    const { actual } = resumen([]);
    for (const t of ["Diuresis", "Otras pérdidas", "Pertenencias"]) expect(seccion(actual, t)).toEqual(["Sin registro"]);
  });
  it("un RUT tecleado en un texto libre no sale en el resumen", () => {
    const { actual } = resumen(
      [otra("a", "drenaje 11.111.111-1", 10, iso(8, 9)), reg({ id: "b", ml: null, noMedida: "de 11.111.111-1", horaControl: iso(8, 10) })],
      [pert("Lentes\nCarnet 11.111.111-1", iso(8, 9))]
    );
    expect(textoAlma(actual)).not.toContain("11.111.111");
    expect(actual.otras.map((g) => [g.nombre, g.total])).toEqual([["Otra", 10]]);
    expect(actual.diuresis.sinMedir).toHaveLength(1);
    expect(actual.pertenencias.vigente).toHaveLength(2);
  });
});

describe("resumenAlma · qué entra y en qué turno", () => {
  it("test_anulado_y_revisar_no_entran; una corrección reemplaza", () => {
    const { actual } = resumen([
      reg({ id: "a", ml: 100 }), reg({ id: "ax", corrige: "a", anulado: true, ml: null, motivo: "error" }),
      reg({ id: "b", ml: 200 }), reg({ id: "b2", corrige: "b", ml: 250 }),
      reg({ id: "r", ml: 400, revisar: true }), temp("t", 39, iso(8, 9), { revisar: true })
    ]);
    expect(actual.diuresis.mediciones.map((m) => m.ml)).toEqual([250]);
    expect(actual.temperaturas).toEqual([]);
  });
  it("test_turno_anterior_corta_a_las_8_y_20: las 08:00 en punto son del día y las 20:00 de la noche", () => {
    const regs = [
      reg({ id: "a", ml: 1, horaControl: iso(7, 19, 59) }), reg({ id: "b", ml: 2, horaControl: iso(7, 20) }),
      reg({ id: "c", ml: 4, horaControl: iso(8, 7, 59) }), reg({ id: "d", ml: 8, horaControl: iso(8, 8) }),
      temp("t", 37, iso(8, 8)), temp("u", 38, iso(7, 20))
    ];
    const dia = resumen(regs);
    expect([dia.anterior.inicio, dia.anterior.fin]).toEqual([f(7, 20), f(8, 8)]);
    expect([dia.actual.inicio, dia.actual.fin]).toEqual([f(8, 8), f(8, 20)]);
    expect([dia.actual.diuresis.total, dia.anterior.diuresis.total]).toEqual([8, 6]);
    expect([dia.actual.tMax, dia.anterior.tMax]).toEqual([37, 38]);
    const noche = resumen(regs, [], f(8, 3));
    expect([noche.actual.inicio, noche.anterior.inicio]).toEqual([f(7, 20), f(7, 8)]);
    expect([noche.actual.diuresis.total, noche.anterior.diuresis.total]).toEqual([6, 1]);
  });
  it("lo anterior al ingreso no entra, igual que en los totales", () => {
    const p = { ...PACIENTE, ingreso: iso(8, 10) };
    const { actual } = resumenAlma(
      [reg({ id: "a", ml: 100, horaControl: iso(8, 9) }), reg({ id: "b", ml: 50, horaControl: iso(8, 10) }), temp("t", 37, iso(8, 9))],
      [], p, AHORA, c
    );
    expect(actual.diuresis.total).toBe(50);
    expect(actual.temperaturas).toEqual([]);
  });
  it("cuadra con totales() en los dos turnos", () => {
    const regs = [
      reg({ id: "a", ml: 300, horaControl: iso(8, 9) }), reg({ id: "b", clase: "VOMITO", ml: 70, horaControl: iso(8, 10) }),
      otra("c", "vómito", 30, iso(8, 11)), otra("d", null, 15, iso(8, 12)), otra("e", "Drenaje", 45, iso(8, 8)),
      reg({ id: "f", clase: "DEPOSICION", ml: null, noMedida: "líquida", horaControl: iso(8, 13) }),
      reg({ id: "g", ml: 99, noMedida: "aprox", horaControl: iso(8, 13) }), reg({ id: "h", ml: 12.5, horaControl: iso(8, 13) }),
      reg({ id: "i", ml: 500, horaControl: iso(7, 23) }), otra("j", "Sudor", 25, iso(8, 7, 59)),
      reg({ id: "k", ml: 800, revisar: true }), reg({ id: "l", ml: 60, pid: "pid-02" })
    ];
    const r = resumen(regs);
    for (const [b, cuando] of [[r.actual, AHORA], [r.anterior, f(8, 3)]] as const) {
      const t = totales(regs, PACIENTE, cuando, c).turno;
      expect(b.diuresis.total).toBe(t.porClase.DIURESIS);
      expect(b.diuresis.total + b.otras.reduce((s, g) => s + g.total, 0)).toBe(t.ml);
      const sinMedir = b.diuresis.sinMedir.length + b.otras.reduce((s, g) => s + g.sinMedir.length, 0);
      expect(sinMedir).toBe(Object.values(t.sinMedir).reduce((s, n) => s + n, 0));
      expect(t.ml).toBeGreaterThan(0);
    }
  });
});

describe("resumenAlma · pertenencias", () => {
  it("test_pertenencia_cambiada_en_turno: lo agregado y lo quitado, contra la lista al empezar el turno", () => {
    const r = resumen([], [pert("- Lentes\n- Anillo", iso(7, 21)), pert("Lentes\nCelular", iso(8, 10))]);
    expect(r.actual.pertenencias).toEqual({ vigente: ["Lentes", "Celular"], cambiaronEnTurno: ["Celular", "Anillo (se quitó)"], entregadas: false });
    expect(r.anterior.pertenencias).toEqual({ vigente: ["Lentes", "Anillo"], cambiaronEnTurno: ["Lentes", "Anillo"], entregadas: false });
    expect(seccion(r.actual, "Pertenencias")).toEqual(["Lentes", "Celular", "Cambió en el turno: Celular; Anillo (se quitó)"]);
  });
  it("si no cambió en el turno, no destaca nada; otro paciente no se mezcla", () => {
    const r = resumen([], [pert("Lentes", iso(6, 21)), pert("Reloj", iso(8, 9), { pid: "pid-02" })]);
    expect(r.actual.pertenencias).toMatchObject({ vigente: ["Lentes"], cambiaronEnTurno: [] });
  });
  it("entregadas al egreso: ya no están vigentes, salvo lo que no se entregó", () => {
    const entrega = pert("Lentes\nAnillo", iso(8, 12), {
      tipo: "ENTREGA", cerrada: true, recibe: "hija",
      entrega: [{ item: "Lentes", entregado: true, a: "hija" }, { item: "Anillo", entregado: false, a: "" }]
    });
    const r = resumen([], [pert("Lentes\nAnillo", iso(7, 21)), entrega]);
    expect(r.actual.pertenencias).toEqual({ vigente: ["Anillo"], cambiaronEnTurno: ["Lentes (entregado)"], entregadas: true });
    expect(r.anterior.pertenencias).toMatchObject({ vigente: ["Lentes", "Anillo"], entregadas: false });
    expect(seccion(r.actual, "Pertenencias")).toContain("Entregadas al egreso");
  });
});

describe("resumenAlma · pertenencias en el borde del turno", () => {
  const entregaTotal = (escritoEn: string) =>
    pert("Lentes", escritoEn, { tipo: "ENTREGA", cerrada: true, recibe: "hija", entrega: [{ item: "Lentes", entregado: true, a: "hija" }] });
  it("un cambio a las 08:00 en punto es del turno día; a las 07:59, de la noche", () => {
    const enPunto = resumen([], [pert("Lentes", iso(8, 8))]);
    expect(enPunto.anterior.pertenencias).toMatchObject({ vigente: [], cambiaronEnTurno: [] });
    expect(enPunto.actual.pertenencias.cambiaronEnTurno).toEqual(["Lentes"]);
    const antes = resumen([], [pert("Lentes", iso(8, 7, 59))]);
    expect(antes.anterior.pertenencias.cambiaronEnTurno).toEqual(["Lentes"]);
    expect(antes.actual.pertenencias).toMatchObject({ vigente: ["Lentes"], cambiaronEnTurno: [] });
  });
  it("lo entregado en el turno anterior no se repite como cambio del actual", () => {
    const r = resumen([], [pert("Lentes", iso(6, 9)), entregaTotal(iso(8, 5))]);
    expect(r.anterior.pertenencias.cambiaronEnTurno).toEqual(["Lentes (entregado)"]);
    expect(r.actual.pertenencias).toEqual({ vigente: [], cambiaronEnTurno: [], entregadas: true });
  });
  it("de dos anillos se quita uno: cuenta uno solo; y si se agrega otro, también", () => {
    const quita = resumen([], [pert("Anillo\nAnillo", iso(7, 9)), pert("Anillo", iso(8, 9))]);
    expect(quita.actual.pertenencias.cambiaronEnTurno).toEqual(["Anillo (se quitó)"]);
    const agrega = resumen([], [pert("Anillo", iso(7, 9)), pert("Anillo\nAnillo", iso(8, 9))]);
    expect(agrega.actual.pertenencias.cambiaronEnTurno).toEqual(["Anillo"]);
  });
});

describe("resumenAlma · lo que queda fuera se cuenta", () => {
  it("por revisar: por turno, solo vigentes de este paciente, sin mostrar sus valores", () => {
    const r = resumen([
      reg({ id: "a", ml: 300 }), reg({ id: "b", corrige: "a", ml: 350, revisar: true }), temp("t", 39.9, iso(8, 9), { revisar: true }),
      reg({ id: "n", ml: 777, revisar: true, horaControl: iso(8, 3) }), reg({ id: "o", revisar: true, pid: "pid-02" }),
      reg({ id: "x", revisar: true }), reg({ id: "y", corrige: "x", anulado: true, ml: null, motivo: "error" })
    ]);
    expect([r.actual.porRevisar, r.anterior.porRevisar]).toEqual([2, 1]);
    expect(textoAlma(r.actual)).toContain("2 controles por revisar, no incluidos");
    expect(textoAlma(r.anterior)).toContain("1 control por revisar, no incluido");
    expect(textoAlma(r.actual)).not.toMatch(/350|39,9/);
  });
  it("anteriores al ingreso (caso A6)", () => {
    const { actual } = resumenAlma([temp("t", 38.8, iso(8, 8, 10))], [], { ...PACIENTE, ingreso: iso(8, 8, 15) }, AHORA, c);
    expect([actual.porRevisar, actual.anterioresAlIngreso]).toEqual([0, 1]);
    expect(textoAlma(actual)).toContain("1 control anterior al ingreso, no incluido");
    expect(textoAlma(actual)).not.toContain("38,8");
  });
  it("si no queda nada fuera, no se dice nada", () => {
    expect(textoAlma(resumen([reg({ id: "a" })]).actual)).not.toContain("incluido");
  });
});

describe("textoAlma", () => {
  it("test_orden_del_texto: los cuatro títulos en el orden de ALMA, con y sin datos", () => {
    const lleno = resumen(
      [otra("o", "Vómito", 10, iso(8, 9)), reg({ id: "d" }), temp("t", 37, iso(8, 9))], [pert("Lentes", iso(8, 9))]
    ).actual;
    expect(titulosDe(textoAlma(lleno))).toEqual(TITULOS);
    expect(titulosDe(textoAlma(resumen([]).actual))).toEqual(TITULOS);
    expect(seccion(lleno, "Otras pérdidas")).toEqual(["Vómito: total 10 mL", "09:00 10 mL"]);
  });
  it("empieza con el turno y su fecha", () => {
    const r = resumen([]);
    expect(textoAlma(r.actual).split("\n")[0]).toBe("Turno día 08-12 · 08:00 a 20:00");
    expect(textoAlma(r.anterior).split("\n")[0]).toBe("Turno noche 07-12 · 20:00 a 08:00");
  });
});

describe("bloqueAlma · toda la estadía", () => {
  it("junta los turnos de la hoja de registro, sin otros pacientes ni reemplazados", () => {
    const b = bloqueAlma([
      temp("a", 36.5, iso(7, 9)), temp("b", 39, iso(7, 23)), temp("b2", 38, iso(7, 23), { corrige: "b" }), temp("c", 37, iso(8, 9)),
      temp("x", 40, iso(8, 9), { pid: "pid-02" })
    ], [], { ...PACIENTE, ingreso: iso(7, 8) }, { inicio: f(7, 8), fin: f(8, 15) });
    expect(b.temperaturas.map((x) => x.tempC)).toEqual([36.5, 38, 37]);
  });
});
