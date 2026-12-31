import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { BaseTens, anotar, guardarPertenencia } from "./db";
import type { BorradorTens } from "./db";
import { SincronizadorTens, estadoSync } from "./sync";
import { servidorFalso } from "./prueba-falsa";
import { nombresPorPid, useNombresTens } from "./nombres";
import type { ApiTens } from "./api";
import type { PertenenciaTens, RegistroTens } from "../core";

/** Teléfono compartido: cada persona sube solo lo suyo, con su sesión. */
const A = "tens.a@inventado.test";
const B = "tens.b@inventado.test";
const HORA = new Date(2026, 11, 8, 9, 0).toISOString();
const borrador = (p: Partial<BorradorTens> = {}): BorradorTens => ({
  pid: "pid-01", cama: 1, tipo: "PERDIDA", horaControl: HORA, tempC: null, clase: "DIURESIS", ml: 150, noMedida: null, detalle: null, obs: null,
  corrige: null, anulado: false, motivo: null, ...p
});

function armar() {
  const db = new BaseTens(`kaptus-tens-persona-${Math.random()}`);
  const srv = servidorFalso();
  const quien = { correo: A as string | null, token: "token-bueno" as string | null };
  const enviados: RegistroTens[] = [];
  const pert: PertenenciaTens[] = [];
  const api: ApiTens = { ...srv.api, sincronizar: (s, r, d, p) => { enviados.push(...r); pert.push(...(p ?? [])); return srv.api.sincronizar(s, r, d, p); } };
  const sync = new SincronizadorTens(db, api, () => undefined, { leerToken: () => quien.token, correoActual: () => quien.correo, programar: () => () => undefined });
  return { db, srv, quien, sync, enviados, pert };
}

describe("la cola por persona", () => {
  it("con la sesión vencida no se pierde nada: sube al volver a entrar, con la hora en que se anotó", async () => {
    const t = armar();
    const r = await anotar(t.db, borrador(), A);
    t.srv.estado.falla = "SESION";
    await t.sync.ahora();
    expect((await t.db.cola.toArray()).map((e) => [e.id, e.estado])).toEqual([[r.id, "pendiente"]]);
    t.quien.token = null;
    await t.sync.ahora();
    expect(await t.db.cola.count()).toBe(1);
    t.srv.estado.falla = null;
    t.quien.token = "token-bueno";
    await t.sync.ahora();
    expect(await t.db.cola.count()).toBe(0);
    expect(t.srv.guardados.get(r.id)?.horaControl).toBe(HORA);
  });
  it("lo de otra persona no viaja, se cuenta aparte y sube cuando entra ella", async () => {
    const t = armar();
    const deA = await anotar(t.db, borrador(), A);
    const deB = await anotar(t.db, borrador({ ml: 200 }), B);
    t.quien.correo = B;
    await t.sync.ahora();
    expect(t.enviados.map((r) => r.id)).toEqual([deB.id]);
    expect(await estadoSync(t.db, B)).toMatchObject({ pendientes: 1, deOtros: 1 });
    expect(await estadoSync(t.db, A)).toMatchObject({ pendientes: 1, deOtros: 0 });
    t.quien.correo = A;
    await t.sync.ahora();
    expect(t.enviados.map((r) => r.id)).toEqual([deB.id, deA.id]);
  });
  it("una entrada sin dueño no la sube nadie en la app nueva; la entrada vieja sigue subiendo todo", async () => {
    const t = armar();
    const r = await anotar(t.db, borrador(), "");
    await t.sync.ahora();
    expect(t.enviados).toEqual([]);
    await new SincronizadorTens(t.db, t.srv.api, () => undefined, { leerToken: () => "token-bueno", programar: () => () => undefined }).ahora();
    expect(t.srv.guardados.has(r.id)).toBe(true);
  });
  it("la corrección de algo que otra persona no ha subido la espera: sola, el servidor la rechazaría", async () => {
    const t = armar();
    const deA = await anotar(t.db, borrador(), A);
    const c1 = await anotar(t.db, borrador({ ml: 160, corrige: deA.id }), B);
    const c2 = await anotar(t.db, borrador({ ml: 170, corrige: c1.id }), B);
    t.quien.correo = B;
    await t.sync.ahora();
    expect(t.enviados).toEqual([]);
    t.quien.correo = A;
    await t.sync.ahora();
    t.quien.correo = B;
    await t.sync.ahora();
    expect(t.enviados.map((r) => r.id)).toEqual([deA.id, c1.id, c2.id]);
  });
  it("las pertenencias siguen la misma regla y el correo no viaja", async () => {
    const t = armar();
    const fila = (previo: string | null) => ({ pid: "pid-01", cama: 1, tipo: "VERSION" as const, texto: "Lentes", entrega: [], recibe: null, anticipada: false, previo });
    const deA = await guardarPertenencia(t.db, fila(null), "Tens A", A, new Date(HORA));
    const deB = await guardarPertenencia(t.db, fila(deA.id), "Tens B", B, new Date(HORA));
    t.quien.correo = B;
    await t.sync.ahora();
    expect(t.pert).toEqual([]);
    expect(await estadoSync(t.db, B)).toMatchObject({ pertenenciasDeOtros: 1, pertenenciasMias: 1 });
    expect(await estadoSync(t.db)).toMatchObject({ pertenenciasDeOtros: 0, pertenenciasMias: 0 });
    t.quien.correo = A;
    await t.sync.ahora();
    expect(t.pert.map((p) => p.id)).toEqual([deA.id]);
    expect(t.pert[0]).not.toHaveProperty("correo");
    expect((await t.db.pertenencias.get(deB.id))?.estadoLocal).toBe("pendiente");
  });
  it("una puerta cerrada un rato se vuelve a probar sola; en la entrada vieja se detiene como siempre", async () => {
    for (const [porPersona, vueltas] of [[true, 1], [false, 0]] as const) {
      const db = new BaseTens(`kaptus-tens-llave-${Math.random()}`);
      const srv = servidorFalso();
      srv.estado.falla = "LLAVE";
      let programadas = 0;
      const s = new SincronizadorTens(db, srv.api, () => undefined, {
        leerToken: () => "token-bueno", programar: () => { programadas += 1; return () => undefined; }, ...(porPersona ? { correoActual: () => A } : {})
      });
      s.iniciar();
      await s.ahora();
      expect(programadas).toBe(vueltas);
      s.detener();
    }
  });
  it("ningún nombre de paciente queda en la base del teléfono", async () => {
    const t = armar();
    useNombresTens.getState().poner(nombresPorPid({ pacientes: [{ cama: 1, nombre: "Inventado Uno" }], censo: [{ cama: 1, ocupada: true, pid: "pid-01" }] }));
    await anotar(t.db, borrador(), A);
    await t.sync.ahora();
    const todo = await Promise.all(t.db.tables.map((x) => x.toArray()));
    expect(useNombresTens.getState().porPid.get("pid-01")).toBe("Inventado Uno");
    expect(JSON.stringify(todo)).not.toContain("Inventado Uno");
    useNombresTens.getState().vaciar();
    expect(useNombresTens.getState().porPid.size).toBe(0);
  });
});
