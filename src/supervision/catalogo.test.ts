import { describe, expect, it } from "vitest";
import { PAUTAS, armarHojas, cumplePauta, fechaHoja, nombreCorto, pautaDe, pide, resumen } from "./catalogo";
import type { PautaAplicada } from "./tipos";
import { buscarUsuario, etiquetaRol, fijarDotacion, DOTACION_DEMO, puedeRegistrar, soloLectura, tituloProfesional } from "@core/index";

describe("catálogo PCIAAS v0.6 (copia del papel)", () => {
  it("las 21 pautas que usa la UCIA, por página", () => {
    expect(PAUTAS.map((p) => p.pagina)).toEqual([5, 6, 8, 9, 10, 11, 12, 13, 14, 17, 18, 19, 20, 21, 22, 23, 25, 26, 27, 30, 34]);
  });
  it("requisitos por pauta como en el papel (mismos números que el servidor)", () => {
    const n = Object.fromEntries(PAUTAS.map((p) => [p.pagina, p.requisitos.length]));
    expect(n).toEqual({ 5: 5, 6: 8, 8: 4, 9: 5, 10: 8, 11: 4, 12: 4, 13: 6, 14: 6, 17: 8, 18: 7, 19: 7, 20: 8, 21: 2, 22: 2, 23: 8, 25: 7, 26: 7, 27: 8, 30: 8, 34: 13 });
  });
  it("N/A solo donde el papel lo trae", () => {
    expect(PAUTAS.filter((p) => p.opciones.includes("NA")).map((p) => p.pagina)).toEqual([5, 8, 9, 10, 13, 14, 23]);
  });
  it("textos exactos: la pág. 26 es la misma del piloto", () => {
    expect(pautaDe(26)!.requisitos.map((r) => r.texto)).toEqual([
      "Realiza higiene de manos.", "Se instala EPP.", "Pre oxigena al paciente.",
      "Introduce la sonda sin aspirar y retirar en forma rotatoria, no demorando más de cinco segundos en cada repetición.",
      "Realizar lavado de la sonda de aspiración utilizando suero y jeringa de primer uso.", "Realiza retiro de EPP.", "Se higieniza las manos."
    ]);
  });
  it("cada observación tiene sus columnas Sí/No(/N/A) y las casillas caen dentro de la tabla", () => {
    for (const p of PAUTAS) {
      expect(p.columnas.length).toBe(p.nObs * p.opciones.length);
      expect(p.obsX.length).toBe(p.nObs);
      for (const r of p.requisitos) expect(r.y1).toBeGreaterThan(r.y0);
      expect(p.cumple.y0).toBeGreaterThanOrEqual(p.requisitos.at(-1)!.y1 - 0.5);
      expect(p.resumen.filas.length).toBe(4);
    }
  });
  it("qué pide cada pauta", () => {
    expect(pide(pautaDe(11)!, "producto")).toBe(true);
    expect(pide(pautaDe(25)!, "supervisado")).toBe(false);
    expect(pide(pautaDe(25)!, "paciente")).toBe(true);
    expect(pide(pautaDe(20)!, "estamento")).toBe(false);
    expect(pautaDe(5)!.requisitos.map((r) => r.seccion)).toEqual(["REQUISITO – MOMENTO 1", "REQUISITO - MOMENTO 2", "REQUISITO - MOMENTO 3", "REQUISITO - MOMENTO 4", "REQUISITO - MOMENTO 5"]);
  });
  it("nombres cortos legibles", () => {
    expect(nombreCorto(pautaDe(10)!)).toBe("Retiro EPP");
    expect(nombreCorto(pautaDe(21)!)).toBe("Indicación y mantención de CVC");
    expect(nombreCorto(pautaDe(34)!)).toBe("Aseos recurrentes por C. difficile");
  });
});

describe("«Cumple» y el cuadro de la hoja", () => {
  it("todos los que aplican en Sí; N/A no cuenta; incompleta o todo N/A no tiene veredicto", () => {
    expect(cumplePauta(["S", "S"], 2)).toBe(true);
    expect(cumplePauta(["S", "N"], 2)).toBe(false);
    expect(cumplePauta(["S", "NA"], 2)).toBe(true);
    expect(cumplePauta(["NA", "NA"], 2)).toBeNull();
    expect(cumplePauta(["S", null], 2)).toBeNull();
  });
  const it0 = (o: Partial<PautaAplicada>): PautaAplicada => ({ id: Math.random().toString(36), fecha: "2026-12-07", registrado: "", pagina: 26, version: "PCIAAS v0.6", aplico: "Jefatura UCIA", supervisado: "", estamento: "", cama: "", paciente: "", producto: "", respuestas: [], cumple: "SI", observacion: "", anulada: false, origen: "supervision", ...o });
  it("resumen (a, b, c, %) sin anuladas", () => {
    expect(resumen([it0({}), it0({ cumple: "NO" }), it0({ cumple: "SI", anulada: true }), it0({ cumple: "" })])).toEqual({ a: 2, b: 1, c: 1, pct: 50 });
  });
  it("hojas: por pauta y por supervisor, de a tantas columnas como trae el papel", () => {
    const items = [...Array(6)].map((_, i) => it0({ fecha: `2026-12-0${i + 1}` })).concat([it0({ aplico: "Subrogancia UCIA" }), it0({ pagina: 19 })]);
    const h = armarHojas(items);
    expect(h.map((x) => [x.pauta.pagina, x.supervisor, x.obs.length])).toEqual([[19, "Jefatura UCIA", 1], [26, "Jefatura UCIA", 4], [26, "Jefatura UCIA", 2], [26, "Subrogancia UCIA", 1]]);
  });
  it("fecha como se escribe en la hoja", () => expect(fechaHoja("2026-12-07")).toBe("07-12-2026"));
});

describe("perfil Supervisión", () => {
  it("se entra con el nombre; no registra nada clínico", () => {
    fijarDotacion(DOTACION_DEMO);
    const j = buscarUsuario("jefatura")!;
    expect(j.rol).toBe("SUPERVISION");
    expect(tituloProfesional(j)).toBe("Jefatura UCIA");
    expect(etiquetaRol("SUPERVISION")).toMatch(/Supervisión/);
    expect(soloLectura("SUPERVISION")).toBe(true);
    expect(puedeRegistrar("SUPERVISION", { tipo: "AUTOEXTUBACION" })).toBe(false);
  });
  it("la hoja «usuarios» con rol SUPERVISION se reconoce", () => {
    const d = fijarDotacion([{ correo: "jefatura@supervision.ucia", nombre: "Jefatura UCIA", turno: "", rol: "SUPERVISION" }]);
    expect(d[0]!.rol).toBe("SUPERVISION");
    fijarDotacion(DOTACION_DEMO);
  });
});

describe("fondos de la hoja", async () => {
  const { baseFondos } = await import("./HojaPapel");
  // El sitio de la app es SITIO_PWA (en el fork, kaptus.kaironda.com/app/; en el repo de Diego, su GitHub Pages).
  const { SITIO_PWA } = await import("../estacion/PanelLlave");
  it("en GitHub Pages y en la demo, del propio sitio; servida por Apps Script, del sitio de la app", () => {
    expect(baseFondos("diegonicolasmelo-cell.github.io", "/RCE-ALMA/")).toBe("/RCE-ALMA/pautas/");
    expect(baseFondos("n-abc123-0lu-script.googleusercontent.com", "/")).toBe(`${SITIO_PWA}pautas/`);
  });
});
