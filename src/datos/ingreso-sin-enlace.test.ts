import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { crearApiHttp } from "./api";
import { DIRECCION_DJANGO, FORMATO_SERVIDOR, direccionEfectiva, direccionPermitida } from "./servidorJson";

/** Entrar sin enlace (solo Django): qué sale por la red y a qué pantalla llega cada teléfono. Todo inventado. */

const GOOGLE = "https://script.google.com/macros/s/inventado/exec";
const LLAVE = "llave-inventada";
const TOKEN = "a".repeat(64);
const VENCE = "2099-01-01T00:00:00.000Z";
const KINE = "kine.uno@inventado.test";
type Pedido = { url: string; cuerpo: Record<string, unknown>; metodo: string };

const responder = (r: unknown): Response => ({ text: async () => JSON.stringify(r), ok: true, status: 200, headers: new Headers() }) as Response;
const leerPedido = (url: string, init?: RequestInit): Pedido => init?.body
  ? { url, metodo: "POST", cuerpo: JSON.parse(String(init.body)) as Record<string, unknown> }
  : { url: url.split("?")[0]!, metodo: "GET", cuerpo: Object.fromEntries(new URL(url).searchParams) };

/** Django de mentira: con `sinLlave`, atiende sin llave y exige sesión; una llave que no es la suya se rechaza. */
function django(pedidos: Pedido[], op: { sinLlave: boolean; llave?: string; sinPost?: boolean }): typeof fetch {
  return (async (url: string, init?: RequestInit) => {
    const p = leerPedido(String(url), init);
    pedidos.push(p);
    const { token, accion, sesion } = p.cuerpo;
    if (accion === "leerReferencia" || p.cuerpo["recurso"] === "referencia") return responder({ ok: true, referencias: [] });
    const pasa = token === undefined ? op.sinLlave : token === op.llave;
    if (!pasa) return responder({ ok: false, error: p.metodo === "GET" ? "TOKEN_INVALIDO" : "PUERTA_CERRADA" });
    if (accion === "login") return responder({ ok: true, correo: KINE, sesion: TOKEN, vence: VENCE });
    if (accion === "definirPin") return responder({ ok: true });
    if (op.sinPost && (accion === "leer" || accion === "dotacion")) return responder({ ok: false, error: "ACCION_DESCONOCIDA" });
    return responder(sesion === TOKEN ? { ok: true, servidorEn: "x", dotacion: [] } : { ok: false, error: "SESION_INVALIDA" });
  }) as unknown as typeof fetch;
}
const lote = { episodios: [], controles: [], eventos: [], apk: [] };
const admite = (url: string): boolean => direccionPermitida(url);

