import { camaRce, columnasApk, documentoApkHtml, esCamaPrueba, firmaApk, formatearRut, huellaPersona, normalizarRut, validarRut } from "@core/index";
import type { Episodio, IdentidadPaciente, ValidacionApk } from "@core/index";
import type { ClienteApi } from "../datos/api";
import { guardarMeta, leerMeta } from "../datos/db";
import type { BaseLocal } from "../datos/db";
import type { Repositorio } from "../datos/repositorio";
import { pidRceDe } from "../datos/sync";
import { borrarHojaPropia, duenoDeHoja, escribirHtml, indiceDeHojas, marcaDeHoja } from "./archivoLocal";
import type { CarpetaHandle, HojaEnCarpeta } from "./archivoLocal";
import { leerClaveUnidad } from "./claveUnidad";
import logoAcreditacion from "./logo-acreditacion.jpg?inline";
import logoGobierno from "./logo-gobierno.jpg?inline";

/**
 * Las hojas APK de la carpeta del PC de respaldo (13-dic-2026).
 *
 * Una hoja sin RUN no es un resultado final (exigencia del hospital y de calidad). Desde el 28-nov-2026 la estación ya
 * no recibe la identidad, y las hojas de esos pacientes no se escribían. Ahora la hoja se guarda siempre: con RUN si se
 * conoce con certeza; si no, rotulada «FALTA RUN», sin darla por terminada, hasta que el RUN se conozca.
 *
 * El RUN solo pasa por la memoria y termina en la hoja: nunca en la base de este PC, en el servidor, ni en un error.
 */

/** Valor de la casilla "Servicio" de la hoja. */
export const SERVICIO_APK = "UCI Adulto";

export const PREFIJO_HOJA = "apkLocal:";

/**
 * Lo que este PC anota de cada hoja. Es la única constancia: no se sube. Los nombres de archivo son solo de hojas sin RUN;
 * los de las completas lo llevan, así que esas se buscan en la carpeta por su marca.
 */
export interface AnotacionHoja {
  /** Las firmas que tiene la hoja guardada ("": ninguna todavía). */
  readonly firma: string;
  readonly completa: boolean;
  /** La hoja incompleta vigente. */
  readonly archivo: string | null;
  /** Hojas sin RUN que ya no valen y aún no se pudieron borrar. */
  readonly porBorrar: readonly string[];
  /** Las firmas de una hoja anterior a la marca de episodio: con ellas se reconoce ese archivo. */
  readonly sinMarca?: string | undefined;
  /** Anotada por la versión de antes, que también daba por buenas hojas sin RUN: falta comprobarla. */
  readonly porVerificar?: boolean | undefined;
  /** Aquí falta, aunque la ficha diga que un PC la guardó. */
  readonly abierta?: boolean | undefined;
  /** Se cerró sin RUN: documento extranjero. */
  readonly extranjero?: boolean | undefined;
  /** Cuándo la terminó una persona (ms). */
  readonly aMano?: number | undefined;
  /** Una hoja con el RUN equivocado sigue en la carpeta: no se completa otra vez hasta que salga. */
  readonly equivocada?: boolean | undefined;
  /** Quedaron hojas de esta estadía con RUN distintos. */
  readonly distintas?: boolean | undefined;
}

const NADA: AnotacionHoja = { firma: "", completa: false, archivo: null, porBorrar: [] };

/** Hasta el 13-dic-2026 se anotaba solo la firma. */
export async function leerAnotacion(db: BaseLocal, episodioId: string): Promise<AnotacionHoja | null> {
  const v = await leerMeta<string | AnotacionHoja>(db, PREFIJO_HOJA + episodioId);
  if (v === undefined) return null;
  return typeof v === "string" ? { ...NADA, firma: v, completa: true, sinMarca: v, porVerificar: true } : v;
}

// ---------------------------------------------------------------------------
// De quién es un RUN
// ---------------------------------------------------------------------------

/** "12345678-5", o null si no es un RUT de verdad (dígito verificador, o puros ceros). */
export function runValido(entrada: string): string | null {
  if (!validarRut(entrada)) return null;
  const n = normalizarRut(entrada)!.replace(/^0+/, "");
  return n.startsWith("-") || n === "" ? null : n;
}

export type RunRevisado = { readonly ok: true; readonly run: string; readonly comparado: boolean } | { readonly ok: false; readonly error: "RUN_INVALIDO" | "OTRA_PERSONA" };

