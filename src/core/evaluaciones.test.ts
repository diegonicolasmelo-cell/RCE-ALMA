import { describe, expect, it } from "vitest";
import { ESCALAS, NE, calcularEscala, camposVisibles, claveChk, escalaDe, escalasDePestana, esEscalaSoloMedico, momentoDeEvaluacion, momentoPreciso, pestanasDePerfil, puntosApache, puntosSofa, resumenEvaluacion } from "./evaluaciones";

const todos = (id: Parameters<typeof escalaDe>[0], v: number) => Object.fromEntries(escalaDe(id).campos.map((c) => [c.id, v]));

describe("pestañas", () => {
  it("cinco bloques: previa a la UCI, delirio, fuerza y función, PVE y extubación, imagen", () => {
    expect(escalasDePestana("PREVIA").map((e) => e.id)).toEqual(["FRAGILIDAD", "BARTHEL"]);
    // 6-dic-2026: Charlson pasa al médico, con APACHE II y SOFA.
    expect(escalasDePestana("MEDICA").map((e) => e.id)).toEqual(["CHARLSON", "APACHE_II", "SOFA"]);
    expect(escalasDePestana("CONCIENCIA").map((e) => e.id)).toEqual(["CAM_ICU", "S5Q"]);
    expect(escalasDePestana("FUERZA").map((e) => e.id)).toEqual(["MRC_SS", "FSS_ICU", "CPAX", "IMS", "DINAMOMETRIA", "FUERZA_RESPIRATORIA"]);
    expect(escalasDePestana("PVE").map((e) => e.id)).toEqual(["TOS_DEGLUCION", "VISAGE", "VIA_AEREA"]);
    expect(escalasDePestana("IMAGEN").map((e) => e.id)).toEqual(["ECOGRAFIA"]);
  });
  it("fragilidad, Barthel y Charlson son datos únicos del episodio", () => {
    expect(ESCALAS.filter((e) => e.unico).map((e) => e.id)).toEqual(["FRAGILIDAD", "BARTHEL", "CHARLSON", "APACHE_II"]);
  });
  it("6-dic-2026: el médico ve solo su pestaña; la kinesiología, todas menos esa", () => {
    expect(pestanasDePerfil(true).map((p) => p.id)).toEqual(["MEDICA"]);
    expect(pestanasDePerfil(false).map((p) => p.id)).not.toContain("MEDICA");
    expect(["APACHE_II", "SOFA", "CHARLSON", "MRC_SS"].map(esEscalaSoloMedico)).toEqual([true, true, true, false]);
  });
});

describe("APACHE II (Knaus 1985), 6-dic-2026", () => {
  const normal = { temp: 37, pam: 85, fc: 80, fr: 16, fio2: 30, pao2: 95, paco2: 40, ph: 7.4, na: 140, k: 4, crea: 1, ira: 0, hto: 40, leu: 8, gcs: 15, edad: 40, cronica: 0 };
  it("todo normal, joven y sin salud crónica: 0", () => {
    expect(calcularEscala("APACHE_II", normal)).toMatchObject({ total: 0, completa: true });
  });
  it("suma por variable: fiebre 39,5 (3), PAM 55 (2), FC 145 (3), Glasgow 10 (5), 70 años (5), crónico no operado (5) = 23", () => {
    expect(calcularEscala("APACHE_II", { ...normal, temp: 39.5, pam: 55, fc: 145, gcs: 10, edad: 70, cronica: 5 })).toMatchObject({ total: 23, completa: true });
  });
  it("FiO₂ ≥ 50 %: puntúa el gradiente A-a; con FiO₂ < 50 %, la PaO₂", () => {
    // FiO2 60 %: A-aDO2 = 0,6·713 − 40/0,8 − 70 = 307,8 → 2 puntos.
    expect(puntosApache({ ...normal, fio2: 60, pao2: 70, paco2: 40 }).puntos["oxi"]).toBe(2);
    expect(puntosApache({ ...normal, fio2: 40, pao2: 58 }).puntos["oxi"]).toBe(3);
  });
  it("la creatinina duplica sus puntos con insuficiencia renal aguda", () => {
    expect(puntosApache({ ...normal, crea: 2.5, ira: 0 }).puntos["crea"]).toBe(3);
    expect(puntosApache({ ...normal, crea: 2.5, ira: 1 }).puntos["crea"]).toBe(6);
  });
  it("con un dato que falta NO hay total y dice cuál falta", () => {
    const { leu: _l, ...sin } = normal; void _l;
    const r = calcularEscala("APACHE_II", sin);
    expect(r.completa).toBe(false);
    expect(r.total).toBeNull();
    expect(r.falta).toContain("leucocitos");
  });
});