describe("el cliente sin llave", () => {
  it("no manda `token` en nada, y sí la sesión", async () => {
    const pedidos: Pedido[] = [];
    const api = crearApiHttp({ url: DIRECCION_DJANGO, appToken: null, stationToken: null, admiteSinLlave: admite }, django(pedidos, { sinLlave: true }));
    expect((await api.definirPin(KINE, "123456", "clave-inventada")).ok).toBe(true);
    expect((await api.login(KINE, "clave-inventada")).ok).toBe(true);
    expect((await api.leerDotacion()).ok).toBe(true);
    expect((await api.leer(null)).ok).toBe(true);
    expect((await api.sincronizar(lote)).ok).toBe(true);
    expect(pedidos.length).toBe(5);
    expect(pedidos.some((p) => "token" in p.cuerpo)).toBe(false);
    expect(pedidos.slice(2).every((p) => p.cuerpo["sesion"] === TOKEN)).toBe(true);
  });

  it("código por correo: a Django va sin llave ni sesión; a otro servidor no sale nada", async () => {
    const pedidos: Pedido[] = [];
    const responde = (async (url: string, init?: RequestInit) => {
      const p = leerPedido(String(url), init);
      pedidos.push(p);
      return responder(p.cuerpo["accion"] === "login" ? { ok: true, correo: KINE, sesion: TOKEN, vence: VENCE } : p.cuerpo["correo"] ? { ok: true } : { ok: false, error: "CORREO_INVALIDO" });
    }) as unknown as typeof fetch;
    const api = crearApiHttp({ url: DIRECCION_DJANGO, appToken: LLAVE, stationToken: null, admiteSinLlave: admite }, responde);
    await api.login(KINE, "x");
    expect(await api.pedirCodigo("")).toEqual({ ok: false, error: "CORREO_INVALIDO" });
    expect(await api.pedirCodigo(KINE)).toEqual({ ok: true });
    expect(await api.definirConCodigo(KINE, "12345678", "clave-inventada")).toEqual({ ok: true });
    expect(pedidos.slice(1).map((p) => p.cuerpo)).toEqual([
      { accion: "pedirCodigo", correo: "" }, { accion: "pedirCodigo", correo: KINE },
      { accion: "definirConCodigo", correo: KINE, codigo: "12345678", pinNuevo: "clave-inventada" }
    ]);
    pedidos.length = 0;
    for (const url of [(): null => null, GOOGLE]) {
      const otro = crearApiHttp({ url, appToken: LLAVE, stationToken: null, admiteSinLlave: admite }, responde);
      expect(await otro.pedirCodigo(KINE)).toEqual({ ok: false, error: "ACCION_DESCONOCIDA" });
      expect(await otro.definirConCodigo(KINE, "12345678", "clave-inventada")).toEqual({ ok: false, error: "ACCION_DESCONOCIDA" });
    }
    expect(pedidos).toEqual([]);
  });

  it("huella del servidor: entrar va sin sesión y deja la suya; lo demás va con ella; a otro servidor no sale nada", async () => {
    const pedidos: Pedido[] = [];
    const llave = { id: 1, credencial: "abc", equipo: "iPhone", copiable: false, creada: "x", ultimoUso: "" };
    const OTRA = "b".repeat(64);
    const responde = (async (url: string, init?: RequestInit) => {
      const p = leerPedido(String(url), init);
      pedidos.push(p);
      const pedido = { ok: true, flujo: "f", opciones: { challenge: "AA" } };
      const r: Record<string, unknown> = {
        login: { ok: true, correo: KINE, sesion: TOKEN, vence: VENCE, huella: { rpId: "k.test", llaves: [llave, { id: "malo" }] } },
        opcionesIngresoHuella: pedido, opcionesRegistroHuella: pedido, registrarHuella: { ok: true, llave },
        ingresarHuella: { ok: true, correo: KINE, sesion: OTRA, vence: VENCE, pase: "p", paseVence: VENCE },
        listarHuellas: { ok: true, rpId: "k.test", llaves: [llave] }, quitarHuella: { ok: true, llaves: [], pase: "q", paseVence: VENCE }
      };
      return responder(r[String(p.cuerpo["accion"])]);
    }) as unknown as typeof fetch;
    const api = crearApiHttp({ url: DIRECCION_DJANGO, appToken: LLAVE, stationToken: null, admiteSinLlave: admite }, responde);
    expect(await api.login(KINE, "x")).toMatchObject({ ok: true, huella: { rpId: "k.test", llaves: [llave] } });
    expect(await api.huellaOpcionesIngreso()).toEqual({ ok: true, flujo: "f", opciones: { challenge: "AA" } });
    expect(await api.huellaIngresar("f", { id: "abc" }, "https://otro.test/movil/exec")).toEqual({ ok: false, error: "SERVIDOR_CAMBIO" });
    // El permiso del PC de respaldo tampoco sale hacia una dirección que no es la que lo dio.
    const van = pedidos.length;
    expect(await api.respaldoLeer("a".repeat(64), null, "https://otro.test/movil/exec")).toEqual({ ok: false, error: "SERVIDOR_CAMBIO" });
    expect(await api.respaldoRun("a".repeat(64), ["ep-1"], "https://otro.test/movil/exec")).toEqual({ ok: false, error: "SERVIDOR_CAMBIO" });
    expect(pedidos).toHaveLength(van);
    expect(await api.huellaIngresar("f", { id: "abc" }, DIRECCION_DJANGO)).toMatchObject({ ok: true, correo: KINE, pase: "p" });
    expect(api.necesitaPin(KINE)).toBe(false);
    expect((await api.huellaOpciones("clave")).ok).toBe(true);
    expect(await api.huellaRegistrar("f", {}, "iPhone")).toEqual({ ok: true, llave });
    expect(await api.huellasListar()).toEqual({ ok: true, rpId: "k.test", llaves: [llave] });
    expect(await api.huellaQuitar(1)).toEqual({ ok: true, llaves: [], pase: "q", paseVence: VENCE });
    expect(pedidos.map((p) => [p.cuerpo["accion"], p.cuerpo["sesion"], "token" in p.cuerpo])).toEqual([
      ["login", undefined, false], ["opcionesIngresoHuella", undefined, false], ["ingresarHuella", undefined, false],
      ["opcionesRegistroHuella", OTRA, false], ["registrarHuella", OTRA, false], ["listarHuellas", OTRA, false], ["quitarHuella", OTRA, false]
    ]);
    pedidos.length = 0;
    const google = crearApiHttp({ url: GOOGLE, appToken: LLAVE, stationToken: null, admiteSinLlave: admite }, responde);
    for (const r of [google.huellaOpciones("x"), google.huellaOpcionesIngreso(), google.huellaIngresar("f", {}, GOOGLE), google.huellaRegistrar("f", {}, "x"), google.huellasListar(), google.huellaQuitar(1)])
      expect(await r).toEqual({ ok: false, error: "ACCION_DESCONOCIDA" });
    expect(pedidos).toEqual([]);
  });

  it("sin dirección, o con una que no es Django, no sale ninguna petición", async () => {
    for (const url of [(): null => null, GOOGLE]) {
      const pedidos: Pedido[] = [];
      const api = crearApiHttp({ url, appToken: null, stationToken: null, admiteSinLlave: admite }, django(pedidos, { sinLlave: true }));
      expect(await api.login(KINE, "x")).toEqual({ ok: false, error: "FALTA_ENLACE" });
      expect(await api.leer(null)).toEqual({ ok: false, error: "FALTA_ENLACE" });
      expect(await api.sincronizar(lote)).toEqual({ ok: false, error: "FALTA_ENLACE" });
      expect(pedidos).toEqual([]);
    }
  });
});

