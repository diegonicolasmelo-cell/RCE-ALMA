import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { derivarClave, huellaPersona, purgaDeIdentidadLista } from "@core/index";
import type { Episodio, IdentidadPaciente, ValidacionApk } from "@core/index";
import { firmarApkCumple } from "@core/apk";
import { unEpisodio } from "@core/fixtures";
import { crearApiLocal } from "../datos/api";
import type { ClienteApi } from "../datos/api";
import { BaseLocal, guardarMeta, leerMeta } from "../datos/db";
import { Repositorio } from "../datos/repositorio";
import { Sincronizador } from "../datos/sync";
import { CLAVE_PERMISO_PC, CLAVE_PERMISO_PC_CAIDO } from "../datos/permisoPc";
import { borrarArchivos } from "./archivoLocal";
import type { CarpetaHandle } from "./archivoLocal";
import { META_CLAVE_UNIDAD } from "./claveUnidad";
import { ESPERA_EXTRANJERO_MS, ESPERA_FALLA_MS, ESPERA_SIN_RUN_MS, HojasApk, PREFIJO_HOJA, SIN_NOVEDAD, htmlApk, leerAnotacion, runDelCenso, runValido } from "./hojasApk";
import type { OpcionesBarrido } from "./hojasApk";

/** Las hojas APK del PC de respaldo llevan RUN (13-dic-2026). Todo inventado. */
const RUN = "11111111-1";
const CON_FORMATO = "11.111.111-1";
const OTRO = "22222222-2";
const PID = "pid-inventado-1";

class NoEsta extends Error { override name = "NotFoundError"; }

/** Una carpeta del disco, en memoria. `falla`: nombres que no se dejan escribir; `noBorra`: que no se dejan borrar. */
function carpetaFalsa() {
  const archivos = new Map<string, string>();
  const falla = new Set<string>();
  const noBorra = new Set<string>();
  const historia: string[] = [];
  const archivo = (n: string) => new Blob([archivos.get(n)!]) as unknown as File;
  const h = {
    name: "hojas",
    async *values() { for (const n of [...archivos.keys()]) yield { kind: "file" as const, name: n, getFile: async () => archivo(n) }; },
    async removeEntry(n: string) {
      if (!archivos.has(n)) throw new NoEsta();
      if (noBorra.has(n)) throw new Error("en uso");
      historia.push(`borra ${n}`);
      archivos.delete(n);
    },
    async getFileHandle(n: string, op: { create: boolean }) {
      if (!archivos.has(n)) { if (!op.create) throw new NoEsta(); }
      return {
        getFile: async () => archivo(n),
        async createWritable() {
          let t = "";
          return { write: async (d: string) => { t += d; }, close: async () => { if ([...falla].some((f) => n.includes(f))) throw new Error("disco"); historia.push(`escribe ${n}`); archivos.set(n, t); } };
        }
      };
    },
    queryPermission: async () => "granted" as const,
    requestPermission: async () => "granted" as const
  } as unknown as CarpetaHandle;
  return { h, archivos, falla, noBorra, historia, nombres: () => [...archivos.keys()].sort() };
}

const enCama = (extra: Partial<Episodio> = {}): Episodio => unEpisodio({ id: "ep-aaaa1111", cama: "UCI-02", pidRce: PID, activo: true, apkArchivada: null, ...extra });
const egresado = (extra: Partial<Episodio> = {}): Episodio => enCama({ activo: false, ingresadoEn: "2026-12-01T12:00:00.000Z", egreso: { motivo: "ALTA", en: "2026-12-05T12:00:00.000Z" }, ...extra });
const apk = (id: string, episodioId = "ep-aaaa1111"): ValidacionApk => firmarApkCumple({ id, episodioId, via: "TET", rutAutor: "kine.a@inventado.test", siglas: "KA", ahora: new Date(2026, 11, 3, 10) });

type Censo = { cama: number; ocupada: boolean; pid?: string; edad?: number | null };
function armar(compartida = carpetaFalsa()) {
  const rce = { falla: false, pacientes: [{ cama: 2, nombre: "", edad: 60, rut: CON_FORMATO }] as { cama: number; nombre: string; edad: number | null; rut?: string }[], censo: [{ cama: 2, ocupada: true, pid: PID, edad: 60 }] as Censo[] };
  const pedidos: (readonly number[])[] = [];
  const api = {
    ...crearApiLocal(), local: false,
    async leerHistorias(camas: readonly number[]) {
      pedidos.push(camas);
      if (rce.falla) return { ok: false, error: "SIN_CONEXION" };
      return { ok: true, historias: [], pacientes: rce.pacientes.filter((p) => camas.includes(p.cama)), censo: rce.censo.filter((c) => camas.includes(c.cama)) };
    }
  } as unknown as ClienteApi;
  const db = new BaseLocal(`hojas-${Math.random()}`);
  const repo = new Repositorio(db, new Sincronizador(db, api));
  const reloj = { t: Date.parse("2026-12-13T12:00:00.000Z") };
  const hojas = new HojasApk(db, repo, api, () => reloj.t);
  const c = compartida;
  const op: { -readonly [K in keyof OpcionesBarrido]: OpcionesBarrido[K] } = { identidades: new Map(), puedePedir: true, local: false, visible: () => true };
  const barrer = () => hojas.barrer(c.h, op);
  const poner = async (ep: Episodio, ...apks: ValidacionApk[]) => { await db.episodios.put(ep); await db.apk.bulkPut(apks); };
  const ep = async (id = "ep-aaaa1111") => (await db.episodios.get(id))!;
  /** Las firmas de la hoja terminada que este PC tiene anotada, o null. */
  const anotada = async (id = "ep-aaaa1111") => { const a = await leerAnotacion(db, id); return a?.completa ? a.firma : null; };
  const porSubir = () => db.cola.count();
  const todaLaBase = async () => JSON.stringify(await Promise.all(db.tables.map((t) => t.toArray())));
  return { rce, pedidos, db, repo, reloj, hojas, c, op, barrer, poner, ep, anotada, porSubir, todaLaBase };
}
let t: ReturnType<typeof armar>;
beforeEach(() => { t = armar(); });

