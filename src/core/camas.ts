import type { Episodio } from "./tipos";

type EpCama = Pick<Episodio, "id" | "cama" | "ingresadoEn" | "pidRce">;

/** El vinculo con el RCE; el de un `rce-<pid>` se lee de su id (como en reflejo-rce). */
const pidDe = (e: EpCama): string => e.pidRce || (e.id.startsWith("rce-") ? e.id.slice(4) : "");
/** La misma ventana que usa el reflejo del RCE para decir que dos ingresos son el mismo. */
const VENTANA_MISMO_INGRESO_MS = 36 * 3600 * 1000;

/**
 * Dos episodios activos en la misma cama son el MISMO paciente si comparten el vinculo con el RCE o, si a
 * alguno le falta, si sus ingresos calzan (± 36 h, o alguno sin hora de ingreso): el mismo criterio con que el
 * reflejo del RCE arma sus DUPLICADOS. Con vinculos distintos, o ingresos lejanos, son pacientes distintos.
 */
export function mismoPaciente(a: EpCama, b: EpCama): boolean {
  if (a.cama !== b.cama) return false;
  const pa = pidDe(a);
  const pb = pidDe(b);
  if (pa && pb) return pa === pb;
  if (!a.ingresadoEn || !b.ingresadoEn) return true;
  return Math.abs(Date.parse(a.ingresadoEn) - Date.parse(b.ingresadoEn)) <= VENTANA_MISMO_INGRESO_MS;
}

/** Lo que se muestra de una cama: un episodio y sus registros. */
export interface RegistrosCama<E extends EpCama, C, V, A> {
  readonly ep: E;
  readonly controles: readonly C[];
  readonly eventos: readonly V[];
  readonly apks?: readonly A[];
}

/** Una cama ya juntada: `ep` es el episodio que recibe lo nuevo; `juntados`, los ids de todos los del paciente. */
export type CamaJuntada<E extends EpCama, C, V, A> = RegistrosCama<E, C, V, A> & { readonly juntados: readonly string[] };

const porHora = <T extends { registradoEn: string }>(l: readonly T[]): T[] => [...l].sort((a, b) => a.registradoEn.localeCompare(b.registradoEn));

/**
 * Un paciente por cama, con TODOS sus registros (6-dic-2026). Si un paciente quedo con dos episodios activos en su
 * cama y los dos tienen controles (el reflejo del RCE solo cierra el vacio), la hoja de registro lo mostraba dos
 * veces, con los controles repartidos («un 14 con 10:46 y 19:48, y otro 14 con 16:38»). Ahora:
 *  · en cada cama manda el ingreso mas reciente; un episodio de OTRO paciente en esa cama (uno viejo que nadie
 *    egreso) no se muestra ni se mezcla;
 *  · los episodios del mismo paciente se juntan: controles, eventos y APK de todos, en orden de hora;
 *  · el que recibe lo nuevo es el de mas registros (a igualdad, el original y no el `rce-<pid>`), el mismo que
 *    deja el reflejo del RCE. No se borra ni se mueve ningun registro: se juntan al mostrarlos.
 * Conserva el orden de entrada (por cama).
 */
export function juntarPorCama<E extends EpCama, C extends { registradoEn: string }, V extends { registradoEn: string }, A extends { registradoEn: string }>(
  filas: readonly RegistrosCama<E, C, V, A>[]
): CamaJuntada<E, C, V, A>[] {
  const porCama = new Map<string, RegistrosCama<E, C, V, A>[]>();
  for (const f of filas) porCama.set(f.ep.cama, [...(porCama.get(f.ep.cama) ?? []), f]);
  const salida: CamaJuntada<E, C, V, A>[] = [];
  for (const f of filas) {
    const grupo0 = porCama.get(f.ep.cama)!;
    // Cada cama sale una vez, en la posicion de su primer episodio.
    if (grupo0[0] !== f) continue;
    if (grupo0.length === 1) { salida.push({ ...f, juntados: [f.ep.id] }); continue; }
    // El ingreso mas reciente manda (a igual ingreso, el ultimo de la lista); se le suman los del mismo paciente.
    const actual = grupo0.reduce((m, x) => ((x.ep.ingresadoEn ?? "") >= (m.ep.ingresadoEn ?? "") ? x : m));
    const grupo = grupo0.filter((x) => x === actual || mismoPaciente(actual.ep, x.ep));
    const n = (x: RegistrosCama<E, C, V, A>): number => x.controles.length + (x.apks?.length ?? 0) + x.eventos.length;
    const principal = [...grupo].sort((x, y) => (n(y) - n(x)) || (Number(x.ep.id.startsWith("rce-")) - Number(y.ep.id.startsWith("rce-"))) || (x.ep.ingresadoEn ?? "").localeCompare(y.ep.ingresadoEn ?? ""))[0]!;
    const apks = grupo.some((x) => x.apks) ? porHora(grupo.flatMap((x) => x.apks ?? [])) : undefined;
    salida.push({
      ep: principal.ep,
      controles: porHora(grupo.flatMap((x) => x.controles)),
      eventos: porHora(grupo.flatMap((x) => x.eventos)),
      ...(apks ? { apks } : {}),
      juntados: grupo.map((x) => x.ep.id)
    });
  }
  return salida;
}

/** Camas con mas de un episodio activo: un ingreso duplicado que conviene cerrar en la estacion. */
export function camasDuplicadas(episodios: readonly Pick<Episodio, "cama">[]): string[] {
  const n = new Map<string, number>();
  for (const e of episodios) n.set(e.cama, (n.get(e.cama) ?? 0) + 1);
  return [...n].filter(([, k]) => k > 1).map(([c]) => c);
}