describe("un teléfono ya enlazado que pasa a Django", () => {
  const cfg = { url: DIRECCION_DJANGO, appToken: LLAVE, stationToken: null, admiteSinLlave: admite };

  it("M4: a Django no le manda la llave de Google, ni la sesión en la URL", async () => {
    const pedidos: Pedido[] = [];
    const api = crearApiHttp(cfg, django(pedidos, { sinLlave: true, llave: "otra-inventada" }));
    expect((await api.login(KINE, "x")).ok).toBe(true);
    expect((await api.leer("2026-12-01")).ok).toBe(true);
    expect((await api.leerDotacion()).ok).toBe(true);
    expect(pedidos.every((p) => !("token" in p.cuerpo) && p.metodo === "POST")).toBe(true);
    expect(pedidos.slice(1).map((p) => p.cuerpo)).toEqual([{ accion: "leer", desde: "2026-12-01", sesion: TOKEN }, { accion: "dotacion", sesion: TOKEN }]);
  });

  it("M4: si Django todavía exige la llave, la manda desde el segundo intento y la recuerda; y lee por GET si no conoce el POST", async () => {
    const pedidos: Pedido[] = [];
    const api = crearApiHttp(cfg, django(pedidos, { sinLlave: false, llave: LLAVE, sinPost: true }));
    expect((await api.login(KINE, "x")).ok).toBe(true);
    expect((await api.leer(null)).ok).toBe(true);
    expect((await api.leer(null)).ok).toBe(true);
    expect(pedidos.map((p) => [p.metodo, p.cuerpo["token"]])).toEqual([["POST", undefined], ["POST", LLAVE], ["POST", LLAVE], ["GET", LLAVE], ["GET", LLAVE]]);
  });

  it("con el modo apagado en el servidor, el error es el de la llave, como hoy", async () => {
    const pedidos: Pedido[] = [];
    const api = crearApiHttp(cfg, django(pedidos, { sinLlave: false, llave: "otra-inventada" }));
    expect(await api.login(KINE, "x")).toEqual({ ok: false, error: "PUERTA_CERRADA" });
    expect(await api.leer(null)).toEqual({ ok: false, error: "PUERTA_CERRADA" });
  });

  it("al Apps Script nunca se le repite nada sin llave", async () => {
    const pedidos: Pedido[] = [];
    const api = crearApiHttp({ ...cfg, url: GOOGLE }, django(pedidos, { sinLlave: true, llave: "otra-inventada" }));
    expect(await api.login(KINE, "x")).toEqual({ ok: false, error: "PUERTA_CERRADA" });
    expect(pedidos.map((p) => p.cuerpo["token"])).toEqual([LLAVE]);
  });

  it("si la dirección vuelve al Apps Script, vuelve a mandar la llave", async () => {
    const pedidos: Pedido[] = [];
    let url = DIRECCION_DJANGO;
    const api = crearApiHttp({ ...cfg, url: () => url }, django(pedidos, { sinLlave: true, llave: "otra-inventada" }));
    await api.login(KINE, "x");
    url = GOOGLE;
    await api.leer(null);
    expect(pedidos.at(-1)).toMatchObject({ url: GOOGLE, cuerpo: { token: LLAVE } });
  });
});

