import { describe, expect, it } from "vitest";
import { PIN_DEMO, crearApiHttp, crearApiLocal } from "./api";
import { DIRECCION_DJANGO } from "./servidorJson";

type Llamada = { url: string; init?: RequestInit };

function fetchFalso(respuesta: unknown, llamadas: Llamada[] = []): typeof fetch {
  return (async (url: string, init?: RequestInit) => {
    llamadas.push({ url: String(url), ...(init ? { init } : {}) });
    return { text: async () => JSON.stringify(respuesta) } as Response;
  }) as unknown as typeof fetch;
}

const cfg = { url: "https://script.example/exec", appToken: "APP", stationToken: "EST" };

describe("cliente HTTP de Apps Script", () => {
  it("los POST van como text/plain para evitar el preflight CORS que Apps Script no responde", async () => {
    const llamadas: Llamada[] = [];
    const api = crearApiHttp(cfg, fetchFalso({ ok: true, servidorEn: "x" }, llamadas));
    await api.sincronizar({ episodios: [], controles: [], eventos: [], apk: [] });
    const h = llamadas[0]?.init?.headers as Record<string, string>;
    expect(h["Content-Type"]).toContain("text/plain");
    expect(llamadas[0]?.init?.method).toBe("POST");
  });

  it("el canal clínico usa el token de app, nunca el de estación", async () => {
    const llamadas: Llamada[] = [];
    const api = crearApiHttp(cfg, fetchFalso({ ok: true, servidorEn: "x" }, llamadas));
    await api.sincronizar({ episodios: [], controles: [], eventos: [], apk: [] });
    const cuerpo = JSON.parse(String(llamadas[0]?.init?.body)) as Record<string, unknown>;
    expect(cuerpo["token"]).toBe("APP");
    expect(cuerpo["accion"]).toBe("sincronizar");
  });

  it("las referencias (identidad cifrada) solo se piden con el token de estación y con nombre neutro", async () => {
    const llamadas: Llamada[] = [];
    const api = crearApiHttp(cfg, fetchFalso({ ok: true, referencias: [{ episodioId: "ep-1", registradoEn: "x", dato: "v1.aaa.bbb" }] }, llamadas));
    const r = await api.leerReferencias();
    expect(llamadas[0]?.url).toContain("recurso=referencia");
    expect(llamadas[0]?.url).not.toMatch(/identidad|nombre|rut/);
    expect(llamadas[0]?.url).toContain("token=EST");
    expect(r.ok && r.referencias[0]?.dato).toBe("v1.aaa.bbb");
  });

  it("al guardar referencias solo viajan episodio, fecha y el bloque cifrado", async () => {
    const llamadas: Llamada[] = [];
    const api = crearApiHttp(cfg, fetchFalso({ ok: true }, llamadas));
    await api.guardarReferencias([{ episodioId: "ep-1", registradoEn: "x", dato: "v1.a.b" }]);
    const cuerpo = JSON.parse(String(llamadas[0]?.init?.body)) as Record<string, unknown>;
    expect(cuerpo["accion"]).toBe("guardarReferencia");
    expect(JSON.stringify(cuerpo)).not.toMatch(/nombre|rut|identidad/i);
  });

  it("un celular sin token de estación no puede ni intentar leer identidad", async () => {
    const llamadas: Llamada[] = [];
    const api = crearApiHttp({ ...cfg, stationToken: null }, fetchFalso({ ok: true }, llamadas));
    expect(await api.leerReferencias()).toEqual({ ok: false, error: "SIN_TOKEN_ESTACION" });
    expect(await api.guardarReferencias([])).toEqual({ ok: false, error: "SIN_TOKEN_ESTACION" });
    expect(llamadas).toHaveLength(0);
  });

  it("una falla de red se convierte en SIN_CONEXION en vez de lanzar", async () => {
    const api = crearApiHttp(cfg, (async () => {
      throw new Error("offline");
    }) as unknown as typeof fetch);
    expect(await api.sincronizar({ episodios: [], controles: [], eventos: [], apk: [] })).toEqual({ ok: false, error: "SIN_CONEXION" });
  });

  it("traduce el rechazo por identidad con las llaves infractoras", async () => {
    const api = crearApiHttp(cfg, fetchFalso({ ok: false, error: "PAYLOAD_CON_IDENTIDAD", llaves: ["nombre"] }));
    const r = await api.sincronizar({ episodios: [], controles: [], eventos: [], apk: [] });
    expect(r).toEqual({ ok: false, error: "PAYLOAD_CON_IDENTIDAD", llaves: ["nombre"] });
  });

  it("la lectura incremental envía el cursor", async () => {
    const llamadas: Llamada[] = [];
    const api = crearApiHttp(cfg, fetchFalso({ ok: true, controles: [], servidorEn: "z" }, llamadas));
    await api.leer("2026-11-03T00:00:00.000Z");
    expect(llamadas[0]?.url).toContain("desde=2026-11-03");
  });
});

