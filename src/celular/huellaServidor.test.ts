import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ClienteApi, HuellasDelServidor } from "../datos/api";
import { BaseLocal } from "../datos/db";
import { b64u } from "./huella";
import { CLAVE_HUELLA_SERVIDOR, DIAS_OFERTA, activarHuellaServidor, conciliar, conviene, entrarConHuellaServidor, esTelefono, huellaParaEntrar, leerHuellaServidor, nombreEquipo, ofertaPospuesta, posponerOferta, textoErrorActivar, textoErrorEntrar } from "./huellaServidor";
import type { HuellaServidor } from "./huellaServidor";

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) Safari";
const ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel) Chrome/140 Mobile Safari";
const DJANGO = "https://kaptus.inventado.test/movil/exec";
const RP = "kaptus.inventado.test";
const YO = "kine.uno@inventado.test";
const bytes = (t: string): Uint8Array => new TextEncoder().encode(t);
const ID = b64u(bytes("llave-uno"));
const guardada: HuellaServidor = { correo: YO, credencial: ID, rpId: RP, destino: DJANGO };
const lista = (...ids: string[]): HuellasDelServidor => ({ rpId: RP, llaves: ids.map((credencial, i) => ({ id: i + 1, credencial, equipo: "iPhone", copiable: false, creada: "", ultimoUso: "" })) });
const error = (name: string): Error => Object.assign(new Error("x"), { name });

let db: BaseLocal;
let n = 0;
beforeEach(() => { db = new BaseLocal(`huella-${++n}`); });
afterEach(async () => { vi.unstubAllGlobals(); await db.delete(); });

function navegador(o: { ua?: string; host?: string; lector?: boolean; create?: () => unknown; get?: () => unknown }): void {
  vi.stubGlobal("navigator", { userAgent: o.ua ?? IPHONE, maxTouchPoints: 5, credentials: { create: vi.fn(async () => o.create?.()), get: vi.fn(async () => o.get?.()) } });
  vi.stubGlobal("window", { location: { hostname: o.host ?? RP }, isSecureContext: true });
  vi.stubGlobal("PublicKeyCredential", { isUserVerifyingPlatformAuthenticatorAvailable: async () => o.lector ?? true });
}
const credencial = (extra: object) => ({ rawId: bytes("llave-uno"), type: "public-key", response: { clientDataJSON: bytes("c"), ...extra } });
const nuevaCred = () => credencial({ attestationObject: bytes("a") });
const firma = () => credencial({ authenticatorData: bytes("d"), signature: bytes("s"), userHandle: null });
function api(cambios: Partial<ClienteApi> = {}): ClienteApi {
  return {
    destino: () => DJANGO,
    huellaOpciones: vi.fn(async () => ({ ok: true, flujo: "f", opciones: { challenge: b64u(bytes("reto")), rp: { id: RP }, user: { id: b64u(bytes("u")), name: YO, displayName: "Uno" }, excludeCredentials: [{ type: "public-key", id: ID }] } })),
    huellaRegistrar: vi.fn(async () => ({ ok: true, llave: lista(ID).llaves[0]! })),
    huellaOpcionesIngreso: vi.fn(async () => ({ ok: true, flujo: "g", opciones: { challenge: b64u(bytes("reto")), rpId: RP } })),
    huellaIngresar: vi.fn(async () => ({ ok: true, correo: YO })),
    ...cambios
  } as unknown as ClienteApi;
}

describe("huella del servidor: dónde se ofrece", () => {
  it("solo en teléfonos: nunca en tablet ni en el PC de la unidad", () => {
    const es = (ua: string, toques = 5, movil?: boolean) => esTelefono({ ua, toques, movil });
    expect([es(IPHONE), es(ANDROID), es(ANDROID, 5, true)]).toEqual([true, true, true]);
    expect([es("Mozilla (iPad; CPU OS)"), es("Mozilla (Macintosh; Intel Mac OS X)", 5), es("Mozilla (Macintosh; Intel)", 0), es("Mozilla (Windows NT 10.0)", 10), es("Mozilla (Linux; Android 16; Tab) Chrome"), es(ANDROID, 5, false), es("")]).toEqual(Array(7).fill(false));
    expect([nombreEquipo(IPHONE), nombreEquipo(ANDROID)]).toEqual(["iPhone", "Teléfono Android"]);
  });

  it("al renovar no se ofrece, pero se olvida la llave que el servidor ya no reconoce", async () => {
    navegador({});
    await db.meta.put({ clave: CLAVE_HUELLA_SERVIDOR, valor: guardada });
    expect(await conviene(db, YO, DJANGO, lista(ID), true)).toBe(false);
    expect(await leerHuellaServidor(db)).toEqual(guardada);
    expect(await conviene(db, YO, DJANGO, lista(), true)).toBe(false);
    expect(await leerHuellaServidor(db)).toBeNull();
  });

  it("no en otro dominio, sin lector, si ya es de alguien o si dijo «Ahora no» hace menos de 30 días", async () => {
    navegador({});
    expect(await conviene(db, YO, DJANGO, lista())).toBe(true);
    navegador({ host: "usuario.github.io" });
    expect(await conviene(db, YO, DJANGO, lista())).toBe(false);
    navegador({ lector: false });
    expect(await conviene(db, YO, DJANGO, lista())).toBe(false);
    navegador({});
    await db.meta.put({ clave: CLAVE_HUELLA_SERVIDOR, valor: { ...guardada, correo: "otra@inventado.test" } });
    expect(await conviene(db, YO, DJANGO, lista())).toBe(false);
    await db.meta.delete(CLAVE_HUELLA_SERVIDOR);
    await posponerOferta(db, YO, 1000);
    expect(await ofertaPospuesta(db, YO, 1000 + DIAS_OFERTA * 86_400_000 - 1)).toBe(true);
    expect(await ofertaPospuesta(db, YO, 1000 + DIAS_OFERTA * 86_400_000)).toBe(false);
    expect(await ofertaPospuesta(db, "otra@inventado.test", 1001)).toBe(false);
  });

  it("olvida la llave que el servidor ya no tiene, y solo si es de esa persona", async () => {
    await db.meta.put({ clave: CLAVE_HUELLA_SERVIDOR, valor: guardada });
    expect(await conciliar(db, YO, DJANGO, lista(ID))).toEqual(guardada);
    expect(await conciliar(db, "otra@inventado.test", DJANGO, lista())).toEqual(guardada);
    expect(await conciliar(db, YO, DJANGO, lista("otra"))).toBeNull();
    expect(await leerHuellaServidor(db)).toBeNull();
  });

  it("en el ingreso: la del servidor y dominio de ahora, y al renovar solo la de quien tiene la app abierta", () => {
    expect(huellaParaEntrar(guardada, DJANGO, RP, null)).toBe(guardada);
    expect(huellaParaEntrar(guardada, DJANGO, RP, YO)).toBe(guardada);
    expect(huellaParaEntrar(guardada, DJANGO, RP, "otra@inventado.test")).toBeNull();
    expect(huellaParaEntrar(guardada, "https://script.google.com/x", RP, null)).toBeNull();
    expect(huellaParaEntrar(guardada, DJANGO, "otro.test", null)).toBeNull();
  });
});