describe("servidor.json cambia con un ingreso en vuelo: nada de Django llega al Apps Script", () => {
  const armar = () => {
    const pedidos: Pedido[] = [];
    const estado = { url: DIRECCION_DJANGO };
    let soltar: () => void = () => {};
    const dj = django(pedidos, { sinLlave: true, llave: LLAVE });
    const lento = (async (u: string, i?: RequestInit) => {
      const r = await dj(u, i);
      if (estado.url === DIRECCION_DJANGO) await new Promise<void>((ok) => { soltar = ok; });
      return r;
    }) as unknown as typeof fetch;
    const api = crearApiHttp({ url: () => estado.url, appToken: LLAVE, stationToken: null, admiteSinLlave: admite }, lento);
    return { api, pedidos, estado, soltar: async () => { await new Promise((r) => setTimeout(r, 0)); soltar(); } };
  };

  it("la sesión que llega tarde no se guarda ni se manda", async () => {
    const { api, pedidos, estado, soltar } = armar();
    const entrando = api.login(KINE, "clave-inventada");
    await new Promise((r) => setTimeout(r, 0));
    estado.url = GOOGLE;
    await soltar();
    expect(await entrando).toEqual({ ok: false, error: "SERVIDOR_CAMBIO" });
    await api.leer(null);
    expect(pedidos.at(-1)).toMatchObject({ url: GOOGLE });
    expect(pedidos.at(-1)?.cuerpo["sesion"]).toBeUndefined();
  });

  it("la contraseña recién creada en Django no se prueba en el Apps Script", async () => {
    const { api, pedidos, estado, soltar } = armar();
    const destino = api.destino();
    const definiendo = api.definirPin(KINE, "123456", "clave-inventada");
    await new Promise((r) => setTimeout(r, 0));
    estado.url = GOOGLE;
    await soltar();
    expect((await definiendo).ok).toBe(true);
    expect(await api.login(KINE, "clave-inventada", destino)).toEqual({ ok: false, error: "SERVIDOR_CAMBIO" });
    expect(pedidos.filter((p) => p.url === GOOGLE)).toEqual([]);
  });

  it("una sesión guardada de Django no se le manda a otra dirección al arrancar", async () => {
    const pedidos: Pedido[] = [];
    const api = crearApiHttp({ url: GOOGLE, appToken: LLAVE, stationToken: null, admiteSinLlave: admite,
      sesionInicial: { emite: true, sesion: { correo: KINE, token: TOKEN, vence: VENCE, url: DIRECCION_DJANGO } } }, django(pedidos, { sinLlave: true, llave: LLAVE }));
    await api.leer(null);
    expect(pedidos[0]?.cuerpo["sesion"]).toBeUndefined();
    expect(api.correoSesion()).toBeNull();
  });
});

describe("sesión rechazada por el servidor", () => {
  const armar = (responde: () => Promise<unknown>) => {
    const rechazos: number[] = [];
    const api = crearApiHttp({
      url: DIRECCION_DJANGO, appToken: null, stationToken: null, admiteSinLlave: admite,
      sesionInicial: { emite: true, sesion: { correo: KINE, token: TOKEN, vence: VENCE } }, alRechazarSesion: () => void rechazos.push(1)
    }, (async (u: string, init?: RequestInit) => {
      const p = leerPedido(String(u), init);
      if (p.cuerpo["accion"] === "login") return responder({ ok: true, correo: KINE, sesion: "b".repeat(64), vence: VENCE });
      return responder(await responde());
    }) as unknown as typeof fetch);
    return { api, rechazos };
  };

  it("una lectura con SESION_INVALIDA pide entrar de nuevo", async () => {
    const { api, rechazos } = armar(async () => ({ ok: false, error: "SESION_INVALIDA" }));
    expect(api.necesitaPin(KINE)).toBe(false);
    await api.leer(null);
    expect(rechazos).toEqual([1]);
    expect(api.necesitaPin(KINE)).toBe(true);
  });

  it("sin señal, o si la rechaza un envío (puede ser un autor distinto), no saca a nadie", async () => {
    const { api, rechazos } = armar(async () => ({ ok: false, error: "SESION_INVALIDA" }));
    await api.sincronizar(lote);
    const caida = armar(async () => { throw new Error("sin red"); });
    expect(await caida.api.leer(null)).toEqual({ ok: false, error: "SIN_CONEXION" });
    expect([...rechazos, ...caida.rechazos]).toEqual([]);
  });

  it("una respuesta atrasada de la sesión anterior no echa a quien acaba de entrar", async () => {
    let soltar: (r: unknown) => void = () => {};
    const { api, rechazos } = armar(() => new Promise((ok) => { soltar = ok; }));
    const lectura = api.leer(null);
    await new Promise((r) => setTimeout(r, 0));
    await api.login(KINE, "clave-inventada");
    soltar({ ok: false, error: "SESION_INVALIDA" });
    await lectura;
    expect(rechazos).toEqual([]);
    expect(api.necesitaPin(KINE)).toBe(false);
  });
});

