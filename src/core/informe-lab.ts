/**
 * Lector del informe del laboratorio (30-nov-2026, Diego: «copio el texto del PDF —o le saco una foto al gas— y que
 * me deje solo la gasometría y lo importante»). Espejo de gsaParsear (svc_gsa.gs del RCE).
 * El texto de entrada trae nombre y RUT: aquí NO se buscan, y quien llama descarta el texto apenas lo lee.
 */
export type ClaveLab = "PH" | "PACO2" | "PAO2" | "HCO3" | "EB" | "LACTATO" | "SATO2" | "FIO2" | "PAFI" | "HB" | "HTO" | "K" | "NA" | "PCR" | "LEUCOCITOS";

const CAMPOS: readonly (readonly [ClaveLab, RegExp])[] = [
  ["PH", /^\s*\*?\s*pH\s/m], ["PACO2", /Presi[oó]n\s+CO2|\bpCO2\b|PaCO2/i], ["PAO2", /Presi[oó]n\s+O2|\bpO2\b(?!\s*\/)|PaO2/i],
  ["HCO3", /Bicarbonato|HCO3/i], ["EB", /Exceso de Base|\bBE\b/i], ["LACTATO", /^\s*\*?\s*Lactato\b/im],
  ["SATO2", /Saturaci[oó]n de O2|\bsO2\b/i], ["FIO2", /^\s*FIO2\b/im], ["PAFI", /PO2\s*\/\s*FIO2/i],
  ["HB", /^\s*\*?\s*Hemoglobina\b/im], ["HTO", /^\s*\*?\s*Hematocrito\b/im], ["NA", /^\s*Na\+/m], ["K", /^\s*K\+/m],
  // 1-dic-2026 (Diego): PCR y leucocitos.
  ["PCR", /Prote[ií]na C Reactiva|^\s*\*?\s*PCR\b/im], ["LEUCOCITOS", /Recuento de Leucocitos|^\s*\*?\s*Leucocitos\b|^\s*\*?\s*Gl[oó]bulos blancos/im]
];

/** «9.99.9» → «9.9»: el PDF repite lo que va en negrita (los críticos, marcados «**»). */
function desdoblar(t: string, critico: boolean): string {
  const n = t.length;
  if (/^-?\d+([.,]\d+)?$/.test(t) && !critico) return t;
  return n >= 2 && n % 2 === 0 && t.slice(0, n / 2) === t.slice(n / 2) ? t.slice(0, n / 2) : t;
}

function numeroTras(texto: string, re: RegExp): number | null {
  const m = texto.match(re);
  if (!m || m.index === undefined) return null;
  const ini = m.index + m[0].length;
  let critico = false;
  for (const c of texto.slice(ini, ini + 160).split(/\s+/).filter((t) => t && t !== ":" && t !== "-")) {
    if (/^\*+$/.test(c)) { critico = c.length >= 2; continue; }
    const t = desdoblar(c, critico), x = t.replace(",", ".");
    if (/^-?\d+(\.\d+)?$/.test(x)) return parseFloat(x);
    if (/[A-Za-zµ%/]/.test(t)) return null;
  }
  return null;
}

export interface InformeLeido { readonly hora: string; readonly valores: Partial<Record<ClaveLab, number>>; readonly venoso: boolean }

export function leerInformeLab(texto: string): InformeLeido {
  const T = String(texto ?? "").replace(/\r/g, "");
  const valores: Partial<Record<ClaveLab, number>> = {};
  for (const [k, re] of CAMPOS) { const n = numeroTras(T, re); if (n !== null) valores[k] = n; }
  if (valores.PAFI !== undefined && valores.PAFI < 10) valores.PAFI = Math.round(valores.PAFI * 100);
  if (valores.PAFI === undefined && valores.PAO2 !== undefined && (valores.FIO2 ?? 0) > 0) valores.PAFI = Math.round(valores.PAO2 / (valores.FIO2! / 100));
  const h = T.match(/Fecha de Ingreso\s*:?\s*\d{2}\/\d{2}\/\d{4}\s*(\d{1,2}):(\d{2})/i);
  return { hora: h ? `${h[1]!.padStart(2, "0")}:${h[2]}` : "", valores, venoso: /Gases Venosos/i.test(T) && !/Gases Arteriales/i.test(T) };
}

/** De lo leído a los campos de la evaluación GSA del celular. */
export const LAB_A_GSA: Readonly<Partial<Record<ClaveLab, string>>> = {
  PH: "ph", PAO2: "pao2", PACO2: "paco2", HCO3: "hco3", EB: "eb", LACTATO: "lact", SATO2: "sao2", FIO2: "fio2", PAFI: "pafi", HB: "hb", K: "k", PCR: "pcr", LEUCOCITOS: "leuco"
};
