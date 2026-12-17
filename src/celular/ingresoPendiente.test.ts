import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { BaseLocal } from "../datos/db";
import { Sincronizador } from "../datos/sync";
import { Repositorio } from "../datos/repositorio";
import { crearApiLocal } from "../datos/api";
import type { ClienteApi, DatosIngresoRce } from "../datos/api";
import { useConexionServidor } from "../datos/conexionServidor";
import { unEpisodio } from "@core/fixtures";
import { faltaIdentificacion } from "@core/index";
import type { CamaCensoRce } from "@core/index";
import { datosIngresoDe, enviarIngresoRce, reintentarIngresosRce } from "./ingresoRce";
import { PREFIJO_INGRESO_PENDIENTE, VENCE_INGRESO_MS, ingresosPendientes } from "./ingresoPendiente";
import { usePacientesRce } from "./pacientesRce";
import { datosDeLaTarjeta, faltaRutEnRce, porCamaDe } from "./pacienteALaVista";

/** 13-dic-2026: el RUT que no alcanzó a llegar al RCE espera en el celular lo justo. Todo inventado. */
const RUT = "21.555.666-2", ANA = "ana.prueba@inventado.test";
const ep = unEpisodio({ id: "ep-9", cama: "UCI-03", ingresadoEn: "2026-12-13T14:05:00.000Z" });
const datos: DatosIngresoRce = { ...datosIngresoDe(ep, 64), rut: RUT, codHospital: "", residente: "R2", nombre: "Pedro Inventado", diagnostico: "Dx inventado", pidVisto: "libre" };
const ok = { ok: true, estado: "ingresado", pid: "pid-nuevo-0077", paciente: { cama: 3, nombre: "", edad: null }, avisos: [] } as const;
type Respuesta = Awaited<ReturnType<ClienteApi["ingresoRce"]>> | "sinSenal";

let n = 0;
async function montar(respuesta: Respuesta, correo: string | null = ANA) {
  const db = new BaseLocal(`ing-${++n}-${Math.random()}`);
  const estado = { respuesta, correo, subidas: [] as unknown[] };
  const enviados: { autor: string; datos: DatosIngresoRce; enDisco: number }[] = [];
  const api: ClienteApi = {
    ...crearApiLocal(), local: false, correoSesion: () => estado.correo,
    async sincronizar(...a) { estado.subidas.push(a); return { ok: true, servidorEn: new Date().toISOString() }; },
    async ingresoRce(autor, d) {
      enviados.push({ autor, datos: d, enDisco: await enDisco(db) });
      if (estado.respuesta === "sinSenal") throw new Error("Failed to fetch");
      return estado.respuesta;
    }
  };
  const sync = new Sincronizador(db, api);
  await db.episodios.put(ep);
  return { db, api, sync, repo: new Repositorio(db, sync), estado, enviados };
}
const enDisco = (db: BaseLocal): Promise<number> => db.meta.where("clave").startsWith(PREFIJO_INGRESO_PENDIENTE).count();
const error = (e: string): Respuesta => ({ ok: false, error: e });

beforeEach(() => {
  usePacientesRce.setState({ porCama: new Map(), enlaces: null, censo: new Map([[3, { cama: 3, ocupada: false }]]) });
  useConexionServidor.setState({ django: true });
});