describe("cerrar la sesión en el servidor", () => {
  const abrir = async (url: () => string, pedidos: Pedido[], red = true) => {
    const dj = django(pedidos, { sinLlave: true, llave: LLAVE });
    let hayRed = true;
    const api = crearApiHttp({ url, appToken: LLAVE, stationToken: null, admiteSinLlave: admite }, (async (u: string, i?: RequestInit) => {
      if (!hayRed) throw new Error("sin red");
      return dj(u, i);
    }) as unknown as typeof fetch);
    await api.login(KINE, "clave-inventada");
    hayRed = red;
    return api;
  };

  it("manda la sesión que se cierra, y en el equipo se olvida enseguida aunque no haya red", async () => {
    for (const red of [true, false]) {
      const pedidos: Pedido[] = [];
      const api = await abrir(() => DIRECCION_DJANGO, pedidos, red);
      const cierre = api.cerrarSesion();
      expect(api.correoSesion()).toBeNull();
      await cierre;
      expect(pedidos.filter((p) => p.cuerpo["accion"] === "cerrarSesion").map((p) => p.cuerpo)).toEqual(red ? [{ accion: "cerrarSesion", sesion: TOKEN }] : []);
    }
  });

  it("nunca se manda al Apps Script", async () => {
    const pedidos: Pedido[] = [];
    let url = DIRECCION_DJANGO;
    const api = await abrir(() => url, pedidos);
    url = GOOGLE;
    await api.cerrarSesion();
    // Ni aunque el Apps Script algún día entregara sesiones.
    const otra = await abrir(() => GOOGLE, pedidos);
    await otra.cerrarSesion();
    expect(pedidos.some((p) => p.cuerpo["accion"] === "cerrarSesion")).toBe(false);
  });
});

describe("reloj del equipo mal puesto", () => {
  const VENCE_TURNO = Date.parse("2026-12-13T00:00:00.000Z");
  it.each([13, -13])("con %i horas de desfase entra, manda la sesión y, al vencer el turno, el servidor la rechaza", async (horas) => {
    let real = VENCE_TURNO - 2 * 3600_000;
    const pedidos: Pedido[] = [];
    let guardado: unknown;
    let rechazos = 0;
    const cfg = {
      url: DIRECCION_DJANGO, appToken: null, stationToken: null, admiteSinLlave: admite, ahora: () => real + horas * 3600_000,
      alCambiarSesion: (e: unknown) => { guardado = e; }, alRechazarSesion: () => { rechazos += 1; }
    };
    const servidorReal = (async (u: string, i?: RequestInit) => {
      const p = leerPedido(String(u), i);
      pedidos.push(p);
      if (p.cuerpo["accion"] === "login") return responder({ ok: true, correo: KINE, sesion: TOKEN, vence: new Date(VENCE_TURNO).toISOString() });
      if (p.cuerpo["sesion"] !== TOKEN || real >= VENCE_TURNO) return responder({ ok: false, error: "SESION_INVALIDA" });
      return responder({ ok: true, dotacion: [], servidorEn: new Date(real).toISOString() });
    }) as unknown as typeof fetch;
    const api = crearApiHttp(cfg, servidorReal);
    await api.login(KINE, "x");
    expect((await api.leerDotacion()).ok).toBe(true);
    expect((await api.leer(null)).ok).toBe(true);
    expect(rechazos).toBe(0);
    // Al reabrir la app, con la hora del servidor ya conocida, la sesión sigue valiendo…
    const reabierta = crearApiHttp({ ...cfg, sesionInicial: guardado as never }, servidorReal);
    expect(reabierta.necesitaPin(KINE)).toBe(false);
    // …y al cambio de turno ya no, ni para el equipo ni para el servidor.
    real = VENCE_TURNO + 60_000;
    expect(reabierta.necesitaPin(KINE)).toBe(true);
    expect(await reabierta.leer(null)).toEqual({ ok: false, error: "SESION_INVALIDA" });
    expect(rechazos).toBe(1);
  });
});

it("sin enlace, la dirección es la de Django o ninguna", () => {
  expect(direccionEfectiva({ tipo: "enlace" }, null)).toBeNull();
  expect(direccionEfectiva(null, null)).toBeNull();
  expect(direccionEfectiva({ tipo: "direccion", nombre: "django", url: DIRECCION_DJANGO }, null)).toBe(DIRECCION_DJANGO);
});