/** Dígito verificador y, si el episodio trae la huella de la persona y este PC tiene la clave, que sea la misma. */
export async function revisarRun(ep: Pick<Episodio, "huellaPersona">, escrito: string, clave: CryptoKey | undefined): Promise<RunRevisado> {
  const run = runValido(escrito);
  if (!run) return { ok: false, error: "RUN_INVALIDO" };
  const comparado = Boolean(ep.huellaPersona && clave);
  if (comparado && (await huellaPersona(clave!, run)) !== ep.huellaPersona) return { ok: false, error: "OTRA_PERSONA" };
  return { ok: true, run, comparado };
}

type Historias = Extract<Awaited<ReturnType<ClienteApi["leerHistorias"]>>, { ok: true }>;

/**
 * El RUN de un paciente en cama, de UNA respuesta del RCE: solo si en ella la cama tiene el mismo episodio (`pid`).
 * Nunca por la cama sola. Ante cualquier duda (filas repetidas, edades distintas, otra huella), null.
 * `seguro` false: el RCE lee la identidad y el censo por separado y nada más confirma que no cambió de paciente entremedio.
 */
export async function runDelCenso(ep: Episodio, r: Historias, clave: CryptoKey | undefined): Promise<{ readonly run: string; readonly seguro: boolean } | null> {
  const pid = pidRceDe(ep);
  const cama = camaRce(ep.cama);
  if (!ep.activo || !pid || cama === null) return null;
  const censo = (r.censo ?? []).filter((c) => c.cama === cama || c.pid === pid);
  const pacientes = (r.pacientes ?? []).filter((p) => p.cama === cama);
  const c = censo[0];
  const p = pacientes[0];
  if (censo.length !== 1 || pacientes.length !== 1 || !c?.ocupada || c.cama !== cama || c.pid !== pid || !p?.rut) return null;
  const conEdad = p.edad != null && c.edad != null;
  if (conEdad && p.edad !== c.edad) return null;
  const v = await revisarRun(ep, p.rut, clave);
  return v.ok ? { run: v.run, seguro: conEdad || v.comparado } : null;
}

// ---------------------------------------------------------------------------
// La hoja
// ---------------------------------------------------------------------------

const ROTULO_SIN_RUN = "FALTA RUN";
const ROTULO_EXTRANJERO = "SIN RUN doc extranjero";
export const TEXTO_EXTRANJERO = "Sin RUN (documento extranjero)";
const idCorto = (id: string): string => id.replace(/\W/g, "").slice(-8);

const documento = (ep: Pick<Episodio, "id">, run: string | null, apks: readonly ValidacionApk[], logos: { logoIzquierdo?: string; logoDerecho?: string }): string =>
  documentoApkHtml({ apks: columnasApk(apks, ep.id), runPaciente: run ?? ROTULO_SIN_RUN, ...(run === null ? { faltaRun: true } : {}), servicio: SERVICIO_APK, ...logos });

/** `run` null: hoja incompleta. */
export function htmlApk(ep: Pick<Episodio, "id">, run: string | null, apks: readonly ValidacionApk[]): string {
  return documento(ep, run, apks, { logoIzquierdo: logoGobierno, logoDerecho: logoAcreditacion }).replace("<head>", () => `<head>${marcaDeHoja(ep.id)}`);
}

/** Lo firmado que muestra una hoja: fechas, marcas y siglas. */
const tablas = (html: string): string => (html.match(/<table>[\s\S]*?<\/table>/g) ?? []).join("");
const tieneLoFirmado = async (h: HojaEnCarpeta, ep: Episodio, firmas: readonly ValidacionApk[]): Promise<boolean> => tablas(await h.leer()) === tablas(documento(ep, null, firmas, {}));

export const nombreHoja = (ep: Pick<Episodio, "cama">, run: string): string => `APK ${ep.cama} ${run}`;
export const nombreHojaSinRun = (ep: Pick<Episodio, "cama" | "id">): string => `APK ${ep.cama} ${ROTULO_SIN_RUN} ${idCorto(ep.id)}`;
const nombreHojaExtranjero = (ep: Pick<Episodio, "cama" | "id">): string => `APK ${ep.cama} ${ROTULO_EXTRANJERO} ${idCorto(ep.id)}`;
export const esHojaSinRun = (archivo: string): boolean => archivo.includes(` ${ROTULO_SIN_RUN} `);
const esHojaExtranjero = (archivo: string): boolean => archivo.includes(` ${ROTULO_EXTRANJERO} `);
/** El RUN del nombre de una hoja completa, o null. */
const runDelNombre = (archivo: string): string | null => {
  const r = /^APK .+? (\d{1,2}\.\d{3}\.\d{3}-[\dK])(?: \(\w+\))?$/.exec(archivo)?.[1];
  return r && runValido(r) ? r : null;
};

