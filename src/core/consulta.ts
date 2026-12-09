/**
 * Consulta por cama (6-dic-2026, perfil médico y kinesiología): exámenes con su tendencia y orden de las camas según el
 * residente a cargo. Funciones puras: la pantalla solo dibuja lo que salga de aquí.
 */
import type { EventoClinico } from "./tipos";
import type { TomaExamen } from "./entrega";

/** Las filas de «Exámenes»: [clave, etiqueta, unidad, decimales, fuera de rango]. */
export const FILAS_EXAMEN: readonly (readonly [string, string, string, number, (x: number) => boolean])[] = [
  ["ph", "pH", "", 2, (x) => x < 7.3 || x > 7.5], ["paco2", "PaCO₂", "mmHg", 1, (x) => x > 50], ["pao2", "PaO₂", "mmHg", 0, (x) => x < 60],
  ["hco3", "HCO₃⁻", "mEq/L", 1, () => false], ["eb", "EB", "mEq/L", 1, () => false], ["sao2", "SaO₂", "%", 0, (x) => x < 90],
  ["fio2", "FiO₂", "%", 0, () => false], ["pafi", "PaFi", "", 0, (x) => x < 200], ["lact", "Lactato", "mmol/L", 1, (x) => x > 2],
  ["hb", "Hb", "g/dL", 1, (x) => x < 7], ["hto", "Hto", "%", 1, () => false], ["leuco", "Leucocitos", "x10³/µL", 1, () => false],
  ["plaq", "Plaquetas", "x10³/µL", 0, (x) => (x > 1000 ? x < 100000 : x < 100)], ["pcr", "PCR", "mg/L", 0, () => false],
  ["inr", "INR", "", 2, () => false], ["k", "K⁺", "mEq/L", 1, (x) => x < 3.5 || x > 5.5], ["na", "Na⁺", "mEq/L", 0, (x) => x < 130 || x > 150],
  ["glic", "Glicemia", "mg/dL", 0, () => false]
];

const p2 = (n: number): string => String(n).padStart(2, "0");

/** Los gases anotados en el celular (evaluación GSA) como tomas, con su fecha y hora local. */
export function tomasDelCelular(eventos: readonly EventoClinico[]): TomaExamen[] {
  const out: TomaExamen[] = [];
  for (const e of eventos) {
    if (e.tipo !== "EVALUACION_PUNTUAL" || e.escala !== "GSA") continue;
    const d = new Date(e.realizadaEn ?? e.registradoEn);
    const v: Record<string, number> = {};
    for (const [k, x] of Object.entries(e.valores as Record<string, unknown>)) if (typeof x === "number" && Number.isFinite(x)) v[k] = x;
    if (Object.keys(v).length) out.push({ fecha: `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`, hora: `${p2(d.getHours())}:${p2(d.getMinutes())}`, origen: "celular", v });
  }
  return out;
}

/**
 * Todas las tomas de la estadía, de la más antigua a la más nueva. Una toma del RCE y otra del celular con la misma
 * fecha, hora y valores son el mismo examen (se anotó en los dos lados): queda una sola, la del RCE.
 */
export function unirTomas(rce: readonly TomaExamen[], celular: readonly TomaExamen[]): TomaExamen[] {
  const firma = (t: TomaExamen): string => `${t.fecha} ${t.hora} ${Object.keys(t.v).sort().map((k) => `${k}=${t.v[k]}`).join(",")}`;
  const vistos = new Set(rce.map(firma));
  return [...rce, ...celular.filter((t) => !vistos.has(firma(t)))].sort((a, b) => (a.fecha + a.hora).localeCompare(b.fecha + b.hora));
}

/** La dirección del cambio respecto de la toma anterior con dato: «↑», «↓» o «». */
export function flechaExamen(vals: readonly (number | null)[], i: number): string {
  const x = vals[i];
  if (x === null || x === undefined) return "";
  for (let j = i - 1; j >= 0; j--) { const a = vals[j]; if (a !== null && a !== undefined) return x > a ? "↑" : x < a ? "↓" : ""; }
  return "";
}

/**
 * Orden de las tarjetas del médico: primero las camas del R elegido (según la asignación VIGENTE del RCE), después el
 * resto, cada grupo en su orden de cama. Es solo una prioridad visual: no se esconde ninguna cama.
 */
export function ordenPorResidente<T>(items: readonly T[], residenteDe: (t: T) => string | undefined, elegido: string | null): T[] {
  if (!elegido) return [...items];
  return [...items.filter((t) => residenteDe(t) === elegido), ...items.filter((t) => residenteDe(t) !== elegido)];
}

export const LARGO_MAX_HISTORIA_MEDICA = 4000;
/** Un texto con forma de RUT no se guarda en la historia (el RUT vive solo en el RCE). */
export const PARECE_RUT_HISTORIA = /\b\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]\b/;