const COMPLETA = `APK UCI-02 ${CON_FORMATO}.html`;
const SIN_RUN = "APK UCI-02 FALTA RUN aaaa1111.html";

describe("paciente en cama", () => {
  it("toma el RUN del RCE, guarda la hoja completa y deja la constancia", async () => {
    await t.poner(enCama(), apk("a1"));
    expect(await t.barrer()).toEqual(SIN_NOVEDAD);
    expect(t.c.nombres()).toEqual([COMPLETA]);
    const html = t.c.archivos.get(COMPLETA)!;
    expect(html).toContain(CON_FORMATO);
    expect(html).not.toContain("FALTA RUN");
    expect(await t.anotada()).toBe("a1");
    expect(await t.todaLaBase()).not.toMatch(/11\.?111\.?111/);
  });

  it("pregunta solo por las camas con una hoja por escribir, y no vuelve a preguntar si no cambió nada", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.poner(enCama({ id: "ep-sin-apk", cama: "UCI-05", pidRce: "pid-5" }));
    await t.barrer();
    await t.barrer();
    t.reloj.t += 24 * ESPERA_SIN_RUN_MS;
    await t.barrer();
    expect(t.pedidos).toEqual([[2]]);
    await t.db.apk.put(apk("a2"));
    await t.barrer();
    expect(t.pedidos).toHaveLength(2);
    expect(await t.anotada()).toBe("a1,a2");
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });

  it("sin el RUT en el RCE espera una hora para preguntar de nuevo; sin red, 5 minutos; «Rehacer» no espera", async () => {
    await t.poner(enCama(), apk("a1"));
    t.rce.pacientes = [{ cama: 2, nombre: "X", edad: 60 }];
    for (let i = 0; i < 5; i++) { await t.barrer(); t.reloj.t += 60_000; }
    expect(t.pedidos).toHaveLength(1);
    t.rce.falla = true;
    t.reloj.t += ESPERA_SIN_RUN_MS;
    await t.barrer();
    t.reloj.t += ESPERA_FALLA_MS - 1;
    await t.barrer();
    expect(t.pedidos).toHaveLength(2);
    await t.hojas.rehacer(t.c.h, t.op);
    expect(t.pedidos).toHaveLength(3);
  });

  it("más de 20 camas: en pedidos de a 20, que es lo que atiende el servidor; las de prueba (19 y 20) no cuentan", async () => {
    for (let n = 1; n <= 27; n++) await t.poner(enCama({ id: `ep-${n}`, cama: `UCI-${String(n).padStart(2, "0")}`, pidRce: `pid-${n}` }), apk(`a-${n}`, `ep-${n}`));
    await t.barrer();
    expect(t.pedidos.map((p) => p.length)).toEqual([20, 5]);
  });

  it("sin sesión contra Django no pregunta; en la demostración, nada cambia: ni preguntas ni hojas sin RUN", async () => {
    await t.poner(enCama(), apk("a1"));
    t.op.puedePedir = false;
    expect((await t.barrer()).sinRun).toHaveLength(1);
    expect(t.pedidos).toEqual([]);
    const demo = armar();
    demo.op.local = true;
    await demo.poner(enCama(), apk("a1"));
    expect(await demo.barrer()).toEqual(SIN_NOVEDAD);
    expect(demo.c.nombres()).toEqual([]);
    demo.op.identidades = new Map([["ep-aaaa1111", { episodioId: "ep-aaaa1111", nombre: "X", rut: RUN, ficha: null } as IdentidadPaciente]]);
    await demo.barrer();
    expect(demo.c.nombres()).toEqual([COMPLETA]);
    expect(demo.pedidos).toEqual([]);
  });
});

describe("de quién es el RUN: ante la duda, de nadie", () => {
  const base = { ok: true as const, historias: [] };
  const pac = (extra = {}) => ({ cama: 2, nombre: "", edad: 60, rut: CON_FORMATO, ...extra });
  const cen = (extra = {}) => ({ cama: 2, ocupada: true, pid: PID, edad: 60, ...extra });
  const run = async (ep: Episodio, pacientes: object[], censo: object[], clave?: CryptoKey) => (await runDelCenso(ep, { ...base, pacientes, censo } as never, clave))?.run ?? null;

  it("exige el mismo episodio en la cama, en la misma respuesta", async () => {
    expect(await run(enCama(), [pac()], [cen()])).toBe(RUN);
    expect(await run(enCama({ id: `rce-${PID}`, pidRce: undefined as never }), [pac()], [cen()])).toBe(RUN);
    expect(await run(enCama(), [pac()], [cen({ pid: "pid-del-siguiente" })]), "cama reocupada").toBeNull();
    expect(await run(enCama(), [pac()], []), "sin censo").toBeNull();
    expect(await run(enCama(), [pac()], [{ cama: 2, ocupada: false }])).toBeNull();
    expect(await run(enCama({ pidRce: "" }), [pac()], [cen({ pid: "" })]), "sin vínculo con el RCE").toBeNull();
    expect(await run(enCama(), [pac({ cama: 3 })], [cen({ cama: 3 })]), "está en otra cama").toBeNull();
    expect(await run(enCama(), [pac()], [cen(), cen({ cama: 3 })]), "el mismo episodio en dos camas").toBeNull();
    expect(await run(enCama(), [pac(), pac({ rut: "22.222.222-2" })], [cen()]), "dos pacientes en la cama").toBeNull();
    expect(await run(enCama(), [pac({ edad: 35 })], [cen()]), "cambió entre las dos lecturas del RCE").toBeNull();
    expect(await run(egresado(), [pac()], [cen()]), "egresado").toBeNull();
  });

  it("dígito verificador", async () => {
    expect(await run(enCama(), [pac({ rut: "11.111.111-2" })], [cen()])).toBeNull();
    expect([runValido("12.345.678-5"), runValido("12345678-9"), runValido("00000000-0"), runValido("")]).toEqual(["12345678-5", null, null, null]);
  });

  it("la huella del episodio, si el PC tiene la clave", async () => {
    const clave = await derivarClave("contraseña-inventada");
    const ep = enCama({ huellaPersona: await huellaPersona(clave, OTRO) });
    expect(await run(ep, [pac()], [cen()], clave)).toBeNull();
    expect(await run(ep, [pac({ rut: "22.222.222-2" })], [cen()], clave)).toBe(OTRO);
    expect(await run(ep, [pac()], [cen()])).toBe(RUN);
  });
});

