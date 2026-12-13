import { describe, expect, it } from "vitest";
import { camasDuplicadas, juntarPorCama, mismoPaciente } from "./camas";

const ep = (id: string, cama: string, ingresadoEn?: string, pidRce?: string) => ({ id, cama, ...(ingresadoEn ? { ingresadoEn } : {}), ...(pidRce ? { pidRce } : {}) });
const ctl = (hora: string) => ({ registradoEn: `2026-12-06T${hora}:00.000Z`, hora });
const fila = (e: ReturnType<typeof ep>, horas: readonly string[] = []) => ({ ep: e, controles: horas.map(ctl), eventos: [] as { registradoEn: string }[] });

describe("un paciente por cama, con todos sus registros", () => {
  it("sin repetidos deja todo igual y en el mismo orden", () => {
    const r = juntarPorCama([fila(ep("a", "UCI-01")), fila(ep("b", "UCI-02")), fila(ep("c", "UCI-03"))]);
    expect(r.map((x) => x.ep.id)).toEqual(["a", "b", "c"]);
    expect(r.map((x) => x.juntados)).toEqual([["a"], ["b"], ["c"]]);
  });

  it("el 14 repetido (10:46 y 19:48 en uno, 16:38 en el otro) se ve una vez con los tres controles", () => {
    const r = juntarPorCama([
      fila(ep("orig-14", "UCI-14", "2026-12-05T08:00:00Z", "77"), ["10:46", "19:48"]),
      fila(ep("rce-77", "UCI-14", "2026-12-05T09:30:00Z"), ["16:38"]),
      fila(ep("b", "UCI-15"))
    ]);
    expect(r.map((x) => x.ep.cama)).toEqual(["UCI-14", "UCI-15"]);
    const c14 = r[0]!;
    expect(c14.controles.map((c) => c.hora)).toEqual(["10:46", "16:38", "19:48"]);
    expect(c14.ep.id).toBe("orig-14");
    expect([...c14.juntados].sort()).toEqual(["orig-14", "rce-77"]);
  });

  it("«Siguiente» desde la cama repetida pasa a otra cama", () => {
    const r = juntarPorCama([fila(ep("rce-5", "UCI-05")), fila(ep("a-dup", "UCI-05", undefined, "5")), fila(ep("b", "UCI-06"))]);
    expect(r[r.findIndex((x) => x.ep.cama === "UCI-05") + 1]?.ep.cama).toBe("UCI-06");
  });

  it("recibe lo nuevo el de más registros; a igualdad, el original y no el rce-<pid>", () => {
    expect(juntarPorCama([fila(ep("rce-9", "UCI-02", "2026-12-06T10:00:00Z"), ["11:00", "12:00"]), fila(ep("x", "UCI-02", "2026-12-06T09:00:00Z", "9"), ["10:00"])])[0]!.ep.id).toBe("rce-9");
    expect(juntarPorCama([fila(ep("rce-9", "UCI-02"), ["11:00"]), fila(ep("x", "UCI-02", undefined, "9"), ["10:00"])])[0]!.ep.id).toBe("x");
  });

  it("otro paciente en la misma cama (uno viejo sin egresar) NO se mezcla: queda el ingreso más reciente", () => {
    const r = juntarPorCama([fila(ep("viejo", "UCI-03", "2026-11-20T08:00:00Z", "1"), ["09:00"]), fila(ep("nuevo", "UCI-03", "2026-12-06T08:00:00Z", "2"), ["10:00"])]);
    expect(r).toHaveLength(1);
    expect(r[0]!.ep.id).toBe("nuevo");
    expect(r[0]!.controles.map((c) => c.hora)).toEqual(["10:00"]);
    expect(r[0]!.juntados).toEqual(["nuevo"]);
  });

  it("con vínculos del RCE distintos son pacientes distintos, aunque el ingreso calce", () => {
    expect(mismoPaciente(ep("a", "UCI-04", "2026-12-06T08:00:00Z", "1"), ep("b", "UCI-04", "2026-12-06T09:00:00Z", "2"))).toBe(false);
    expect(mismoPaciente(ep("a", "UCI-04", "2026-12-01T08:00:00Z", "1"), ep("rce-1", "UCI-04", "2026-12-06T09:00:00Z"))).toBe(true);
    expect(mismoPaciente(ep("a", "UCI-04"), ep("b", "UCI-05"))).toBe(false);
  });

  it("camasDuplicadas dice qué cama quedó repetida", () => {
    expect(camasDuplicadas([ep("a", "UCI-01"), ep("b", "UCI-02"), ep("c", "UCI-02")])).toEqual(["UCI-02"]);
  });
});
