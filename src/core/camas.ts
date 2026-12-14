import type { Episodio } from "./tipos";

type EpCama = Pick<Episodio, "id" | "cama" | "ingresadoEn" | "pidRce">;

/** El vinculo con el RCE; el de un `rce-<pid>` se lee de su id (como en reflejo-rce). */
const pidDe = (e: EpCama): string => e.pidRce || (e.id.startsWith("rce-") ? e.id.slice(4) : "");

/**
 * Dos episodios activos en la misma cama son el MISMO paciente solo si comparten el vinculo con el RCE (que compara el
 * RUT o el codigo). Que hayan ingresado a horas parecidas no lo dice (13-dic-2026): si a alguno le falta el vinculo, no
 * se sabe, y la tarjeta lo pregunta.
 */
export function mismoPaciente(a: EpCama, b: EpCama): boolean {
  return a.cama === b.cama && pidDe(a) !== "" && pidDe(a) === pidDe(b);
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
 *  · un episodio vinculado a OTRO paciente del RCE que el del ingreso mas reciente (uno viejo que nadie egreso) no se
 *    muestra ni se mezcla;
 *  · uno sin vinculo no se sabe de quien es (13-dic-2026): sale aparte, con sus propios registros, hasta que el RCE lo
 *    reconozca por RUT o codigo o alguien responda la pregunta. Asi nada se mezcla y nada desaparece. Los de una
 *    misma cama salen por orden de ingreso (el mas reciente, al final);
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
    // De los vinculados manda el ingreso mas reciente (a igual ingreso, el ultimo de la lista), con los de su paciente.
    const ing = (x: RegistrosCama<E, C, V, A>): string => x.ep.ingresadoEn ?? "";
    const vinculados = grupo0.filter((x) => pidDe(x.ep) !== "");
    const actual = vinculados.length ? vinculados.reduce((m, x) => (ing(x) >= ing(m) ? x : m)) : null;
    const grupos = grupo0.filter((x) => pidDe(x.ep) === "").map((x) => [x]);
    if (actual) grupos.push(vinculados.filter((x) => mismoPaciente(actual.ep, x.ep)));
    const reciente = (g: readonly RegistrosCama<E, C, V, A>[]): string => g.reduce((m, x) => (ing(x) > m ? ing(x) : m), "");
    grupos.sort((a, b) => reciente(a).localeCompare(reciente(b)));
    const n = (x: RegistrosCama<E, C, V, A>): number => x.controles.length + (x.apks?.length ?? 0) + x.eventos.length;
    for (const grupo of grupos) {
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
  }
  return salida;
}

/** «· ingreso 13-12 09:05» si su cama tiene mas de una tarjeta (no se sabe si son el mismo paciente); si no, vacio. */
export function distingueIngreso(ep: Pick<Episodio, "cama" | "ingresadoEn">, todos: readonly Pick<Episodio, "cama">[]): string {
  if (todos.filter((e) => e.cama === ep.cama).length < 2) return "";
  if (!ep.ingresadoEn) return " · ingreso sin hora";
  const d = new Date(ep.ingresadoEn);
  const p = (x: number): string => String(x).padStart(2, "0");
  return ` · ingreso ${p(d.getDate())}-${p(d.getMonth() + 1)} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** Camas con mas de un episodio activo: un ingreso duplicado que conviene cerrar en la estacion. */
export function camasDuplicadas(episodios: readonly Pick<Episodio, "cama">[]): string[] {
  const n = new Map<string, number>();
  for (const e of episodios) n.set(e.cama, (n.get(e.cama) ?? 0) + 1);
  return [...n].filter(([, k]) => k > 1).map(([c]) => c);
}
