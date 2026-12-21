import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { CLAVE_SERVIDOR, DIRECCION_DJANGO, FORMATO_SERVIDOR, HOST_DJANGO, RUTA_DJANGO, TOPE_SERVIDOR_JSON, direccionEfectiva, direccionPermitida, leerEleccionGuardada, leerServidorJson, validarServidorJson } from "./servidorJson";
import type { AlmacenClaves } from "../tens/datos/sesion";

const DJANGO = DIRECCION_DJANGO;
const H = HOST_DJANGO;
const R = RUTA_DJANGO;
const archivo = (usar: string, direcciones: Record<string, unknown> = { django: DJANGO }): string => JSON.stringify({ formato: FORMATO_SERVIDOR, usar, direcciones });

function memoria(): AlmacenClaves {
  const datos = new Map<string, string>();
  return { getItem: (k) => datos.get(k) ?? null, setItem: (k, v) => void datos.set(k, v), removeItem: (k) => void datos.delete(k) };
}

const responde = (cuerpo: string, status = 200, cabeceras: Record<string, string> = {}): typeof fetch =>
  (async () => new Response(cuerpo, { status, headers: cabeceras })) as unknown as typeof fetch;

describe("direccionPermitida: solo el Django de la lista, por https, con su ruta exacta", () => {
  it("acepta la dirección de Django", () => {
    expect(direccionPermitida(DJANGO)).toBe(true);
  });
  it.each([
    ["http (sin cifrar)", `http://${H}${R}`],
    ["otro dominio", `https://${H}.atacante.cl${R}`],
    ["subdominio parecido", `https://evil-${H}${R}`],
    ["otra ruta", `https://${H}/rce/api`],
    ["con usuario", `https://x:y@${H}${R}`],
    ["con puerto", `https://${H}:8443${R}`],
    ["con consulta", `${DJANGO}?x=1`],
    ["con fragmento", `${DJANGO}#x`],
    ["un Apps Script cualquiera", "https://script.google.com/macros/s/AKfyc-cualquiera/exec"],
    ["javascript:", "javascript:alert(1)"],
    ["local sin permiso", "http://127.0.0.1:8792/movil/exec"],
    ["no es texto", 42]
  ])("rechaza %s", (_n, url) => {
    expect(direccionPermitida(url)).toBe(false);
  });
  it("lo local solo con el permiso de pruebas, y con la misma ruta", () => {
    expect(direccionPermitida("http://127.0.0.1:8792/movil/exec", { permitirLocal: true })).toBe(true);
    expect(direccionPermitida("http://localhost:8792/movil/exec", { permitirLocal: true })).toBe(true);
    expect(direccionPermitida("http://127.0.0.1:8792/otra", { permitirLocal: true })).toBe(false);
    expect(direccionPermitida("http://192.168.1.5:8792/movil/exec", { permitirLocal: true })).toBe(false);
  });
});

describe("validarServidorJson", () => {
  it("«enlace» sigue con la dirección del enlace de cada teléfono", () => {
    expect(validarServidorJson(archivo("enlace"))).toEqual({ ok: true, eleccion: { tipo: "enlace" } });
  });
  it("«django» elige su dirección", () => {
    expect(validarServidorJson(archivo("django"))).toEqual({ ok: true, eleccion: { tipo: "direccion", nombre: "django", url: DJANGO } });
  });
  it("el servidor.json publicado en public/ es válido y apunta a Django (corte del 21-dic-2026)", () => {
    const texto = readFileSync(new URL("../../public/servidor.json", import.meta.url), "utf8");
    expect(validarServidorJson(texto)).toEqual({ ok: true, eleccion: { tipo: "direccion", nombre: "django", url: DIRECCION_DJANGO } });
  });
  it("la dirección de Django es la del host propio de Kaptus", () => {
    // Se cambia a propósito, junto con HOST_DJANGO y public/servidor.json (11-dic-2026: kaptus.kaironda.com).
    expect(DIRECCION_DJANGO).toBe("https://kaptus.kaironda.com/movil/exec");
  });
  it("public/servidor.json trae la misma dirección de Django que la constante", () => {
    const d = JSON.parse(readFileSync(new URL("../../public/servidor.json", import.meta.url), "utf8")) as { direcciones: Record<string, string> };
    expect(d.direcciones["django"]).toBe(DIRECCION_DJANGO);
  });
  it.each([
    ["no es JSON", "{", "NO_ES_JSON"],
    ["es una lista", "[]", "FORMA"],
    ["otro formato", JSON.stringify({ formato: "otro", usar: "enlace", direcciones: {} }), "FORMATO"],
    ["usar desconocido", archivo("pulse"), "USAR"],
    ["usar con __proto__", archivo("__proto__"), "USAR"],
    ["una dirección mala aunque no se use", archivo("enlace", { django: DJANGO, otra: "https://atacante.cl/movil/exec" }), "DIRECCION"],
    ["un nombre raro", archivo("enlace", { "Django!": DJANGO }), "DIRECCION"],
    ["demasiado grande", JSON.stringify({ formato: FORMATO_SERVIDOR, usar: "enlace", direcciones: {}, relleno: "x".repeat(TOPE_SERVIDOR_JSON) }), "GRANDE"]
  ])("rechaza: %s", (_n, texto, motivo) => {
    expect(validarServidorJson(texto)).toEqual({ ok: false, motivo });
  });
});