describe("sin RUN: la hoja se guarda, pero no es la definitiva", () => {
  beforeEach(() => { t.rce.pacientes = []; });

  it("lo dice en el nombre y en la hoja, se cuenta, y no autoriza a borrar la identidad", async () => {
    await t.poner(enCama(), apk("a1"));
    const r = await t.barrer();
    expect(r.errores).toEqual([]);
    expect(r.sinRun.map((h) => [h.ep.id, h.firmas.map((f) => f.siglas)])).toEqual([["ep-aaaa1111", ["KA"]]]);
    expect(t.c.nombres()).toEqual([SIN_RUN]);
    expect(t.c.archivos.get(SIN_RUN)).toContain("FALTA RUN · HOJA INCOMPLETA");
    const ep = await t.ep();
    expect(ep.apkArchivada).toBeNull();
    expect(purgaDeIdentidadLista(ep, [apk("a1")])).toBe(false);
    expect(await t.hojas.porHacer(t.op)).toEqual({ faltan: 1, guardoAntes: true });
    t.c.historia.length = 0;
    await t.barrer();
    expect(t.c.historia, "no se reescribe si no cambió nada").toEqual([]);
  });

  it("una identidad con solo la ficha tampoco basta", async () => {
    await t.poner(egresado(), apk("a1"));
    t.op.identidades = new Map([["ep-aaaa1111", { episodioId: "ep-aaaa1111", nombre: "X", rut: null, ficha: "998877" } as IdentidadPaciente]]);
    expect((await t.barrer()).sinRun).toHaveLength(1);
    expect(await t.anotada()).toBeNull();
  });

  it("se completa sola al conocerse el RUN: primero queda escrita la buena y después se borra la incompleta", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.rce.pacientes = [{ cama: 2, nombre: "", edad: 60, rut: CON_FORMATO }];
    t.reloj.t += ESPERA_SIN_RUN_MS;
    t.c.historia.length = 0;
    expect((await t.barrer()).sinRun).toEqual([]);
    expect(t.c.historia).toEqual([`escribe ${COMPLETA}`, `borra ${SIN_RUN}`]);
    expect(await t.anotada()).toBe("a1");
  });

  it("si la completa no se pudo escribir, la incompleta sigue y no se da por guardada", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.rce.pacientes = [{ cama: 2, nombre: "", edad: 60, rut: CON_FORMATO }];
    t.c.falla.add(CON_FORMATO);
    t.reloj.t += ESPERA_SIN_RUN_MS;
    expect(await t.barrer()).toMatchObject({ sinRun: [], errores: ["UCI-02"] });
    expect(t.c.archivos.get(SIN_RUN)).toContain("FALTA RUN");
    expect(await t.anotada()).toBeNull();
  });

  it("si la incompleta no se deja borrar, queda anotada y se reintenta", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.c.noBorra.add(SIN_RUN);
    t.rce.pacientes = [{ cama: 2, nombre: "", edad: 60, rut: CON_FORMATO }];
    t.reloj.t += ESPERA_SIN_RUN_MS;
    await t.barrer();
    expect(t.c.nombres()).toEqual([COMPLETA, SIN_RUN].sort());
    expect((await t.barrer()).errores).toEqual(["UCI-02"]);
    t.c.noBorra.clear();
    await t.barrer();
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });

  it("al cambiar de cama no quedan dos incompletas, y nunca borra un archivo que no es suyo", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.c.archivos.set(SIN_RUN, "<html>algo que puso otra persona</html>");
    await t.db.episodios.update("ep-aaaa1111", { cama: "UCI-07" });
    await t.barrer();
    expect(t.c.nombres()).toEqual([SIN_RUN, SIN_RUN.replace("02", "07")].sort());
    await t.db.episodios.update("ep-aaaa1111", { cama: "UCI-08" });
    await t.barrer();
    expect(t.c.nombres()).toEqual([SIN_RUN, SIN_RUN.replace("02", "08")].sort());
  });

  it("un error en una hoja no corta las demás", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.poner(enCama({ id: "ep-bbbb2222", cama: "UCI-03", pidRce: "pid-3" }), apk("b1", "ep-bbbb2222"));
    t.c.falla.add("UCI-02");
    const r = await t.barrer();
    expect(r.errores).toEqual(["UCI-02"]);
    expect(t.c.nombres()).toEqual(["APK UCI-03 FALTA RUN bbbb2222.html"]);
  });
});

