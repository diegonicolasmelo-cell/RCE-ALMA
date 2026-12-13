import { camaRce, columnasApk, documentoApkHtml, esCamaPrueba, firmaApk, formatearRut, huellaPersona, normalizarRut, validarRut } from "@core/index";
import type { Episodio, IdentidadPaciente, ValidacionApk } from "@core/index";
import type { ClienteApi } from "../datos/api";
import { guardarMeta, leerMeta } from "../datos/db";
import type { BaseLocal } from "../datos/db";
import type { Repositorio } from "../datos/repositorio";
import { pidRceDe } from "../datos/sync";
import { borrarHojaPropia, duenoDeHoja, episodiosEnCarpeta, escribirHtml, marcaDeHoja } from "./archivoLocal";
import type { CarpetaHandle } from "./archivoLocal";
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

/** Lo que este PC anota de cada hoja. Los nombres de archivo son solo de hojas incompletas: los de las completas llevan RUN. */
export interface AnotacionHoja {
  /** Las firmas que tiene la hoja guardada ("": ninguna todavía). */
  readonly firma: string;
  readonly completa: boolean;
  /** La hoja incompleta vigente. */
  readonly archivo: string | null;
  /** Hojas incompletas que ya no valen y aún no se pudieron borrar. */
  readonly porBorrar: readonly string[];
  /** La hoja completa que pueda haber es anterior a la marca de episodio: igual es de este. */
  readonly sinMarca?: boolean;
}

const NADA: AnotacionHoja = { firma: "", completa: false, archivo: null, porBorrar: [] };

/** Hasta el 13-dic-2026 se anotaba solo la firma, y solo de hojas con identidad. */
export async function leerAnotacion(db: BaseLocal, episodioId: string): Promise<AnotacionHoja | null> {
  const v = await leerMeta<string | AnotacionHoja>(db, PREFIJO_HOJA + episodioId);
  if (v === undefined) return null;
  return typeof v === "string" ? { ...NADA, firma: v, completa: true, sinMarca: true } : v;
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

export type RunRevisado = { readonly ok: true; readonly run: string } | { readonly ok: false; readonly error: "RUN_INVALIDO" | "OTRA_PERSONA" };

/** Dígito verificador y, si el episodio trae la huella de la persona y este PC tiene la clave, que sea la misma. */
export async function revisarRun(ep: Pick<Episodio, "huellaPersona">, escrito: string, clave: CryptoKey | undefined): Promise<RunRevisado> {
  const run = runValido(escrito);
  if (!run) return { ok: false, error: "RUN_INVALIDO" };
  if (ep.huellaPersona && clave && (await huellaPersona(clave, run)) !== ep.huellaPersona) return { ok: false, error: "OTRA_PERSONA" };
  return { ok: true, run };
}

type Historias = Extract<Awaited<ReturnType<ClienteApi["leerHistorias"]>>, { ok: true }>;

/**
 * El RUN de un paciente en cama, de UNA respuesta del RCE: solo si en ella la cama tiene el mismo episodio (`pid`).
 * Nunca por la cama sola. Ante cualquier duda (filas repetidas, edades distintas, otra huella), null.
 */
export async function runDelCenso(ep: Episodio, r: Historias, clave: CryptoKey | undefined): Promise<string | null> {
  const pid = pidRceDe(ep);
  const cama = camaRce(ep.cama);
  if (!ep.activo || !pid || cama === null) return null;
  const censo = (r.censo ?? []).filter((c) => c.cama === cama || c.pid === pid);
  const pacientes = (r.pacientes ?? []).filter((p) => p.cama === cama);
  const c = censo[0];
  const p = pacientes[0];
  if (censo.length !== 1 || pacientes.length !== 1 || !c?.ocupada || c.cama !== cama || c.pid !== pid || !p?.rut) return null;
  // El RCE lee la identidad y el censo por separado: si cambió de paciente entremedio, las edades lo delatan.
  if (p.edad != null && c.edad != null && p.edad !== c.edad) return null;
  const v = await revisarRun(ep, p.rut, clave);
  return v.ok ? v.run : null;
}

// ---------------------------------------------------------------------------
// La hoja
// ---------------------------------------------------------------------------

const ROTULO_SIN_RUN = "FALTA RUN";
const idCorto = (id: string): string => id.replace(/\W/g, "").slice(-8);

/** `run` null: hoja incompleta. */
export function htmlApk(ep: Pick<Episodio, "id">, run: string | null, apks: readonly ValidacionApk[]): string {
  return documentoApkHtml({
    apks: columnasApk(apks, ep.id),
    runPaciente: run ?? ROTULO_SIN_RUN,
    ...(run === null ? { faltaRun: true } : {}),
    servicio: SERVICIO_APK,
    logoIzquierdo: logoGobierno,
    logoDerecho: logoAcreditacion
  }).replace("<head>", () => `<head>${marcaDeHoja(ep.id)}`);
}

export const nombreHoja = (ep: Pick<Episodio, "cama">, run: string): string => `APK ${ep.cama} ${run}`;
export const nombreHojaSinRun = (ep: Pick<Episodio, "cama" | "id">): string => `APK ${ep.cama} ${ROTULO_SIN_RUN} ${idCorto(ep.id)}`;
export const esHojaSinRun = (archivo: string): boolean => archivo.includes(` ${ROTULO_SIN_RUN} `);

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
}