/** El RUN con formato de la identidad que la estación ya tenía. En la demostración vale también la ficha, como siempre. */
function runDeIdentidad(i: IdentidadPaciente | null, local: boolean): string | null {
  const run = i?.rut ? runValido(i.rut) : null;
  if (run) return formatearRut(run);
  return local && i ? (i.rut ? formatearRut(i.rut) : (i.ficha ?? "")) : null;
}

// ---------------------------------------------------------------------------
// El barrido
// ---------------------------------------------------------------------------

export interface HojaSinRun {
  readonly ep: Episodio;
  readonly firmas: readonly ValidacionApk[];
  /** La hoja con el RUN equivocado que no se pudo borrar. Lleva el RUN: solo para mostrarla. */
  readonly equivocada?: string;
}

export interface HojasPorHacer {
  /** Pacientes con firmas cuya hoja completa con esas firmas no está anotada en este PC. */
  readonly faltan: number;
  /** Este PC ya guardó hojas alguna vez. */
  readonly guardoAntes: boolean;
}

export interface ResultadoBarrido {
  readonly sinRun: readonly HojaSinRun[];
  /** Camas cuya hoja no se pudo guardar. */
  readonly errores: readonly string[];
  /** Hojas de una misma estadía con RUN distintos (nombres de archivo, solo para mostrarlos). */
  readonly distintas: readonly (readonly string[])[];
  /** Hojas «FALTA RUN» cuyo episodio ya no está en este PC y cuyas firmas no están en otra hoja. */
  readonly huerfanas: readonly string[];
  /** Camas con una hoja completa que no está en la carpeta y que el RCE no dejó rehacer. */
  readonly sinRehacer: readonly string[];
  /** La última que terminó una persona, por si se equivocó. */
  readonly ultima: (HojaSinRun & { readonly extranjero: boolean }) | null;
}

export const SIN_NOVEDAD: ResultadoBarrido = { sinRun: [], errores: [], distintas: [], huerfanas: [], sinRehacer: [], ultima: null };

export interface OpcionesBarrido {
  readonly identidades: ReadonlyMap<string, IdentidadPaciente>;
  /** ¿Se le puede preguntar al RCE ahora? (contra Django, solo con una sesión abierta). */
  readonly puedePedir: boolean;
  readonly local: boolean;
  /** ¿La pestaña está a la vista? En segundo plano la copia de la ficha puede estar atrasada. */
  readonly visible: () => boolean;
}

export type ResultadoCompletar =
  | { readonly ok: true }
  | { readonly ok: false; readonly error: "RUN_INVALIDO" | "OTRA_PERSONA" | "YA_NO_ESTA" | "NO_SE_PUDO" }
  /** `archivo` lleva el RUN: solo para mostrarlo. */
  | { readonly ok: false; readonly error: "FALTA_BORRAR" | "OTRO_RUN"; readonly archivo: string };

/** Cuánto se espera para volver a preguntar por la misma hoja: cada pregunta queda en el registro de accesos. */
export const ESPERA_SIN_RUN_MS = 60 * 60_000;
export const ESPERA_FALLA_MS = 5 * 60_000;
/** El servidor atiende hasta 20 camas por pedido. */
const CAMAS_POR_PEDIDO = 20;

interface Candidata {
  readonly ep: Episodio;
  readonly firmas: readonly ValidacionApk[];
  readonly firma: string;
  readonly anot: AnotacionHoja | null;
  readonly identidad: IdentidadPaciente | null;
  /** Egresado cuya hoja completa guardó otro PC (o este, antes de vaciar la carpeta): aquí no hay nada que hacer. */
  readonly deOtroPc: boolean;
}

const alDia = (c: Candidata): boolean => c.anot?.completa === true && c.anot.firma === c.firma;

export class HojasApk {
  private readonly intentos = new Map<string, { readonly que: string; readonly hasta: number }>();
  private cola: Promise<unknown> = Promise.resolve();

  constructor(
    private readonly db: BaseLocal,
    private readonly repo: Repositorio,
    private readonly api: ClienteApi,
    private readonly ahora: () => number = Date.now
  ) {}

  /** De a una, también entre pestañas: dos barridos a la vez escribirían y borrarían el mismo archivo. */
  private enSerie<T>(fn: () => Promise<T>): Promise<T> {
    const locks = typeof navigator === "undefined" ? undefined : navigator.locks;
    const correr = (): Promise<T> => (locks ? (locks.request("kaptus-hojas-apk", fn) as Promise<T>) : fn());
    const r = this.cola.then(correr, correr);
    this.cola = r.catch(() => undefined);
    return r;
  }