describe("el ingreso que no alcanza a llegar al RCE", () => {
  it("se guarda antes de enviar (si el teléfono se apaga a medias, no se pierde) y se borra al llegar", async () => {
    const s = await montar(ok);
    expect((await enviarIngresoRce(s, ANA, datos, ep)).ok).toBe(true);
    expect(s.enviados[0]!.enDisco).toBe(1);
    expect(await enDisco(s.db)).toBe(0);
    expect((await s.db.episodios.get("ep-9"))?.pidRce).toBe("pid-nuevo-0077");
  });

  it("sin señal guarda lo mínimo: ni el nombre ni el diagnóstico; y nada de eso sube con la cola", async () => {
    const s = await montar("sinSenal", null);
    expect(await enviarIngresoRce(s, ANA, datos, ep)).toMatchObject({ ok: false, espera: true, sinSenal: true });
    const [p] = await ingresosPendientes(s.db, Date.now());
    expect(Object.keys(p!).sort()).toEqual(["autor", "codHospital", "edad", "episodioId", "guardadoEn", "pidVisto", "residente", "rut"]);
    expect(JSON.stringify(p)).not.toMatch(/Pedro|Dx/);
    await s.repo.guardarEpisodio({ ...ep, tallaCm: 171 });
    await s.sync.empujar();
    expect(s.estado.subidas.length).toBeGreaterThan(0);
    const fuera = JSON.stringify([s.estado.subidas, await s.db.episodios.toArray(), await s.db.cola.toArray(), await s.db.eventos.toArray()]);
    expect(fuera).not.toMatch(/21\.?555\.?666|Pedro/);
  });

  it("al volver la señal va una vez, con la hora del ingreso, a nombre de quien lo hizo", async () => {
    const s = await montar("sinSenal");
    await enviarIngresoRce(s, ANA, datos, ep);
    expect(await reintentarIngresosRce(s, Date.now())).toEqual([]);
    expect(await enDisco(s.db)).toBe(1);
    s.estado.respuesta = ok;
    expect(await reintentarIngresosRce(s, Date.now())).toHaveLength(1);
    expect(s.enviados.at(-1)).toMatchObject({ autor: ANA, datos: { rut: RUT, residente: "R2", edad: 64, ts: datosIngresoDe(ep).ts, pidVisto: "libre" } });
    expect(await reintentarIngresosRce(s, Date.now())).toEqual([]);
    expect(s.enviados).toHaveLength(3);
    expect(await enDisco(s.db)).toBe(0);
  });

  it.each(["OTRO_PACIENTE_EN_CAMA", "RCE_YA_HOSPITALIZADO", "RCE_FALTA_IDENTIFICACION", "RUT_INVALIDO"])("una respuesta definitiva (%s) lo borra y avisa, sin unir", async (e) => {
    const s = await montar("sinSenal");
    await enviarIngresoRce(s, ANA, datos, ep);
    s.estado.respuesta = error(e);
    expect(await reintentarIngresosRce(s, Date.now())).toHaveLength(1);
    expect(await enDisco(s.db)).toBe(0);
    expect((await s.db.episodios.get("ep-9"))?.pidRce).toBeUndefined();
  });

  it.each(["OCUPADO_REINTENTAR", "RCE_ENLACE_APAGADO", "RCE_SIN_RESPUESTA", "SESION_INVALIDA", "RCE_NO_SE_INGRESO"])("una pasajera (%s) lo conserva", async (e) => {
    const s = await montar(error(e));
    expect(await enviarIngresoRce(s, ANA, datos, ep)).toMatchObject({ ok: false, espera: true });
    expect(await enDisco(s.db)).toBe(1);
  });

  it("reintentar no renueva el plazo: las 12 h corren desde el primer intento (Diego, RCE-ALMA 11)", async () => {
    const s = await montar("sinSenal");
    await enviarIngresoRce(s, ANA, datos, ep);
    const desde = (await ingresosPendientes(s.db, Date.now()))[0]!.guardadoEn;
    s.estado.respuesta = error("OCUPADO_REINTENTAR");
    await new Promise((r) => setTimeout(r, 5));
    await reintentarIngresosRce(s, Date.now());
    expect(s.enviados).toHaveLength(2);
    expect((await ingresosPendientes(s.db, Date.now()))[0]?.guardadoEn).toBe(desde);
  });

  it("con la sesión de otra persona no sale a nombre de nadie: espera", async () => {
    const s = await montar("sinSenal");
    await enviarIngresoRce(s, ANA, datos, ep);
    s.estado.respuesta = ok; s.estado.correo = "bruno@inventado.test";
    await reintentarIngresosRce(s, Date.now());
    expect(s.enviados).toHaveLength(1);
    expect(await enDisco(s.db)).toBe(1);
  });

  it("se borra a las 12 h o si el paciente ya no está activo, también sin señal", async () => {
    const s = await montar("sinSenal");
    await enviarIngresoRce(s, ANA, datos, ep);
    expect(await ingresosPendientes(s.db, Date.now() + VENCE_INGRESO_MS - 60_000)).toHaveLength(1);
    expect(await ingresosPendientes(s.db, Date.now() + VENCE_INGRESO_MS + 1)).toHaveLength(0);
    expect(await enDisco(s.db)).toBe(0);
    await enviarIngresoRce(s, ANA, datos, ep);
    await s.db.episodios.put({ ...ep, activo: false });
    expect(await ingresosPendientes(s.db, Date.now())).toHaveLength(0);
    expect(await enDisco(s.db)).toBe(0);
  });
});