describe("egresados", () => {
  it("los que quedaron sin hoja desde el 28-nov se rehacen al abrir; los ya confirmados por un PC, no", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.poner(egresado({ id: "ep-listo", apkArchivada: "z1" }), apk("z1", "ep-listo"));
    const r = await t.barrer();
    expect(r.sinRun.map((h) => h.ep.id)).toEqual(["ep-aaaa1111"]);
    expect(t.c.nombres()).toEqual([SIN_RUN]);
    expect(t.pedidos, "por un egresado no se pregunta al RCE").toEqual([]);
  });

  it("el RUN a mano queda solo en la hoja: ni en la base, ni en la cola, ni en un pedido", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.barrer();
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", "11111111-1")).toEqual({ ok: true });
    expect(t.c.nombres()).toEqual([COMPLETA]);
    expect(await t.anotada()).toBe("a1");
    expect(await t.porSubir(), "la ficha no se sube").toBe(0);
    expect(await t.todaLaBase()).not.toMatch(/11\.?111\.?111/);
    expect(t.pedidos).toEqual([]);
    expect((await t.barrer()).sinRun).toEqual([]);
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", "22222222-2")).toEqual({ ok: false, error: "YA_NO_ESTA" });
  });

  it("rechaza el dígito malo y el RUN de otra persona, sin tocar la carpeta", async () => {
    const clave = await derivarClave("contraseña-inventada");
    await guardarMeta(t.db, META_CLAVE_UNIDAD, clave);
    await t.poner(egresado({ huellaPersona: await huellaPersona(clave, RUN) }), apk("a1"));
    await t.barrer();
    t.c.historia.length = 0;
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", "11111111-2")).toEqual({ ok: false, error: "RUN_INVALIDO" });
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", OTRO)).toEqual({ ok: false, error: "OTRA_PERSONA" });
    expect(t.c.historia).toEqual([]);
    expect(await t.anotada()).toBeNull();
    expect((await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).ok).toBe(true);
  });

  it("un paciente en cama no se completa a mano", async () => {
    await t.poner(enCama(), apk("a1"));
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).toEqual({ ok: false, error: "YA_NO_ESTA" });
  });

  it("si el RUN confirmado estaba mal, vuelve a «FALTA RUN», también después de recargar la página", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.barrer();
    await t.hojas.completar(t.c.h, "ep-aaaa1111", OTRO);
    const recargada = new HojasApk(t.db, t.repo, t.hojas["api"]);
    expect((await recargada.barrer(t.c.h, t.op)).ultima).toMatchObject({ ep: { id: "ep-aaaa1111" } });
    expect(await recargada.corregir(t.c.h, "ep-aaaa1111")).toEqual({ ok: true, queda: null });
    expect(t.c.nombres()).toEqual([SIN_RUN]);
    expect(await t.barrer()).toMatchObject({ sinRun: [{ ep: { id: "ep-aaaa1111" } }], ultima: null });
    expect((await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).ok).toBe(true);
    expect(t.c.nombres()).toEqual([COMPLETA]);
    expect(await t.todaLaBase()).not.toMatch(/(11|22)\.?(111|222)\.?(111|222)/);
  });

  it("si la equivocada no se deja borrar, lo dice con su nombre y no se completa de nuevo hasta que salga", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.hojas.completar(t.c.h, "ep-aaaa1111", OTRO);
    const mala = "APK UCI-02 22.222.222-2";
    t.c.noBorra.add(`${mala}.html`);
    expect(await t.hojas.corregir(t.c.h, "ep-aaaa1111")).toEqual({ ok: true, queda: mala });
    expect(t.c.nombres()).toEqual([`${mala}.html`, SIN_RUN].sort());
    expect((await t.barrer()).sinRun[0]?.equivocada).toBe(mala);
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).toEqual({ ok: false, error: "FALTA_BORRAR", archivo: mala });
    expect(t.c.nombres()).not.toContain(COMPLETA);
    expect(await t.todaLaBase()).not.toContain("22.222.222");
    t.c.archivos.delete(`${mala}.html`);   // la borró una persona
    expect((await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).ok).toBe(true);
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });

  it("si la «FALTA RUN» no se puede escribir, la otra no se toca y vale como estaba", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.hojas.completar(t.c.h, "ep-aaaa1111", OTRO);
    const mala = "APK UCI-02 22.222.222-2.html";
    t.c.falla.add("FALTA RUN");
    expect(await t.hojas.corregir(t.c.h, "ep-aaaa1111")).toEqual({ ok: false, queda: null });
    expect(await t.anotada()).toBe("a1");
    await t.barrer();
    expect(t.c.nombres()).toEqual([mala]);
  });

  it("si el PC se apagó a medio corregir, el barrido también escribe primero y borra después", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.hojas.completar(t.c.h, "ep-aaaa1111", OTRO);
    await guardarMeta(t.db, `${PREFIJO_HOJA}ep-aaaa1111`, { firma: "", completa: false, archivo: null, porBorrar: [], abierta: true, equivocada: true });
    t.c.falla.add("FALTA RUN");
    expect((await t.barrer()).errores).toEqual(["UCI-02"]);
    expect((await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN))).toEqual({ ok: false, error: "NO_SE_PUDO" });
    expect(t.c.nombres()).toEqual(["APK UCI-02 22.222.222-2.html"]);
    t.c.falla.clear();
    t.c.historia.length = 0;
    await t.barrer();
    expect(t.c.historia).toEqual([`escribe ${SIN_RUN}`, "borra APK UCI-02 22.222.222-2.html"]);
  });

  it("documento extranjero: no, si el episodio trae la huella de un RUT o una identidad con RUN", async () => {
    await t.poner(egresado({ huellaPersona: "abc" }), apk("a1"));
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", null)).toEqual({ ok: false, error: "TIENE_RUN" });
    const otro = armar();
    await otro.poner(egresado(), apk("a1"));
    const conRun = new Map([["ep-aaaa1111", { episodioId: "ep-aaaa1111", nombre: "X", rut: RUN, ficha: null } as IdentidadPaciente]]);
    expect(await otro.hojas.completar(otro.c.h, "ep-aaaa1111", null, conRun)).toEqual({ ok: false, error: "TIENE_RUN" });
  });

  it("documento extranjero en cama: si después el RCE trae su RUN, se completa sola; no se pregunta a cada rato", async () => {
    t.rce.pacientes = [];
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    await t.hojas.completar(t.c.h, "ep-aaaa1111", null);
    expect((await t.barrer()).extranjeras).toHaveLength(1);
    t.reloj.t += ESPERA_SIN_RUN_MS;
    await t.barrer();
    const n = t.pedidos.length;
    t.reloj.t += ESPERA_EXTRANJERO_MS - 1;
    await t.barrer();
    expect(t.pedidos).toHaveLength(n);
    t.rce.pacientes = [{ cama: 2, nombre: "", edad: 60, rut: CON_FORMATO }];
    t.reloj.t += 1;
    expect((await t.barrer()).extranjeras).toEqual([]);
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });

  it("con una firma nueva se pide el RUN otra vez, y uno distinto al de la hoja anterior se rechaza", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN);
    await t.db.apk.put(apk("a2"));
    expect((await t.barrer()).sinRun).toHaveLength(1);
    expect(t.c.nombres()).toEqual([COMPLETA, SIN_RUN].sort());
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", OTRO)).toEqual({ ok: false, error: "OTRO_RUN", archivo: COMPLETA.slice(0, -5) });
    expect((await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).ok).toBe(true);
    expect(t.c.nombres()).toEqual([COMPLETA]);
    expect(await t.barrer()).toMatchObject({ sinRun: [], distintas: [] });
  });

  it("documento extranjero: se cierra sin RUN, la hoja lo dice, no queda aviso y sigue así con otra firma", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.barrer();
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", null)).toEqual({ ok: true });
    const nombre = "APK UCI-02 SIN RUN doc extranjero aaaa1111.html";
    expect(t.c.nombres()).toEqual([nombre]);
    expect(t.c.archivos.get(nombre)).toContain("Sin RUN (documento extranjero)");
    await t.db.apk.put(apk("a2"));
    expect(await t.barrer()).toMatchObject({ sinRun: [], errores: [], ultima: null, extranjeras: [{ ep: { id: "ep-aaaa1111" } }] });
    expect(await t.anotada()).toBe("a1,a2");
    await t.hojas.corregir(t.c.h, "ep-aaaa1111");
    expect(t.c.nombres()).toEqual([SIN_RUN]);
  });

  it("la misma persona en la misma cama, en otra estadía: no pisa la hoja anterior", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN);
    await t.poner(egresado({ id: "ep-cccc3333" }), apk("c1", "ep-cccc3333"));
    await t.hojas.completar(t.c.h, "ep-cccc3333", RUN);
    expect(t.c.nombres()).toEqual([`APK UCI-02 ${CON_FORMATO} (cccc3333).html`, COMPLETA].sort());
  });
});

