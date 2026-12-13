import { describe, expect, it } from "vitest";
import { correoEscrito, revisarPrimeraVez, textoErrorIngreso, textoErrorPrimeraVez } from "./ingreso";

const bien = { correo: " Kine.Dos@inventado.test ", temporal: "123456", nueva: "clave-inventada", repetida: "clave-inventada" };

describe("ingreso con correo y contraseña (Django)", () => {
  it("toma el correo escrito, limpio; un nombre no es un correo", () => {
    expect(correoEscrito(bien.correo)).toBe("kine.dos@inventado.test");
    for (const x of ["", "Kine Dos", "kine@", "a b@inventado.test", "kine@inventado"]) expect(correoEscrito(x)).toBeNull();
  });

  it("revisa el formulario de la primera vez antes de mandarlo", () => {
    expect(revisarPrimeraVez(bien)).toBeNull();
    expect(revisarPrimeraVez({ ...bien, correo: "Kine Dos" })).toMatch(/correo completo/);
    expect(revisarPrimeraVez({ ...bien, temporal: " " })).toMatch(/PIN temporal/);
    expect(revisarPrimeraVez({ ...bien, nueva: "1234567", repetida: "1234567" })).toMatch(/8 caracteres/);
    expect(revisarPrimeraVez({ ...bien, repetida: "otra-inventada" })).toMatch(/no coinciden/);
    expect(revisarPrimeraVez({ ...bien, temporal: "12345678", nueva: "12345678", repetida: "12345678" })).toMatch(/PIN temporal/);
  });

  it("no dice si el correo existe: el mismo texto para correo y contraseña malos", () => {
    expect(textoErrorIngreso("PIN_INCORRECTO")).toBe(textoErrorIngreso("USUARIO_NO_ENCONTRADO"));
    expect(textoErrorPrimeraVez("PIN_ACTUAL_INCORRECTO")).toBe(textoErrorPrimeraVez("USUARIO_NO_ENCONTRADO"));
    expect(textoErrorIngreso("PIN_INCORRECTO")).toContain("«Es mi primera vez»");
  });
});