describe("contra el Apps Script, que todavía une por la hora", () => {
  const OTRO = "pid-del-otro-01";
  type Lectura = Awaited<ReturnType<ClienteApi["leerHistorias"]>>;
  const lectura = (ocupada: boolean, rut?: string): Lectura => ({ ok: true, historias: [], censo: [ocupada ? { cama: 3, ocupada, pid: OTRO } : { cama: 3, ocupada }], pacientes: rut ? [{ cama: 3, nombre: "", edad: null, rut }] : [] });
  async function conLectura(l: Lectura | "sinSenal") {
    const s = await montar(ok, null);
    const vista = { l };
    s.api.leerHistorias = async () => { if (vista.l === "sinSenal") throw new Error("Failed to fetch"); return vista.l; };
    return { s, vista };
  }
  beforeEach(() => useConexionServidor.setState({ django: false }));

  it("el censo guardado dice «libre», pero la cama ya la ocupa otro sin RUT: no se manda", async () => {
    const { s, vista } = await conLectura(lectura(true));
    expect(await enviarIngresoRce(s, ANA, datos, ep)).toMatchObject({ ok: false, espera: true });
    await reintentarIngresosRce(s, Date.now());
    expect(s.enviados).toHaveLength(0);
    // Con el «Sí», sale con su vínculo.
    await s.db.episodios.put({ ...ep, pidRce: OTRO });
    vista.l = "sinSenal";
    await reintentarIngresosRce(s, Date.now());
    expect(s.enviados).toMatchObject([{ datos: { pid: OTRO, rut: RUT } }]);
  });
  it("hace falta el RUT en los dos lados: un NN con código no sale aunque el RCE tenga el RUT del otro", async () => {
    const { s } = await conLectura(lectura(true, "20.111.222-2"));
    await enviarIngresoRce(s, ANA, { ...datos, rut: "", codHospital: "CP-4821" }, ep);
    expect(s.enviados).toHaveLength(0);
    await enviarIngresoRce(s, ANA, datos, ep);
    expect(s.enviados).toHaveLength(1);
  });
  it("con la cama libre sale; sin poder leerla, espera", async () => {
    const { s, vista } = await conLectura("sinSenal");
    expect(await enviarIngresoRce(s, ANA, datos, ep)).toMatchObject({ espera: true, sinSenal: true });
    expect(s.enviados).toHaveLength(0);
    vista.l = lectura(false);
    await reintentarIngresosRce(s, Date.now());
    expect(s.enviados).toHaveLength(1);
  });
});

describe("lo que queda en memoria tras un ingreso", () => {
  it("el RUT y el nombre del paciente anterior de la cama no pasan al nuevo", async () => {
    usePacientesRce.setState({ porCama: new Map([[3, { cama: 3, nombre: "Anterior Inventado", edad: 70, rut: "20.111.222-2" }]]), censo: porCamaDe([{ cama: 3, ocupada: true, pid: "pid-anterior-01", faltaRut: false }]) });
    const s = await montar(ok);
    await enviarIngresoRce(s, ANA, { ...datos, rut: "", codHospital: "CP-4821" }, ep);
    const { porCama, censo } = usePacientesRce.getState();
    const nuevo = { ...ep, pidRce: ok.pid };
    expect(datosDeLaTarjeta(nuevo, censo, porCama)).toEqual({ cama: 3, nombre: "", edad: null });
    expect(faltaRutEnRce(nuevo, censo, undefined, false)).toBe(true);
  });
  it("un error que se repite queda a la vista en la tarjeta", async () => {
    const s = await montar(error("RCE_NO_SE_INGRESO"));
    await enviarIngresoRce(s, ANA, datos, ep);
    expect((await ingresosPendientes(s.db, Date.now()))[0]?.ultimoError).toMatch(/NO_SE_INGRESO/);
  });
});

describe("identificación obligatoria y «Falta RUT»", () => {
  it("RUT válido o, en NN, un código con números", () => {
    expect(faltaIdentificacion(RUT, "")).toBeNull();
    expect(faltaIdentificacion("", "CP-4821")).toBeNull();
    expect(faltaIdentificacion("", "")).toMatch(/Falta el RUT/);
    expect(faltaIdentificacion("", "NN")).toMatch(/números/);
    for (const malo of ["21.555.666-3", "00.000.000-0", "NN"]) expect(faltaIdentificacion(malo, "CP-4821"), malo).toMatch(/Revisa el RUT/);
  });
  const propio = unEpisodio({ id: "e", cama: "UCI-03", pidRce: "pid-uno-0001" });
  const c = (extra: Partial<CamaCensoRce>) => porCamaDe([{ cama: 3, ocupada: true, pid: "pid-uno-0001", ...extra }]);
  it("lo dice el censo de Django; con el Apps Script, solo si manda los RUT; de la cama de otro, nada", () => {
    expect(faltaRutEnRce(propio, c({ faltaRut: true }), undefined, false)).toBe(true);
    expect(faltaRutEnRce(propio, c({ faltaRut: false }), undefined, true)).toBe(false);
    expect(faltaRutEnRce(propio, c({}), undefined, true)).toBe(true);
    expect(faltaRutEnRce(propio, c({}), undefined, false)).toBe(false);
    expect(faltaRutEnRce(propio, c({ pid: "pid-dos-0002", faltaRut: true }), undefined, true)).toBe(false);
    expect(faltaRutEnRce(propio, porCamaDe([{ cama: 3, ocupada: false }]), undefined, false)).toBe(true);
    expect(faltaRutEnRce(propio, new Map(), undefined, true)).toBe(false);
  });
  it("el nombre y el RUT de la cama no se muestran en la tarjeta de otro paciente ni en una sin vínculo", () => {
    const porCama = new Map([[3, "datos del RCE"]]);
    expect(datosDeLaTarjeta(propio, c({}), porCama)).toBe("datos del RCE");
    expect(datosDeLaTarjeta(propio, c({ pid: "pid-dos-0002" }), porCama)).toBeUndefined();
    expect(datosDeLaTarjeta(ep, c({}), porCama)).toBeUndefined();
  });
});