describe("lo que ya había en el PC", () => {
  /** Como las dejaba la versión de antes: sin marca, y en la base solo las firmas. */
  const antigua = async (nombre: string, run: string, firmas = [apk("a1")]) => {
    const html = htmlApk({ id: "ep-aaaa1111" }, run, firmas).replace(/<meta name="kaptus-episodio"[^>]*>/, "").replace(/^\.falta.*$/m, "");
    t.c.archivos.set(`${nombre}.html`, html);
    await guardarMeta(t.db, `${PREFIJO_HOJA}ep-aaaa1111`, firmas.map((a) => a.id).join(","));
    return html;
  };

  it("una hoja antigua con su RUN vale, y con una firma nueva se actualiza en el mismo archivo", async () => {
    await t.poner(enCama({ apkArchivada: "a1" }), apk("a1"));
    await antigua(COMPLETA.slice(0, -5), CON_FORMATO);
    await t.barrer();
    expect([t.pedidos, t.c.historia]).toEqual([[], []]);
    await t.db.apk.put(apk("a2"));
    await t.barrer();
    expect(t.c.nombres()).toEqual([COMPLETA]);
    expect(await t.anotada()).toBe("a1,a2");
  });

  it("una hoja antigua sin RUN (era opcional) no vale: se revisa, aunque la ficha diga que está guardada, sin tocarla", async () => {
    await t.poner(egresado({ apkArchivada: "a1" }), apk("a1"));
    const html = await antigua("APK UCI-02 ep-aaaa1", "");
    expect((await t.barrer()).sinRun.map((h) => h.ep.id)).toEqual(["ep-aaaa1111"]);
    expect(t.c.archivos.get("APK UCI-02 ep-aaaa1.html")).toBe(html);
    expect((await t.barrer()).sinRun, "sigue pendiente en la pasada siguiente").toHaveLength(1);
    expect((await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).ok).toBe(true);
    expect((await t.barrer()).sinRun).toEqual([]);
  });

  it("una hoja antigua buena sigue valiendo si el paciente cambió de cama después", async () => {
    await t.poner(egresado({ cama: "UCI-09" }), apk("a1"));
    await antigua(COMPLETA.slice(0, -5), CON_FORMATO);
    expect((await t.barrer()).sinRun).toEqual([]);
    expect(t.c.historia).toEqual([]);
  });

  it("pero no toma la de otro paciente con las mismas firmas; con la huella se sabe cuál es", async () => {
    const otraHoja = async (pc: typeof t) => {
      await pc.poner(egresado({ id: "ep-bbbb2222", cama: "UCI-02" }), apk("b1", "ep-bbbb2222"));
      await guardarMeta(pc.db, `${PREFIJO_HOJA}ep-bbbb2222`, "b1");
    };
    await t.poner(egresado({ cama: "UCI-09" }), apk("a1"));
    await antigua(COMPLETA.slice(0, -5), CON_FORMATO);
    await otraHoja(t);
    expect((await t.barrer()).sinRun.map((h) => h.ep.id)).toEqual(["ep-aaaa1111"]);

    t = armar();
    const clave = await derivarClave("contraseña-inventada");
    await guardarMeta(t.db, META_CLAVE_UNIDAD, clave);
    await t.poner(egresado({ cama: "UCI-09", huellaPersona: await huellaPersona(clave, RUN) }), apk("a1"));
    await antigua(COMPLETA.slice(0, -5), CON_FORMATO);
    await otraHoja(t);
    expect((await t.barrer()).sinRun).toEqual([]);
  });

  it("tampoco si el otro paciente con las mismas firmas figura en otra cama: pudo moverse él también", async () => {
    await t.poner(egresado({ cama: "UCI-09" }), apk("a1"));
    await antigua(COMPLETA.slice(0, -5), CON_FORMATO);
    await t.poner(egresado({ id: "ep-bbbb2222", cama: "UCI-05", apkArchivada: "b1" }), apk("b1", "ep-bbbb2222"));
    expect((await t.barrer()).sinRun.map((h) => h.ep.id)).toEqual(["ep-aaaa1111"]);
    expect(t.c.nombres()).toContain(COMPLETA);
  });

  it("el nombre solo no prueba nada: si la hoja antigua muestra otras firmas, es de otra estadía y no se pisa", async () => {
    await t.poner(egresado(), apk("a1"));
    const html = await antigua(COMPLETA.slice(0, -5), CON_FORMATO, [{ ...apk("a1"), siglas: "ZZ" }]);
    expect((await t.barrer()).sinRun).toHaveLength(1);
    await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN);
    expect(t.c.archivos.get(COMPLETA)).toBe(html);
    expect(t.c.nombres()).toEqual([`APK UCI-02 ${CON_FORMATO} (aaaa1111).html`, COMPLETA].sort());
  });

  it("«Rehacer» sin RUN del RCE conserva la hoja buena y no crea una «FALTA RUN»", async () => {
    await t.poner(enCama(), apk("a1"));
    await antigua(COMPLETA.slice(0, -5), CON_FORMATO);
    await t.barrer();
    t.rce.pacientes = [];
    expect((await t.hojas.rehacer(t.c.h, t.op)).sinRehacer).toEqual([]);
    expect(t.c.nombres()).toEqual([COMPLETA]);
    t.c.archivos.clear();
    expect(await t.hojas.rehacer(t.c.h, t.op)).toMatchObject({ sinRun: [], sinRehacer: ["UCI-02"] });
    expect(t.c.nombres()).toEqual([]);
    expect(await t.anotada()).toBe("a1");
  });

  it("«Rehacer» vuelve a escribir la de un paciente en cama que ya no está en la carpeta", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.c.archivos.clear();
    await t.barrer();
    expect(t.c.nombres()).toEqual([]);
    await t.hojas.rehacer(t.c.h, t.op);
    expect(t.c.nombres()).toEqual([COMPLETA]);
    expect(await t.anotada()).toBe("a1");
  });

  it("un PC que nunca guardó hojas lo dice, sin inventar faltantes que otro PC ya confirmó", async () => {
    await t.poner(egresado({ apkArchivada: "a1" }), apk("a1"));
    expect(await t.hojas.porHacer(t.op)).toEqual({ faltan: 0, guardoAntes: false });
  });

  it("vaciar la carpeta no falla si una hoja ya no está", async () => {
    await expect(borrarArchivos(t.c.h, ["no-existe.html"])).resolves.toBeUndefined();
  });

  it("dos barridos a la vez no se pisan", async () => {
    await t.poner(enCama(), apk("a1"));
    await Promise.all([t.barrer(), t.barrer()]);
    expect(t.pedidos).toHaveLength(1);
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });

  it("nada del RUN llega a la consola", async () => {
    const dichos: unknown[] = [];
    const espias = (["log", "warn", "error", "info"] as const).map((m) => vi.spyOn(console, m).mockImplementation((...a) => { dichos.push(...a); }));
    t.c.falla.add(CON_FORMATO);
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    espias.forEach((e) => e.mockRestore());
    expect(dichos).toEqual([]);
    expect(await leerMeta(t.db, `${PREFIJO_HOJA}ep-aaaa1111`)).toBeUndefined();
  });
});