describe("huella del servidor: activar y entrar", () => {
  it("activa y recuerda la llave; al servidor va en base64url", async () => {
    navegador({ create: nuevaCred });
    const a = api();
    expect(await activarHuellaServidor(a, db, YO, "clave-inventada")).toEqual({ ok: true });
    expect(a.huellaOpciones).toHaveBeenCalledWith("clave-inventada");
    expect(a.huellaRegistrar).toHaveBeenCalledWith("f", expect.objectContaining({ id: ID, rawId: ID, response: { clientDataJSON: b64u(bytes("c")), attestationObject: b64u(bytes("a")) } }), "iPhone");
    expect(await leerHuellaServidor(db)).toEqual(guardada);
  });

  it("si falla cualquier paso no recuerda nada", async () => {
    navegador({ create: nuevaCred });
    expect(await activarHuellaServidor(api({ huellaOpciones: async () => ({ ok: false, error: "PIN_INCORRECTO" }) }), db, YO, "x")).toEqual({ ok: false, error: "PIN_INCORRECTO" });
    expect(await activarHuellaServidor(api({ huellaRegistrar: async () => ({ ok: false, error: "HUELLA_VENCIDA" }) }), db, YO, "x")).toEqual({ ok: false, error: "HUELLA_VENCIDA" });
    navegador({ create: () => { throw error("NotAllowedError"); } });
    expect(await activarHuellaServidor(api(), db, YO, "x")).toEqual({ ok: false, error: "CANCELADO" });
    expect(await leerHuellaServidor(db)).toBeNull();
  });

  it("si el teléfono ya tenía una llave suya, la reconoce sin crear otra (de una vez o al segundo toque)", async () => {
    const repetida = () => { throw error("InvalidStateError"); };
    navegador({ create: repetida, get: firma });
    const a = api();
    expect(await activarHuellaServidor(a, db, YO, "x")).toEqual({ ok: true });
    expect(a.huellaRegistrar).not.toHaveBeenCalled();
    expect((await leerHuellaServidor(db))?.credencial).toBe(ID);

    navegador({ create: repetida, get: () => { throw error("NotAllowedError"); } });
    const r = await activarHuellaServidor(a, db, YO, "x");
    expect(r).toEqual({ ok: false, error: "YA_TIENE", reconocer: { rpId: RP, ids: [ID] } });
    navegador({ get: firma });
    const pedidos = vi.mocked(a.huellaOpciones).mock.calls.length;
    expect(await activarHuellaServidor(a, db, YO, "x", r.ok ? undefined : r.reconocer)).toEqual({ ok: true });
    expect(vi.mocked(a.huellaOpciones).mock.calls.length).toBe(pedidos);
  });

  it("entra con la llave recordada, atada al servidor que la entregó; cancelar no manda nada", async () => {
    navegador({ get: firma });
    const a = api();
    expect(await entrarConHuellaServidor(a, guardada)).toEqual({ ok: true, correo: YO });
    expect(a.huellaIngresar).toHaveBeenCalledWith("g", expect.objectContaining({ id: ID }), DJANGO);
    navegador({ get: () => { throw error("NotAllowedError"); } });
    const b = api();
    expect(await entrarConHuellaServidor(b, guardada)).toEqual({ ok: false, error: "CANCELADO" });
    expect(b.huellaIngresar).not.toHaveBeenCalled();
  });

  it("los textos: cancelar calla, sin señal lo dice, lo demás manda a la contraseña", () => {
    expect(textoErrorEntrar("CANCELADO")).toBeNull();
    expect(textoErrorActivar("CANCELADO")).toBeNull();
    expect(textoErrorEntrar("SIN_CONEXION")).toBe("Sin señal: no se puede abrir el turno.");
    for (const c of ["HUELLA_NO_RECONOCIDA", "TELEFONO", "ERROR_INTERNO"]) expect(textoErrorEntrar(c)).toBe("No pudimos confirmar tu identidad. Entra con tu contraseña.");
  });
});
