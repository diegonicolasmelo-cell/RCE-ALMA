/**
 * Frescura de un total (PRD R8, O5): hasta que hora hay datos sincronizados y si el total puede
 * estar incompleto. Registros propios sin subir mandan sobre la falta de novedades.
 */

export interface Frescura { hasta: string | null; incompleto: boolean; motivo: "PENDIENTES" | "SIN_NOVEDADES" | null }

export function frescura(
  pendientesPropios: number,
  ultimaSincronizacion: string | null,
  ahora: Date,
  minutosTolerancia = 5
): Frescura {
  const hasta = ultimaSincronizacion;
  if (pendientesPropios > 0) return { hasta, incompleto: true, motivo: "PENDIENTES" };
  const t = ultimaSincronizacion === null ? NaN : Date.parse(ultimaSincronizacion);
  // Sin sincronizacion conocida (o ilegible) no hay como fiarse: se marca incompleto.
  if (!(ahora.getTime() - t <= minutosTolerancia * 60_000)) return { hasta, incompleto: true, motivo: "SIN_NOVEDADES" };
  return { hasta, incompleto: false, motivo: null };
}