  /** Volver a preguntar ya por los RUN que faltan (alguien lo pidió, o volvió a entrar). */
  olvidarEsperas(): void {
    this.intentos.clear();
  }

  private anotar(id: string, a: AnotacionHoja): Promise<void> {
    return guardarMeta(this.db, PREFIJO_HOJA + id, a);
  }

  /** Se lee todo de la base y no de la pantalla: entre medio pudo llegar una firma o completarse una hoja. */
  private async candidatas(op: Pick<OpcionesBarrido, "identidades" | "local">): Promise<Candidata[]> {
    const porEp = new Map<string, ValidacionApk[]>();
    for (const a of await this.db.apk.toArray()) porEp.set(a.episodioId, [...(porEp.get(a.episodioId) ?? []), a]);
    const salida: Candidata[] = [];
    for (const ep of await this.db.episodios.toArray()) {
      const firmas = porEp.get(ep.id);
      const identidad = op.identidades.get(ep.id) ?? null;
      if (!firmas || (!identidad && (op.local || esCamaPrueba(ep.cama)))) continue;
      const firma = firmaApk(firmas, ep.id);
      const anot = await leerAnotacion(this.db, ep.id);
      const deOtroPc = !ep.activo && !identidad && ep.apkArchivada === firma && !anot?.completa && !anot?.abierta;
      salida.push({ ep, firmas: columnasApk(firmas, ep.id), firma, anot, identidad, deOtroPc });
    }
    return salida;
  }

  /** Para los avisos, sin tocar la carpeta. */
  async porHacer(op: Pick<OpcionesBarrido, "identidades" | "local">): Promise<HojasPorHacer> {
    return {
      faltan: (await this.candidatas(op)).filter((c) => !c.deOtroPc && !alDia(c)).length,
      guardoAntes: (await this.db.meta.where("clave").startsWith(PREFIJO_HOJA).count()) > 0
    };
  }

  /**
   * `apkArchivada` solo sirve para autorizar que se borre la identidad guardada de un egresado (`purgaDeIdentidadLista`), y
   * subirla reguarda la ficha entera con la hora de ahora. Por eso va solo si hay una identidad que borrar, con la pestaña
   * a la vista, recién leído el servidor, desde la ficha que quedó en la base y sin versiones de esa ficha por subir.
   */
  private async sellar(listas: readonly Candidata[], op: OpcionesBarrido): Promise<void> {
    const tocan = listas.filter((c) => c.identidad && !c.ep.activo && c.ep.apkArchivada !== c.firma);
    if (op.local || tocan.length === 0 || !op.visible()) return;
    if ((await this.repo.sync.traer()).error !== null) return;
    const { db } = this;
    for (const c of tocan) {
      if (!op.visible()) return;
      await db.transaction("rw", [db.episodios, db.controles, db.eventos, db.apk, db.cola, db.meta], async () => {
        const ep = await db.episodios.get(c.ep.id);
        if (!ep || ep.activo || ep.apkArchivada === c.firma) return;
        if ((await db.cola.filter((e) => e.tipo === "episodio" && e.payload["episodioId"] === ep.id).count()) > 0) return;
        if (firmaApk(await db.apk.where("episodioId").equals(ep.id).toArray(), ep.id) !== c.firma) return;
        await this.repo.guardarEpisodio({ ...ep, apkArchivada: c.firma });
      });
    }
  }

  private async limpiar(carpeta: CarpetaHandle, id: string, a: AnotacionHoja): Promise<void> {
    if (a.porBorrar.length === 0) return;
    for (const n of a.porBorrar) await borrarHojaPropia(carpeta, n, id);
    await this.anotar(id, { ...a, porBorrar: [] });
  }

  /** Las hojas terminadas de un episodio que hay en la carpeta, por su marca. */
  private async terminadas(carpeta: CarpetaHandle, id: string): Promise<string[]> {
    return (await indiceDeHojas(carpeta)).filter((h) => h.dueno === id && !esHojaSinRun(h.nombre)).map((h) => h.nombre);
  }

