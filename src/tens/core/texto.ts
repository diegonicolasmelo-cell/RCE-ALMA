/** Nombres y formatos que usan el nucleo y las pantallas. La interfaz los toma de `ui/formato`. */

import type { ClasePerdida } from "./tipos";

export const NOMBRE_CLASE: Record<ClasePerdida, string> = {
  DIURESIS: "Diuresis",
  VOMITO: "Vómito",
  DEPOSICION: "Deposición",
  DRENAJE: "Drenaje",
  SNG: "SNG",
  OTRA: "Otra"
};

export const dos = (n: number): string => String(n).padStart(2, "0");

export function hhmm(iso: string | Date | null): string {
  if (iso === null) return "--:--";
  const d = typeof iso === "string" ? new Date(iso) : iso;
  if (!Number.isFinite(d.getTime())) return "--:--";
  return `${dos(d.getHours())}:${dos(d.getMinutes())}`;
}

/** 37.8 → «37,8». */
export function temp(t: number): string {
  return t.toFixed(1).replace(".", ",");
}

/** 2150 → «2.150». */
export function ml(n: number): string {
  return n.toLocaleString("es-CL");
}
