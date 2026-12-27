/**
 * Lo hecho en el RCE se refleja en Kaptus (28-nov-2026, Diego: «cosas que yo hago en el RCE deberían
 * reflejarse en Kaptus, y cosas que hago en Kaptus deberían reflejarse en el RCE… salvo la evolución y los
 * signos vitales, que el colega corrobora»).
 *
 * Función pura: compara el censo de camas del RCE con los episodios del celular y dice qué hacer. Reglas:
 *  · INGRESO en el RCE sin episodio aquí → se crea con id `rce-<pid>` (el mismo en todos los teléfonos:
 *    nunca se duplica). Si ya existió uno con ese vínculo (aunque se haya dado de alta aquí), no se recrea.
 *  · Un episodio de aquí en esa cama y sin vínculo → se PREGUNTA, siempre (13-dic-2026, Manuel). Antes se vinculaba solo
 *    si las horas de ingreso calzaban (± 36 h): dos pacientes seguidos en la misma cama quedaban unidos, y el alta de
 *    uno egresaba al otro. El vínculo lo da el RCE al recibir el ingreso, que compara el RUT o el código del paciente
 *    (el censo no trae el RUT), o quien responde que es el mismo.
 *  · Un episodio vinculado que el RCE tiene en OTRA cama → se MUEVE a esa cama (si está libre aquí).
 *  · Un episodio vinculado que el RCE ya no tiene en ninguna cama → se da de ALTA aquí.
 *  · EGRESO DESHECHO (27-dic-2026, Diego): un episodio que se cerró aquí porque el RCE lo egresó, y que el RCE vuelve a
 *    tener en cama, se REACTIVA con todos sus registros, salvo que ya lo hayan ingresado de nuevo aquí. Antes quedaba de alta para siempre. Si el alta se dio en el
 *    celular no se reactiva solo (el RCE puede no haberla recibido): lo decide quien mira la tarjeta.
 *  · VÍA AÉREA: si el RCE cambió la vía DESPUÉS del último cambio de aquí, se toma la del RCE.
 *  · FILTROS: una fecha de etiqueta del RCE más nueva que la del celular se anota aquí (manda la última).
 *  · DUPLICADOS (6-dic-2026): si un paciente del RCE tiene varios episodios activos aquí CON SU VÍNCULO, se avisa con
 *    DUPLICADOS y el resto de la pasada no los toca: el celular deja uno y cierra los vacíos. Uno sin vínculo no entra.
 *  · El vínculo de un `rce-<pid>` se lee de su propio id aunque la copia no traiga `pidRce`.
 */

import { metasDesdeDatos, metasVigentes } from "./metas";
import { ALTA_DESDE_RCE, DUPLICADO_CERRADO } from "./para-rce";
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
  | { readonly tipo: "REACTIVAR"; readonly ep: Episodio; readonly cama: string }
  /** Un paciente del RCE con VARIOS episodios activos aquí (6-dic-2026). El celular deja uno y cierra los vacíos. */
  | { readonly tipo: "DUPLICADOS"; readonly pid: string; readonly eps: readonly Episodio[] }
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

/** Lo que se espera tras un alta antes de creerle a un censo que todavía muestra al paciente. */
const ESPERA_ALTA_MS = 2 * 60_000;

/**
 * Altas dadas en el celular que el RCE no refleja (13-dic-2026): el censo todavia tiene en cama a ese mismo paciente.
 * Cama del RCE -> hora del alta. Es la comprobacion final, sea cual sea la causa de que no haya llegado.
 */
export function altasSinReflejo(censo: readonly CamaCensoRce[], episodios: readonly Episodio[], ahora: Date): Map<string, string> {
  const pid = (e: Episodio): string => e.pidRce || (e.id.startsWith("rce-") ? e.id.slice(4) : "");
  const activos = new Set(episodios.filter((e) => e.activo).map(pid));
  const r = new Map<string, string>();
  for (const c of censo) {
    if (!c.ocupada || !c.pid || activos.has(c.pid)) continue;
    const en = episodios.filter((e) => pid(e) === c.pid && e.egreso && e.egreso.destino !== ALTA_DESDE_RCE && e.egreso.destino !== DUPLICADO_CERRADO).map((e) => e.egreso!.en).sort().at(-1);
    if (en && ahora.getTime() - Date.parse(en) > ESPERA_ALTA_MS) r.set(camaKaptus(c.cama), en);
  }
  return r;
}

const n2 = (n: number): string => String(n).padStart(2, "0");
/** «UCI-07» a partir del número de cama del RCE (las de prueba van aparte y no se reflejan). */
export const camaKaptus = (n: number): string => `UCI-${n2(n)}`;