export interface HojasPorHacer {
  /** Pacientes con firmas cuya hoja completa con esas firmas no está en este PC ni la confirmó otro. */
  readonly faltan: number;
  /** Este PC ya guardó hojas alguna vez. */
  readonly guardoAntes: boolean;
}

export interface ResultadoBarrido {
  readonly sinRun: readonly HojaSinRun[];
  /** Camas cuya hoja no se pudo guardar. */
  readonly errores: readonly string[];
}

export interface OpcionesBarrido {
  readonly identidades: ReadonlyMap<string, IdentidadPaciente>;
  /** ¿Se le puede preguntar al RCE ahora? (contra Django, solo con una sesión abierta). */
  readonly puedePedir: boolean;
  readonly local: boolean;
}

export type ResultadoCompletar =
  | { readonly ok: true; /** Solo para la memoria de la pantalla: lleva el RUN. */ readonly archivo: string }
  | { readonly ok: false; readonly error: "RUN_INVALIDO" | "OTRA_PERSONA" | "YA_NO_ESTA" | "NO_SE_PUDO" };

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
}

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
      // Egresado cuya hoja completa ya se guardó (aquí, y quizás se vació la carpeta, o en otro PC): está lista.
      if (!ep.activo && !identidad && ep.apkArchivada === firma && !(anot?.completa && anot.porBorrar.length)) continue;
      salida.push({ ep, firmas: columnasApk(firmas, ep.id), firma, anot, identidad });
    }
    return salida;
  }

  /** Para los avisos, sin tocar la carpeta. */
  async porHacer(op: Pick<OpcionesBarrido, "identidades" | "local">): Promise<HojasPorHacer> {
    const c = await this.candidatas(op);
    return {
      faltan: c.filter((x) => x.ep.apkArchivada !== x.firma && !(x.anot?.completa && x.anot.firma === x.firma)).length,
      guardoAntes: (await this.db.meta.where("clave").startsWith(PREFIJO_HOJA).count()) > 0
    };
  }

  /** Constancia para los demás PC (o se retira): parte de la ficha de ahora, no de la que se leyó al empezar. */
  private async sellar(episodioId: string, firma: string | null): Promise<void> {
    const ep = await this.db.episodios.get(episodioId);
    if (ep && ep.apkArchivada !== firma) await this.repo.guardarEpisodio({ ...ep, apkArchivada: firma });
  }

  private async limpiar(carpeta: CarpetaHandle, id: string, a: AnotacionHoja): Promise<void> {
    if (a.porBorrar.length === 0) return;
    for (const n of a.porBorrar) await borrarHojaPropia(carpeta, n, id);
    await this.anotar(id, { ...a, porBorrar: [] });
  }

  /** La hoja con RUN. Las incompletas se borran solo cuando esta ya quedó bien escrita. */
  private async escribirCompleta(carpeta: CarpetaHandle, c: Candidata, run: string): Promise<string> {
    const { ep, firma } = c;
    const anot = c.anot ?? NADA;
    let nombre = nombreHoja(ep, run);
    const dueno = await duenoDeHoja(carpeta, nombre);
    // La misma persona en la misma cama, en otra estadía: esa hoja no se pisa.
    if (dueno !== null && dueno !== ep.id && !(dueno === "" && anot.sinMarca)) nombre += ` (${idCorto(ep.id)})`;
    await escribirHtml(carpeta, nombre, htmlApk(ep, run, c.firmas));
    const lista: AnotacionHoja = { firma, completa: true, archivo: null, porBorrar: [...anot.porBorrar, ...(anot.archivo ? [anot.archivo] : [])] };
    await this.anotar(ep.id, lista);
    await this.sellar(ep.id, firma);
    // Si la incompleta no se deja borrar, queda anotada y el próximo barrido lo reintenta y lo avisa.
    await this.limpiar(carpeta, ep.id, lista).catch(() => undefined);
    return nombre;
  }

  /** La hoja sin RUN, para no perder las firmas. No se da por guardada: `apkArchivada` no se toca. */
  private async escribirIncompleta(carpeta: CarpetaHandle, c: Candidata): Promise<void> {
    const { ep, firma } = c;
    const anot = c.anot ?? NADA;
    const nombre = nombreHojaSinRun(ep);
    if (!anot.completa && anot.firma === firma && anot.archivo === nombre) return this.limpiar(carpeta, ep.id, anot);
    const sinMarca = anot.sinMarca ? { sinMarca: true } : {};
    const viejas = [...anot.porBorrar, ...(anot.archivo ? [anot.archivo] : [])].filter((n) => n !== nombre);
    // Se anota antes de crearla: si el PC se apaga a medias, el archivo no queda huérfano.
    await this.anotar(ep.id, { firma: "", completa: false, archivo: nombre, porBorrar: viejas, ...sinMarca });
    await escribirHtml(carpeta, nombre, htmlApk(ep, null, c.firmas));
    const lista: AnotacionHoja = { firma, completa: false, archivo: nombre, porBorrar: viejas, ...sinMarca };
    await this.anotar(ep.id, lista);
    await this.limpiar(carpeta, ep.id, lista);
  }

  /** Los RUN de los pacientes en cama, preguntando solo por las camas con una hoja por escribir o completar. */
  private async pedirRun(lista: readonly Candidata[]): Promise<ReadonlyMap<string, string>> {
    const runs = new Map<string, string>();
    const t = this.ahora();
    const que = (c: Candidata): string => `${c.firma}|${c.ep.cama}|${pidRceDe(c.ep)}`;
    const tocan = lista.filter((c) => {
      if (!c.ep.activo || !pidRceDe(c.ep) || camaRce(c.ep.cama) === null) return false;
      const i = this.intentos.get(c.ep.id);
      return !i || i.que !== que(c) || t >= i.hasta;
    });
    const camas = [...new Set(tocan.map((c) => camaRce(c.ep.cama)!))];
    const clave = camas.length ? await leerClaveUnidad(this.db) : undefined;
    for (let i = 0; i < camas.length; i += CAMAS_POR_PEDIDO) {
      const lote = camas.slice(i, i + CAMAS_POR_PEDIDO);
      const r = await this.api.leerHistorias(lote).catch(() => ({ ok: false as const, error: "SIN_CONEXION" }));
      for (const c of tocan.filter((x) => lote.includes(camaRce(x.ep.cama)!))) {
        // La cama o el vínculo pudieron cambiar mientras respondía: vale la ficha de ahora.
        const ep = await this.db.episodios.get(c.ep.id);
        const run = r.ok && ep ? await runDelCenso(ep, r, clave) : null;
        if (run) {
          runs.set(c.ep.id, formatearRut(run));
          this.intentos.delete(c.ep.id);
        } else this.intentos.set(c.ep.id, { que: que(c), hasta: t + (r.ok ? ESPERA_SIN_RUN_MS : ESPERA_FALLA_MS) });
      }
    }
    return runs;
  }

  /** Pone al día la carpeta. Un error en una hoja no corta las demás. */
  barrer(carpeta: CarpetaHandle, op: OpcionesBarrido): Promise<ResultadoBarrido> {
    return this.enSerie(async () => {
      const sinRun: HojaSinRun[] = [];
      const errores: string[] = [];
      const listas: Candidata[] = [];
      const trabajo: Candidata[] = [];
      for (const c of await this.candidatas(op)) (c.anot?.completa && c.anot.firma === c.firma ? listas : trabajo).push(c);
      const conocido = new Map(trabajo.flatMap((c) => {
        const run = runDeIdentidad(c.identidad, op.local);
        return run === null ? [] : [[c.ep.id, run] as const];
      }));
      const delRce = op.local || !op.puedePedir ? new Map<string, string>() : await this.pedirRun(trabajo.filter((c) => !conocido.has(c.ep.id)));
      for (const c of listas) {
        try {
          await this.sellar(c.ep.id, c.firma);
          await this.limpiar(carpeta, c.ep.id, c.anot!);
        } catch {
          errores.push(c.ep.cama);
        }
      }
      for (const c of trabajo) {
        const run = conocido.get(c.ep.id) ?? delRce.get(c.ep.id) ?? null;
        try {
          if (run !== null) await this.escribirCompleta(carpeta, c, run);
          else await this.escribirIncompleta(carpeta, c);
        } catch {
          errores.push(c.ep.cama);
        }
        if (run === null) sinRun.push({ ep: c.ep, firmas: c.firmas });
      }
      return { sinRun, errores };
    });
  }

  /**
   * «Rehacer hojas faltantes»: pregunta de nuevo por los RUN y vuelve a escribir las hojas que ya no están en la carpeta.
   * De las completas, solo las de pacientes en cama: las de egresados pudieron moverse a propósito y su RUN no se sabe.
   */
  rehacer(carpeta: CarpetaHandle, op: OpcionesBarrido): Promise<ResultadoBarrido> {
    this.olvidarEsperas();
    return this.enSerie(async () => {
      const enCarpeta = await episodiosEnCarpeta(carpeta);
      for (const { ep, anot, firma } of await this.candidatas(op)) {
        if (!anot || enCarpeta.has(ep.id) || (anot.completa && !ep.activo)) continue;
        await this.anotar(ep.id, { ...anot, firma: "", completa: false });
        if (anot.completa && ep.apkArchivada === firma) await this.sellar(ep.id, null);
      }
    }).then(() => this.barrer(carpeta, op));
  }

  /** El RUN de un egresado, escrito y confirmado por una persona. Solo queda en la hoja. */
  completar(carpeta: CarpetaHandle, episodioId: string, escrito: string): Promise<ResultadoCompletar> {
    return this.enSerie(async () => {
      const c = (await this.candidatas({ identidades: new Map(), local: false })).find((x) => x.ep.id === episodioId);
      if (!c || c.ep.activo || (c.anot?.completa && c.anot.firma === c.firma)) return { ok: false, error: "YA_NO_ESTA" };
      const v = await revisarRun(c.ep, escrito, await leerClaveUnidad(this.db));
      if (!v.ok) return v;
      try {
        return { ok: true, archivo: await this.escribirCompleta(carpeta, c, formatearRut(v.run)) };
      } catch {
        return { ok: false, error: "NO_SE_PUDO" };
      }
    });
  }

  /** Se confirmó un RUN equivocado: la hoja vuelve a «FALTA RUN» y recién entonces se borra la equivocada. */
  corregir(carpeta: CarpetaHandle, episodioId: string, archivo: string): Promise<boolean> {
    return this.enSerie(async () => {
      const ep = await this.db.episodios.get(episodioId);
      const firmas = columnasApk(await this.db.apk.where("episodioId").equals(episodioId).toArray(), episodioId);
      if (!ep || firmas.length === 0) return false;
      try {
        await this.sellar(episodioId, null);
        await this.escribirIncompleta(carpeta, { ep, firmas, firma: firmaApk(firmas, episodioId), anot: null, identidad: null });
        await borrarHojaPropia(carpeta, archivo, episodioId);
        return true;
      } catch {
        return false;
      }
    });
  }
}