describe("SOFA (Vincent 1996), 6-dic-2026", () => {
  const base = { pafi: 450, sop: 0, plaq: 200, bili: 0.8, cv: 0, gcs: 15, crea: 0.9 };
  it("sin disfunción: 0", () => {
    expect(calcularEscala("SOFA", base)).toMatchObject({ total: 0, completa: true });
  });
  it("PaFi < 200 da 3 o 4 SOLO con soporte ventilatorio; sin soporte queda en 2", () => {
    expect(puntosSofa({ ...base, pafi: 150, sop: 1 }).sistemas.resp).toBe(3);
    expect(puntosSofa({ ...base, pafi: 80, sop: 1 }).sistemas.resp).toBe(4);
    expect(puntosSofa({ ...base, pafi: 150, sop: 0 }).sistemas.resp).toBe(2);
  });
  it("un caso completo: PaFi 180 con VM (3), plaquetas 90 (2), bilirrubina 2,5 (2), noradrenalina > 0,1 (4), Glasgow 9 (3), creatinina 2,1 (2) = 16", () => {
    expect(calcularEscala("SOFA", { pafi: 180, sop: 1, plaq: 90, bili: 2.5, cv: 4, gcs: 9, crea: 2.1 })).toMatchObject({ total: 16, completa: true });
  });
  it("la diuresis de 24 h sube el renal si es peor que la creatinina", () => {
    expect(puntosSofa({ ...base, crea: 1, diu: 350 }).sistemas.renal).toBe(3);
    expect(puntosSofa({ ...base, crea: 1, diu: 150 }).sistemas.renal).toBe(4);
  });
  it("con un dato que falta NO hay total", () => {
    const r = calcularEscala("SOFA", { ...base, bili: null });
    expect(r).toMatchObject({ completa: false, total: null });
    expect(r.falta).toContain("bilirrubina");
  });
});

describe("CAM-ICU (25-nov-2026)", () => {
  it("positivo = rasgos 1 y 2 y (3 o 4)", () => {
    expect(calcularEscala("CAM_ICU", { ne: 0, r1: 1, r2: 1, r3: 0, r4: 1 })).toMatchObject({ total: 1, interpretacion: "Delirio", completa: true });
    expect(calcularEscala("CAM_ICU", { ne: 0, r1: 1, r2: 1, r3: 0, r4: 0 })).toMatchObject({ total: 0, completa: true });
  });
  it("sin rasgo 1 es negativo aunque falten los otros", () => {
    expect(calcularEscala("CAM_ICU", { ne: 0, r1: 0 })).toMatchObject({ total: 0, interpretacion: "Sin delirio", completa: true });
  });
  it("no evaluable se guarda sin total; sin decir si se evaluó no se guarda", () => {
    expect(calcularEscala("CAM_ICU", { ne: 1 })).toMatchObject({ total: null, completa: true, interpretacion: "No evaluable" });
    expect(calcularEscala("CAM_ICU", {}).completa).toBe(false);
    // 29-nov-2026: S5Q de vuelta en el celular; 3 o más coopera.
    expect(calcularEscala("S5Q", { q1: 1, q2: 1, q3: 1, q4: 0, q5: 0 })).toMatchObject({ total: 3, interpretacion: "Coopera", completa: true });
    expect(calcularEscala("S5Q", { q1: 1, q2: 0, q3: 0, q4: 0, q5: 0 })).toMatchObject({ total: 1, interpretacion: "No coopera" });
    expect(calcularEscala("S5Q", { q1: 1 }).completa).toBe(false);
    // 30-nov-2026: gasometría; basta un valor (a veces solo la PaFi).
    expect(calcularEscala("GSA", { pafi: 180 })).toMatchObject({ total: 180, completa: true, lineas: ["PaFi 180"] });
    expect(calcularEscala("GSA", { ph: 7.32, pao2: 78, paco2: 48 }).lineas[0]).toBe("pH 7,32 · PaO₂ 78 · PaCO₂ 48");
    expect(calcularEscala("GSA", {}).completa).toBe(false);
    expect(calcularEscala("CAM_ICU", { ne: 0, r1: 1, r2: 1 }).completa).toBe(false);
  });
});