describe("la ficha del paciente no se reguarda para anotar una hoja", () => {
  const identidad = (rut: string | null = RUN) => new Map([["ep-aaaa1111", { episodioId: "ep-aaaa1111", nombre: "X", rut, ficha: null } as IdentidadPaciente]]);

  it("sin identidad guardada que borrar, nada se sube: ni en cama, ni egresado, ni con dos PC", async () => {
    const otro = armar();
    for (const pc of [t, otro]) {
      await pc.poner(enCama(), apk("a1"));
      await pc.poner(egresado({ id: "ep-bbbb2222", cama: "UCI-03" }), apk("b1", "ep-bbbb2222"));
      for (let i = 0; i < 3; i++) await pc.barrer();
      await pc.hojas.completar(pc.c.h, "ep-bbbb2222", OTRO);
      await pc.barrer();
      expect([await pc.porSubir(), (await pc.ep()).apkArchivada, (await pc.ep("ep-bbbb2222")).apkArchivada]).toEqual([0, null, null]);
      expect([await pc.anotada(), await pc.anotada("ep-bbbb2222")]).toEqual(["a1", "b1"]);
    }
  });

  it("un paciente en cama con identidad tampoco: un celular sin señal pudo darle el alta, y esto lo reviviría", async () => {
    t.op.identidades = identidad();
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    expect(await t.porSubir()).toBe(0);
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });

  it("egresado con identidad: parte de lo que trajo el servidor recién, no de la copia que había", async () => {
    t.op.identidades = identidad();
    await t.poner(egresado({ faseClinica: "vieja" }), apk("a1"));
    const traer = vi.spyOn(t.repo.sync, "traer").mockImplementation(async () => {
      await t.db.episodios.update("ep-aaaa1111", { faseClinica: "la de otro celular" });
      return { controles: 0, eventos: 0, apk: 0, episodios: 1, error: null };
    });
    await t.barrer();
    const ep = await t.ep();
    expect([ep.apkArchivada, ep.faseClinica, await t.porSubir()]).toEqual(["a1", "la de otro celular", 1]);
    expect(purgaDeIdentidadLista(ep, [apk("a1")])).toBe(true);
    await t.barrer();
    expect([await t.porSubir(), traer.mock.calls.length]).toEqual([1, 1]);
  });

  it.each([
    ["con la pestaña en segundo plano", async () => { t.op.visible = () => false; }],
    ["si no se pudo leer el servidor", async () => { vi.spyOn(t.repo.sync, "traer").mockResolvedValue({ controles: 0, eventos: 0, apk: 0, episodios: 0, error: "SIN_CONEXION" }); }],
    ["si la lectura trajo que volvió a estar en cama", async () => { vi.spyOn(t.repo.sync, "traer").mockImplementation(async () => { await t.db.episodios.update("ep-aaaa1111", { activo: true }); return { controles: 0, eventos: 0, apk: 0, episodios: 1, error: null }; }); }],
    ["si llegó otra firma", async () => { vi.spyOn(t.repo.sync, "traer").mockImplementation(async () => { await t.db.apk.put(apk("a2")); return { controles: 0, eventos: 0, apk: 1, episodios: 0, error: null }; }); }]
  ])("egresado con identidad: no se sella %s", async (_, preparar) => {
    t.op.identidades = identidad();
    await t.poner(egresado(), apk("a1"));
    await preparar();
    await t.barrer();
    expect([(await t.ep()).apkArchivada, await t.porSubir()]).toEqual([null, 0]);
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });

  it("egresado con identidad: no se sella si su ficha tiene versiones por subir", async () => {
    t.op.identidades = identidad();
    await t.poner(egresado(), apk("a1"));
    await t.repo.guardarEpisodio(await t.ep());
    await t.barrer();
    expect([(await t.ep()).apkArchivada, await t.porSubir()]).toEqual([null, 1]);
  });
});

