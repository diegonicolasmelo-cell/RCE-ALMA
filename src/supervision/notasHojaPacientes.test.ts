import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import type { CamaCensoRce } from "@core/index";
import type { CamaResumen } from "../celular/listaDia";
import { BaseLocal } from "../datos/db";
import { actualizarNotas, armarPacientes, cambiarNota, filaDe, leerNotas, notaDe, podar } from "./notasHojaPacientes";
import type { NotasHoja } from "./notasHojaPacientes";

const AHORA = new Date(2026, 11, 30, 10, 0);
const T = "2026-12-30:DIA";
const cama = (id: string, pidRce: string | null, vm = false): CamaResumen => ({
  ep: { id, cama: "UCI-03", pidRce, ingresadoEn: new Date(2026, 11, 28, 9).toISOString(), viaAereaActual: vm ? "TET" : "NATURAL" },
  ultimo: vm ? { ventilacion: { modalidad: "ACVC" } } : null, eventos: [], apks: []
}) as unknown as CamaResumen;
const censo = (pid?: string) => new Map<number, CamaCensoRce>([[3, pid ? { cama: 3, ocupada: true, pid, ingreso: "2026-12-25 08:00" } : { cama: 3, ocupada: false }]]);
const rce = new Map([[3, { cama: 3, nombre: "Paciente Inventado", edad: 50, rut: "11.111.111-1" }]]);
const armar = (c: CamaResumen[], ce: ReadonlyMap<number, CamaCensoRce>) => armarPacientes(c, ce, rce, new Map(), AHORA);

describe("hoja de pacientes: quién está en la cama", () => {
  it("episodio y RCE coinciden: nombre, RUT, día de estada y VMI", () => {
    const [p] = armar([cama("ep-a", "pid-a", true)], censo("pid-a"));
    expect(p).toMatchObject({ claves: ["pid-a", "ep-a"], nombre: "Paciente Inventado", rut: "11.111.111-1", dia: 6, vmiAuto: true });
  });
  it("si la app tiene a otro (o no se sabe), manda el RCE y no se usa nada del episodio", () => {
    for (const suyo of ["pid-viejo", null]) {
      expect(armar([cama("ep-a", suyo, true)], censo("pid-b"))[0]).toMatchObject({ claves: ["pid-b"], dia: 6, vmiAuto: false });
    }
  });
  it("cama ocupada solo en el RCE: también sale", () => expect(armar([], censo("pid-b"))).toHaveLength(1));
  it("cama libre en el RCE con episodio en la app: sale sin los datos de otro", () => {
    expect(armar([cama("ep-a", null)], censo())[0]).toMatchObject({ claves: ["ep-a"], nombre: "", rut: "", dia: 3 });
  });
  it("el diagnóstico es el del RCE; lo escrito a mano solo vale si el RCE no lo manda", () => {
    const conDx = new Map([[3, { ...rce.get(3)!, diagnostico: "Dx del RCE" }]]);
    const con = armarPacientes([], censo("pid-b"), conDx, new Map(), AHORA)[0]!;
    const sin = armar([], censo("pid-b"))[0]!;
    const n = cambiarNota({}, sin, { diagnostico: "Dx a mano" }, T);
    expect(filaDe(sin, notaDe(n, sin), T).diagnostico).toBe("Dx a mano");
    expect(filaDe(con, notaDe(n, con), T).diagnostico).toBe("Dx del RCE");
    expect(JSON.stringify(cambiarNota({}, con, { cvc: true }, T))).not.toContain("Dx del RCE");
  });
  it("cama vacía: no sale", () => expect(armar([], censo())).toEqual([]));
});

describe("hoja de pacientes: lo rellenado", () => {
  const a = armar([cama("ep-a", "pid-a", true)], censo("pid-a"))[0]!;
  const b = armar([], censo("pid-b"))[0]!;
  it("no pasa al siguiente paciente de la cama", () => {
    const n = cambiarNota({}, a, { aislamiento: "Contacto", cvc: true, kpc: "Positivo" }, T);
    expect(filaDe(b, notaDe(n, b), T)).toMatchObject({ aislamiento: "", cvc: false, kpc: "" });
  });
  it("se conserva cuando el episodio se vincula al RCE", () => {
    const antes = armar([cama("ep-a", null)], censo())[0]!;
    const n = cambiarNota({}, antes, { aislamiento: "Gotitas" }, T);
    expect(filaDe(a, notaDe(n, a), T).aislamiento).toBe("Gotitas");
    expect(Object.keys(cambiarNota(n, a, { cup: true }, T))).toEqual(["pid-a"]);
  });
  it("TENS y enfermero/a se borran al cambiar el turno; lo demás queda", () => {
    let n: NotasHoja = cambiarNota({}, a, { tens: "Ana", cup: true }, T);
    n = cambiarNota(n, a, { enf: "Luis" }, T);
    expect(filaDe(a, notaDe(n, a), T)).toMatchObject({ tens: "Ana", enf: "Luis", cup: true });
    expect(filaDe(a, notaDe(n, a), "2026-12-30:NOCHE")).toMatchObject({ tens: "", enf: "", cup: true });
    n = cambiarNota(n, a, { enf: "Eva" }, "2026-12-30:NOCHE");
    expect(filaDe(a, notaDe(n, a), "2026-12-30:NOCHE")).toMatchObject({ tens: "", enf: "Eva" });
  });
  it("VMI: la corrección vale hasta que cambia lo que dice el control", () => {
    const n = cambiarNota({}, a, { vmi: false }, T);
    expect(filaDe(a, notaDe(n, a), T).vmi).toBe(false);
    const extubado = { ...a, vmiAuto: false };
    const m = cambiarNota({}, extubado, { vmi: true }, T);
    expect(filaDe(a, notaDe(m, a), T).vmi).toBe(true);
    expect(filaDe(extubado, notaDe(n, extubado), T).vmi).toBe(false);
  });
  it("lo del egresado se borra solo con el censo completo", () => {
    const n = cambiarNota(cambiarNota({}, a, { cvc: true }, T), b, { cup: true }, T);
    expect(podar(n, [b], censo("pid-b"))).toBe(n);
    const completo = new Map<number, CamaCensoRce>(Array.from({ length: 18 }, (_, i) => [i + 1, { cama: i + 1, ocupada: false }]));
    expect(Object.keys(podar(n, [b], completo))).toEqual(["pid-b"]);
  });
  it("se guarda en el equipo, sin nombre ni RUT, y dos cambios seguidos no se pisan", async () => {
    const db = new BaseLocal("hoja-enf-prueba");
    await Promise.all([actualizarNotas(db, (n) => cambiarNota(n, a, { cvc: true }, T)), actualizarNotas(db, (n) => cambiarNota(n, a, { kpc: "N/A" }, T))]);
    const n = await leerNotas(db);
    expect(filaDe(a, notaDe(n, a), T)).toMatchObject({ cvc: true, kpc: "N/A" });
    expect(JSON.stringify(n)).not.toMatch(/Inventado|11\.111/);
    db.close();
  });
});