describe("API local (modo demostración)", () => {
  it("acepta el PIN de demostración para cualquier profesional de la dotación", async () => {
    const api = crearApiLocal();
    expect((await api.login("diego.melo@demo.upc", PIN_DEMO)).ok).toBe(true);
    expect((await api.login("diego.melo@demo.upc", "1234")).ok).toBe(false);
    expect((await api.login("nadie@demo.upc", PIN_DEMO)).ok).toBe(false);
  });
});

describe("errores del servidor por HTTP, dichos por su nombre", () => {
  const api = (respuesta: () => Promise<Response>) =>
    crearApiHttp({ url: "https://script.google.com/macros/s/X/exec", appToken: "A", stationToken: null }, (() => respuesta()) as typeof fetch);
  it("una página en vez de datos (inicio de sesión de Google) no es «sin conexión»", async () => {
    const r = await api(async () => new Response("<html>Iniciar sesión</html>")).leerDotacion();
    expect(r).toEqual({ ok: false, error: "RESPUESTA_NO_ES_LA_APP" });
  });
  it("una llave antigua llega como TOKEN_INVALIDO", async () => {
    const r = await api(async () => new Response(JSON.stringify({ ok: false, error: "TOKEN_INVALIDO" }))).leerDotacion();
    expect(r).toEqual({ ok: false, error: "TOKEN_INVALIDO" });
  });
  it("sin red sí es sin conexión", async () => {
    const r = await api(async () => { throw new TypeError("Failed to fetch"); }).leerDotacion();
    expect(r).toEqual({ ok: false, error: "SIN_CONEXION" });
  });
});

