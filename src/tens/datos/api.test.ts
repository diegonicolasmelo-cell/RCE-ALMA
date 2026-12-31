import { describe, expect, it } from "vitest";
import { crearApiTens, registroDesdeServidor } from "./api";
import { CONFIG_POR_DEFECTO } from "../core";
import { registroAjeno } from "./prueba-falsa";

/** fetch falso: guarda lo pedido y responde lo indicado. */
function fetchFalso(respuesta: unknown | (() => Promise<Response>)) {
  const pedidos: { url: string; init: RequestInit | undefined }[] = [];
  const fn = (async (url: string | URL | Request, init?: RequestInit) => {
    pedidos.push({ url: String(url), init });
    if (typeof respuesta === "function") return (respuesta as () => Promise<Response>)();
    return new Response(typeof respuesta === "string" ? respuesta : JSON.stringify(respuesta));
  }) as typeof fetch;
  return { fn, pedidos };
}

const cuerpo = (p: { init: RequestInit | undefined } | undefined): Record<string, unknown> =>
  JSON.parse(String(p?.init?.body)) as Record<string, unknown>;

describe("registroDesdeServidor · detalle", () => {
  const { detalle: _d, ...sinDetalle } = registroAjeno("r1", "2026-12-08T09:00:00.000Z");
  it("pasa el texto, y si falta o es null queda null", () => {
    expect(registroDesdeServidor({ ...sinDetalle, clase: "OTRA", detalle: "Vómito" })?.detalle).toBe("Vómito");
    expect(registroDesdeServidor(sinDetalle)).toMatchObject({ id: "r1", detalle: null });
    expect(registroDesdeServidor({ ...sinDetalle, detalle: null })).toMatchObject({ id: "r1", detalle: null });
  });
  it("si no es texto, el registro no pasa", () => {
    expect(registroDesdeServidor({ ...sinDetalle, detalle: 5 })).toBeNull();
  });
});

describe("crearApiTens", () => {
  it("entrar: POST text/plain con llave, accion, correo y pin", async () => {
    const f = fetchFalso({
      ok: true,
      sesion: "s1",
      vence: "2026-12-08T21:00:00.000Z",
      persona: { nombre: "Paula", rol: "TENS" },
      config: CONFIG_POR_DEFECTO,
      servidorEn: "2026-12-08T08:00:00.000Z"
    });
    const api = crearApiTens("https://servicio.test/exec", "llave-1", f.fn, { equipo: () => "eq-1" });
    const r = await api.entrar("tens1@ensayo.cl", "1234");
    expect(r).toEqual({
      ok: true,
      sesion: "s1",
      vence: "2026-12-08T21:00:00.000Z",
      persona: { nombre: "Paula", rol: "TENS" },
      config: CONFIG_POR_DEFECTO,
      servidorEn: "2026-12-08T08:00:00.000Z"
    });
    const p = f.pedidos[0];
    expect(p?.url).toBe("https://servicio.test/exec");
    expect(p?.init?.method).toBe("POST");
    expect((p?.init?.headers as Record<string, string>)["Content-Type"]).toMatch(/^text\/plain/);
    expect(cuerpo(p)).toEqual({ llave: "llave-1", accion: "entrar", correo: "tens1@ensayo.cl", pin: "1234", equipo: "eq-1" });
  });

  it("activar manda el codigo", async () => {
    const f = fetchFalso({ ok: false, error: "CODIGO" });
    const api = crearApiTens("https://s.test", "k", f.fn, { equipo: () => "eq-2" });
    expect(await api.activar("a@b.cl", "XYZ", "5678")).toEqual({ ok: false, error: "CODIGO" });
    expect(cuerpo(f.pedidos[0])).toEqual({ llave: "k", accion: "activar", correo: "a@b.cl", codigo: "XYZ", pin: "5678", equipo: "eq-2" });
  });

  it("sincronizar manda sesion, registros y desde, y limpia lo que no es del contrato", async () => {
    const ajeno = registroAjeno("r1", "2026-12-08T09:00:00.000Z");
    const f = fetchFalso({
      ok: true,
      aceptados: ["a"],
      rechazados: [{ id: "b", motivo: "PACIENTE" }],
      novedades: [{ ...ajeno, nombre: "NO DEBE LLEGAR" }, { basura: true }],
      hasta: "2026-12-08T09:00:00.000Z",
      pacientes: [{ pid: "pid-01", cama: 1, ingreso: "2026-12-05T14:00:00.000Z", sexo: "F", rangoEdad: "60–64", ocupando: true, vistoEn: "2026-12-08T09:00:00.000Z", nombre: "X", rut: "1-9" }],
      censoEn: "2026-12-08T09:00:00.000Z",
      totales: {},
      config: CONFIG_POR_DEFECTO,
      servidorEn: "2026-12-08T09:00:01.000Z"
    });
    const api = crearApiTens("https://s.test", "k", f.fn);
    const r = await api.sincronizar("s1", [ajeno], null);
    expect(cuerpo(f.pedidos[0])).toEqual({ llave: "k", accion: "sincronizar", sesion: "s1", registros: [ajeno], desde: null });
    if (!r.ok) throw new Error(r.error);
    expect(r.aceptados).toEqual(["a"]);
    expect(r.rechazados).toEqual([{ id: "b", motivo: "PACIENTE" }]);
    expect(r.novedades).toEqual([ajeno]);
    expect(r.pacientes).toHaveLength(1);
    expect(Object.keys(r.pacientes[0] ?? {})).not.toContain("nombre");
    expect(Object.keys(r.pacientes[0] ?? {})).not.toContain("rut");
    expect(r.hasta).toBe("2026-12-08T09:00:00.000Z");
  });

  it("salir manda la sesion", async () => {
    const f = fetchFalso({ ok: true });
    const api = crearApiTens("https://s.test", "k", f.fn);
    expect(await api.salir("s1")).toEqual({ ok: true });
    expect(cuerpo(f.pedidos[0])).toEqual({ llave: "k", accion: "salir", sesion: "s1" });
  });

  it("sin red responde RED; una pagina que no es JSON responde RESPUESTA_INVALIDA", async () => {
    const sinRed = crearApiTens("https://s.test", "k", fetchFalso(() => Promise.reject(new TypeError("Failed to fetch"))).fn);
    expect(await sinRed.salir("s")).toEqual({ ok: false, error: "RED" });
    const html = crearApiTens("https://s.test", "k", fetchFalso("<html>login</html>").fn);
    expect(await html.entrar("a", "1")).toEqual({ ok: false, error: "RESPUESTA_INVALIDA" });
  });

  it("errores del servidor pasan tal cual", async () => {
    const api = crearApiTens("https://s.test", "k", fetchFalso({ ok: false, error: "LLAVE" }).fn);
    expect(await api.sincronizar("s", [], null)).toEqual({ ok: false, error: "LLAVE" });
  });

  it("una respuesta ok sin la forma esperada es RESPUESTA_INVALIDA", async () => {
    const api = crearApiTens("https://s.test", "k", fetchFalso({ ok: true }).fn);
    expect(await api.sincronizar("s", [], null)).toEqual({ ok: false, error: "RESPUESTA_INVALIDA" });
    expect(await api.entrar("a", "1")).toEqual({ ok: false, error: "RESPUESTA_INVALIDA" });
  });
});