describe("MRC-ss (como en el RCE)", () => {
  it("12 movimientos de 0 a 5: subtotales /30 y total /60", () => {
    const r = calcularEscala("MRC_SS", todos("MRC_SS", 5));
    expect(r.total).toBe(60);
    expect(r.interpretacion).toBe("Sin DAUCI");
  });
  it("menos de 48 es DAUCI y menos de 36 DAUCI severa", () => {
    expect(calcularEscala("MRC_SS", { ...todos("MRC_SS", 4), m1d: 3 }).interpretacion).toMatch(/^DAUCI \(< 48\)/);
    expect(calcularEscala("MRC_SS", todos("MRC_SS", 4)).interpretacion).toBe("Sin DAUCI");
    expect(calcularEscala("MRC_SS", todos("MRC_SS", 2)).interpretacion).toMatch(/severa/);
  });
  it("sin los 12 no se guarda; con un NE se guarda sin total", () => {
    expect(calcularEscala("MRC_SS", { m1d: 5 }).completa).toBe(false);
    const ne = calcularEscala("MRC_SS", { ...todos("MRC_SS", 5), m3i: NE });
    expect(ne.completa).toBe(true);
    expect(ne.total).toBeNull();
  });
});

describe("FSS-ICU (manual: hasta 2 NE se promedian)", () => {
  it("5 actividades de 0 a 7, total /35", () => {
    expect(calcularEscala("FSS_ICU", todos("FSS_ICU", 7)).total).toBe(35);
  });
  it("2 NE se imputan con el promedio; con 3 no hay total", () => {
    expect(calcularEscala("FSS_ICU", { a1: 4, a2: 4, a3: 4, a4: NE, a5: NE }).total).toBe(20);
    expect(calcularEscala("FSS_ICU", { a1: 4, a2: 4, a3: NE, a4: NE, a5: NE }).total).toBeNull();
  });
});

describe("Previa a la UCI", () => {
  it("fragilidad: un nivel de 1 a 9 con su nombre", () => {
    expect(calcularEscala("FRAGILIDAD", { nivel: 5 }).lineas[0]).toBe("ECF 5 · Vive con fragilidad leve");
    expect(calcularEscala("FRAGILIDAD", {}).completa).toBe(false);
  });
  it("Barthel: las 10 actividades; 90 es dependencia moderada", () => {
    const v = { ...todos("BARTHEL", 10), b2: 5, b4: 5 };
    expect(calcularEscala("BARTHEL", v).total).toBe(90);
    expect(calcularEscala("BARTHEL", v).interpretacion).toBe("Dependencia moderada");
  });
  it("Charlson suma los pesos del RCE; la edad la agrega el PC", () => {
    const r = calcularEscala("CHARLSON", { [claveChk("c", 4)]: 1, [claveChk("c", 17)]: 1 });
    expect(r.total).toBe(7);
    expect(r.lineas[0]).toBe("Charlson 7 pts sin edad");
    expect(calcularEscala("CHARLSON", {}).total).toBe(0);
  });
});