describe("dos lecturas del RCE que no traen edad", () => {
  const sinEdad = () => { t.rce.pacientes[0]!.edad = null; };

  it("pregunta una vez más, y vale si las dos coinciden", async () => {
    sinEdad();
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    expect(t.pedidos).toEqual([[2], [2]]);
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });

  it("si la segunda trae otro RUN, no es de nadie", async () => {
    sinEdad();
    await t.poner(enCama(), apk("a1"));
    const original = t.pedidos.push.bind(t.pedidos);
    t.pedidos.push = (...x) => { if (t.pedidos.length === 1) t.rce.pacientes[0]!.rut = "22.222.222-2"; return original(...x); };
    expect((await t.barrer()).sinRun).toHaveLength(1);
    expect(t.c.nombres()).toEqual([SIN_RUN]);
  });
});

describe("hojas que sobran", () => {
  it("si la estadía se unió a otra, la «FALTA RUN» se borra cuando sus firmas ya están en la otra hoja", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.barrer();
    await t.poner(egresado({ id: "ep-dddd4444", cama: "UCI-04" }), { ...apk("a1"), episodioId: "ep-dddd4444" });
    await t.db.episodios.delete("ep-aaaa1111");
    expect((await t.barrer()).huerfanas).toEqual([]);
    expect(t.c.nombres()).toEqual(["APK UCI-04 FALTA RUN dddd4444.html"]);
  });

  it("si el paciente se borró en el servidor, no se borra la hoja: se avisa, hasta que alguien la saque", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.barrer();
    await t.db.episodios.clear();
    await t.db.apk.clear();
    expect((await t.barrer()).huerfanas).toEqual([SIN_RUN.slice(0, -5)]);
    t.c.archivos.clear();
    expect((await t.barrer()).huerfanas).toEqual([]);
  });

  it("si otro PC ya confirmó la buena, la incompleta de este se borra", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.barrer();
    await t.db.episodios.update("ep-aaaa1111", { apkArchivada: "a1" });
    expect((await t.barrer()).sinRun).toEqual([]);
    expect(t.c.nombres()).toEqual([]);
  });

  it("con el navegador borrado, las hojas terminadas de la carpeta se reconocen y no se piden de nuevo", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN);
    const nuevo = armar(t.c);
    await nuevo.poner(egresado(), apk("a1"));
    t.c.historia.length = 0;
    expect((await nuevo.barrer()).sinRun).toEqual([]);
    expect(t.c.historia).toEqual([]);
  });

  it("si el RCE corrigió el RUN y quedan dos hojas de la estadía, se avisa hasta que quede una", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.rce.pacientes[0]!.rut = "22.222.222-2";
    await t.db.apk.put(apk("a2"));
    expect((await t.barrer()).distintas.map((d) => d.length)).toEqual([2]);
    expect((await t.barrer()).distintas).toHaveLength(1);
    t.c.archivos.delete(COMPLETA);
    expect((await t.barrer()).distintas).toEqual([]);
  });
});

describe("vaciar la carpeta después de un respaldo", () => {
  const RESPALDO = async () => (await t.hojas.respaldar(t.c.h)).resumen;

  it("borra lo respaldado, y la nota de la hoja terminada queda: no se pide de nuevo", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN);
    expect(await t.hojas.vaciar(t.c.h, await RESPALDO())).toEqual({ borradas: 1, cambiaron: [], enUso: [], ajenas: [], sinRun: 0 });
    expect(t.c.nombres()).toEqual([]);
    expect((await t.barrer()).sinRun).toEqual([]);
  });

  it.each([["en cama", false], ["egresado", true]])("una firma que llega entre «Generar» y «Vaciar» no se pierde (%s)", async (_, fuera) => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    const resumen = await RESPALDO();
    await t.db.apk.put(apk("a2"));
    await t.barrer();
    if (fuera) await t.db.episodios.put(egresado());
    expect(await t.hojas.vaciar(t.c.h, resumen)).toMatchObject({ borradas: 0, cambiaron: [COMPLETA.slice(0, -5)] });
    await t.barrer();
    expect(t.c.nombres()).toEqual([COMPLETA]);
    expect(t.c.archivos.get(COMPLETA)!.match(/>KA</g)).toHaveLength(2);
    expect(await t.anotada()).toBe("a1,a2");
  });

  it("un archivo en uso no corta los demás, se dice cuál y se puede repetir", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.poner(egresado({ id: "ep-bbbb2222", cama: "UCI-03" }), apk("b1", "ep-bbbb2222"));
    await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN);
    await t.hojas.completar(t.c.h, "ep-bbbb2222", OTRO);
    const resumen = await RESPALDO();
    t.c.noBorra.add(COMPLETA);
    expect(await t.hojas.vaciar(t.c.h, resumen)).toMatchObject({ borradas: 1, enUso: [COMPLETA.slice(0, -5)] });
    t.c.noBorra.clear();
    expect(await t.hojas.vaciar(t.c.h, resumen)).toMatchObject({ borradas: 1, enUso: [] });
    expect(t.c.nombres()).toEqual([]);
  });

  it("no toca un .html que no anotó este PC, ni las «FALTA RUN», que siguen pendientes", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.barrer();
    t.c.archivos.set("apuntes.html", "<html>de otra persona</html>");
    t.c.archivos.set("APK UCI-07 22.222.222-2.html", htmlApk({ id: "ep-de-otro-pc" }, "22.222.222-2", [apk("z", "ep-de-otro-pc")]));
    const r = await t.hojas.vaciar(t.c.h, await RESPALDO());
    expect(r).toMatchObject({ borradas: 0, sinRun: 1 });
    expect([...r.ajenas].sort()).toEqual(["APK UCI-07 22.222.222-2", "apuntes"]);
    expect(t.c.nombres()).toHaveLength(3);
  });

  it("una hoja antigua, sin marca, también se vacía si es la que este PC anotó", async () => {
    await t.poner(egresado(), apk("a1"));
    t.c.archivos.set(COMPLETA, htmlApk({ id: "ep-aaaa1111" }, CON_FORMATO, [apk("a1")]).replace(/<meta name="kaptus-episodio"[^>]*>/, ""));
    await guardarMeta(t.db, `${PREFIJO_HOJA}ep-aaaa1111`, "a1");
    expect(await t.hojas.vaciar(t.c.h, await RESPALDO())).toMatchObject({ borradas: 1 });
  });

  it("espera a que termine el barrido en curso", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    const resumen = await RESPALDO();
    await t.db.apk.put(apk("a2"));
    const [, r] = await Promise.all([t.barrer(), t.hojas.vaciar(t.c.h, resumen)]);
    expect(r.cambiaron).toHaveLength(1);
    expect(t.c.nombres()).toEqual([COMPLETA]);
  });
});

