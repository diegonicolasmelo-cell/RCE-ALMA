/**
 * Pauta de supervisión n.º 22 · «Aspiración de secreciones por circuito cerrado» (prevención de NAVM).
 * Digitalizada el 1-dic-2026 (Diego) como COPIA FIEL de la hoja PCIAAS del hospital (Versión 0.6, vigencia mayo 2029).
 * Una evaluación = un kinesiólogo supervisado, con sus 7 requisitos Sí/No; el «Cumple» se calcula solo.
 * El supervisor es quien aplica la pauta (la sesión del celular); el RUT del paciente sale del paciente elegido.
 */
export const PAUTA_SUCCION = {
  numero: 22,
  titulo: "PAUTA DE SUPERVISIÓN MEDIDAS DE PREVENCION NAVM:",
  subtitulo: "“ASPIRACIÓN DE SECRECIONES POR CIRCUITO CERRADO”",
  objetivo: "Supervisar la correcta aspiración de secreciones con circuito cerrado.",
  instruccion: "Marque Si o No, según cumple o no el aspecto observado.",
  servicio: "UCI Adulto",
  estamento: "Kinesiólogo",
  pagina: "Página 26 de 36",
  version: "Versión 0.6",
  codigo: "PCIAAS",
  vigencia: "Fecha de Vigencia: Mayo 2029",
  encabezado1: "HOSPITAL SAN PABLO COQUIMBO",
  encabezado2: "PAUTAS DE SUPERVISION MEDIDAS PREVENTIVAS IAAS",
  requisitos: [
    "Realiza higiene de manos.",
    "Se instala EPP.",
    "Pre oxigena al paciente.",
    "Introduce la sonda sin aspirar y retirar en forma rotatoria, no demorando más de cinco segundos en cada repetición.",
    "Realizar lavado de la sonda de aspiración utilizando suero y jeringa de primer uso.",
    "Realiza retiro de EPP.",
    "Se higieniza las manos."
  ],
  /** Evaluaciones por carilla (las 4 columnas Sí / No de la hoja). */
  porHoja: 4
} as const;

export const N_REQUISITOS_SUCCION = PAUTA_SUCCION.requisitos.length;

/** Cumple si TODOS los requisitos están en «Sí». Con alguno sin responder no hay veredicto. */
export function cumpleSuccion(resp: readonly (boolean | null)[]): boolean | null {
  if (resp.length !== N_REQUISITOS_SUCCION || resp.some((r) => r === null)) return null;
  return resp.every((r) => r === true);
}

/** Respuestas ⇄ texto compacto para viajar al RCE («1,1,0,1,1,1,1»). */
export const respuestasATexto = (resp: readonly boolean[]): string => resp.map((r) => (r ? "1" : "0")).join(",");
export function respuestasDeTexto(t: string): (boolean | null)[] {
  const p = String(t ?? "").split(",");
  return Array.from({ length: N_REQUISITOS_SUCCION }, (_, i) => (p[i] === "1" ? true : p[i] === "0" ? false : null));
}

export interface ResumenSuccion { readonly total: number; readonly cumplen: number; readonly noCumplen: number; readonly porcentaje: number | null }
/** El cuadro final de la hoja: pautas aplicadas (a), que cumplen (b), que no cumplen (c) y % (b/a×100). */
export function resumenSuccion(cumple: readonly (boolean | null)[]): ResumenSuccion {
  const v = cumple.filter((c): c is boolean => c !== null);
  const b = v.filter(Boolean).length;
  return { total: v.length, cumplen: b, noCumplen: v.length - b, porcentaje: v.length ? Math.round((b / v.length) * 1000) / 10 : null };
}