describe("Fuerza y función", () => {
  it("Pimáx: valor absoluto y cargas al 50, 60, 70 y 80 %", () => {
    const r = calcularEscala("FUERZA_RESPIRATORIA", { pim: -60 });
    expect(r.total).toBe(60);
    expect(r.lineas[1]).toBe("Cargas (cmH₂O): 50% 30 · 60% 36 · 70% 42 · 80% 48");
    expect(r.interpretacion).toMatch(/Disminuida/);
  });
  it("prensión: los cortes dependen del sexo (11 kg hombre, 7 kg mujer)", () => {
    expect(calcularEscala("DINAMOMETRIA", { kg: 8 }, { sexo: "M" }).interpretacion).toMatch(/DAUCI \(corte 11/);
    expect(calcularEscala("DINAMOMETRIA", { kg: 8 }, { sexo: "F" }).interpretacion).toMatch(/Normal/);
  });
  it("CPAx: 10 dominios, total /50; IMS: nivel 0 a 10", () => {
    expect(calcularEscala("CPAX", todos("CPAX", 3)).total).toBe(30);
    expect(calcularEscala("IMS", { nivel: 3 }).interpretacion).toMatch(/sin marcha/);
  });
});

describe("PVE y extubación", () => {
  it("VISAGE: 4 ítems sí/no; ≥ 3 es alta probabilidad de éxito", () => {
    expect(calcularEscala("VISAGE", { v: 1, i: 1, a: 0, g: 1 }).interpretacion).toMatch(/alta probabilidad/);
    expect(calcularEscala("VISAGE", { v: 1 }).completa).toBe(false);
  });
  it("score de cuidados de vía aérea: 6 ítems de 0 a 3, total /18", () => {
    expect(calcularEscala("VIA_AEREA", todos("VIA_AEREA", 2)).total).toBe(12);
  });
  it("tos y deglución: el flujo pico interpreta la tos; azul de metileno y PTT solo con TQT", () => {
    expect(calcularEscala("TOS_DEGLUCION", { pcf: 55 }).interpretacion).toMatch(/ineficaz/);
    expect(camposVisibles(escalaDe("TOS_DEGLUCION"), "TET").map((c) => c.id)).toEqual(["pcf", "deg"]);
    expect(camposVisibles(escalaDe("TOS_DEGLUCION"), "TQT").map((c) => c.id)).toEqual(["pcf", "deg", "bdt", "ptt"]);
  });
});

describe("ecografía", () => {
  it("una fracción de engrosamiento bajo 20 % sugiere disfunción diafragmática", () => {
    const r = calcularEscala("ECOGRAFIA", { fd: 15, [claveChk("h", 1)]: 1 });
    expect(r.lineas[0]).toBe("FED D 15 % · Patrón B bilateral");
    expect(r.interpretacion).toMatch(/disfunción diafragmática/);
  });
});

describe("resumen", () => {
  it("una línea con el resultado, la interpretación y la nota", () => {
    expect(resumenEvaluacion("MRC_SS", todos("MRC_SS", 5), 60, "post sedación")).toBe("MRC-ss 60/60 · Sin DAUCI · post sedación");
    expect(resumenEvaluacion("FRAGILIDAD", { nivel: 5 }, 5)).toBe("Fragilidad: ECF 5 · Vive con fragilidad leve");
    expect(resumenEvaluacion("TOS_DEGLUCION", { pcf: 180, deg: 3 }, 180)).toBe("Tos y deglución: PCF 180 L/min · deglución adecuada · Tos eficaz (≥ 160 L/min)");
  });
  it("los registros de una versión anterior se siguen leyendo", () => {
    expect(resumenEvaluacion("DEGLUCION", { nivel: 1 }, null)).toBe("Deglución: Esporádica");
    expect(resumenEvaluacion("FLUJO_PICO_TOS", { pef: 60 }, 60)).toBe("Flujo pico de tos: 60 L/min");
  });
});

describe("hora real de la evaluación", () => {
  const ahora = new Date(2026, 10, 9, 0, 10);
  it("una hora posterior a la actual es de ayer; más de 12 h atrás no se acepta", () => {
    expect(momentoDeEvaluacion("23:50", ahora)?.getDate()).toBe(8);
    expect(momentoDeEvaluacion("10:00", ahora)).toBeNull();
    expect(momentoDeEvaluacion("25:00", ahora)).toBeNull();
  });
});

describe("momento preciso", () => {
  it("dos registros del mismo minuto quedan en el orden en que se anotaron, y nunca en el futuro", () => {
    const real = new Date(2026, 10, 10, 15, 9);
    const a = momentoPreciso(real, new Date(2026, 10, 10, 15, 9, 10));
    const b = momentoPreciso(real, new Date(2026, 10, 10, 15, 9, 40));
    expect(a.getTime()).toBeLessThan(b.getTime());
    expect(momentoPreciso(new Date(2026, 10, 10, 15, 0), new Date(2026, 10, 10, 15, 9, 40)).getMinutes()).toBe(0);
  });
});
