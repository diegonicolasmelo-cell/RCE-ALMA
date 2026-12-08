/**
 * Lo que Coordinación editó en el PC (8-dic-2026, modo edición sobre la sábana del RCE).
 *
 * Diego: «quien manda es el celular, el PC recibe… el PC puede modificar manualmente y ahí sí mandaría la
 * corrección». El servidor trae cada edición del RCE como un evento AJUSTE_RCE (de solo agregar). Aquí se
 * aplica: un control o evento anulado deja de contar en todas partes, uno restaurado vuelve, y los valores
 * corregidos reemplazan a los anotados. Nada se borra: el control original sigue en el log.
 *
 * `valores` llega con los nombres del RCE (los de para-rce.ts); la traducción de vuelta vive solo aquí.
 */

import type { Control, EventoClinico, Modalidad, Ventilacion } from "./tipos";

type Ajuste = Extract<EventoClinico, { tipo: "AJUSTE_RCE" }>;
type Anulacion = Extract<EventoClinico, { tipo: "ANULACION_EVENTO" }>;

/**
 * Los ids anulados (controles y eventos), aplicando en orden las anulaciones del celular y las anulaciones y
 * restauraciones del RCE: vale la última palabra sobre cada uno.
 */
export function idsAnulados(eventos: readonly EventoClinico[]): ReadonlySet<string> {
  const marcas = eventos
    .filter((e): e is Ajuste | Anulacion => e.tipo === "ANULACION_EVENTO" || (e.tipo === "AJUSTE_RCE" && e.accion !== "VALORES"))
    .slice()
    .sort((a, b) => a.registradoEn.localeCompare(b.registradoEn));
  const fuera = new Set<string>();
  for (const m of marcas) {
    if (m.tipo === "ANULACION_EVENTO") fuera.add(m.anulaId);
    else if (m.accion === "ANULA") fuera.add(m.objetoId);
    else fuera.delete(m.objetoId);
  }
  return fuera;
}

/** Modo del RCE → modalidad del celular (lo inverso de soporteRce en para-rce.ts). */
const MODALIDAD_DE_RCE: Readonly<Record<string, Modalidad>> = {
  ACVC: "ACVC", ACPC: "PCV", "CPAP/PS": "CPAP_PS", CPAP: "VNI_CPAP", "S/T": "VNI_ST", AVAPS: "AVAPS",
  "Tubo T": "TUBO_T", HME: "TUBO_T", CTAF: "CNAF_TQT", CNAF: "CNAF", NRC: "O2_NARICERA", MMV: "O2_VENTURI",
  MR: "O2_RESERVORIO", Mascarilla: "O2_MASCARILLA", "Válvula de fonación": "VALVULA_FONACION", "Sin soporte": "AIRE_AMBIENTE"
};

const CANTIDAD_DE_RCE: Readonly<Record<string, Control["kineResp"]["cantidad"]>> = {
  escasa: "ESCASA", moderada: "MODERADA", abundante: "ABUNDANTE", auto: "TOSE_DEGLUTE"
};

const num = (x: string | number | null | undefined): number | null => {
  if (x === null || x === undefined || x === "") return null;
  const n = typeof x === "number" ? x : Number(String(x).replace(",", "."));
  return Number.isFinite(n) ? n : null;
};

/** Un control con los valores que corrigió Coordinación (nombres del RCE). Lo que no reconoce, lo deja. */
export function aplicarValoresRce(c: Control, valores: Readonly<Record<string, string | number | null>>): Control {
  let v: Ventilacion = c.ventilacion;
  let out: Control = c;
  const vent = (campo: keyof Ventilacion, x: unknown): void => { v = { ...v, [campo]: x } as Ventilacion; };
  // El modo primero: de él depende a qué casilla va el Vt (programado o espirado).
  const orden = Object.entries(valores).sort(([a], [b]) => (a === "VENT_MODO" ? -1 : b === "VENT_MODO" ? 1 : 0));
  for (const [k, crudo] of orden) {
    const n = num(crudo);
    switch (k) {
      case "KAP_FC": out = { ...out, fc: n }; break;
      case "KAP_PAS": out = { ...out, pas: n }; break;
      case "KAP_PAD": out = { ...out, pad: n }; break;
      case "VENT_SPO2": out = { ...out, spo2: n }; break;
      case "SED_SAS": out = { ...out, sas: n as Control["sas"] }; break;
      // El RCE muestra el Vt programado en ACVC y el espirado en el resto (para-rce.ts).
      case "VENT_VT": vent(v.modalidad === "ACVC" ? "vtProgramado" : "vtEspirado", n); break;
      case "VENT_FLUJO": vent("flujo", n); break;
      case "VENT_TI": vent("ti", n); break;
      case "VENT_FR": vent(v.frTotal !== null ? "frTotal" : "frProgramada", n); break;
      case "VENT_PEEP": case "VENT_EPAP": vent("peep", n); break;
      case "VENT_PS": case "VENT_IPAP": vent("presion", n); break;
      case "VENT_PMAX": vent("pPico", n); break;
      case "VENT_PMEDIA": vent("pMedia", n); break;
      case "VENT_PPL": vent("pPlateau", n); break;
      case "VENT_AUTOPEEP": vent("autoPeep", n); break;
      case "VENT_FIO2": vent("fio2", n); break;
      case "CALC_CESR": vent("compliance", n); break;
      case "VENT_MODO": { const m = MODALIDAD_DE_RCE[String(crudo ?? "")]; if (m) vent("modalidad", m); break; }
      case "RESP_SECR_QTY": {
        const q = crudo === null || crudo === "" ? null : CANTIDAD_DE_RCE[String(crudo).toLowerCase()];
        if (q !== undefined) out = { ...out, kineResp: { ...out.kineResp, cantidad: q } };
        break;
      }
      default: break;
    }
  }
  return v === c.ventilacion ? out : { ...out, ventilacion: v };
}

/**
 * Los controles como los dejó Coordinación: sin los anulados y con los valores corregidos (en orden: vale
 * la última corrección de cada dato). `eventos` es el log CRUDO del episodio (con las marcas).
 */
export function conAjustesRce(controles: readonly Control[], eventos: readonly EventoClinico[]): readonly Control[] {
  const ajustes = eventos.filter((e): e is Ajuste => e.tipo === "AJUSTE_RCE" && e.objeto === "control");
  const anulaciones = eventos.some((e) => e.tipo === "ANULACION_EVENTO");
  if (!ajustes.length && !anulaciones) return controles;
  const fuera = idsAnulados(eventos);
  const valores = new Map<string, Ajuste[]>();
  for (const a of ajustes.slice().sort((x, y) => x.registradoEn.localeCompare(y.registradoEn))) {
    if (a.accion === "VALORES" && a.valores) valores.set(a.objetoId, [...(valores.get(a.objetoId) ?? []), a]);
  }
  return controles
    .filter((c) => !fuera.has(c.id))
    .map((c) => (valores.get(c.id) ?? []).reduce((acc, a) => aplicarValoresRce(acc, a.valores ?? {}), c));
}
