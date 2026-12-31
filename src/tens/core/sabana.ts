/**
 * Sábana de un turno: las horas de control en columnas y los ítems guardados en filas. Sale del bloque del resumen
 * para ALMA (`resumenAlma`), así que cuenta lo mismo y sus totales cuadran.
 */

import type { BloqueAlma, PerdidaAlma } from "./resumen";
import { ml, temp } from "./texto";

export interface FilaSabana {
  nombre: string;
  unidad: string;
  /** Total del turno, o máxima y mínima. */
  resumen: string | null;
  /** Una por hora; "" si no hay dato. */
  celdas: string[];
}
export interface Sabana { horas: Date[]; filas: FilaSabana[] }

/** Los controles se juntan por minuto: es lo que se ve en la hora. */
export const minutoDe = (t: Date): number => Math.floor(t.getTime() / 60_000);

type Punto = { t: Date; texto: string };

export function sabana(b: BloqueAlma, observaciones: readonly Punto[] = []): Sabana {
  const dePerdida = (p: PerdidaAlma): Punto[] => [
    ...p.mediciones.map((m) => ({ t: m.t, texto: ml(m.ml) })),
    ...p.sinMedir.map((m) => ({ t: m.t, texto: m.texto }))
  ];
  const total = (p: PerdidaAlma): string | null => (p.mediciones.length > 0 ? `Total ${ml(p.total)}` : null);
  const items: { nombre: string; unidad: string; resumen: string | null; puntos: readonly Punto[] }[] = [
    {
      nombre: "Temperatura", unidad: "°C",
      resumen: b.tMax !== null && b.tMin !== null ? `Máx ${temp(b.tMax)} · mín ${temp(b.tMin)}` : null,
      puntos: b.temperaturas.map((x) => ({ t: x.t, texto: temp(x.tempC) }))
    },
    { nombre: "Diuresis", unidad: "mL", resumen: total(b.diuresis), puntos: dePerdida(b.diuresis) },
    ...b.otras.map((o) => ({ nombre: o.nombre, unidad: "mL", resumen: total(o), puntos: dePerdida(o) })),
    ...(observaciones.length > 0 ? [{ nombre: "Observación", unidad: "", resumen: null, puntos: observaciones }] : [])
  ];
  const minutos = [...new Set(items.flatMap((i) => i.puntos.map((p) => minutoDe(p.t))))].sort((x, y) => x - y);
  return {
    horas: minutos.map((m) => new Date(m * 60_000)),
    filas: items.map(({ puntos, ...i }) => ({
      ...i,
      celdas: minutos.map((m) => puntos.filter((p) => minutoDe(p.t) === m).map((p) => p.texto).join(" / "))
    }))
  };
}
