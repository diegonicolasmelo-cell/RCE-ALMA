/**
 * Registros vigentes: resuelve correcciones y anulaciones (PRD R12, candados de §5).
 *
 * - Cada cadena `corrige` se resuelve a su ultimo eslabon.
 * - Si dos registros corrigen al mismo, vale el de `recibidoEn` mayor; sin `recibidoEn` (aun no
 *   sube) cuenta como mas nuevo que cualquiera recibido; el empate se decide por `id` (gana el mayor).
 *   La rama perdedora queda en el historial y no suma.
 * - Si el eslabon vigente es una anulacion, la cadena entera desaparece.
 * - Decisiones conservadoras (el plan no las fija):
 *   · una correccion que apunta a un id ausente se trata como raiz (es el unico valor conocido);
 *   · un registro `anulado` sin a quien anular no queda vigente;
 *   · un ciclo de `corrige` no tiene raiz y no suma.
 */

import type { RegistroTens } from "./tipos";

function masNuevo(a: RegistroTens, b: RegistroTens): RegistroTens {
  if (a.recibidoEn !== b.recibidoEn) {
    if (a.recibidoEn === null) return a;
    if (b.recibidoEn === null) return b;
    const ta = Date.parse(a.recibidoEn);
    const tb = Date.parse(b.recibidoEn);
    if (ta !== tb) return ta > tb ? a : b;
  }
  return a.id > b.id ? a : b;
}

export function vigentes(regs: readonly RegistroTens[]): RegistroTens[] {
  const porId = new Map<string, RegistroTens>();
  for (const r of regs) porId.set(r.id, r);

  const hijos = new Map<string, RegistroTens[]>();
  const raices: RegistroTens[] = [];
  for (const r of porId.values()) {
    if (r.corrige !== null && porId.has(r.corrige) && r.corrige !== r.id) {
      const lista = hijos.get(r.corrige) ?? [];
      lista.push(r);
      hijos.set(r.corrige, lista);
    } else {
      raices.push(r);
    }
  }

  const salida: RegistroTens[] = [];
  for (const raiz of raices) {
    let actual = raiz;
    const visto = new Set<string>([actual.id]);
    for (;;) {
      const candidatos = hijos.get(actual.id);
      if (!candidatos || candidatos.length === 0) break;
      const ganador = candidatos.reduce(masNuevo);
      if (visto.has(ganador.id)) break;
      visto.add(ganador.id);
      actual = ganador;
    }
    if (!actual.anulado) salida.push(actual);
  }
  return salida;
}
