import { describe, expect, it } from "vitest";
import { crearApiHttp } from "./api";

const URL_D = "https://kaptus.inventado.test/movil/exec";
const YO = "tens.uno@inventado.test";
const TOKEN = "a".repeat(64);

function armar(respuesta: object, correo: string | null = YO) {
  const cuerpos: Record<string, unknown>[] = [];
  let rechazos = 0;
  const api = crearApiHttp({
    url: URL_D, appToken: null, stationToken: null, admiteSinLlave: () => true,
    sesionInicial: { emite: true, sesion: correo === null ? null : { correo, token: TOKEN, vence: "2030-01-01T00:00:00.000Z", url: URL_D } },
    alRechazarSesion: () => { rechazos += 1; }
  }, (async (_u: unknown, i?: RequestInit) => { cuerpos.push(JSON.parse(String(i?.body))); return new Response(JSON.stringify(respuesta)); }) as typeof fetch);
  return { api, cuerpos, rechazos: () => rechazos };
}

describe("api.tens: el servicio de TENS con la sesión de Kaptus", () => {
  it("manda la sesión de esa persona", async () => {
    const t = armar({ ok: true });
    expect(await t.api.tens(YO.toUpperCase(), { accion: "tensSincronizar" })).toEqual({ ok: true });
    expect(t.cuerpos).toEqual([{ accion: "tensSincronizar", sesion: TOKEN }]);
  });
  it("si la sesión del equipo es de otra persona, no sale nada", async () => {
    const t = armar({ ok: true }, "otra@inventado.test");
    expect(await t.api.tens(YO, { accion: "tensSincronizar" })).toEqual({ ok: false, error: "SESION_INVALIDA" });
    expect([t.cuerpos.length, t.rechazos()]).toEqual([0, 0]);
  });
  it("si el servidor rechaza la sesión, o no hay, pide entrar de nuevo", async () => {
    const t = armar({ ok: false, error: "SESION_INVALIDA" });
    await t.api.tens(YO, { accion: "tensSincronizar" });
    expect([t.rechazos(), t.api.correoSesion()]).toEqual([1, null]);
    await t.api.tens(YO, { accion: "tensSincronizar" });
    expect([t.cuerpos.length, t.rechazos()]).toEqual([1, 2]);
  });
});
