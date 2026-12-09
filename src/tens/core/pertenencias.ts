/**
 * Pertenencias del paciente (PRD §9, R27–R35): un bloc de notas por paciente que se edita con
 * historial (cada «Guardar» es una versión nueva; nada se borra) y se cierra con la entrega al egreso.
 *
 * Las reglas de forma (RUT, ítems, límites) son las MISMAS que las de Logica.gs (tensPareceRut,
 * tensItemsDeTexto, tensLimitesPertenencias); src/tens/servicio/logica.test.ts lo comprueba.
 */

export type TipoPertenencia = "VERSION" | "ENTREGA";

/** Una cosa de la lista en la entrega: si se entregó y a quién (solo parentesco o rol). */
export interface ItemEntrega {
  item: string;
  entregado: boolean;
  a: string;
}

/** Una fila de pertenencias, tal como la manda el servidor (sin el correo del autor). */
export interface PertenenciaTens {
  id: string;
  pid: string;
  cama: number;
  /** Número de versión que fijó el servidor; 0 mientras no sube. */
  version: number;
  tipo: TipoPertenencia;
  /** VERSION: la lista completa. ENTREGA: la lista que se revisó. */
  texto: string;
  entrega: ItemEntrega[];
  /** ENTREGA: quién recibe (parentesco o rol). */
  recibe: string | null;
  /** ENTREGA hecha con el paciente aún en el censo («sale hoy»). */
  anticipada: boolean;
  cerrada: boolean;
  /** id de la fila anterior que vio el teléfono; null en la primera. */
  previo: string | null;
  /** Nombre de la persona (DOTACION) que fijó el servidor; en el teléfono, el de la sesión mientras no sube. */
  autor: string;
  /** Hora del teléfono al guardar. */
  escritoEn: string;
  /** Hora del servidor al recibirla; null mientras no sube. */
  en: string | null;
}

export const LIMITES_PERTENENCIAS = { textoMax: 2000, lineasMax: 60, recibeMax: 40 } as const;

/** ¿El texto parece traer un RUT chileno? (12.345.678-5, 12345678-5, 12345678K). */
export function pareceRut(texto: string): boolean {
  return (
    /(^|[^\d.])\d{1,2}\.?\d{3}\.?\d{3}\s*[-‐‑–]\s*[\dkK](?![\dA-Za-z])/.test(texto) ||
    /(^|[^\d.])\d{1,2}\.?\d{3}\.?\d{3}[kK](?![\dA-Za-z])/.test(texto)
  );
}

/** Las cosas de la lista: una por línea, sin viñeta inicial ni líneas vacías. */
export function itemsDeTexto(texto: string): string[] {
  return texto
    .split(/\r?\n/)
    .map((l) => l.replace(/^\s*(?:[-*•·]\s*)?/, "").trim())
    .filter((l) => l !== "");
}

/** Lo que tiene de malo un texto de lista antes de guardarlo, o null si está bien. */
export function problemaTexto(texto: string): string | null {
  if (pareceRut(texto)) return "Parece un RUT. Aquí no se anotan nombres ni RUT: quítalo para poder guardar.";
  if (texto.length > LIMITES_PERTENENCIAS.textoMax) return `La lista no puede pasar de ${LIMITES_PERTENENCIAS.textoMax} caracteres.`;
  if (texto.split(/\r?\n/).length > LIMITES_PERTENENCIAS.lineasMax) return `La lista no puede pasar de ${LIMITES_PERTENENCIAS.lineasMax} líneas.`;
  return null;
}

export interface EstadoPertenencias {
  /** Filas en orden: las del servidor por versión y, al final, las propias aún sin subir. */
  cadena: PertenenciaTens[];
  /** Última fila (la que va como `previo` de la siguiente). */
  ultimo: PertenenciaTens | null;
  /** Última VERSION: la lista vigente. */
  vigente: PertenenciaTens | null;
  /** La entrega, si la hay. */
  entrega: PertenenciaTens | null;
  cerrada: boolean;
}

/** Estado de la lista de un paciente. `filas` ya filtradas por pid y sin las rechazadas. */
export function estadoPertenencias(filas: readonly PertenenciaTens[]): EstadoPertenencias {
  const subidas = filas.filter((f) => f.en !== null).sort((a, b) => a.version - b.version);
  const propias = filas.filter((f) => f.en === null).sort((a, b) => a.escritoEn.localeCompare(b.escritoEn));
  const cadena = [...subidas, ...propias];
  let vigente: PertenenciaTens | null = null;
  let entrega: PertenenciaTens | null = null;
  for (const f of cadena) {
    if (f.tipo === "VERSION") vigente = f;
    else entrega = f;
  }
  return {
    cadena,
    ultimo: cadena.at(-1) ?? null,
    vigente,
    entrega,
    cerrada: entrega !== null || cadena.some((f) => f.cerrada)
  };
}
