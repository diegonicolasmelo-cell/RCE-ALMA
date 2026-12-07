import { describe, expect, it } from "vitest";
import { iso } from "./prueba-util";
import { pacienteDesdeCenso, rangoEdad } from "./censo";

describe("rangoEdad", () => {
  it("usa los tramos del REM de src/core", () => {
    expect(rangoEdad(62)).toBe("60–64");
    expect(rangoEdad(0)).toBe("0–4");
    expect(rangoEdad(85)).toBe("80 y más");
  });
  it("sin edad devuelve vacio, nunca un rango inventado", () => {
    expect(rangoEdad(null)).toBe("");
    expect(rangoEdad(Number.NaN)).toBe("");
    expect(rangoEdad(-3)).toBe("");
  });
});

describe("pacienteDesdeCenso", () => {
  const visto = iso(8, 10);
  const fila = { pid: "pid-01", cama: 7, ingreso: iso(5, 14), sexo: "F", edad: 62 };

  it("arma el paciente y convierte la edad a rango", () => {
    expect(pacienteDesdeCenso(fila, visto)).toEqual({
      pid: "pid-01", cama: 7, ingreso: iso(5, 14), sexo: "F", rangoEdad: "60–64", ocupando: true, vistoEn: visto
    });
  });

  it("una fila con nombre y rut no los deja pasar, ni la edad exacta", () => {
    const p = pacienteDesdeCenso({ ...fila, nombre: "Fulana", rut: "1-9", diagnostico: "x" }, visto);
    expect(p).not.toBeNull();
    expect(Object.keys(p ?? {}).sort()).toEqual(["cama", "ingreso", "ocupando", "pid", "rangoEdad", "sexo", "vistoEn"]);
    expect(JSON.stringify(p)).not.toMatch(/Fulana|1-9|edad"/);
  });

  it("fila sin pid → null", () => {
    const { pid: _pid, ...sinPid } = fila;
    expect(pacienteDesdeCenso(sinPid, visto)).toBeNull();
  });

  it("formas inesperadas → null", () => {
    expect(pacienteDesdeCenso(null, visto)).toBeNull();
    expect(pacienteDesdeCenso("pid-01", visto)).toBeNull();
    expect(pacienteDesdeCenso({ ...fila, cama: "7" }, visto)).toBeNull();
    expect(pacienteDesdeCenso({ ...fila, ingreso: "no es fecha" }, visto)).toBeNull();
    expect(pacienteDesdeCenso({ ...fila, sexo: "X" }, visto)).toBeNull();
    expect(pacienteDesdeCenso({ ...fila, pid: "" }, visto)).toBeNull();
  });

  it("sexo ausente es null; rangoEdad ya calculado se acepta si es un tramo valido", () => {
    const { sexo: _s, edad: _e, ...resto } = fila;
    const p = pacienteDesdeCenso({ ...resto, rangoEdad: "70–74" }, visto);
    expect(p?.sexo).toBeNull();
    expect(p?.rangoEdad).toBe("70–74");
    expect(pacienteDesdeCenso({ ...resto, rangoEdad: "73" }, visto)?.rangoEdad).toBe("");
  });

  it("respeta ocupando: false si viene", () => {
    expect(pacienteDesdeCenso({ ...fila, ocupando: false }, visto)?.ocupando).toBe(false);
  });
});