describe("sesión de turno que entrega el login de Django (mudanza, bloque 5)", () => {
  const TOKEN = "a".repeat(64);
  const VENCE = "2026-12-11T00:00:00.000Z"; // 21:00 en Santiago
  const AHORA = Date.parse("2026-12-10T15:00:00.000Z");

  /** Responde al login con sesión (como Django) o sin ella (como el Apps Script de hoy); al resto, ok. */
  function servidor(conSesion: boolean, llamadas: Llamada[]): typeof fetch {
    return (async (url: string, init?: RequestInit) => {
      llamadas.push({ url: String(url), ...(init ? { init } : {}) });
      const cuerpo = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      const r = cuerpo["accion"] === "login"
        ? { ok: true, correo: "kine.uno@inventado.test", ...(conSesion ? { sesion: TOKEN, vence: VENCE } : {}) }
        : { ok: true, servidorEn: "x", dotacion: [] };
      return { text: async () => JSON.stringify(r) } as Response;
    }) as unknown as typeof fetch;
  }
  const cuerpoDe = (l: Llamada | undefined): Record<string, unknown> => JSON.parse(String(l?.init?.body)) as Record<string, unknown>;
  const lote = { episodios: [], controles: [], eventos: [], apk: [] };

  it("la guarda y la manda en los POST y GET con la llave de la app; no en login, definirPin ni con la llave de estación", async () => {
    const llamadas: Llamada[] = [];
    const guardados: unknown[] = [];
    const api = crearApiHttp({ ...cfg, ahora: () => AHORA, alCambiarSesion: (e) => void guardados.push(e) }, servidor(true, llamadas));
    expect(api.necesitaPin("kine.uno@inventado.test", AHORA)).toBe(false); // aún no sabe si el servidor emite
    const r = await api.login("Kine.Uno@inventado.test", "1234");
    expect(r).toMatchObject({ ok: true, sesion: { correo: "kine.uno@inventado.test", token: TOKEN, vence: VENCE } });
    expect(guardados).toEqual([{ emite: true, sesion: { correo: "kine.uno@inventado.test", token: TOKEN, vence: VENCE, url: cfg.url } }]);
    expect(cuerpoDe(llamadas[0])["sesion"]).toBeUndefined();

    await api.sincronizar(lote);
    await api.leerInventario();
    await api.guardarHistoria("kine.uno@inventado.test", 3, "texto inventado", "pid-inventado-1");
    for (const l of llamadas.slice(1)) expect(cuerpoDe(l)["sesion"]).toBe(TOKEN);
    await api.leer(null);
    await api.leerDotacion();
    expect(llamadas.at(-2)?.url).toContain(`sesion=${TOKEN}`);
    expect(llamadas.at(-1)?.url).toContain(`sesion=${TOKEN}`);

    await api.definirPin("kine.uno@inventado.test", "1234", "5678");
    expect(cuerpoDe(llamadas.at(-1))["sesion"]).toBeUndefined();
    await api.leerReferencias();
    await api.guardarReferencias([]);
    expect(llamadas.at(-2)?.url).not.toContain("sesion=");
    expect(cuerpoDe(llamadas.at(-1))["sesion"]).toBeUndefined();
  });

  it("vencida según este equipo hace falta la contraseña (la huella no basta), pero se manda igual: decide el servidor", async () => {
    const llamadas: Llamada[] = [];
    let ahora = AHORA;
    const api = crearApiHttp({ ...cfg, ahora: () => ahora }, servidor(true, llamadas));
    await api.login("kine.uno@inventado.test", "1234");
    expect(api.necesitaPin("kine.uno@inventado.test")).toBe(false);
    expect(api.necesitaPin("kine.dos@inventado.test")).toBe(true); // la sesión es de otra persona
    ahora = Date.parse(VENCE) + 1;
    expect(api.necesitaPin("kine.uno@inventado.test")).toBe(true);
    await api.sincronizar(lote);
    expect(cuerpoDe(llamadas.at(-1))["sesion"]).toBe(TOKEN);
  });

  it("con el Apps Script de hoy (login sin sesión) no cambia nada: ni sesión ni contraseña extra", async () => {
    const llamadas: Llamada[] = [];
    const api = crearApiHttp(cfg, servidor(false, llamadas));
    expect(await api.login("kine.uno@inventado.test", "1234")).toEqual({ ok: true, correo: "kine.uno@inventado.test" });
    await api.sincronizar(lote);
    expect(cuerpoDe(llamadas.at(-1))["sesion"]).toBeUndefined();
    expect(api.necesitaPin("kine.uno@inventado.test")).toBe(false);
  });

  it("una sesión mal formada no se guarda ni se manda", async () => {
    const llamadas: Llamada[] = [];
    const malo = (async (url: string, init?: RequestInit) => {
      llamadas.push({ url: String(url), ...(init ? { init } : {}) });
      return { text: async () => JSON.stringify({ ok: true, correo: "k@inventado.test", sesion: "<script>", vence: VENCE, servidorEn: "x" }) } as Response;
    }) as unknown as typeof fetch;
    const api = crearApiHttp(cfg, malo);
    expect((await api.login("k@inventado.test", "1")).ok).toBe(true);
    await api.sincronizar(lote);
    expect(cuerpoDe(llamadas.at(-1))["sesion"]).toBeUndefined();
  });

  it("arranca con la guardada en el equipo, y olvidarSesion deja de mandarla", async () => {
    const llamadas: Llamada[] = [];
    const sesionInicial = { emite: true, sesion: { correo: "kine.uno@inventado.test", token: TOKEN, vence: VENCE } };
    const api = crearApiHttp({ ...cfg, ahora: () => AHORA, sesionInicial }, servidor(true, llamadas));
    await api.sincronizar(lote);
    expect(cuerpoDe(llamadas.at(-1))["sesion"]).toBe(TOKEN);
    api.olvidarSesion();
    await api.sincronizar(lote);
    expect(cuerpoDe(llamadas.at(-1))["sesion"]).toBeUndefined();
    expect(api.necesitaPin("kine.uno@inventado.test")).toBe(true);
    api.olvidarSesion({ tambienEmite: true });
    expect(api.necesitaPin("kine.uno@inventado.test")).toBe(false);
  });

  it("la dirección puede cambiar sin recargar (servidor.json)", async () => {
    const llamadas: Llamada[] = [];
    let url = "https://script.example/exec";
    const api = crearApiHttp({ ...cfg, url: () => url }, servidor(false, llamadas));
    await api.sincronizar(lote);
    url = DIRECCION_DJANGO;
    await api.sincronizar(lote);
    expect(llamadas.map((l) => l.url)).toEqual(["https://script.example/exec", DIRECCION_DJANGO]);
  });
});