export function reflejoDelRce(
  censo: readonly CamaCensoRce[], episodios: readonly Episodio[], camaRceDe: (cama: string) => number | null,
  eventosDe: (episodioId: string) => readonly EventoClinico[] = () => [], pedidoEn: Date = new Date()
): AccionReflejo[] {
  const acciones: AccionReflejo[] = [];
  if (!censo.length) return acciones;
  // 6-dic-2026: hasta hoy `pidRce` no viajaba al servidor; un teléfono nuevo bajaba los episodios sin vínculo. El de
  // un `rce-<pid>` se recupera de su id.
  const pidDe = (e: Episodio): string => e.pidRce || (e.id.startsWith("rce-") ? e.id.slice(4) : "");
  const activos0 = episodios.filter((e) => e.activo);
  const pidsOcupados = new Map(censo.filter((c) => c.ocupada && c.pid).map((c) => [c.pid!, c] as const));
  const camasCenso = new Set(censo.map((c) => c.cama));

  // DUPLICADOS: por cada paciente del censo, sus episodios activos aquí (con su vínculo).
  const enGrupo = new Set<string>();
  for (const c of pidsOcupados.values()) {
    const grupo = activos0.filter((e) => pidDe(e) === c.pid);
    if (grupo.length < 2) continue;
    grupo.forEach((e) => enGrupo.add(e.id));
    acciones.push({ tipo: "DUPLICADOS", pid: c.pid!, eps: grupo });
  }
  const activos = activos0.filter((e) => !enGrupo.has(e.id)).map((e) => (e.pidRce || !pidDe(e) ? e : { ...e, pidRce: pidDe(e) }));
  // Un `rce-<pid>` que llegó sin vínculo lo recupera (y así viaja a los demás).
  for (const e of activos0) if (!enGrupo.has(e.id) && !e.pidRce && pidDe(e)) acciones.push({ tipo: "VINCULAR", ep: e, pid: pidDe(e) });
  // 1-dic-2026: una cama ocupada aquí se puede usar si su ocupante también se va (el RCE lo tiene en otra cama
  // o ya no lo tiene). Así se resuelven los intercambios (3↔5) y las cadenas, que antes quedaban trabados.
  const ocupanteAqui = new Map(activos0.map((e) => [camaRceDe(e.cama), e] as const));
  const seLibera = (n: number): boolean => {
    const o = ocupanteAqui.get(n);
    if (!o) return true;
    if (!pidDe(o)) return false;
    const r = pidsOcupados.get(pidDe(o));
    return !r || r.cama !== n;
  };

  // Altas y cambios de cama de los episodios ya vinculados.
  for (const ep of activos) {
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

  // Ingresos del RCE que aquí no están. Se crea solo si la cama está libre aquí y ese paciente nunca tuvo episodio. Por
  // cada episodio sin vínculo en la cama se pregunta, aunque el paciente del RCE ya tenga el suyo (puede ser el mismo
  // ingresado en los dos lados, o el anterior que nadie dio de alta).
  const conocidos = new Set(episodios.map(pidDe).filter(Boolean));
  for (const c of censo) {
    if (!c.ocupada || !c.pid) continue;
    const aqui = activos0.filter((e) => camaRceDe(e.cama) === c.cama);
    if (!aqui.length && !conocidos.has(c.pid)) acciones.push({ tipo: "CREAR", cama: c });
    // Egreso deshecho en el RCE. Los 2 minutos se cuentan hasta que se PIDIÓ el censo (`pedidoEn`), no hasta que se procesa:
    // un teléfono que se durmió con la respuesta a medias revivía a un paciente bien egresado.
    // Si alguien ya lo ingresó de nuevo aquí, sigue ese, aunque todavía no tenga controles: con los dos activos, el primer
    // control del nuevo los dejaba juntos para siempre (DUPLICADOS) y la app ya no seguía su cama ni su vía del RCE.
    if (!aqui.length && !activos0.some((e) => pidDe(e) === c.pid)) {
      const cerrado = episodios.filter((e) => !e.activo && pidDe(e) === c.pid && e.egreso && e.egreso.destino !== DUPLICADO_CERRADO)
        .reduce<Episodio | null>((m, e) => (!m || e.egreso!.en > m.egreso!.en ? e : m), null);
      if (cerrado?.egreso?.destino === ALTA_DESDE_RCE && pedidoEn.getTime() - Date.parse(cerrado.egreso.en) > ESPERA_ALTA_MS)
        acciones.push({ tipo: "REACTIVAR", ep: cerrado, cama: camaKaptus(c.cama) });
    }
    for (const ep of aqui) if (!pidDe(ep)) acciones.push({ tipo: "PREGUNTAR", ep, cama: c });
  }
  return acciones;
}
