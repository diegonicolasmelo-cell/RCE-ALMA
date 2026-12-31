/**
 * Sincronizacion de Kaptus TENS: sube la cola y trae lo de los demas telefonos.
 *
 * IDEMPOTENTE: el servidor reconoce los ids que ya tiene y los vuelve a dar por aceptados, asi
 * que reenviar un lote cortado a medias nunca duplica. El cursor `desde` es la hora de recepcion
 * del SERVIDOR (no la del telefono), asi que un reloj atrasado no hace perder novedades.
 *
 * Una sola sincronizacion a la vez: `ahora()` llamado mientras otra corre devuelve la misma.
 */

import { guardarMetaTens, leerMetaTens } from "./db";
import type { BaseTens, EntradaColaTens, PertenenciaLocal } from "./db";
import type { ApiTens } from "./api";
import { leerSesion } from "./sesion";

/** Tamano del lote de subida (plan, tarea 6). */
export const LOTE_TENS = 100;
/** El servidor devuelve como maximo esta cantidad de novedades; si llegan todas, se pide de nuevo. */
export const MAX_NOVEDADES = 500;
/**
 * Con más novedades que estas, la página pudo quedar cortada. El servidor no parte un lote (misma hora de recepción):
 * si el corte cae dentro de uno, lo deja entero para la siguiente y manda menos de 500, hasta un lote menos.
 */
const PUDO_CORTAR = MAX_NOVEDADES - LOTE_TENS;
/** Intervalo normal entre sincronizaciones con `iniciar()`. */
export const INTERVALO_TENS_MS = 30_000;

/** 2 s, 4 s, 8 s… hasta 60 s. */
export function esperaReintentoMs(fallos: number): number {
  return Math.min(2000 * 2 ** Math.max(0, fallos - 1), 60_000);
}

/**
 * De lo que falta subir, lo de esta persona. Lo que se apoya en algo que otra no ha subido (una corrección, o la versión
 * siguiente de una lista) la espera: solo, el servidor lo rechazaría.
 */
function soloDe<T extends { id: string; correo?: string }>(correo: string | null, filas: readonly T[], base: (f: T, i: number) => string | null): T[] {
  if (!correo) return [];
  const retenidas = new Set(filas.filter((f) => f.correo !== correo.toLowerCase()).map((f) => f.id));
  return filas.filter((f, i) => {
    const b = base(f, i);
    if (!retenidas.has(f.id) && b !== null && retenidas.has(b)) retenidas.add(f.id);
    return !retenidas.has(f.id);
  });
}

/** Errores que se reintentan con espera creciente. */
const REINTENTAR = new Set(["RED", "OCUPADO_REINTENTAR", "RESPUESTA_INVALIDA"]);
/** Errores que detienen la sincronizacion hasta que alguien actue (PIN, enlace nuevo, coordinacion). */
const DETENER = new Set(["SESION", "LLAVE", "DESACTIVADA", "BLOQUEADA"]);

export interface ErrorSyncTens {
  /** `SESION`, `LLAVE`, `RED`, `SOLO_LECTURA`, `OCUPADO_REINTENTAR`, `LOCAL` (fallo de la base del telefono)… */
  codigo: string;
  /** ISO, hora del telefono. */
  en: string;
}

export interface OpcionesSincronizador {
  /** Token de la sesion vigente. Por defecto, el de `leerSesion()`. */
  leerToken?: () => string | null;
  /** Programa `fn` en `ms`; devuelve como cancelarlo. Por defecto, setTimeout. */
  programar?: (fn: () => void, ms: number) => () => void;
  /** Reloj del telefono, en ms. */
  ahora?: () => number;
  tamLote?: number;
  /**
   * De quién es la sesión: solo se sube lo de esa persona; lo de otras espera en el teléfono a que entren. Sin esto (la
   * entrada `/app/tens/`), se sube todo con la sesión que haya.
   */
  correoActual?: () => string | null;
}

const programarConTimeout = (fn: () => void, ms: number): (() => void) => {
  const t = setTimeout(fn, ms);
  return () => clearTimeout(t);
};

export class SincronizadorTens {
  private readonly leerToken: () => string | null;
  private readonly programar: (fn: () => void, ms: number) => () => void;
  private readonly reloj: () => number;
  private readonly tamLote: number;
  private readonly correoActual: (() => string | null) | null;

  private corriendo: Promise<void> | null = null;
  /** null = no iniciado (o detenido). */
  private intervalo: number | null = null;
  private cancelar: (() => void) | null = null;
  private fallos = 0;
  private error: ErrorSyncTens | null = null;

  constructor(
    private readonly db: BaseTens,
    private readonly api: ApiTens,
    private readonly alCambiar: () => void,
    opciones: OpcionesSincronizador = {}
  ) {
    this.leerToken = opciones.leerToken ?? (() => leerSesion()?.token ?? null);
    this.programar = opciones.programar ?? programarConTimeout;
    this.reloj = opciones.ahora ?? Date.now;
    this.tamLote = opciones.tamLote ?? LOTE_TENS;
    this.correoActual = opciones.correoActual ?? null;
  }

