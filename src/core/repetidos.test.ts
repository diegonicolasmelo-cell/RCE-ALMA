import { describe, expect, it } from "vitest";
import { esControlRepetido, sinControlesRepetidos } from "./repetidos";
import type { Control } from "./tipos";

const base = { episodioId: "ep1", numero: 1, hora: "07:12", rutAutor: "aw@x", esControlApoyo: false, corrige: null, fc: 104, pas: 124, pad: 68, spo2: 98, ventilacion: { modalidad: "VMI_ACVC", fio2: 30 } } as unknown as Control;
const c = (id: string, registradoEn: string, cambios: Partial<Record<string, unknown>> = {}): Control => ({ ...base, id, registradoEn, ...cambios }) as Control;

describe("controles repetidos (toque doble a Guardar)", () => {
  it("cinco copias del mismo control quedan en una", () => {
    const l = [1, 2, 3, 4, 5].map((i) => c(`c${i}`, `2026-12-08T10:12:0${i}.000Z`, { numero: i }));
    expect(sinControlesRepetidos(l).map((x) => x.id)).toEqual(["c1"]);
  });
  it("mismo valor a otra hora, otro autor u otro dato: no es repetido", () => {
    const a = c("a", "2026-12-08T10:12:00.000Z");
    expect(esControlRepetido(a, c("b", "2026-12-08T10:12:05.000Z", { hora: "07:13" }))).toBe(false);
    expect(esControlRepetido(a, c("b", "2026-12-08T10:12:05.000Z", { rutAutor: "otro@x" }))).toBe(false);
    expect(esControlRepetido(a, c("b", "2026-12-08T10:12:05.000Z", { ventilacion: { modalidad: "VMI_ACVC", fio2: 35 } }))).toBe(false);
  });
  it("igual pero guardado más de 10 minutos después: se respeta", () => {
    expect(esControlRepetido(c("a", "2026-12-08T10:12:00.000Z"), c("b", "2026-12-08T10:30:00.000Z"))).toBe(false);
  });
  it("el orden de las llaves no importa", () => {
    const b = { ...c("b", "2026-12-08T10:12:03.000Z"), ventilacion: { fio2: 30, modalidad: "VMI_ACVC" } } as unknown as Control;
    expect(esControlRepetido(c("a", "2026-12-08T10:12:00.000Z"), b)).toBe(true);
  });
});
