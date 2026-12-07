/**
 * Catálogo de las 21 pautas PCIAAS v0.6 que usa la UCIA (PRD_PAUTAS_IAAS.md).
 *
 * `catalogo.json` NO se escribe a mano: lo genera `scripts/pautas/catalogo.py` desde el PDF original
 * («Pautas de supervisión PCIAAS V 0.6»). Trae los textos EXACTOS del papel y la posición de cada casilla
 * (en puntos PDF, hoja carta 612×792) para escribir encima de la página original al imprimir.
 * El servidor (svc_pautas.gs del RCE) tiene una copia de lo mínimo: requisitos por pauta y si admite N/A.
 */
import datos from "./catalogo.json";
import type { PautaAplicada, Respuesta } from "./tipos";

export type IdCampo = "supervisado" | "estamento" | "paciente" | "fecha" | "producto";

export interface Columna { readonly obs: number; readonly op: Respuesta; readonly x0: number; readonly x1: number }
export interface Franja { readonly y0: number; readonly y1: number }
export interface CampoHoja extends Franja { readonly id: IdCampo; readonly etiqueta: string }
export interface Requisito extends Franja { readonly texto: string; readonly seccion?: string }
export interface Punto { readonly x: number; readonly y: number }

export interface Pauta {
  readonly pagina: number;
  /** Número de la pauta dentro del documento (el «22.» del título); el de Jarol es la PÁGINA. */
  readonly numero: number;
  readonly grupo: string;
  readonly titulo: readonly string[];
  readonly instrucciones: string;
  /** Observaciones (columnas) que caben en una hoja de papel. */
  readonly nObs: number;
  readonly opciones: readonly Respuesta[];
  readonly columnas: readonly Columna[];
  readonly obsX: readonly (readonly [number, number])[];
  readonly campos: readonly CampoHoja[];
  readonly requisitos: readonly Requisito[];
  readonly cumple: Franja;
  readonly servicio: Punto | null;
  readonly supervisor: Punto | null;
  readonly resumen: { readonly x0: number; readonly x1: number; readonly filas: readonly (readonly [number, number])[] };
  readonly nota: { readonly titulo: string; readonly items: readonly string[] } | null;
}

export const CATALOGO = datos as unknown as { readonly version: string; readonly fuente: string; readonly ancho: number; readonly alto: number; readonly pautas: readonly Pauta[] };
export const PAUTAS: readonly Pauta[] = CATALOGO.pautas;
export const VERSION_PCIAAS = CATALOGO.version;

export function pautaDe(pagina: number): Pauta | undefined {
  return PAUTAS.find((p) => p.pagina === pagina);
}

/** Nombre corto para listas: lo que va entre comillas en el título («RETIRO EPP» → «Retiro EPP»). */
export function nombreCorto(p: Pauta): string {
  const t = p.titulo.join(" ");
  const m = /[“"]([^”"]+)[”"]/.exec(t);
  const base = (m ? m[1]! : t.replace(/^\d+\.\s*PAUTA DE SUPERVISIÓN\s*/i, "")).trim().replace(/\.$/, "");
  const minus = base.toLocaleLowerCase("es-CL");
  const frase = minus.charAt(0).toLocaleUpperCase("es-CL") + minus.slice(1);
  // Siglas que deben quedar en mayúscula.
  return frase.replace(/\b(epp|cvc|cup|dve|tot|navm|reas)\b/gi, (x) => x.toUpperCase()).replace(/clostridioides difficile/i, "C. difficile");
}

/** Lo que pide la pauta antes de los requisitos. */
export function pide(p: Pauta, campo: IdCampo): boolean {
  return p.campos.some((c) => c.id === campo);
}

/** «Cumple»: todos los requisitos que aplican en Sí. Con alguno sin responder, o todos N/A, no hay veredicto. */
export function cumplePauta(resp: readonly (Respuesta | null)[], n: number): boolean | null {
  if (resp.length !== n || resp.some((r) => r === null)) return null;
  const aplican = resp.filter((r) => r !== "NA");
  if (aplican.length === 0) return null;
  return aplican.every((r) => r === "S");
}

export interface Resumen { readonly a: number; readonly b: number; readonly c: number; readonly pct: number | null }
/** El cuadro del papel: aplicadas (a), cumplen (b), no cumplen (c) y % (b/a)·100. Sin anuladas ni sin veredicto. */
export function resumen(items: readonly PautaAplicada[]): Resumen {
  const v = items.filter((x) => !x.anulada && (x.cumple === "SI" || x.cumple === "NO"));
  const b = v.filter((x) => x.cumple === "SI").length;
  return { a: v.length, b, c: v.length - b, pct: v.length ? Math.round((b / v.length) * 1000) / 10 : null };
}

/** Estamentos (Diego, 7-dic-2026). */
export const ESTAMENTOS = ["Enfermería", "TENS", "Kinesiología", "Médico", "Médico becado", "Auxiliar", "Fonoaudiología", "Terapia ocupacional", "Nutricionista"] as const;

/** Grupos en el orden del documento. */
export function porGrupo(): { readonly grupo: string; readonly pautas: readonly Pauta[] }[] {
  const out: { grupo: string; pautas: Pauta[] }[] = [];
  for (const p of PAUTAS) {
    const g = out.find((x) => x.grupo === p.grupo);
    if (g) g.pautas.push(p);
    else out.push({ grupo: p.grupo, pautas: [p] });
  }
  return out;
}

/**
 * Hojas de papel de un mes: por pauta y por quién la aplicó (el SUPERVISOR de la hoja), de a `nObs` columnas,
 * en orden de fecha. El cuadro de resumen de cada hoja cuenta lo de esa hoja, como se hace a mano.
 */
export interface HojaImpresa { readonly pauta: Pauta; readonly supervisor: string; readonly obs: readonly PautaAplicada[] }
export function armarHojas(items: readonly PautaAplicada[]): HojaImpresa[] {
  const hojas: HojaImpresa[] = [];
  const vigentes = items.filter((x) => !x.anulada);
  for (const p of PAUTAS) {
    const deEsta = vigentes.filter((x) => x.pagina === p.pagina);
    const supervisores = [...new Set(deEsta.map((x) => x.aplico))];
    for (const s of supervisores) {
      const lista = deEsta.filter((x) => x.aplico === s).sort((a, b) => (a.fecha + a.registrado).localeCompare(b.fecha + b.registrado));
      for (let i = 0; i < lista.length; i += p.nObs) hojas.push({ pauta: p, supervisor: s, obs: lista.slice(i, i + p.nObs) });
    }
  }
  return hojas;
}

/** «2026-12-07» → «07-12-2026», como se escribe a mano en la hoja. */
export function fechaHoja(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${m[3]}-${m[2]}-${m[1]}` : iso;
}
