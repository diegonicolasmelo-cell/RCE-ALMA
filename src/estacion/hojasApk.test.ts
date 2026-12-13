import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { derivarClave, firmaApk, huellaPersona, purgaDeIdentidadLista } from "@core/index";
import type { Episodio, IdentidadPaciente, ValidacionApk } from "@core/index";
import { firmarApkCumple } from "@core/apk";
import { unEpisodio } from "@core/fixtures";
import { crearApiLocal } from "../datos/api";
import type { ClienteApi } from "../datos/api";
import { BaseLocal, guardarMeta, leerMeta } from "../datos/db";
import { Repositorio } from "../datos/repositorio";
import { Sincronizador } from "../datos/sync";
import { borrarArchivos } from "./archivoLocal";
import type { CarpetaHandle } from "./archivoLocal";
import { META_CLAVE_UNIDAD } from "./claveUnidad";
import { ESPERA_FALLA_MS, ESPERA_SIN_RUN_MS, HojasApk, PREFIJO_HOJA, runDelCenso, runValido } from "./hojasApk";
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
function armar() {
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
  const c = carpetaFalsa();
  const op: { -readonly [K in keyof OpcionesBarrido]: OpcionesBarrido[K] } = { identidades: new Map(), puedePedir: true, local: false };
  const barrer = () => hojas.barrer(c.h, op);
  const poner = async (ep: Episodio, ...apks: ValidacionApk[]) => { await db.episodios.put(ep); await db.apk.bulkPut(apks); };
  const ep = async (id = "ep-aaaa1111") => (await db.episodios.get(id))!;
  const todaLaBase = async () => JSON.stringify(await Promise.all(db.tables.map((t) => t.toArray())));
  return { rce, pedidos, db, repo, reloj, hojas, c, op, barrer, poner, ep, todaLaBase };
}
let t: ReturnType<typeof armar>;
beforeEach(() => { t = armar(); });

const COMPLETA = `APK UCI-02 ${CON_FORMATO}.html`;
const SIN_RUN = "APK UCI-02 FALTA RUN aaaa1111.html";

describe("paciente en cama", () => {
  it("toma el RUN del RCE, guarda la hoja completa y deja la constancia", async () => {
    await t.poner(enCama(), apk("a1"));
    expect(await t.barrer()).toEqual({ sinRun: [], errores: [] });
    expect(t.c.nombres()).toEqual([COMPLETA]);
    const html = t.c.archivos.get(COMPLETA)!;
    expect(html).toContain(CON_FORMATO);
    expect(html).not.toContain("FALTA RUN");
    expect((await t.ep()).apkArchivada).toBe("a1");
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
    expect((await t.ep()).apkArchivada).toBe("a1,a2");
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
    expect(await demo.barrer()).toEqual({ sinRun: [], errores: [] });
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
  const run = (ep: Episodio, pacientes: object[], censo: object[], clave?: CryptoKey) => runDelCenso(ep, { ...base, pacientes, censo } as never, clave);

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
    expect((await t.ep()).apkArchivada).toBeNull();
  });

  it("se completa sola al conocerse el RUN: primero queda escrita la buena y después se borra la incompleta", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.rce.pacientes = [{ cama: 2, nombre: "", edad: 60, rut: CON_FORMATO }];
    t.reloj.t += ESPERA_SIN_RUN_MS;
    t.c.historia.length = 0;
    expect((await t.barrer()).sinRun).toEqual([]);
    expect(t.c.historia).toEqual([`escribe ${COMPLETA}`, `borra ${SIN_RUN}`]);
    expect((await t.ep()).apkArchivada).toBe("a1");
  });

  it("si la completa no se pudo escribir, la incompleta sigue y no se da por guardada", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.rce.pacientes = [{ cama: 2, nombre: "", edad: 60, rut: CON_FORMATO }];
    t.c.falla.add(CON_FORMATO);
    t.reloj.t += ESPERA_SIN_RUN_MS;
    expect(await t.barrer()).toEqual({ sinRun: [], errores: ["UCI-02"] });
    expect(t.c.archivos.get(SIN_RUN)).toContain("FALTA RUN");
    expect((await t.ep()).apkArchivada).toBeNull();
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
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", "11111111-1")).toEqual({ ok: true, archivo: `APK UCI-02 ${CON_FORMATO}` });
    expect(t.c.nombres()).toEqual([COMPLETA]);
    const ep = await t.ep();
    expect(ep.apkArchivada).toBe(firmaApk([apk("a1")], ep.id));
    expect(purgaDeIdentidadLista(ep, [apk("a1")])).toBe(true);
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
    expect((await t.ep()).apkArchivada).toBeNull();
    expect((await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).ok).toBe(true);
  });

  it("un paciente en cama no se completa a mano", async () => {
    await t.poner(enCama(), apk("a1"));
    expect(await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).toEqual({ ok: false, error: "YA_NO_ESTA" });
  });

  it("si el RUN confirmado estaba mal, vuelve a «FALTA RUN» y se retira la constancia", async () => {
    await t.poner(egresado(), apk("a1"));
    await t.barrer();
    const r = await t.hojas.completar(t.c.h, "ep-aaaa1111", OTRO);
    expect(r.ok && (await t.hojas.corregir(t.c.h, "ep-aaaa1111", r.archivo))).toBe(true);
    expect(t.c.nombres()).toEqual([SIN_RUN]);
    expect((await t.ep()).apkArchivada).toBeNull();
    expect((await t.barrer()).sinRun).toHaveLength(1);
    expect((await t.hojas.completar(t.c.h, "ep-aaaa1111", RUN)).ok).toBe(true);
    expect(t.c.nombres()).toEqual([COMPLETA]);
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
  it("una hoja anotada como antes (solo la firma) vale, y con una firma nueva se actualiza en el mismo archivo", async () => {
    await t.poner(enCama({ apkArchivada: "a1" }), apk("a1"));
    await guardarMeta(t.db, `${PREFIJO_HOJA}ep-aaaa1111`, "a1");
    t.c.archivos.set(COMPLETA, "<html>hoja de noviembre</html>");
    await t.barrer();
    expect([t.pedidos, t.c.historia]).toEqual([[], []]);
    await t.db.apk.put(apk("a2"));
    await t.barrer();
    expect(t.c.nombres()).toEqual([COMPLETA]);
    expect(t.c.archivos.get(COMPLETA)).toContain(CON_FORMATO);
  });

  it("«Rehacer» vuelve a escribir la de un paciente en cama que ya no está en la carpeta", async () => {
    await t.poner(enCama(), apk("a1"));
    await t.barrer();
    t.c.archivos.clear();
    await t.barrer();
    expect(t.c.nombres()).toEqual([]);
    await t.hojas.rehacer(t.c.h, t.op);
    expect(t.c.nombres()).toEqual([COMPLETA]);
    expect((await t.ep()).apkArchivada).toBe("a1");
  });

  it("un PC que nunca guardó hojas lo dice, sin inventar faltantes que otro PC ya confirmó", async () => {
    await t.poner(enCama({ apkArchivada: "a1" }), apk("a1"));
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
