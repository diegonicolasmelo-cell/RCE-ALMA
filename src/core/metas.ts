/**
 * Metas por paciente (30-nov-2026, Diego). Se fijan por EPISODIO con el engranaje de la tarjeta (celular o RCE)
 * y viajan de ida y vuelta: manda la más nueva (`en`). En la tarjeta se ven como chips y en el control las
 * casillas fuera de meta cambian de COLOR (sin texto, para no ocupar espacio). Nunca bloquean.
 */
import type { Control } from "./tipos";
import type { DerivadosControl } from "./fisiologia";

export interface MetasPaciente {
  readonly pamMin?: number | null;
  readonly spo2Min?: number | null;
  readonly spo2Max?: number | null;
  readonly sasMin?: number | null;
  readonly sasMax?: number | null;
  /** Solo neurocrítico. */
  readonly picMax?: number | null;
  /** Protección pulmonar: Vt ≤ 6 ml/kg, Pplat ≤ 30, ΔP ≤ 15. */
  readonly protPulm?: boolean;
  /** Texto libre («No sentar hasta TAC»): solo se muestra. */
  readonly otra?: string;
  /** 1-dic-2026 (Diego: «fase y plan, ida y vuelta»): la fase clínica y el plan viajan con las metas. */
  readonly fase?: string;
  readonly plan?: string;
  /** ISO: cuándo se fijaron (manda la más nueva entre celular y RCE). */
  readonly en: string;
}

export type ClaveMeta = "pam" | "spo2" | "sas" | "pic" | "vt" | "pplat" | "dp";

export interface ChipMeta {
  readonly clave: ClaveMeta;
  readonly etiqueta: string;
  /** Lo medido en el control (null = sin dato: el chip queda neutro). */
  readonly valor: number | null;
  readonly cumple: boolean | null;
}

const n = (x: unknown): number | null => (x === null || x === undefined || x === "" || Number.isNaN(Number(x)) ? null : Number(x));
const fmt = (x: number): string => String(Math.round(x * 10) / 10).replace(".", ",");
const rango = (min?: number | null, max?: number | null): string =>
  min != null && max != null ? `${fmt(min)}–${fmt(max)}` : min != null ? `≥ ${fmt(min)}` : max != null ? `≤ ${fmt(max)}` : "";
const dentro = (v: number | null, min?: number | null, max?: number | null): boolean | null =>
  v === null ? null : (min == null || v >= min) && (max == null || v <= max);

export function hayMetas(m: MetasPaciente | null | undefined): m is MetasPaciente {
  return !!m && (!!m.fase?.trim() || !!m.plan?.trim() || m.pamMin != null || m.spo2Min != null || m.spo2Max != null || m.sasMin != null || m.sasMax != null || m.picMax != null || !!m.protPulm || !!m.otra?.trim());
}

/** Los chips de la tarjeta, comparados con el último control (sin control, todos neutros). */
export function chipsMetas(m: MetasPaciente | null | undefined, c: Control | null, d: DerivadosControl | null): ChipMeta[] {
  if (!hayMetas(m)) return [];
  const out: ChipMeta[] = [];
  const add = (clave: ClaveMeta, et: string, v: number | null, min?: number | null, max?: number | null): void => {
    out.push({ clave, etiqueta: `${et} ${rango(min, max)}`, valor: v, cumple: dentro(v, min, max) });
  };
  if (m.pamMin != null) add("pam", "PAM", d?.pam ?? null, m.pamMin, null);
  if (m.spo2Min != null || m.spo2Max != null) add("spo2", "SpO₂", n(c?.spo2), m.spo2Min, m.spo2Max);
  if (m.sasMin != null || m.sasMax != null) add("sas", "SAS", n(c?.sas), m.sasMin, m.sasMax);
  if (m.picMax != null) add("pic", "PIC", n(c?.neuro?.pic), null, m.picMax);
  if (m.protPulm) {
    const vt = d?.vtEspiradoPorKg ?? d?.vtProgramadoPorKg ?? null;
    add("vt", "Vt ml/kg", vt, null, 6);
    add("pplat", "Pplat", n(c?.ventilacion.pPlateau), null, 30);
    add("dp", "ΔP", d?.drivingPressure ?? null, null, 15);
  }
  return out;
}

/** Para colorear una casilla del control mientras se escribe: true = fuera de meta. */
export function fueraDeMeta(m: MetasPaciente | null | undefined, clave: ClaveMeta, valor: unknown): boolean {
  if (!hayMetas(m)) return false;
  const v = n(valor);
  if (v === null) return false;
  switch (clave) {
    case "pam": return dentro(v, m.pamMin, null) === false;
    case "spo2": return dentro(v, m.spo2Min, m.spo2Max) === false;
    case "sas": return dentro(v, m.sasMin, m.sasMax) === false;
    case "pic": return dentro(v, null, m.picMax) === false;
    case "vt": return !!m.protPulm && v > 6;
    case "pplat": return !!m.protPulm && v > 30;
    case "dp": return !!m.protPulm && v > 15;
  }
}

/** Metas ⇄ texto simple para viajar al RCE (claves cortas, solo números, sí/no y el texto libre). */
export function metasADatos(m: MetasPaciente): Record<string, string | number | boolean> {
  const o: Record<string, string | number | boolean> = { en: m.en };
  const put = (k: string, v: number | null | undefined): void => { if (v != null) o[k] = v; };
  put("pamMin", m.pamMin); put("spo2Min", m.spo2Min); put("spo2Max", m.spo2Max); put("sasMin", m.sasMin); put("sasMax", m.sasMax); put("picMax", m.picMax);
  if (m.protPulm) o["protPulm"] = true;
  if (m.otra?.trim()) o["otra"] = m.otra.trim().slice(0, 80);
  if (m.fase?.trim()) o["fase"] = m.fase.trim().slice(0, 80);
  if (m.plan?.trim()) o["plan"] = m.plan.trim().slice(0, 300);
  return o;
}

export function metasDesdeDatos(d: Readonly<Record<string, unknown>> | null | undefined, en: string): MetasPaciente | null {
  if (!d) return null;
  const m: MetasPaciente = {
    pamMin: n(d["pamMin"]), spo2Min: n(d["spo2Min"]), spo2Max: n(d["spo2Max"]), sasMin: n(d["sasMin"]), sasMax: n(d["sasMax"]), picMax: n(d["picMax"]),
    protPulm: d["protPulm"] === true || d["protPulm"] === "true", otra: typeof d["otra"] === "string" ? d["otra"] : "",
    fase: typeof d["fase"] === "string" ? d["fase"] : "", plan: typeof d["plan"] === "string" ? d["plan"] : "", en
  };
  return m;
}

/** Las metas que valen: la más nueva entre las del episodio (vinieron del RCE) y el último engranaje del celular. */
export function metasVigentes(ep: { readonly metas?: MetasPaciente | null }, eventos: readonly import("./tipos").EventoClinico[]): MetasPaciente | null {
  let m: MetasPaciente | null = ep.metas ?? null;
  for (const e of eventos) if (e.tipo === "METAS" && (!m || e.metas.en > m.en)) m = e.metas;
  return m;
}
