import { describe, expect, it } from "vitest";
import { crearApiTensMovil } from "./apiMovil";

const vacia = { ok: true, aceptados: ["a"], rechazados: [], novedades: [], hasta: null, pacientes: [], censoEn: null, totales: {}, config: {}, servidorEn: "2026-12-23T12:00:00.000Z" };

describe("crearApiTensMovil", () => {
  it("manda tensSincronizar sin autor ni llave: los ponen la sesión y el transporte", async () => {
    const enviados: Record<string, unknown>[] = [];
    const api = crearApiTensMovil(async (c) => { enviados.push(c); return vacia; });
    const r = await api.sincronizar("s", [], "2026-12-23T11:00:00.000Z", []);
    expect(r).toMatchObject({ ok: true, aceptados: ["a"], pertenencias: null });
    expect(enviados).toEqual([{ accion: "tensSincronizar", registros: [], desde: "2026-12-23T11:00:00.000Z", pertenencias: [] }]);
  });
  it("traduce los errores de la puerta del celular a los de TENS", async () => {
    const casos: [string, string][] = [["SESION_INVALIDA", "SESION"], ["SOLO_TENS", "SOLO_LECTURA"], ["SIN_CONEXION", "RED"], ["TOKEN_INVALIDO", "LLAVE"],
      ["PUERTA_CERRADA", "LLAVE"], ["RESPUESTA_NO_ES_LA_APP", "RESPUESTA_INVALIDA"], ["ACCION_DESCONOCIDA", "ACCION"], ["OCUPADO_REINTENTAR", "OCUPADO_REINTENTAR"], ["NO_ES_TENS", "NO_ES_TENS"]];
    for (const [error, esperado] of casos) expect(await crearApiTensMovil(async () => ({ ok: false, error })).sincronizar("s", [], null)).toEqual({ ok: false, error: esperado });
  });
  it("una respuesta con otra forma o un fallo del transporte no se toman por buenos", async () => {
    expect(await crearApiTensMovil(async () => ({ ok: true })).sincronizar("s", [], null)).toEqual({ ok: false, error: "RESPUESTA_INVALIDA" });
    expect(await crearApiTensMovil(async () => { throw new Error("x"); }).sincronizar("s", [], null)).toEqual({ ok: false, error: "RED" });
  });
  it("no entra, no activa ni sale: eso es de la cuenta de Kaptus", async () => {
    const api = crearApiTensMovil(async () => vacia);
    for (const r of [await api.entrar("a", "b"), await api.activar("a", "b", "c"), await api.salir("s")]) expect(r).toEqual({ ok: false, error: "ACCION" });
  });
});