  /**
   * La hoja terminada: con RUN, o cerrada como documento extranjero (`run` null). Las que dicen «FALTA RUN» se borran solo
   * cuando esta ya quedó bien escrita.
   */
  private async escribirCompleta(carpeta: CarpetaHandle, c: Candidata, run: string | null, aMano: boolean): Promise<void> {
    const { ep, firma } = c;
    const anot = c.anot ?? NADA;
    let nombre = run === null ? nombreHojaExtranjero(ep) : nombreHoja(ep, run);
    const dueno = await duenoDeHoja(carpeta, nombre);
    if (dueno !== null && dueno !== ep.id) {
      // La misma persona en la misma cama, en otra estadía: esa hoja no se pisa. Una anterior a la marca es de esta
      // estadía solo si muestra justo las firmas que este PC anotó.
      const vieja = dueno === "" && anot.sinMarca ? (await indiceDeHojas(carpeta)).find((h) => h.nombre === nombre) : undefined;
      const ids = new Set(anot.sinMarca?.split(","));
      if (!vieja || !(await tieneLoFirmado(vieja, ep, c.firmas.filter((a) => ids.has(a.id))))) nombre += ` (${idCorto(ep.id)})`;
    }
    await escribirHtml(carpeta, nombre, htmlApk(ep, run ?? TEXTO_EXTRANJERO, c.firmas));
    const porBorrar = [...new Set([...anot.porBorrar, ...(anot.archivo ? [anot.archivo] : []), nombreHojaSinRun(ep), ...(run === null ? [] : [nombreHojaExtranjero(ep)])])];
    const lista: AnotacionHoja = {
      firma, completa: true, archivo: null, porBorrar, sinMarca: anot.sinMarca,
      ...(run === null ? { extranjero: true } : {}), aMano: aMano ? this.ahora() : run === null ? anot.aMano : undefined,
      // Aparte se comprueba; por si no alcanza, queda anotado que hay que mirar.
      distintas: true
    };
    await this.anotar(ep.id, lista);
    // Si no se deja borrar, queda anotado y el próximo barrido lo reintenta y lo avisa.
    await this.limpiar(carpeta, ep.id, lista).catch(() => undefined);
  }

  /** La hoja sin RUN, para no perder las firmas. No cuenta como guardada. */
  private async escribirIncompleta(carpeta: CarpetaHandle, c: Candidata): Promise<void> {
    const { ep, firma } = c;
    const anot = c.anot ?? NADA;
    const nombre = nombreHojaSinRun(ep);
    if (!anot.completa && anot.firma === firma && anot.archivo === nombre) return this.limpiar(carpeta, ep.id, anot);
    const viejas = [...anot.porBorrar, ...(anot.archivo ? [anot.archivo] : [])].filter((n) => n !== nombre);
    const base: AnotacionHoja = { firma: "", completa: false, archivo: nombre, porBorrar: viejas, sinMarca: anot.sinMarca, abierta: anot.abierta, equivocada: anot.equivocada };
    // Se anota antes de crearla: si el PC se apaga a medias, el archivo no queda huérfano.
    await this.anotar(ep.id, base);
    await escribirHtml(carpeta, nombre, htmlApk(ep, null, c.firmas));
    await this.anotar(ep.id, { ...base, firma });
    await this.limpiar(carpeta, ep.id, { ...base, firma });
  }

  /** Los RUN de los pacientes en cama, preguntando solo por las camas con una hoja por escribir o completar. */
  private async pedirRun(lista: readonly Candidata[]): Promise<ReadonlyMap<string, string>> {
    const runs = new Map<string, string>();
    const t = this.ahora();
    const que = (c: Candidata): string => `${c.firma}|${c.ep.cama}|${pidRceDe(c.ep)}`;
    const camaDe = (c: Candidata): number => camaRce(c.ep.cama)!;
    const tocan = lista.filter((c) => {
      if (!c.ep.activo || !pidRceDe(c.ep) || camaRce(c.ep.cama) === null) return false;
      const i = this.intentos.get(c.ep.id);
      return !i || i.que !== que(c) || t >= i.hasta;
    });
    const camas = [...new Set(tocan.map(camaDe))];
    const clave = camas.length ? await leerClaveUnidad(this.db) : undefined;
    /** null: no hubo respuesta. */
    const preguntar = async (cs: readonly Candidata[]): Promise<Map<string, { run: string; seguro: boolean }> | null> => {
      const r = await this.api.leerHistorias([...new Set(cs.map(camaDe))]).catch(() => null);
      if (!r?.ok) return null;
      const m = new Map<string, { run: string; seguro: boolean }>();
      for (const c of cs) {
        // La cama o el vínculo pudieron cambiar mientras respondía: vale la ficha de ahora.
        const ep = await this.db.episodios.get(c.ep.id);
        const v = ep ? await runDelCenso(ep, r, clave) : null;
        if (v) m.set(c.ep.id, v);
      }
      return m;
    };
    for (let i = 0; i < camas.length; i += CAMAS_POR_PEDIDO) {
      const lote = camas.slice(i, i + CAMAS_POR_PEDIDO);
      const cs = tocan.filter((c) => lote.includes(camaDe(c)));
      const una = await preguntar(cs);
      // Sin edad ni huella que lo confirmen, se pregunta una vez más: si cambió de paciente entremedio, no coinciden.
      const dudosas = cs.filter((c) => una?.get(c.ep.id)?.seguro === false);
      const otra = dudosas.length ? await preguntar(dudosas) : null;
      for (const c of cs) {
        const v = una?.get(c.ep.id);
        if (v && (v.seguro || otra?.get(c.ep.id)?.run === v.run)) {
          runs.set(c.ep.id, formatearRut(v.run));
          this.intentos.delete(c.ep.id);
        } else this.intentos.set(c.ep.id, { que: que(c), hasta: t + (una && !v ? ESPERA_SIN_RUN_MS : ESPERA_FALLA_MS) });
      }
    }
    return runs;
  }

