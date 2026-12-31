import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO, totales } from "../core";
import { PACIENTE, f, iso, reg } from "../core/prueba-util";
import type { DatosTens } from "./formato";
import { armarResumen, textoResumen } from "./textoResumen";

const AHORA = f(8, 15);
const datos = (p: Partial<DatosTens> = {}): DatosTens => ({
  pacientes: [PACIENTE], registros: [reg({ id: "a", ml: 300 })], rechazados: [], porSubir: new Set(), pendientes: 0, deOtros: 0, pertenenciasDeOtros: 0, pertenenciasMias: 0,
  ultima: iso(8, 14, 58), servidorEn: iso(8, 14, 58), bajadaAMedias: false, censoEn: null, config: CONFIG_POR_DEFECTO, totalesServidor: {}, error: null,
  pertenencias: [], ...p
});

const fila = {
  id: "p1", pid: PACIENTE.pid, cama: 7, version: 0, tipo: "VERSION" as const, texto: "Lentes", entrega: [], recibe: null, anticipada: false,
  cerrada: false, previo: null, autor: "Tens Uno Inventada", escritoEn: iso(8, 9), en: null, motivo: null
};

describe("resumen para copiar", () => {
  it("lleva la cama, el sello, y el turno actual antes del anterior", () => {
    const t = textoResumen(PACIENTE.cama, armarResumen(datos(), PACIENTE, AHORA));
    expect(t.split("\n")[0]).toBe("Cama 7 · Datos hasta 14:58");
    expect(t.indexOf("Turno día 08-12")).toBeGreaterThan(0);
    expect(t.indexOf("Turno noche 07-12")).toBeGreaterThan(t.indexOf("Turno día 08-12"));
    expect(t).not.toContain(PACIENTE.pid);
  });
  it("con anotaciones por subir o sin novedades recientes avisa que puede estar incompleto", () => {
    for (const d of [datos({ pendientes: 1 }), datos({ ultima: iso(8, 14) }), datos({ ultima: null })]) {
      expect(textoResumen(7, armarResumen(d, PACIENTE, AHORA)).split("\n")[0]).toMatch(/ · Puede estar incompleto$/);
    }
  });
  it("si el servidor tiene otro total, al teléfono le faltan registros: también avisa", () => {
    const delServidor = totales([reg({ id: "a", ml: 300 }), reg({ id: "b", ml: 200 })], PACIENTE, AHORA, CONFIG_POR_DEFECTO);
    expect(armarResumen(datos({ totalesServidor: { [PACIENTE.pid]: delServidor } }), PACIENTE, AHORA).incompleto).toBe(true);
    const igual = totales(datos().registros, PACIENTE, AHORA, CONFIG_POR_DEFECTO);
    expect(armarResumen(datos({ totalesServidor: { [PACIENTE.pid]: igual } }), PACIENTE, AHORA).incompleto).toBe(false);
  });
  it.each(["turno", "dia", "ingreso"] as const)("basta con que difiera solo el total de «%s»", (ventana) => {
    const srv = totales(datos().registros, PACIENTE, AHORA, CONFIG_POR_DEFECTO);
    srv[ventana] = { ...srv[ventana], ml: srv[ventana].ml + 1 };
    expect(armarResumen(datos({ totalesServidor: { [PACIENTE.pid]: srv } }), PACIENTE, AHORA).incompleto).toBe(true);
  });
  it("de día, si falta una diuresis de la noche, el turno anterior no dice «Sin registro» a secas (caso A1)", () => {
    const ahora = f(8, 8, 20);
    const srv = totales([reg({ id: "n", ml: 900, horaControl: iso(8, 3) })], PACIENTE, ahora, CONFIG_POR_DEFECTO);
    const d = datos({ registros: [], ultima: iso(8, 8, 20), servidorEn: iso(8, 8, 20), totalesServidor: { [PACIENTE.pid]: srv } });
    const t = textoResumen(7, armarResumen(d, PACIENTE, ahora));
    expect(t).toContain("Puede estar incompleto");
    expect(t).not.toMatch(/Sin registro|Sin controles/);
    expect(t.match(/En este teléfono no hay datos: puede faltar información/g)).toHaveLength(8);
  });
  it("con la bajada a medias avisa aunque los totales cuadren (caso A8: temperaturas que faltan)", () => {
    const igual = totales(datos().registros, PACIENTE, AHORA, CONFIG_POR_DEFECTO);
    const r = armarResumen(datos({ bajadaAMedias: true, totalesServidor: { [PACIENTE.pid]: igual } }), PACIENTE, AHORA);
    expect(r.incompleto).toBe(true);
    expect(textoResumen(7, r)).not.toContain("Sin controles");
  });
  it("completo, una sección vacía dice «Sin registro» y «Sin controles»", () => {
    const t = textoResumen(7, armarResumen(datos(), PACIENTE, AHORA));
    expect(t).toMatch(/Temperatura\nSin controles/);
    expect(t).toMatch(/Otras pérdidas\nSin registro/);
  });
  it("las pertenencias por subir o rechazadas se avisan, sin copiar la lista rechazada", () => {
    const aviso = (estadoLocal: "subida" | "pendiente" | "rechazada", pid = PACIENTE.pid) =>
      armarResumen(datos({ pertenencias: [{ ...fila, pid, estadoLocal }] }), PACIENTE, AHORA);
    expect(aviso("subida").avisos).toEqual([]);
    expect(aviso("pendiente").avisos).toEqual(["Pertenencias: hay cambios por subir."]);
    expect(aviso("rechazada").avisos).toEqual(["Pertenencias: hay cambios que no se guardaron y no están en este resumen."]);
    expect(aviso("rechazada", "pid-02").avisos).toEqual([]);
    const t = textoResumen(7, aviso("rechazada"));
    expect(t).toContain("no se guardaron");
    expect(t).not.toContain("Lentes");
  });
  it("un control rechazado se avisa, solo en su paciente y sin mostrar el valor", () => {
    const con = (...pids: string[]) => armarResumen(datos({
      rechazados: pids.map((pid, i) => ({ id: `r${i}`, motivo: "FORMATO", registro: reg({ id: `r${i}`, pid, ml: 512 }) }))
    }), PACIENTE, AHORA);
    expect(con("pid-02").avisos).toEqual([]);
    expect(con(PACIENTE.pid).avisos).toEqual(["1 control que no se guardó y no está en este resumen."]);
    expect(con(PACIENTE.pid, PACIENTE.pid).avisos).toEqual(["2 controles que no se guardaron y no están en este resumen."]);
    expect(textoResumen(7, con(PACIENTE.pid))).not.toContain("512");
  });
  it("una lista de pertenencias que el servidor rechazó no sale", () => {

    const vigente = (estadoLocal: "pendiente" | "rechazada") =>
      armarResumen(datos({ pertenencias: [{ ...fila, estadoLocal }] }), PACIENTE, AHORA).alma.actual.pertenencias.vigente;
    expect(vigente("pendiente")).toEqual(["Lentes"]);
    expect(vigente("rechazada")).toEqual([]);
  });
});
