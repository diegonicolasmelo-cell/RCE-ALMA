/**
 * Lo hecho en el RCE se refleja en Kaptus (28-nov-2026, Diego: «cosas que yo hago en el RCE deberían
 * reflejarse en Kaptus, y cosas que hago en Kaptus deberían reflejarse en el RCE… salvo la evolución y los
 * signos vitales, que el colega corrobora»).
 *
 * Función pura: compara el censo de camas del RCE con los episodios del celular y dice qué hacer. Reglas:
 *  · INGRESO en el RCE sin episodio aquí → se crea con id `rce-<pid>` (el mismo en todos los teléfonos:
 *    nunca se duplica). Si ya existió uno con ese vínculo (aunque se haya dado de alta aquí), no se recrea.
 *  · Un episodio de aquí en esa cama, sin vínculo y con horas de ingreso que calzan (± 36 h) → se VINCULA.
 *    Si no calzan, no se adivina: se PREGUNTA (puede ser un paciente viejo que nadie egresó en el RCE).
 *  · Un episodio vinculado que el RCE tiene en OTRA cama → se MUEVE a esa cama (si está libre aquí).
 *  · Un episodio vinculado que el RCE ya no tiene en ninguna cama → se da de ALTA aquí.
 *  · VÍA AÉREA: si el RCE cambió la vía DESPUÉS del último cambio de aquí, se toma la del RCE.
 *  · FILTROS: una fecha de etiqueta del RCE más nueva que la del celular se anota aquí (manda la última).
 *  · DUPLICADO (6-dic-2026): si el mismo paciente del RCE tiene DOS episodios activos aquí y uno es el `rce-<pid>`
 *    que creó un celular recién instalado antes de bajar los datos, ese sobra: se cierra (si no tiene registros).
 */

import { metasDesdeDatos, metasVigentes } from "./metas";
import type { MetasPaciente } from "./metas";
import type { CamaCensoRce } from "./entrega";
import type { ElementoFiltro, Episodio, EventoClinico, ViaAerea } from "./tipos";

/** Eventos que cambian el tubo o la cánula: lo más nuevo entre ellos y la corrección del PC manda. */
const TIPOS_TUBO: ReadonlySet<EventoClinico["tipo"]> = new Set(["REINTUBACION", "TRAQUEOSTOMIA", "CAMBIO_TUBO", "CAMBIO_CANULA", "AJUSTE_TUBO"]);

/** Los tres elementos del circuito con fecha de etiqueta, con su llave en el censo del RCE. */
const FILTROS_RCE: readonly { readonly k: "hme" | "tc" | "hepa"; readonly elemento: "HME" | ElementoFiltro }[] = [
  { k: "hme", elemento: "HME" }, { k: "tc", elemento: "TRACHCARE" }, { k: "hepa", elemento: "HEPA" }
];