  /**
   * Lo anotado por la versión de antes vale solo si en la carpeta está esa hoja, con un RUN de verdad en el nombre y justo
   * esas firmas. Si no, se revisa de nuevo; el archivo que haya no se toca.
   */
  private async verificarAntiguas(carpeta: CarpetaHandle, lista: readonly Candidata[]): Promise<void> {
    const tocan = lista.filter((c) => c.anot?.porVerificar);
    if (tocan.length === 0) return;
    const indice = await indiceDeHojas(carpeta);
    for (const c of tocan) {
      const { porVerificar: _, ...anot } = c.anot!;
      const buena = await this.hojaAntigua(indice, c);
      await this.anotar(c.ep.id, buena ? anot : { ...anot, firma: "", completa: false, abierta: true });
    }
  }

  private async hojaAntigua(indice: readonly HojaEnCarpeta[], c: Candidata): Promise<boolean> {
    const ids = new Set(c.anot?.sinMarca?.split(","));
    const firmas = c.firmas.filter((a) => ids.has(a.id));
    const runs = new Set<string>();
    for (const h of indice) {
      const run = h.dueno === "" && h.nombre.startsWith(`APK ${c.ep.cama} `) ? runDelNombre(h.nombre) : null;
      if (run && firmas.length > 0 && (await tieneLoFirmado(h, c.ep, firmas))) runs.add(run);
    }
    return runs.size === 1;
  }

  /** Sin nota de este PC (navegador nuevo, otro PC con la misma carpeta) pero con su hoja ya terminada en la carpeta: vale. */
  private async adoptar(carpeta: CarpetaHandle, lista: readonly Candidata[]): Promise<void> {
    const tocan = lista.filter((c) => !c.anot && !c.deOtroPc);
    if (tocan.length === 0) return;
    const indice = await indiceDeHojas(carpeta);
    for (const c of tocan) {
      for (const h of indice.filter((x) => x.dueno === c.ep.id && (runDelNombre(x.nombre) || esHojaExtranjero(x.nombre)))) {
        if (!(await tieneLoFirmado(h, c.ep, c.firmas))) continue;
        await this.anotar(c.ep.id, { ...NADA, firma: c.firma, completa: true, porBorrar: [nombreHojaSinRun(c.ep)], distintas: true, ...(esHojaExtranjero(h.nombre) ? { extranjero: true } : {}) });
        break;
      }
    }
  }

  /**
   * Hojas «FALTA RUN» de episodios que ya no están aquí (se unieron a otro, o se borraron en el servidor). Si sus firmas ya
   * están en la hoja de otro episodio, sobran y se borran; si no, se avisan.
   */
  private async huerfanas(carpeta: CarpetaHandle): Promise<string[]> {
    const quedan: string[] = [];
    for (const m of await this.db.meta.where("clave").startsWith(PREFIJO_HOJA).toArray()) {
      const id = m.clave.slice(PREFIJO_HOJA.length);
      const a = typeof m.valor === "string" ? null : (m.valor as AnotacionHoja);
      const archivos = a ? [...a.porBorrar, ...(a.archivo ? [a.archivo] : [])] : [];
      if (!a || archivos.length === 0) continue;
      if ((await this.db.episodios.get(id)) && (await this.db.apk.where("episodioId").equals(id).count()) > 0) continue;
      const ids = a.firma.split(",").filter(Boolean);
      let enOtra = ids.length > 0;
      for (const f of ids) {
        const otro = (await this.db.apk.get(f))?.episodioId;
        if (!otro || otro === id || !(await leerAnotacion(this.db, otro))?.firma.split(",").includes(f)) enOtra = false;
      }
      for (const n of archivos) {
        if (enOtra) await borrarHojaPropia(carpeta, n, id);
        else if ((await duenoDeHoja(carpeta, n)) === id) quedan.push(n);
      }
      if (!archivos.some((n) => quedan.includes(n))) {
        if (a.completa) await this.anotar(id, { ...a, archivo: null, porBorrar: [] });
        else await this.db.meta.delete(m.clave);
      }
    }
    return quedan;
  }

