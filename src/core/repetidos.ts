/**
 * Controles repetidos (8-dic-2026, Álvaro: el mismo control de las 07:12 cinco veces en la hoja de registro).
 * Un toque doble a «Guardar» en un celular lento guardaba el mismo control varias veces, cada uno con su id: el
 * servidor no los podía reconocer. Un repetido es el MISMO contenido, del mismo autor, a la misma hora del mismo
 * paciente, guardado a menos de 10 minutos del otro. Dos controles iguales a horas distintas no son repetidos.
 */
import type { Control } from "./tipos";

const VENTANA_MS = 10 * 60 * 1000;

/** JSON con las llaves ordenadas en todos los niveles: el mismo contenido da el mismo texto. */
function canonico(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canonico).join(",")}]`;
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    return `{${Object.keys(o).filter((k) => o[k] !== undefined).sort().map((k) => `${JSON.stringify(k)}:${canonico(o[k])}`).join(",")}}`;
  }
  return JSON.stringify(v) ?? "null";
}

function firma(c: Control): string {
  const { id: _id, numero: _n, registradoEn: _r, ...resto } = c;
  return canonico(resto);
}

/** `b` es una copia de `a` guardada por un toque de más. */
export function esControlRepetido(a: Control, b: Control): boolean {
  if (a.id === b.id || a.episodioId !== b.episodioId || a.hora !== b.hora || a.rutAutor !== b.rutAutor) return false;
  if (Math.abs(Date.parse(a.registradoEn) - Date.parse(b.registradoEn)) > VENTANA_MS) return false;
  return firma(a) === firma(b);
}

/** La lista sin las copias (queda la primera guardada). Mantiene el orden recibido. */
export function sinControlesRepetidos<C extends Control>(controles: readonly C[]): C[] {
  const quedan: C[] = [];
  const porOrden = [...controles].sort((x, y) => x.registradoEn.localeCompare(y.registradoEn));
  const fuera = new Set<string>();
  for (const c of porOrden) {
    if (quedan.some((q) => esControlRepetido(q, c))) fuera.add(c.id);
    else quedan.push(c);
  }
  return fuera.size ? controles.filter((c) => !fuera.has(c.id)) : [...controles];
}
