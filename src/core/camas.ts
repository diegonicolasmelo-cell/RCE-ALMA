import type { Episodio } from "./tipos";

/**
 * Un paciente por cama. Si la copia del celular trae dos episodios activos en la misma cama
 * (un ingreso duplicado), se queda con el de ingreso mas reciente; a igual ingreso, con el
 * ultimo de la lista. Asi la lista de camas y «Guardar y siguiente / anterior» recorren las
 * mismas camas: antes la lista mostraba una tarjeta por cama, pero «siguiente» pasaba por el
 * duplicado y volvia a mostrar al mismo paciente.
 * Conserva el orden de entrada.
 */
export function unEpisodioPorCama<T extends Pick<Episodio, "cama" | "ingresadoEn">>(episodios: readonly T[]): T[] {
  const elegido = new Map<string, T>();
  for (const e of episodios) {
    const previo = elegido.get(e.cama);
    if (!previo || (e.ingresadoEn ?? "") >= (previo.ingresadoEn ?? "")) elegido.set(e.cama, e);
  }
  const quedan = new Set(elegido.values());
  return episodios.filter((e) => quedan.has(e));
}

/** Camas con mas de un episodio activo: un ingreso duplicado que hay que revisar en la estacion. */
export function camasDuplicadas(episodios: readonly Pick<Episodio, "cama">[]): string[] {
  const n = new Map<string, number>();
  for (const e of episodios) n.set(e.cama, (n.get(e.cama) ?? 0) + 1);
  return [...n].filter(([, k]) => k > 1).map(([c]) => c);
}