  /** El ultimo error, o null si la ultima sincronizacion salio bien. */
  ultimoError(): ErrorSyncTens | null {
    return this.error;
  }

  /** Sincroniza ya. Si otra esta corriendo, devuelve esa. */
  ahora(): Promise<void> {
    if (this.corriendo) return this.corriendo;
    const p = this.correr().finally(() => {
      this.corriendo = null;
    });
    this.corriendo = p;
    return p;
  }

  /** Sincroniza ahora y luego cada `ms`, con espera creciente si falla la red. Llamar de nuevo tras entrar con PIN. */
  iniciar(ms: number = INTERVALO_TENS_MS): void {
    this.intervalo = ms;
    this.fallos = 0;
    void this.ahora();
  }

  detener(): void {
    this.intervalo = null;
    this.cancelar?.();
    this.cancelar = null;
  }

  private siguiente(ms: number): void {
    this.cancelar?.();
    this.cancelar = null;
    if (this.intervalo === null) return;
    this.cancelar = this.programar(() => {
      this.cancelar = null;
      void this.ahora();
    }, ms);
  }

  private async correr(): Promise<void> {
    try {
      const codigo = await this.ciclo();
      if (codigo === null) {
        this.fallos = 0;
        this.error = null;
        this.siguiente(this.intervalo ?? INTERVALO_TENS_MS);
      } else {
        await this.fallar(codigo);
      }
    } catch {
      await this.fallar("LOCAL").catch(() => undefined);
    }
    try {
      this.alCambiar();
    } catch {
      // La pantalla no puede romper la sincronizacion.
    }
  }

  private async fallar(codigo: string): Promise<void> {
    this.error = { codigo, en: new Date(this.reloj()).toISOString() };
    // Con la cuenta de Kaptus no hay «Otro enlace» que tocar: una puerta cerrada un rato se vuelve a probar sola.
    if (DETENER.has(codigo) && !(codigo === "LLAVE" && this.correoActual !== null)) {
      // R16: se detiene y se pide PIN; la cola queda intacta.
      this.detener();
    } else if (REINTENTAR.has(codigo)) {
      this.fallos += 1;
      this.siguiente(esperaReintentoMs(this.fallos));
    } else {
      this.siguiente(this.intervalo ?? INTERVALO_TENS_MS);
    }
    await guardarMetaTens(this.db, "error", this.error);
  }

  private async pendientesEnOrden(limite: number): Promise<EntradaColaTens[]> {
    const cola = await this.db.cola.orderBy("n").filter((e) => e.estado === "pendiente").toArray();
    if (this.correoActual === null) return cola.slice(0, limite);
    const registros = await this.db.registros.bulkGet(cola.map((e) => e.id));
    return soloDe(this.correoActual(), cola, (_e, i) => registros[i]?.corrige ?? null).slice(0, limite);
  }

  private async pertenenciasPorSubir(): Promise<PertenenciaLocal[]> {
    const filas = (await this.db.pertenencias.filter((f) => f.estadoLocal === "pendiente").toArray())
      .sort((x, y) => x.escritoEn.localeCompare(y.escritoEn));
    return this.correoActual === null ? filas : soloDe(this.correoActual(), filas, (f) => f.previo);
  }

