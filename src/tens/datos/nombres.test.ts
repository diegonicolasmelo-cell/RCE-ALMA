import { describe, expect, it } from "vitest";
import { nombresPorPid } from "./nombres";

const cama = (n: number, pid: string) => ({ cama: n, ocupada: true, pid });

describe("nombresPorPid", () => {
  it("une por pid con el censo de la misma respuesta", () => {
    const m = nombresPorPid({ pacientes: [{ cama: 1, nombre: "Inventado Uno" }, { cama: 2, nombre: "Inventada Dos" }], censo: [cama(1, "pid-a"), cama(2, "pid-b")] });
    expect([...m]).toEqual([["pid-a", "Inventado Uno"], ["pid-b", "Inventada Dos"]]);
  });
  it("una cama sin pid, libre o fuera del censo no da nombre", () => {
    const pacientes = [1, 2, 3].map((c) => ({ cama: c, nombre: `Inventado ${c}` }));
    expect(nombresPorPid({ pacientes, censo: [{ cama: 1, ocupada: true }, { cama: 2, ocupada: false, pid: "pid-b" }] }).size).toBe(0);
  });
  it("si la cama cambió de paciente, el nombre es del pid nuevo y no del viejo", () => {
    const m = nombresPorPid({ pacientes: [{ cama: 4, nombre: "Inventada Nueva" }], censo: [cama(4, "pid-nuevo")] });
    expect(m.get("pid-nuevo")).toBe("Inventada Nueva");
    expect(m.has("pid-viejo")).toBe(false);
  });
  it("una respuesta con otra forma, o sin nombres, no da ninguno", () => {
    for (const x of [null, "x", {}, { pacientes: 3, censo: [] }, { pacientes: [{ cama: 1, nombre: " " }], censo: [cama(1, "a")] }]) expect(nombresPorPid(x).size).toBe(0);
  });
});