  /** Borra las hojas terminadas de un episodio cuyo RUN estaba mal. Devuelve la que no se dejó, o null. */
  private async quitarEquivocadas(carpeta: CarpetaHandle, id: string): Promise<string | null> {
    let queda: string | null = null;
    for (const n of await this.terminadas(carpeta, id)) {
      try {
        await borrarHojaPropia(carpeta, n, id);
      } catch {
        queda = n;
      }
    }
    if (queda === null) {
      const a = await leerAnotacion(this.db, id);
      if (a?.equivocada) await this.anotar(id, { ...a, equivocada: undefined });
    }
    return queda;
  }

  /** Pone al día la carpeta. Un error en una hoja no corta las demás. */
  barrer(carpeta: CarpetaHandle, op: OpcionesBarrido): Promise<ResultadoBarrido> {
    return this.enSerie(() => this.pasada(carpeta, op, new Set()));
  }

  /** `noEstan`: episodios cuya hoja terminada ya no está en la carpeta y se pidió rehacer. */
  private async pasada(carpeta: CarpetaHandle, op: OpcionesBarrido, noEstan: ReadonlySet<string>): Promise<ResultadoBarrido> {
    const sinRun: HojaSinRun[] = [];
    const errores: string[] = [];
    const distintas: string[][] = [];
    const sinRehacer: string[] = [];
    const antes = await this.candidatas(op);
    await this.verificarAntiguas(carpeta, antes);
    await this.adoptar(carpeta, antes);
    const lista = await this.candidatas(op);
    const trabajo = lista.filter((c) => !c.deOtroPc && (!alDia(c) || noEstan.has(c.ep.id)));
    const conocido = new Map(trabajo.flatMap((c) => {
      const run = runDeIdentidad(c.identidad, op.local);
      return run === null ? [] : [[c.ep.id, run] as const];
    }));
    const delRce = op.local || !op.puedePedir ? new Map<string, string>() : await this.pedirRun(trabajo.filter((c) => !conocido.has(c.ep.id)));
    for (const c of trabajo) {
      const run = conocido.get(c.ep.id) ?? delRce.get(c.ep.id) ?? null;
      let equivocada: string | null = null;
      try {
        if (c.anot?.equivocada) equivocada = await this.quitarEquivocadas(carpeta, c.ep.id);
        if (equivocada === null && (run !== null || c.anot?.extranjero)) {
          await this.escribirCompleta(carpeta, c, run, false);
          continue;
        }
        if (alDia(c)) {
          // La hoja era buena y no hay con qué rehacerla: se deja como estaba.
          sinRehacer.push(c.ep.cama);
          continue;
        }
        await this.escribirIncompleta(carpeta, c);
      } catch {
        errores.push(c.ep.cama);
      }
      if (run === null || equivocada !== null) sinRun.push({ ep: c.ep, firmas: c.firmas, ...(equivocada !== null ? { equivocada } : {}) });
    }

    const despues = await this.candidatas(op);
    const listas = despues.filter((c) => !c.deOtroPc && alDia(c));
    for (const c of despues) {
      try {
        if (c.deOtroPc) {
          // La buena está en otro PC: la incompleta de este sobra.
          const a = c.anot;
          if (a) await this.limpiar(carpeta, c.ep.id, { ...a, archivo: null, porBorrar: [...a.porBorrar, ...(a.archivo ? [a.archivo] : [])] });
        } else if (c.anot?.completa) {
          await this.limpiar(carpeta, c.ep.id, c.anot);
          if (c.anot.distintas) {
            const hay = (await this.terminadas(carpeta, c.ep.id)).filter((n) => runDelNombre(n));
            if (new Set(hay.map(runDelNombre)).size > 1) distintas.push(hay);
            else await this.anotar(c.ep.id, { ...c.anot, porBorrar: [], distintas: undefined });
          }
        }
      } catch {
        errores.push(c.ep.cama);
      }
    }
    const huerfanas = await this.huerfanas(carpeta).catch(() => []);
    await this.sellar(listas, op).catch(() => undefined);   // se reintenta en la próxima pasada
    const u = listas.filter((c) => c.anot?.aMano !== undefined).sort((a, b) => b.anot!.aMano! - a.anot!.aMano!)[0];
    return { sinRun, errores: [...new Set(errores)], distintas, huerfanas, sinRehacer, ultima: u ? { ep: u.ep, firmas: u.firmas, extranjero: u.anot!.extranjero === true } : null };
  }