  /** Devuelve null si todo salio bien, o el codigo de error. */
  private async ciclo(): Promise<string | null> {
    const db = this.db;
    const token = this.leerToken();
    if (!token) return "SESION";
    let desde = (await leerMetaTens<string | null>(db, "desde")) ?? null;
    // SOLO_LECTURA (escritura apagada en el servidor): la cola se conserva y se sigue leyendo sin registros.
    let soloLectura = false;

    for (let vuelta = 0; vuelta < 100; vuelta++) {
      const entradas = soloLectura ? [] : await this.pendientesEnOrden(this.tamLote);
      const registros = await db.registros.bulkGet(entradas.map((e) => e.id));
      const lote = registros.filter((r): r is NonNullable<typeof r> => r !== undefined);

      // Pertenencias: las propias por subir van en la primera vuelta (el servidor las reconoce por id).
      const pertPendientes =
        soloLectura || vuelta > 0
          ? []
          : await this.pertenenciasPorSubir();
      const pertSubir = pertPendientes.map(({ estadoLocal: _e, motivo: _m, correo: _c, ...f }) => f);

      const r = await this.api.sincronizar(token, lote, desde, pertSubir);
      if (!r.ok) {
        if (r.error === "SOLO_LECTURA" && entradas.length > 0 && !soloLectura) {
          soloLectura = true;
          continue;
        }
        return r.error;
      }

      const aceptados = new Set(r.aceptados);
      const rechazados = new Map(r.rechazados.map((x) => [x.id, x.motivo]));
      let sinRespuesta = 0;
      const quedanNovedades = r.novedades.length > PUDO_CORTAR && r.hasta !== null && r.hasta !== desde;

      await db.transaction("rw", [db.registros, db.pacientes, db.cola, db.meta, db.pertenencias], async () => {
        const pert = r.pertenencias;
        if (pert) {
          // R31: lo rechazado queda en el teléfono con su motivo para que la persona no pierda su texto.
          const pertRechazos = new Map(pert.rechazados.map((x) => [x.id, x.motivo]));
          const pertAceptadas = new Set(pert.aceptados);
          const enServidor = new Set(pert.filas.map((f) => f.id));
          for (const f of pertPendientes) {
            const motivo = pertRechazos.get(f.id);
            if (motivo !== undefined) await db.pertenencias.update(f.id, { estadoLocal: "rechazada", motivo });
            // Aceptada pero ya fuera de la vista (paciente que dejó de ser visible): no queda nada por subir.
            else if (pertAceptadas.has(f.id) && !enServidor.has(f.id)) await db.pertenencias.delete(f.id);
          }
          if (pert.filas.length) {
            await db.pertenencias.bulkPut(pert.filas.map((f) => ({ ...f, estadoLocal: "subida" as const, motivo: null })));
          }
        }
        for (const [i, e] of entradas.entries()) {
          if (e.n === undefined) continue;
          const motivo = rechazados.get(e.id);
          if (aceptados.has(e.id) || registros[i] === undefined) await db.cola.delete(e.n);
          else if (motivo !== undefined) await db.cola.update(e.n, { estado: "rechazado", motivo });
          else sinRespuesta += 1;
        }
        if (r.novedades.length) await db.registros.bulkPut(r.novedades);
        await db.pacientes.clear();
        if (r.pacientes.length) await db.pacientes.bulkPut(r.pacientes);
        if (r.hasta !== null) desde = r.hasta;
        await guardarMetaTens(db, "desde", desde);
        // Si la siguiente página falla, esto queda en true: `ultima` ya dice «al día», pero faltan registros.
        await guardarMetaTens(db, "bajadaAMedias", quedanNovedades);
        await guardarMetaTens(db, "ultima", new Date(this.reloj()).toISOString());
        await guardarMetaTens(db, "servidorEn", r.servidorEn);
        await guardarMetaTens(db, "censoEn", r.censoEn);
        await guardarMetaTens(db, "config", r.config);
        await guardarMetaTens(db, "totales", r.totales);
        await db.meta.delete("error");
      });

      // Seguir mientras quede cola y el servidor haya respondido por todo el lote, o mientras
      // la página de novedades pueda haber quedado cortada.
      const quedaCola = !soloLectura && sinRespuesta === 0 && entradas.length > 0 && (await this.pendientesEnOrden(1)).length > 0;
      if (!quedaCola && !quedanNovedades) break;
    }
    return soloLectura ? "SOLO_LECTURA" : null;
  }
}

/**
 * Para la barra de estado. `ultima` es la hora del telefono de la ultima sincronizacion correcta. `pendientes` son todos los
 * registros por subir; con `correo`, `deOtros` y `pertenenciasDeOtros` dicen cuantos esperan a otra persona, y
 * `pertenenciasMias` cuantas listas de esa persona faltan (pueden estar esperando a la version de otra).
 */
export async function estadoSync(
  db: BaseTens,
  correo: string | null = null
): Promise<{ pendientes: number; deOtros: number; pertenenciasDeOtros: number; pertenenciasMias: number; ultima: string | null; servidorEn: string | null; censoEn: string | null; bajadaAMedias: boolean }> {
  const cola = await db.cola.filter((e) => e.estado === "pendiente").toArray();
  const pert = await db.pertenencias.filter((f) => f.estadoLocal === "pendiente").toArray();
  const ajeno = (x: { correo?: string }): boolean => correo !== null && x.correo !== correo.toLowerCase();
  return {
    pendientes: cola.length,
    deOtros: cola.filter(ajeno).length,
    pertenenciasDeOtros: pert.filter(ajeno).length,
    pertenenciasMias: correo === null ? 0 : pert.filter((f) => !ajeno(f)).length,
    ultima: (await leerMetaTens<string>(db, "ultima")) ?? null,
    servidorEn: (await leerMetaTens<string>(db, "servidorEn")) ?? null,
    censoEn: (await leerMetaTens<string | null>(db, "censoEn")) ?? null,
    bajadaAMedias: (await leerMetaTens<boolean>(db, "bajadaAMedias")) === true
  };
}

/** Registros que el servidor rechazo, con su motivo (`PACIENTE`, `ANULADO`…). No se reintentan. */
export async function leerRechazados(db: BaseTens): Promise<{ id: string; motivo: string }[]> {
  const cola = await db.cola.orderBy("n").filter((e) => e.estado === "rechazado").toArray();
  return cola.map((e) => ({ id: e.id, motivo: e.motivo ?? "RECHAZADO" }));
}

/** El ultimo error guardado (sobrevive a recargar la pagina), o null. */
export async function leerErrorSync(db: BaseTens): Promise<ErrorSyncTens | null> {
  return (await leerMetaTens<ErrorSyncTens>(db, "error")) ?? null;
}