describe("el permiso propio del PC de respaldo", () => {
  const URL = "https://kaptus.inventado.test/movil/exec";
  const PERMISO = "a".repeat(64);
  function conPermiso(ruts: Record<string, string>) {
    const visto = { pedidos: [] as (readonly string[])[], lecturas: [] as (string | null)[], leer: { ok: false, error: "SIN_CONEXION" } as unknown, falla: false, pid: PID };
    const api = {
      ...crearApiLocal(), local: false, destino: () => URL,
      async respaldoRun(p: string, ids: readonly string[]) {
        visto.pedidos.push(ids);
        return visto.falla || p !== PERMISO ? { ok: false, error: "SIN_CONEXION" } : { ok: true, runs: new Map(ids.filter((i) => ruts[i]).map((i) => [i, { pid: visto.pid, rut: ruts[i]! }])) };
      },
      async respaldoLeer(_p: string, desde: string | null) { visto.lecturas.push(desde); return visto.leer; }
    } as unknown as ClienteApi;
    const sync = new Sincronizador(t.db, api);
    const hojas = new HojasApk(t.db, new Repositorio(t.db, sync), api, () => t.reloj.t);
    t.op.puedePedir = false;   // nadie ha entrado
    return { visto, sync, barrer: () => hojas.barrer(t.c.h, t.op) };
  }
  const dar = (url = URL) => guardarMeta(t.db, CLAVE_PERMISO_PC, { url, permiso: PERMISO, id: 1, nombre: "PC inventado" });

  it("sin sesión completa la hoja de quien ya egresó, y el RUN no queda en la base", async () => {
    const p = conPermiso({ "ep-aaaa1111": RUN });
    await dar();
    await t.poner(egresado(), apk("a1"));
    expect((await p.barrer()).sinRun).toEqual([]);
    expect(t.c.nombres()).toEqual([`APK UCI-02 ${CON_FORMATO}.html`]);
    expect(await t.todaLaBase()).not.toContain("11111111");
  });

  it("si el servidor lo buscó por otro episodio del RCE, ese RUN no se usa", async () => {
    const p = conPermiso({ "ep-aaaa1111": RUN });
    p.visto.pid = "pid-de-otro";
    await dar();
    await t.poner(egresado(), apk("a1"));
    expect((await p.barrer()).sinRun).toHaveLength(1);
    expect(t.c.nombres().join()).not.toContain("11.111.111");
  });

  it("sin permiso, o con el de otra dirección, no pregunta nada", async () => {
    const p = conPermiso({ "ep-aaaa1111": RUN });
    await t.poner(egresado(), apk("a1"));
    await p.barrer();
    await dar("https://otro.inventado.test/movil/exec");
    expect((await p.barrer()).sinRun).toHaveLength(1);
    expect(p.visto.pedidos).toEqual([]);
  });

  it("no pregunta de nuevo en cada barrido", async () => {
    const p = conPermiso({});
    await dar();
    await t.poner(egresado(), apk("a1"));
    await p.barrer(); await p.barrer();
    expect(p.visto.pedidos).toHaveLength(1);
    t.reloj.t += ESPERA_SIN_RUN_MS;
    await p.barrer();
    expect(p.visto.pedidos).toHaveLength(2);
  });

  it("si la huella de la persona no coincide, la hoja sigue sin RUN", async () => {
    const clave = await derivarClave("contraseña-inventada");
    await guardarMeta(t.db, META_CLAVE_UNIDAD, clave);
    const p = conPermiso({ "ep-aaaa1111": OTRO });
    await dar();
    await t.poner(egresado({ huellaPersona: await huellaPersona(clave, RUN) }), apk("a1"));
    expect((await p.barrer()).sinRun).toHaveLength(1);
    expect(t.c.nombres().join()).not.toContain("22.222.222-2");
  });

  const nube = (ep: Episodio, registradoEn: string) => { const { id, ...resto } = ep; return { ...resto, episodioId: id, id: `${id}#1`, registradoEn }; };
  it("baja las firmas y el egreso sin que nadie entre, y no mueve la lectura de siempre", async () => {
    const p = conPermiso({ "ep-aaaa1111": RUN });
    await dar();
    p.visto.leer = { ok: true, datos: { episodios: [nube(egresado(), "2026-12-05T12:00:00.000Z")], apk: [apk("a1")], servidorEn: "2026-12-13T12:00:00.000Z", epoca: "" } };
    expect(await p.sync.traerParaHojas()).toBeNull();
    expect((await t.ep()).activo).toBe(false);
    expect(await t.db.apk.count()).toBe(1);
    expect(await leerMeta(t.db, "ultimaLectura")).toBeUndefined();
    await p.sync.traerParaHojas();
    expect(p.visto.lecturas).toEqual([null, "2026-12-12T12:00:00.000Z"]);
  });

  it("tras una limpieza total del servidor espera a que alguien entre", async () => {
    const p = conPermiso({});
    await dar();
    p.visto.leer = { ok: true, datos: { episodios: [], apk: [apk("a1")], servidorEn: "", epoca: "2026-12-12T00:00:00.000Z" } };
    expect(await p.sync.traerParaHojas()).toBe("FALTA_ENTRAR");
    expect(await t.db.apk.count()).toBe(0);
  });

  it("si lo quitaron, se olvida y queda el aviso; sin conexión, no", async () => {
    const p = conPermiso({});
    await dar();
    expect(await p.sync.traerParaHojas()).toBe("SIN_CONEXION");
    expect(await leerMeta(t.db, CLAVE_PERMISO_PC)).toBeDefined();
    p.visto.leer = { ok: false, error: "PERMISO_INVALIDO" };
    await p.sync.traerParaHojas();
    expect(await leerMeta(t.db, CLAVE_PERMISO_PC)).toBeUndefined();
    expect(await leerMeta(t.db, CLAVE_PERMISO_PC_CAIDO)).toBe(true);
  });
});