  /**
   * «Rehacer hojas faltantes»: pregunta de nuevo por los RUN y vuelve a escribir las hojas que ya no están en la carpeta.
   * De las terminadas, solo las de pacientes en cama (las de egresados pudieron moverse a propósito y su RUN no se sabe), y
   * si el RCE no da el RUN se dejan como estaban: una hoja buena no pasa a «FALTA RUN».
   */
  rehacer(carpeta: CarpetaHandle, op: OpcionesBarrido): Promise<ResultadoBarrido> {
    this.olvidarEsperas();
    return this.enSerie(async () => {
      const indice = await indiceDeHojas(carpeta);
      const conHoja = new Set(indice.filter((h) => !esHojaSinRun(h.nombre)).map((h) => h.dueno));
      const incompletas = new Set(indice.filter((h) => esHojaSinRun(h.nombre)).map((h) => h.dueno));
      const noEstan = new Set<string>();
      for (const c of await this.candidatas(op)) {
        const { ep, anot } = c;
        if (!anot || anot.porVerificar || c.deOtroPc) continue;
        if (!anot.completa) {
          if (!incompletas.has(ep.id)) await this.anotar(ep.id, { ...anot, firma: "" });
        } else if (ep.activo && !conHoja.has(ep.id) && !(await this.hojaAntigua(indice, c))) noEstan.add(ep.id);
      }
      return this.pasada(carpeta, op, noEstan);
    });
  }

  /**
   * Lo que termina una persona: el RUN de un egresado (solo queda en la hoja) o, con `escrito` null, el cierre «sin RUN,
   * documento extranjero», también de un paciente en cama.
   */
  completar(carpeta: CarpetaHandle, episodioId: string, escrito: string | null): Promise<ResultadoCompletar> {
    return this.enSerie(async (): Promise<ResultadoCompletar> => {
      const c = (await this.candidatas({ identidades: new Map(), local: false })).find((x) => x.ep.id === episodioId);
      if (!c || alDia(c) || (c.ep.activo && escrito !== null)) return { ok: false, error: "YA_NO_ESTA" };
      const v = escrito === null ? null : await revisarRun(c.ep, escrito, await leerClaveUnidad(this.db));
      if (v && !v.ok) return v;
      const run = v ? formatearRut(v.run) : null;
      try {
        if (c.anot?.equivocada) {
          const archivo = await this.quitarEquivocadas(carpeta, episodioId);
          if (archivo !== null) return { ok: false, error: "FALTA_BORRAR", archivo };
        }
        // Con una firma nueva se pide el RUN otra vez: no pueden quedar dos hojas de la misma estadía con RUN distintos.
        const otra = (await this.terminadas(carpeta, episodioId)).find((n) => runDelNombre(n) !== null && runDelNombre(n) !== run);
        if (otra) return { ok: false, error: "OTRO_RUN", archivo: otra };
        await this.escribirCompleta(carpeta, c, run, true);
        return { ok: true };
      } catch {
        return { ok: false, error: "NO_SE_PUDO" };
      }
    });
  }

  /**
   * El RUN de la hoja terminada estaba mal: queda la «FALTA RUN» y recién entonces se borra la equivocada. Si no se deja
   * borrar, se anota y no se puede completar de nuevo hasta que salga.
   */
  corregir(carpeta: CarpetaHandle, episodioId: string): Promise<{ readonly ok: boolean; /** Lleva el RUN. */ readonly queda: string | null }> {
    return this.enSerie(async () => {
      const ep = await this.db.episodios.get(episodioId);
      const firmas = columnasApk(await this.db.apk.where("episodioId").equals(episodioId).toArray(), episodioId);
      if (!ep || firmas.length === 0) return { ok: false, queda: null };
      try {
        const anot: AnotacionHoja = { ...((await leerAnotacion(this.db, episodioId)) ?? NADA), firma: "", completa: false, abierta: true, equivocada: true };
        await this.anotar(episodioId, anot);
        await this.escribirIncompleta(carpeta, { ep, firmas, firma: firmaApk(firmas, episodioId), anot, identidad: null, deOtroPc: false });
        return { ok: true, queda: await this.quitarEquivocadas(carpeta, episodioId) };
      } catch {
        return { ok: false, queda: null };
      }
    });
  }
}
