import { describe, expect, it } from "vitest";
import { CLAVE_EQUIPO, CLAVE_SESION, cerrarSesion, guardarSesion, idEquipo, leerSesion } from "./sesion";
import { almacenMemoria } from "./prueba-falsa";

const SESION = { token: "s1", vence: "2026-12-08T21:00:00.000Z", persona: { nombre: "Paula", rol: "TENS" } };

describe("sesion", () => {
  it("guarda con el prefijo kaptus-tens: y sin PIN", () => {
    const a = almacenMemoria();
    guardarSesion(SESION, a);
    expect(CLAVE_SESION.startsWith("kaptus-tens:")).toBe(true);
    expect([...a.datos.keys()]).toEqual([CLAVE_SESION]);
    expect(a.datos.get(CLAVE_SESION)).not.toMatch(/pin/i);
    expect(leerSesion(new Date("2026-12-08T10:00:00.000Z"), a)).toEqual(SESION);
  });

  it("una sesion vencida se lee como null", () => {
    const a = almacenMemoria();
    guardarSesion(SESION, a);
    expect(leerSesion(new Date("2026-12-08T21:00:00.000Z"), a)).toBeNull();
  });

  it("cerrar la borra; basura se lee como null", () => {
    const a = almacenMemoria();
    guardarSesion(SESION, a);
    cerrarSesion(a);
    expect(leerSesion(new Date("2026-12-08T10:00:00.000Z"), a)).toBeNull();
    a.setItem(CLAVE_SESION, "{no es json");
    expect(leerSesion(new Date("2026-12-08T10:00:00.000Z"), a)).toBeNull();
    a.setItem(CLAVE_SESION, JSON.stringify({ token: 3 }));
    expect(leerSesion(new Date("2026-12-08T10:00:00.000Z"), a)).toBeNull();
  });

  it("guardarSesion descarta llaves de mas (nunca guarda un pin)", () => {
    const a = almacenMemoria();
    guardarSesion({ ...SESION, pin: "1234" } as typeof SESION, a);
    expect(a.datos.get(CLAVE_SESION)).not.toContain("1234");
  });

  it("idEquipo se crea una vez y se guarda con prefijo", () => {
    const a = almacenMemoria();
    const id = idEquipo(a);
    expect(id).toMatch(/^tel-[0-9a-f]{8}$/);
    expect(idEquipo(a)).toBe(id);
    expect(a.datos.get(CLAVE_EQUIPO)).toBe(id);
    expect(CLAVE_EQUIPO.startsWith("kaptus-tens:")).toBe(true);
  });

  it("sin localStorage no revienta", () => {
    expect(leerSesion(new Date(), undefined)).toBeNull();
    expect(() => cerrarSesion(undefined)).not.toThrow();
  });
});
