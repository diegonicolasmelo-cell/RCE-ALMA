/**
 * Ronda de equipos (Diego, 22/23-nov-2026): quien toma las salas de atrás recorre cama por cama y
 * revisa el ventilador y los equipos de la sala, y las fechas de etiqueta de HME, TrachCare y HEPA.
 * Lo que encuentra le aparece en la campana a quien tiene esa cama, hasta que se resuelve. La ronda
 * confirma la fecha que se VE en la etiqueta: si alguien cambió el filtro y no lo anotó, la ronda
 * corrige la fecha y deja de aparecer vencido.
 */

import { periodoDe } from "./estadistica";
import { ETIQUETA_ELEMENTO, elementoDeCambio, fechaEtiquetaAhora, filtrosPorCambiar, vigenciaFiltros } from "./filtros";
import type { ContextoFiltros, ElementoCircuito, VigenciaFiltro } from "./filtros";
import type { EventoClinico, HallazgoRonda } from "./tipos";
import { turnoDe } from "./turnos";

type Ronda = Extract<EventoClinico, { tipo: "RONDA_EQUIPOS" }>;

const ddmm = (ymd: string | null): string => (ymd ? `${ymd.slice(8, 10)}-${ymd.slice(5, 7)}` : "");

function rondasDelTurno(eventos: readonly EventoClinico[], ahora: Date): readonly Ronda[] {
  const t = periodoDe("TURNO", ahora);
  return eventos.filter((e): e is Ronda => e.tipo === "RONDA_EQUIPOS" && Date.parse(e.registradoEn) >= t.desde.getTime() && Date.parse(e.registradoEn) < t.hasta.getTime());
}

/** La última ronda de esta cama en el turno de ahora, o null. */
export function rondaDelTurno(eventos: readonly EventoClinico[], ahora: Date): Ronda | null {
  return rondasDelTurno(eventos, ahora).slice().sort((a, b) => a.registradoEn.localeCompare(b.registradoEn)).pop() ?? null;
}

/** Lo que la ronda debería anotar solo: filtros vencidos o que vencen hoy. */
export function hallazgosSugeridos(eventos: readonly EventoClinico[], ahora: Date, ctx?: ContextoFiltros): readonly HallazgoRonda[] {
  return filtrosPorCambiar(eventos, ahora, ctx).map((f) => ({
    elemento: f.elemento,
    texto: `${ETIQUETA_ELEMENTO[f.elemento]} ${f.estado === "VENCIDO" ? "vencido" : "vence hoy"}${f.cambiadoEn ? ` (etiqueta ${ddmm(f.cambiadoEn)})` : ""}`
  }));
}

/**
 * Hallazgos de la última ronda del turno que siguen abiertos: los de un filtro se cierran solos
 * cuando alguien anota ese cambio DESPUÉS de la ronda; el resto queda hasta que termina el turno.
 */
export function hallazgosPendientes(eventos: readonly EventoClinico[], ahora: Date): { readonly ronda: Ronda; readonly hallazgos: readonly HallazgoRonda[] } | null {
  const r = rondaDelTurno(eventos, ahora);
  if (!r) return null;
  const abiertosDe = (x: Ronda): readonly HallazgoRonda[] => x.hallazgos.filter((h) => !h.elemento || !eventos.some((e) => elementoDeCambio(e) === h.elemento && e.registradoEn > x.registradoEn));
  // «Sigue igual» después de una revisión completa no resuelve lo que ella encontró (30-dic-2026).
  const completa = r.completa ? undefined : rondasDelTurno(eventos, ahora).filter((x) => x.completa).sort((a, b) => a.registradoEn.localeCompare(b.registradoEn)).pop();
  const previos = completa ? abiertosDe(completa) : [];
  const abiertos = [...previos, ...abiertosDe(r).filter((h) => !previos.some((p) => (h.elemento ? p.elemento === h.elemento : p.texto === h.texto)))];
  return abiertos.length ? { ronda: r, hallazgos: abiertos } : null;
}

// --- Revisión obligatoria del turno noche (Manuel, 30-dic-2026): docs/prd/PRD_EQUIPOS_TURNO_NOCHE.md ---

export type RespuestaFiltro = { readonly tipo: "COINCIDE" } | { readonly tipo: "FECHA"; readonly fecha: string } | { readonly tipo: "NO_SE_VE" };
export type RespuestasFiltros = Partial<Record<ElementoCircuito, RespuestaFiltro>>;

/** ¿Falta la revisión de equipos de esta noche? Vale cualquier ronda completa del turno, no solo la última. */
export function exigeRevision(eventos: readonly EventoClinico[], ahora: Date): boolean {
  return turnoDe(ahora).tipo === "NOCHE" && !rondasDelTurno(eventos, ahora).some((r) => r.completa === true);
}

/** Los filtros cuya fecha hay que mirar: los que corresponden a este paciente y se cambian (no los de toda la estadía). */
export function filtrosPorRevisar(eventos: readonly EventoClinico[], ahora: Date, ctx: ContextoFiltros): readonly VigenciaFiltro[] {
  return vigenciaFiltros(eventos, ahora, ctx).filter((v) => v.estado !== "NO_APLICA" && v.estado !== "POR_ESTADIA");
}

/** Lo que falta o está mal en una respuesta, o null si sirve. */
export function problemaRespuesta(v: VigenciaFiltro, r: RespuestaFiltro | undefined, ahora: Date): string | null {
  const nombre = ETIQUETA_ELEMENTO[v.elemento];
  if (!r || (r.tipo === "COINCIDE" && !v.cambiadoEn)) return `Falta: ${nombre}.`;
  if (r.tipo !== "FECHA") return null;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(r.fecha)) return `Falta la fecha: ${nombre}.`;
  if (r.fecha > fechaEtiquetaAhora(ahora)) return `La fecha no puede ser posterior a la de hoy: ${nombre}.`;
  // Un filtro dura días: más de dos meses es un año o un mes mal escrito.
  return ahora.getTime() - Date.parse(r.fecha) > 60 * 86_400_000 ? `Revisa el mes y el año: ${nombre}.` : null;
}

/** Las fechas que cambian respecto de lo anotado. */
export function fechasCorregidas(vig: readonly VigenciaFiltro[], r: RespuestasFiltros): readonly { readonly elemento: ElementoCircuito; readonly fecha: string }[] {
  return vig.flatMap((v) => {
    const x = r[v.elemento];
    return x?.tipo === "FECHA" && x.fecha !== v.cambiadoEn ? [{ elemento: v.elemento, fecha: x.fecha }] : [];
  });
}

/** Un hallazgo por cada etiqueta que falta o no se lee: queda en la campana hasta que se anote el cambio. */
export function hallazgosNoSeVe(r: RespuestasFiltros): readonly HallazgoRonda[] {
  return (Object.keys(r) as ElementoCircuito[]).filter((el) => r[el]?.tipo === "NO_SE_VE")
    .map((elemento) => ({ elemento, texto: `${ETIQUETA_ELEMENTO[elemento]}: no se ve la fecha, revisar o cambiar` }));
}