const p2 = (n: number): string => String(n).padStart(2, "0");
const diaLocal = (iso: string): string => { const d = new Date(iso); return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`; };
/** La última fecha de etiqueta que conoce el celular para ese elemento (o "" si nunca se anotó). */
export function ultimaEtiqueta(eventos: readonly EventoClinico[], elemento: "HME" | ElementoFiltro): string {
  let ult = "";
  for (const e of eventos) {
    const es = elemento === "HME" ? e.tipo === "CAMBIO_HMEF" : e.tipo === "CAMBIO_FILTRO" && e.elemento === elemento;
    if (!es) continue;
    const f = "fechaEtiqueta" in e && typeof e.fechaEtiqueta === "string" && e.fechaEtiqueta ? e.fechaEtiqueta : diaLocal(e.registradoEn);
    if (f > ult) ult = f;
  }
  return ult;
}

export type AccionReflejo =
  | { readonly tipo: "CREAR"; readonly cama: CamaCensoRce }
  | { readonly tipo: "VINCULAR"; readonly ep: Episodio; readonly pid: string }
  | { readonly tipo: "PREGUNTAR"; readonly ep: Episodio; readonly cama: CamaCensoRce }
  | { readonly tipo: "MOVER"; readonly ep: Episodio; readonly cama: string }
  | { readonly tipo: "EGRESAR"; readonly ep: Episodio }
  /** El `rce-<pid>` sobrante cuando el mismo paciente ya tiene otro episodio activo aquí. Se cierra solo si está vacío. */
  | { readonly tipo: "DUPLICADO"; readonly ep: Episodio }
  | { readonly tipo: "VIA"; readonly ep: Episodio; readonly via: ViaAerea; readonly calibre: string | null; readonly cm: string | null; readonly desde: string }
  /** Corrección del PC al tubo/cánula (misma vía) o a los días previos a la UCI: no es evento clínico. */
  | { readonly tipo: "METAS"; readonly ep: Episodio; readonly metas: MetasPaciente }
  | { readonly tipo: "DATOS_VIA"; readonly ep: Episodio; readonly calibre: string | null; readonly cm: string | null; readonly tipoCanula: string | null; readonly diasPrevios: number }
  | { readonly tipo: "FILTRO"; readonly ep: Episodio; readonly elemento: "HME" | ElementoFiltro; readonly fecha: string };

/** «yyyy-MM-dd HH:mm» (hora local) → ISO. */
export function isoDeLocal(t: string | undefined): string | null {
  if (!t || !/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(t)) return null;
  const d = new Date(`${t.replace(" ", "T")}:00`);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

export function viaDeRce(va: string | undefined): ViaAerea {
  return va === "TOT" ? "TET" : va === "TQT" ? "TQT" : "NATURAL";
}

const VENTANA_VINCULO_MS = 36 * 3600 * 1000;
const n2 = (n: number): string => String(n).padStart(2, "0");
/** «UCI-07» a partir del número de cama del RCE (las de prueba van aparte y no se reflejan). */
export const camaKaptus = (n: number): string => `UCI-${n2(n)}`;

export function reflejoDelRce(
  censo: readonly CamaCensoRce[], episodios: readonly Episodio[], camaRceDe: (cama: string) => number | null,
  eventosDe: (episodioId: string) => readonly EventoClinico[] = () => []
): AccionReflejo[] {
  const acciones: AccionReflejo[] = [];
  if (!censo.length) return acciones;
  const activos = episodios.filter((e) => e.activo);
  const pidsOcupados = new Map(censo.filter((c) => c.ocupada && c.pid).map((c) => [c.pid!, c] as const));
  const camasCenso = new Set(censo.map((c) => c.cama));
  // 1-dic-2026: una cama ocupada aquí se puede usar si su ocupante también se va (el RCE lo tiene en otra cama
  // o ya no lo tiene). Así se resuelven los intercambios (3↔5) y las cadenas, que antes quedaban trabados.
  const ocupanteAqui = new Map(activos.map((e) => [camaRceDe(e.cama), e] as const));
  const seLibera = (n: number): boolean => {
    const o = ocupanteAqui.get(n);
    if (!o) return true;
    if (!o.pidRce) return false;
    const r = pidsOcupados.get(o.pidRce);
    return !r || r.cama !== n;
  };

  // 6-dic-2026: un paciente, dos episodios activos. El `rce-<pid>` es el que sobra (lo creó un teléfono que aún no
  // había bajado el episodio original); el resto de la pasada lo ignora para no moverlo ni egresarlo dos veces.
  const sobrantes = new Set<string>();
  for (const ep of activos) {
    if (!ep.pidRce || ep.id !== `rce-${ep.pidRce}`) continue;
    if (activos.some((o) => o.id !== ep.id && o.pidRce === ep.pidRce)) { sobrantes.add(ep.id); acciones.push({ tipo: "DUPLICADO", ep }); }
  }

  // Altas y cambios de cama de los episodios ya vinculados.
  for (const ep of activos) {
    if (sobrantes.has(ep.id)) continue;
    if (!ep.pidRce) continue;
    const enRce = pidsOcupados.get(ep.pidRce);
    const nAqui = camaRceDe(ep.cama);
    if (!enRce) {
      // Solo si el censo cubrió su cama (no se da de alta por una lectura parcial).
      if (nAqui !== null && camasCenso.has(nAqui)) acciones.push({ tipo: "EGRESAR", ep });
      continue;
    }
    if (enRce.cama !== nAqui && seLibera(enRce.cama)) acciones.push({ tipo: "MOVER", ep, cama: camaKaptus(enRce.cama) });
    const via = viaDeRce(enRce.va);
    const desde = isoDeLocal(enRce.vaDesde);
    const ultimoAqui = ep.viaDesde ?? ep.ingresadoEn ?? "";
    if (via !== ep.viaAereaActual && desde && desde > ultimoAqui) {
      acciones.push({ tipo: "VIA", ep, via, calibre: via === "NATURAL" ? null : enRce.calibre || null, cm: via === "TET" ? enRce.cm || null : null, desde });
    }
    // 30-nov-2026 (ida y vuelta): con la MISMA vía, el tubo/cánula corregido en el PC vuelve al celular solo si la
    // corrección es más nueva que el último evento de tubo del celular; los días previos a la UCI vienen siempre del PC.
    if (via === ep.viaAereaActual && via !== "NATURAL") {
      const tsPc = isoDeLocal(enRce.tsDatosVa) ?? "";
      const ultTubo = eventosDe(ep.id).filter((e) => TIPOS_TUBO.has(e.tipo)).reduce((m, e) => (e.registradoEn > m ? e.registradoEn : m), ep.viaDesde ?? "");
      const pcManda = !!tsPc && tsPc > ultTubo;
      const cal = pcManda && enRce.calibre ? enRce.calibre : ep.calibreVia;
      const cm = pcManda && via === "TET" && enRce.cm ? enRce.cm : ep.fijacionCm;
      const tipoCanula = pcManda && via === "TQT" && enRce.tqtTipo ? enRce.tqtTipo : ep.tipoCanula ?? null;
      const diasPrevios = enRce.vaPrevDias ?? 0;
      const mismo = (a: string | null | undefined, b: string | null | undefined): boolean => String(a ?? "").replace(",", ".") === String(b ?? "").replace(",", ".");
      if (!mismo(cal, ep.calibreVia) || !mismo(cm, ep.fijacionCm) || !mismo(tipoCanula, ep.tipoCanula) || diasPrevios !== (ep.diasViaPrevios ?? 0))
        acciones.push({ tipo: "DATOS_VIA", ep, calibre: cal, cm, tipoCanula, diasPrevios });
    }
    // METAS (30-nov-2026): las fijadas en el RCE vuelven al celular si son más nuevas que las de aquí.
    {
      const tsPc = isoDeLocal(enRce.tsMetas) ?? "";
      const aqui = metasVigentes(ep, eventosDe(ep.id));
      if (tsPc && enRce.metas && (!aqui || tsPc > aqui.en)) {
        const m = metasDesdeDatos(enRce.metas, tsPc);
        if (m) acciones.push({ tipo: "METAS", ep, metas: m });
      }
    }
    // FILTROS: una fecha de etiqueta del RCE más nueva que la última del celular se anota aquí (con vía artificial).
    if (via !== "NATURAL" && enRce.filtros) {
      const evs = eventosDe(ep.id);
      for (const f of FILTROS_RCE) {
        const fecha = enRce.filtros[f.k] ?? "";
        if (/^\d{4}-\d{2}-\d{2}$/.test(fecha) && fecha > ultimaEtiqueta(evs, f.elemento)) acciones.push({ tipo: "FILTRO", ep, elemento: f.elemento, fecha });
      }
    }
  }

  // Ingresos del RCE que aquí no están.
  const vinculados = new Set(episodios.map((e) => e.pidRce).filter(Boolean));
  const ids = new Set(episodios.map((e) => e.id));
  for (const c of censo) {
    if (!c.ocupada || !c.pid || vinculados.has(c.pid) || ids.has(`rce-${c.pid}`)) continue;
    const aqui = activos.find((e) => camaRceDe(e.cama) === c.cama);
    if (!aqui) { acciones.push({ tipo: "CREAR", cama: c }); continue; }
    if (aqui.pidRce) continue;   // otro episodio vinculado en esa cama: su alta o su cambio se resuelve arriba
    const ingRce = isoDeLocal(c.ingreso);
    const calzan = !aqui.ingresadoEn || !ingRce || Math.abs(Date.parse(aqui.ingresadoEn) - Date.parse(ingRce)) <= VENTANA_VINCULO_MS;
    acciones.push(calzan ? { tipo: "VINCULAR", ep: aqui, pid: c.pid } : { tipo: "PREGUNTAR", ep: aqui, cama: c });
  }
  return acciones;
}
