/**
 * Los nombres de los pacientes para las pantallas de TENS dentro de Kaptus (R4). Viven SOLO en la memoria de la app (zustand
 * sin persistencia): ni la base del teléfono ni el servicio de TENS los reciben. Llegan de `historias`, con el interruptor
 * KAPTUS_NOMBRES_CELULAR del RCE.
 */
import { create } from "zustand";

type Obj = Record<string, unknown>;
const lista = (x: unknown): Obj[] => (Array.isArray(x) ? x.filter((y): y is Obj => typeof y === "object" && y !== null) : []);

/**
 * Une `pacientes` (cama → nombre) con el `censo` DE LA MISMA respuesta (cama → pid): así un nombre nunca queda en quien dejó
 * la cama. Una cama libre o sin pid no da nombre.
 */
export function nombresPorPid(resp: unknown): Map<string, string> {
  const r = (typeof resp === "object" && resp !== null ? resp : {}) as Obj;
  const pidDe = new Map(lista(r["censo"]).filter((c) => c["ocupada"] === true && typeof c["pid"] === "string" && c["pid"] !== "").map((c) => [Number(c["cama"]), c["pid"] as string]));
  const nombres = new Map<string, string>();
  for (const p of lista(r["pacientes"])) {
    const pid = pidDe.get(Number(p["cama"]));
    const nombre = typeof p["nombre"] === "string" ? p["nombre"].trim() : "";
    if (pid !== undefined && nombre !== "") nombres.set(pid, nombre);
  }
  return nombres;
}

interface EstadoNombres {
  porPid: ReadonlyMap<string, string>;
  poner: (porPid: ReadonlyMap<string, string>) => void;
  vaciar: () => void;
}

export const useNombresTens = create<EstadoNombres>((set) => ({
  porPid: new Map(),
  poner: (porPid) => set({ porPid }),
  vaciar: () => set({ porPid: new Map() })
}));
