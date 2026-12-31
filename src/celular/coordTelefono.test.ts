import { afterEach, describe, expect, it, vi } from "vitest";
import { crearApiLocal, solicitudDe } from "../datos/api";
import type { ClienteApi, SolicitudCoordinacion } from "../datos/api";
import { b64u } from "./huella";
import { aprobar, dejarDePreguntar, llaveUsable, textoError } from "./coordTelefono";

const bytes = (t: string): Uint8Array => new TextEncoder().encode(t);
const LLAVE = b64u(bytes("llave-inventada"));
const sol: SolicitudCoordinacion = { id: 7, numeros: ["41", "73", "18"], segundos: 100, llaves: [LLAVE] };

function api(cambios: Partial<ClienteApi> = {}): ClienteApi {
  return {
    ...crearApiLocal(), local: false,
    coordOpcionesHuella: vi.fn(async () => ({ ok: true, flujo: "f".repeat(64), opciones: { challenge: b64u(bytes("reto")), rpId: "kaptus.inventado.test" } })),
    coordAprobar: vi.fn(async () => ({ ok: true })),
    ...cambios
  } as ClienteApi;
}
function telefono(get: () => unknown): void {
  vi.stubGlobal("navigator", { credentials: { get: vi.fn(async () => get()) } });
}
afterEach(() => vi.unstubAllGlobals());

describe("lo que manda el servidor", () => {
  it("solo una solicitud bien formada: id entero, tres números de dos cifras distintos y las llaves vivas", () => {
    expect(solicitudDe({ id: 7, numeros: ["41", "73", "18"], segundos: 100, llaves: [LLAVE, "<b>"] })).toEqual(sol);
    expect(solicitudDe({ id: 7, numeros: ["41", "73", "18"], segundos: 100 })?.llaves).toEqual([]);
    for (const malo of [null, 3, {}, { id: "7", numeros: ["41", "73", "18"] }, { id: 0, numeros: ["41", "73", "18"] },
      { id: 7, numeros: ["41", "73"] }, { id: 7, numeros: ["41", "41", "18"] }, { id: 7, numeros: ["41", "73", "<b>"] },
      { id: 7, numeros: ["41", "73", "08"] }, { id: 7.5, numeros: ["41", "73", "18"] }])
      expect(solicitudDe(malo)).toBeNull();
  });
});

describe("confirmar en el teléfono: solo huella", () => {
  it("pide el desafío de ESTA solicitud y firma con la llave del teléfono; nunca manda una contraseña", async () => {
    telefono(() => ({ rawId: bytes("llave-inventada"), type: "public-key", response: { clientDataJSON: bytes("c"), authenticatorData: bytes("d"), signature: bytes("s"), userHandle: null } }));
    const a = api();
    expect(await aprobar(a, sol, "73", LLAVE)).toEqual({ ok: true });
    expect(a.coordOpcionesHuella).toHaveBeenCalledWith(7);
    const [id, datos] = (a.coordAprobar as ReturnType<typeof vi.fn>).mock.calls[0]!;
    expect(id).toBe(7);
    expect(datos).toMatchObject({ numero: "73", flujo: "f".repeat(64) });
    expect(Object.keys(datos as object).sort()).toEqual(["flujo", "numero", "respuesta"]);
    expect((datos as { respuesta: { id: string } }).respuesta.id).toBe(LLAVE);
  });

  it("sin la llave de este teléfono entre las vivas: SIN_HUELLA, sin pedir nada al servidor", async () => {
    for (const credencial of [null, undefined, "otra-llave"]) {
      const a = api();
      expect(llaveUsable(sol, credencial)).toBeNull();
      expect(await aprobar(a, sol, "73", credencial)).toEqual({ ok: false, error: "SIN_HUELLA" });
      expect(a.coordOpcionesHuella).not.toHaveBeenCalled();
      expect(a.coordAprobar).not.toHaveBeenCalled();
    }
    expect(await aprobar(api(), { ...sol, llaves: [] }, "73", LLAVE)).toEqual({ ok: false, error: "SIN_HUELLA" });
    expect(textoError("SIN_HUELLA")).toMatch(/clave y el código/);
  });

  it("si la persona cierra el diálogo de la huella: CANCELADO, sin aprobar", async () => {
    telefono(() => { throw Object.assign(new Error("x"), { name: "NotAllowedError" }); });
    const a = api();
    expect(await aprobar(a, sol, "73", LLAVE)).toEqual({ ok: false, error: "CANCELADO" });
    expect(a.coordAprobar).not.toHaveBeenCalled();
    expect(textoError("CANCELADO")).toBeNull();
  });

  it("los errores del servidor pasan tal cual y tienen texto", async () => {
    const a = api({ coordOpcionesHuella: vi.fn(async () => ({ ok: false as const, error: "SOLICITUD_VENCIDA" })) });
    expect(await aprobar(a, sol, "41", LLAVE)).toEqual({ ok: false, error: "SOLICITUD_VENCIDA" });
    for (const c of ["NUMERO_EQUIVOCADO", "SOLICITUD_VENCIDA", "HUELLA_NO_RECONOCIDA", "OTRO"]) expect(textoError(c)).toBeTruthy();
    expect([dejarDePreguntar("ACCION_DESCONOCIDA"), dejarDePreguntar("SESION_INVALIDA"), dejarDePreguntar("SIN_CONEXION")]).toEqual([true, true, false]);
  });

  it("la app de demostración y el Apps Script no conocen las acciones", async () => {
    const local = crearApiLocal();
    expect(await local.coordPendiente()).toEqual({ ok: false, error: "ACCION_DESCONOCIDA" });
    expect(await local.coordRechazar(1)).toEqual({ ok: false, error: "ACCION_DESCONOCIDA" });
  });
});