describe("leerServidorJson: si falla, la última dirección buena", () => {
  it("lee, valida y guarda lo bueno", async () => {
    const almacen = memoria();
    const r = await leerServidorJson({ url: "servidor.json", fetchImpl: responde(archivo("django")), almacen });
    expect(r).toEqual({ eleccion: { tipo: "direccion", nombre: "django", url: DJANGO }, fuente: "archivo" });
    expect(leerEleccionGuardada(almacen)).toEqual(r.eleccion);
  });
  it("un archivo alterado no cambia nada: sigue la última buena", async () => {
    const almacen = memoria();
    await leerServidorJson({ url: "s", fetchImpl: responde(archivo("django")), almacen });
    const alterado = archivo("malo", { malo: "https://atacante.cl/movil/exec" });
    const r = await leerServidorJson({ url: "s", fetchImpl: responde(alterado), almacen });
    expect(r).toEqual({ eleccion: { tipo: "direccion", nombre: "django", url: DJANGO }, fuente: "guardada", motivo: "DIRECCION" });
  });
  it("sin red, 404 o un content-length enorme: la guardada; sin guardada, ninguna (el enlace)", async () => {
    const almacen = memoria();
    const sinRed = (async () => {
      throw new TypeError("red");
    }) as unknown as typeof fetch;
    expect(await leerServidorJson({ url: "s", fetchImpl: sinRed, almacen })).toEqual({ eleccion: null, fuente: "ninguna", motivo: "SIN_RED" });
    await leerServidorJson({ url: "s", fetchImpl: responde(archivo("enlace")), almacen });
    expect((await leerServidorJson({ url: "s", fetchImpl: responde("no", 404), almacen })).fuente).toBe("guardada");
    expect((await leerServidorJson({ url: "s", fetchImpl: responde(archivo("django"), 200, { "content-length": "999999" }), almacen })).motivo).toBe("GRANDE");
  });
  it("lo guardado también se revisa: una dirección alterada en el navegador no se usa", () => {
    const almacen = memoria();
    almacen.setItem(CLAVE_SERVIDOR, JSON.stringify({ tipo: "direccion", nombre: "django", url: "https://atacante.cl/movil/exec" }));
    expect(leerEleccionGuardada(almacen)).toBeNull();
  });
  it("pide sin caché, sin cookies y sin seguir redirecciones", async () => {
    let init: RequestInit | undefined;
    const espia = (async (_u: string, i: RequestInit) => {
      init = i;
      return new Response(archivo("enlace"));
    }) as unknown as typeof fetch;
    await leerServidorJson({ url: "s", fetchImpl: espia, almacen: memoria() });
    expect(init).toMatchObject({ cache: "no-store", credentials: "omit", redirect: "error" });
  });
});

describe("direccionEfectiva", () => {
  it("la de servidor.json si eligió una; si no, la del enlace", () => {
    expect(direccionEfectiva({ tipo: "direccion", nombre: "django", url: DJANGO }, "https://script.google.com/x/exec")).toBe(DJANGO);
    expect(direccionEfectiva({ tipo: "enlace" }, "https://script.google.com/x/exec")).toBe("https://script.google.com/x/exec");
    expect(direccionEfectiva(null, "E")).toBe("E");
  });
});