describe("arranque de la app publicada según servidor.json", () => {
  const archivo = (usar: string): string => JSON.stringify({ formato: FORMATO_SERVIDOR, usar, direcciones: { django: DIRECCION_DJANGO } });
  let servidor: string | null; // null: sin red
  let pedidos: Pedido[];
  let recargas: number;
  let oyentes: Record<string, (() => void)[]>;
  let almacen: Map<string, string>;

  beforeEach(() => {
    vi.resetModules();
    indexedDB.deleteDatabase("upc-pulse");
    indexedDB.deleteDatabase("upc-pulse-demo");
    servidor = archivo("enlace");
    pedidos = [];
    recargas = 0;
    oyentes = {};
    almacen = new Map();
    vi.stubEnv("VITE_EXIGIR_CONFIG", "1");
    const escuchar = (n: string, f: () => void): void => void (oyentes[n] ??= []).push(f);
    vi.stubGlobal("localStorage", { getItem: (k: string) => almacen.get(k) ?? null, setItem: (k: string, v: string) => void almacen.set(k, v), removeItem: (k: string) => void almacen.delete(k) });
    vi.stubGlobal("window", { location: { hash: "", search: "", pathname: "/", reload: () => { recargas += 1; } }, history: { replaceState: () => {} }, addEventListener: escuchar, setInterval: () => 0, localStorage: globalThis.localStorage });
    vi.stubGlobal("document", { addEventListener: escuchar, visibilityState: "visible" });
    const dj = django(pedidos, { sinLlave: true, llave: LLAVE });
    vi.stubGlobal("fetch", (async (url: string, init?: RequestInit) => {
      if (String(url).endsWith("servidor.json")) {
        if (servidor === null) throw new Error("sin red");
        return new Response(servidor);
      }
      return dj(url, init);
    }) as unknown as typeof fetch);
  });
  afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

  const arrancar = async (hash = "") => {
    window.location.hash = hash;
    const { iniciarServicios } = await import("./servicios");
    const { useConexionServidor } = await import("./conexionServidor");
    const { MENSAJE_SIN_CONFIGURAR_PWA } = await import("./gas");
    const s = await iniciarServicios().catch((e: Error) => e.message);
    return { s, conexion: () => useConexionServidor.getState(), conectar: s === MENSAJE_SIN_CONFIGURAR_PWA };
  };
  const releer = async (): Promise<void> => {
    for (const f of oyentes["visibilitychange"] ?? []) f();
    await new Promise((r) => setTimeout(r, 20));
  };
  const ENLACE = `#config?u=${encodeURIComponent(GOOGLE)}&a=${LLAVE}`;

  it("«enlace» sin conexión guardada: pantalla de conectar, sin una sola petición al servidor", async () => {
    expect((await arrancar()).conectar).toBe(true);
    expect(pedidos).toEqual([]);
  });

  it("sin archivo ni elección guardada: pantalla de conectar", async () => {
    servidor = null;
    expect((await arrancar()).conectar).toBe(true);
    expect(pedidos).toEqual([]);
  });

  it("Django: entra sin enlace, no es la demostración y no pide la dotación antes de la sesión", async () => {
    servidor = archivo("django");
    const { s, conexion } = await arrancar();
    expect(s).toMatchObject({ local: false, config: { appToken: null } });
    expect(conexion()).toMatchObject({ django: true, faltaEnlace: false });
    expect(pedidos).toEqual([]);
  });

  it("sin red, pero con Django ya elegido antes: también entra", async () => {
    almacen.set("kaptus:servidor", JSON.stringify({ tipo: "direccion", nombre: "django", url: DIRECCION_DJANGO }));
    servidor = null;
    expect((await arrancar()).conexion()).toMatchObject({ django: true, faltaEnlace: false });
  });

  it("en la pantalla de conectar, si el archivo pasa a Django la app parte de nuevo", async () => {
    expect((await arrancar()).conectar).toBe(true);
    await releer();
    expect(recargas).toBe(0);
    servidor = archivo("django");
    await releer();
    expect(recargas).toBe(1);
  });

  it("sin enlace, si vuelve a «enlace» falta conectar y nada sale hacia ningún lado", async () => {
    servidor = archivo("django");
    const { s, conexion } = await arrancar();
    servidor = archivo("enlace");
    await releer();
    expect(conexion()).toMatchObject({ django: false, faltaEnlace: true });
    if (typeof s === "string") throw new Error(s);
    expect(await s.api.leer(null)).toEqual({ ok: false, error: "FALTA_ENLACE" });
    expect(pedidos).toEqual([]);
    servidor = archivo("django");
    await releer();
    expect(conexion()).toMatchObject({ django: true, faltaEnlace: false });
  });

  it("un teléfono enlazado va y vuelve entre Apps Script y Django sin pedir enlace", async () => {
    const { s, conexion } = await arrancar(ENLACE);
    if (typeof s === "string") throw new Error(s);
    expect(conexion()).toMatchObject({ django: false, faltaEnlace: false });
    expect(pedidos.at(-1)).toMatchObject({ url: GOOGLE, cuerpo: { token: LLAVE } });
    servidor = archivo("django");
    await releer();
    expect(conexion()).toMatchObject({ django: true, faltaEnlace: false });
    expect((await s.api.login(KINE, "x")).ok).toBe(true);
    expect(pedidos.at(-1)?.url).toBe(DIRECCION_DJANGO);
    servidor = archivo("enlace");
    await releer();
    await s.api.leer(null);
    expect(pedidos.at(-1)).toMatchObject({ url: GOOGLE, cuerpo: { token: LLAVE } });
    expect(pedidos.at(-1)?.cuerpo["sesion"]).toBeUndefined();
  });

  describe("el PC de estación (#estacion)", () => {
    const DE_GOOGLE = "llave-estacion-google";
    const DE_DJANGO = "llave-estacion-django";
    const enlaceDjango = `#estacion?u=${encodeURIComponent(DIRECCION_DJANGO)}&t=${DE_DJANGO}`;
    const llavesDeEstacion = (url: string): unknown[] => pedidos.filter((p) => p.url === url && (p.cuerpo["recurso"] === "referencia" || p.cuerpo["accion"] === "leerReferencia")).map((p) => p.cuerpo["token"]);

    it("sin enlace y con Django: parte, para poder pedir correo y contraseña", async () => {
      servidor = archivo("django");
      const { s, conexion } = await arrancar("#estacion");
      expect(s).toMatchObject({ local: false, tokenEstacion: null, tokenEstacionDjango: null });
      expect(conexion()).toMatchObject({ django: true, correoSesion: null });
      expect(pedidos).toEqual([]);
    });

    it("sin enlace y con «enlace»: pantalla de conectar, como siempre; al pasar a Django parte de nuevo", async () => {
      expect((await arrancar("#estacion")).conectar).toBe(true);
      servidor = archivo("django");
      await releer();
      expect(recargas).toBe(1);
    });

    it("`correoSesion` sigue a la sesión del servidor: al entrar, al salir y al cambiar de servidor", async () => {
      servidor = archivo("django");
      const { s, conexion } = await arrancar(ENLACE.replace("#config", "#estacion"));
      if (typeof s === "string") throw new Error(s);
      await s.api.login(KINE, "clave-inventada");
      expect(conexion().correoSesion).toBe(KINE);
      s.api.olvidarSesion();
      expect(conexion().correoSesion).toBeNull();
      await s.api.login(KINE, "clave-inventada");
      servidor = archivo("enlace");
      await releer();
      expect(conexion().correoSesion).toBeNull();
    });

    it("la llave de estación de Google no viaja a Django, y la de Django no viaja a Google", async () => {
      const { s } = await arrancar(`${ENLACE.replace("#config", "#estacion")}&t=${DE_GOOGLE}`);
      if (typeof s === "string") throw new Error(s);
      await s.api.leerReferencias();
      expect(llavesDeEstacion(GOOGLE)).toEqual([DE_GOOGLE]);
      servidor = archivo("django");
      await releer();
      expect(await s.api.leerReferencias()).toEqual({ ok: false, error: "SIN_TOKEN_ESTACION" });
      expect(llavesDeEstacion(DIRECCION_DJANGO)).toEqual([]);

      // Se abre el enlace de Django en el mismo PC: las dos quedan, cada una para su servidor.
      vi.resetModules();
      const otra = await arrancar(enlaceDjango);
      if (typeof otra.s === "string") throw new Error(otra.s);
      expect(otra.s).toMatchObject({ tokenEstacion: DE_GOOGLE, tokenEstacionDjango: DE_DJANGO });
      await otra.s.api.leerReferencias();
      expect(llavesDeEstacion(DIRECCION_DJANGO)).toEqual([DE_DJANGO]);
      servidor = archivo("enlace");
      await releer();
      await otra.s.api.leerReferencias();
      expect(llavesDeEstacion(GOOGLE)).toEqual([DE_GOOGLE, DE_GOOGLE]);
    });

    const llavesTras = async (primero: string, despues: string, antesDeAbrir: () => void): Promise<unknown> => {
      await arrancar(primero);
      vi.resetModules();
      antesDeAbrir();
      const { s } = await arrancar(despues);
      if (typeof s === "string") throw new Error(s);
      return { google: s.tokenEstacion, django: s.tokenEstacionDjango };
    };
    const enlaceGoogle = `${ENLACE.replace("#config", "#estacion")}&t=${DE_GOOGLE}`;

    it("el enlace de Django abierto antes del corte, o sin servidor.json, no pisa la llave de Google", async () => {
      expect(await llavesTras(enlaceGoogle, enlaceDjango, () => {})).toEqual({ google: DE_GOOGLE, django: DE_DJANGO });
      vi.resetModules();
      servidor = null;
      const { s } = await arrancar(enlaceDjango);
      expect(s).toMatchObject({ tokenEstacion: DE_GOOGLE, tokenEstacionDjango: DE_DJANGO });
    });

    it("una llave sola es siempre la de Google: se guarda aunque servidor.json no cargue, y nunca pisa la de Django", async () => {
      expect(await llavesTras(enlaceGoogle, "#estacion?t=google-nueva", () => {})).toEqual({ google: "google-nueva", django: null });
      vi.resetModules();
      // El PC de hoy con el archivo caído: la llave ya salió de la barra, así que descartarla la perdería sin aviso.
      servidor = null;
      expect((await arrancar("#estacion?t=google-otra")).s).toMatchObject({ tokenEstacion: "google-otra", tokenEstacionDjango: null });
      vi.resetModules();
      // Un marcador viejo después del corte: la de Django no cambia, y la del marcador no viaja a Django.
      servidor = archivo("django");
      await arrancar(enlaceDjango);
      vi.resetModules();
      const { s } = await arrancar("#estacion?t=marcador-viejo");
      if (typeof s === "string") throw new Error(s);
      expect(s).toMatchObject({ tokenEstacion: "marcador-viejo", tokenEstacionDjango: DE_DJANGO });
      await s.api.leerReferencias();
      expect(llavesDeEstacion(DIRECCION_DJANGO)).toEqual([DE_DJANGO]);
    });

    it("con una dirección que no está permitida ni es la de este PC, la llave no se guarda", async () => {
      const mala = encodeURIComponent("https://kaptus.kaironda.com.malo.test/movil/exec");
      expect(await llavesTras(enlaceGoogle, `#estacion?u=${mala}&t=${DE_DJANGO}`, () => {})).toEqual({ google: DE_GOOGLE, django: null });
    });

    it("a Django la llave de estación va en el cuerpo, nunca en la URL; a Google, como siempre", async () => {
      servidor = archivo("django");
      const { s } = await arrancar(enlaceDjango);
      if (typeof s === "string") throw new Error(s);
      await s.api.leerReferencias();
      expect(pedidos.at(-1)).toEqual({ url: DIRECCION_DJANGO, metodo: "POST", cuerpo: { accion: "leerReferencia", token: DE_DJANGO } });
    });

    it("si a esta pestaña la rechazan, no borra la sesión que guardó otra persona en otra pestaña", async () => {
      servidor = archivo("django");
      const { s } = await arrancar(enlaceDjango);
      if (typeof s === "string") throw new Error(s);
      await s.api.login(KINE, "clave-inventada");
      const deDos = { emite: true, sesion: { correo: "kine.dos@inventado.test", token: "c".repeat(64), vence: VENCE, url: DIRECCION_DJANGO } };
      await new Promise((r) => setTimeout(r, 20));
      await s.db.meta.put({ clave: "sesionServidor", valor: deDos });
      s.api.olvidarSesion();
      await new Promise((r) => setTimeout(r, 20));
      expect((await s.db.meta.get("sesionServidor"))?.valor).toEqual(deDos);
      // Al entrar sí queda la nueva.
      await s.api.login(KINE, "clave-inventada");
      await new Promise((r) => setTimeout(r, 20));
      expect((await s.db.meta.get("sesionServidor"))?.valor).toMatchObject({ sesion: { correo: KINE } });
    });

    it("el enlace de Apps Script (`a` y `t`, sin `u`) abierto contra Django no guarda su llave como si fuera de Django", async () => {
      servidor = archivo("django");
      const { s } = await arrancar(`#estacion?a=${LLAVE}&t=${DE_GOOGLE}`);
      expect(s).toMatchObject({ tokenEstacion: DE_GOOGLE, tokenEstacionDjango: null });
    });
  });
});
