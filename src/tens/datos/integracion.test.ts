/**
 * Integracion: el cliente real (crearApiTens + SincronizadorTens) contra la Logica.gs real,
 * cargada con src/tens/servicio/cargar.ts. El «fetch» entrega el cuerpo a tensProcesar sin red.
 */
import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { almacenMemoria, cargarLogica, utilNode } from "../servicio/cargar";
import { crearApiTens } from "./api";
import { BaseTens, anotar } from "./db";
import type { BorradorTens } from "./db";
import { SincronizadorTens, estadoSync, leerRechazados } from "./sync";

let n = 0;

function montar() {
  const L = cargarLogica();
  let reloj = new Date(2026, 11, 8, 10, 0).getTime();
  const ahora = (): Date => new Date((reloj += 1000));
  const almacen = almacenMemoria({ LLAVE_HASH: utilNode.sha256("ensayo"), PIMIENTA: "pimienta-de-ensayo" });
  const dia = (d: number, h: number): string => new Date(2026, 11, d, h).toISOString();
  almacen.reemplazar("DOTACION", [
    { correo: "tens1@ensayo.cl", nombre: "TENS Uno", turno: "T1", rol: "TENS", estado: "ACTIVA" },
    { correo: "tens2@ensayo.cl", nombre: "TENS Dos", turno: "T2", rol: "TENS", estado: "ACTIVA" }
  ]);
  almacen.reemplazar("CENSO_ENSAYO", [
    { pid: "pid-01", cama: 1, ingreso: dia(5, 10), sexo: "F", edad: 67, nombre: "NO DEBE LLEGAR", rut: "1-9" },
    { pid: "pid-02", cama: 2, ingreso: dia(6, 15), sexo: "M", edad: 54 }
  ]);
  L.tensRefrescarCenso(almacen, ahora(), almacen.leer("CENSO_ENSAYO"));
  for (const correo of ["tens1@ensayo.cl", "tens2@ensayo.cl"]) {
    const codigo = L.tensCodigoActivacion(almacen, correo, utilNode, ahora());
    const r = L.tensProcesar({ llave: "ensayo", accion: "activar", correo, codigo, pin: "1234" }, almacen, ahora(), utilNode);
    if (!r.ok) throw new Error(r.error);
  }
  const fetchLogica = (async (_url: string | URL | Request, init?: RequestInit) =>
    new Response(JSON.stringify(L.tensProcesar(JSON.parse(String(init?.body)), almacen, ahora(), utilNode)))) as typeof fetch;
  const api = crearApiTens("https://servicio.test/exec", "ensayo", fetchLogica, { equipo: () => "tel-prueba" });
  return { L, almacen, api };
}

const borrador = (p: Partial<BorradorTens> = {}): BorradorTens => ({
  pid: "pid-01",
  cama: 1,
  tipo: "PERDIDA",
  horaControl: new Date(2026, 11, 8, 9, 0).toISOString(),
  tempC: null,
  clase: "DIURESIS",
  ml: 350,
  noMedida: null, detalle: null,
  obs: null,
  corrige: null,
  anulado: false,
  motivo: null,
  ...p
});

describe("cliente contra Logica.gs", () => {
  it("dos telefonos: lo que anota uno aparece en el otro, sin duplicar, y sin nombre ni RUT", async () => {
    const { api, almacen } = montar();
    const e1 = await api.entrar("tens1@ensayo.cl", "1234");
    const e2 = await api.entrar("tens2@ensayo.cl", "1234");
    if (!e1.ok || !e2.ok) throw new Error("no entro");
    expect(almacen.leer("SESIONES").some((s) => s["equipo"] === "tel-prueba")).toBe(true);

    const db1 = new BaseTens(`kaptus-tens-prueba-int-${++n}`);
    const db2 = new BaseTens(`kaptus-tens-prueba-int-${++n}`);
    const s1 = new SincronizadorTens(db1, api, () => undefined, { leerToken: () => e1.sesion, programar: () => () => undefined });
    const s2 = new SincronizadorTens(db2, api, () => undefined, { leerToken: () => e2.sesion, programar: () => () => undefined });

    const r = await anotar(db1, borrador(), "tens1@ensayo.cl");
    const malo = await anotar(db1, borrador({ pid: "pid-99" }), "tens1@ensayo.cl");
    await s1.ahora();
    await s1.ahora();
    await s2.ahora();

    expect(s1.ultimoError()).toBeNull();
    expect(almacen.leer("REGISTROS")).toHaveLength(1);
    expect((await estadoSync(db1)).pendientes).toBe(0);
    expect(await leerRechazados(db1)).toEqual([{ id: malo.id, motivo: "PACIENTE" }]);
    const enOtro = await db2.registros.get(r.id);
    expect(enOtro?.ml).toBe(350);
    expect(enOtro?.autor).toBe("tens1@ensayo.cl");
    expect(enOtro?.recibidoEn).not.toBeNull();

    const pacientes = await db2.pacientes.toArray();
    expect(pacientes.map((p) => p.pid).sort()).toEqual(["pid-01", "pid-02"]);
    const todo = JSON.stringify([pacientes, await db2.registros.toArray(), await db2.meta.toArray()]);
    expect(todo).not.toContain("NO DEBE LLEGAR");
    expect(todo).not.toMatch(/"(nombre|rut|edad)"/);
  });

  it("escritura apagada: la cola queda y el error es SOLO_LECTURA", async () => {
    const { api, almacen } = montar();
    const e1 = await api.entrar("tens1@ensayo.cl", "1234");
    if (!e1.ok) throw new Error("no entro");
    const filasConfig = almacen.leer("CONFIG");
    almacen.reemplazar("CONFIG", [...filasConfig.filter((f) => f["clave"] !== "escritura"), { clave: "escritura", valor: false }]);
    const db = new BaseTens(`kaptus-tens-prueba-int-${++n}`);
    const s = new SincronizadorTens(db, api, () => undefined, { leerToken: () => e1.sesion, programar: () => () => undefined });
    await anotar(db, borrador(), "tens1@ensayo.cl");
    await s.ahora();
    expect(s.ultimoError()?.codigo).toBe("SOLO_LECTURA");
    expect((await estadoSync(db)).pendientes).toBe(1);
    expect(await db.pacientes.count()).toBe(2);
  });
});
