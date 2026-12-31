import {
  CAMAS_UNIDAD,
  ETIQUETA_MODALIDAD,
  GRUPO_MODALIDAD,
  apkVigente,
  bnmEnCurso,
  bnmVigente,
  diaDeEstadia,
  esViaAereaArtificial,
  estadoFlujoPve,
  estadoProno,
  horasDeVm,
  listaDelDiaHtml,
  nombreCama,
  turnoDe
} from "@core/index";
import type { Control, Episodio, EventoClinico, FilaListaDia, HorasVm, PacienteRce, ValidacionApk } from "@core/index";

/** Lo que se sabe de una cama ocupada (lo comparten la lista del celular y la vista del médico en el PC). */
export interface CamaResumen {
  readonly ep: Episodio;
  readonly ultimo: Control | null;
  readonly eventos: readonly EventoClinico[];
  readonly apks: readonly ValidacionApk[];
}

/** En ventilación mecánica invasiva, según la vía aérea y el último control. */
export function enVm(c: CamaResumen): boolean {
  const m = c.ultimo?.ventilacion.modalidad;
  return esViaAereaArtificial(c.ep.viaAereaActual) && !!m && GRUPO_MODALIDAD[m] === "VENTILACION_MECANICA";
}

/** Alertas cortas de una cama: PVE en curso, prono, BNM. */
export function alertasCama(c: CamaResumen, ahora: Date): string[] {
  const flujo = estadoFlujoPve(c.eventos, ahora);
  const prono = estadoProno(c.eventos, ahora);
  return [
    flujo.fase === "EN_CURSO" ? "PVE en curso" : null,
    prono.enProno ? `Prono ${prono.horasAcumuladas} h` : null,
    bnmVigente(c.eventos) || bnmEnCurso(c.ultimo?.infusiones) ? "BNM" : null
  ].filter((x): x is string => !!x);
}

/** «10:40 · ACVC · FiO2 40 · PEEP 8 · SpO2 95». */
export function resumenControl(u: Control | null): string {
  if (!u) return "sin controles";
  const v = u.ventilacion;
  return [u.hora, ETIQUETA_MODALIDAD[v.modalidad], v.fio2 != null ? `FiO2 ${v.fio2}` : null, v.peep != null ? `PEEP ${v.peep}` : null, u.spo2 != null ? `SpO2 ${u.spo2}` : null]
    .filter(Boolean)
    .join(" · ");
}

/** La lista de pacientes del día para imprimir (sin RUT), en el orden de las camas. `pacDe`: los datos del RCE de ESE paciente (datosDeLaTarjeta). */
export function htmlListaDelDia(camas: readonly CamaResumen[], pacDe: (ep: Episodio) => PacienteRce | undefined, ahora: Date): string {
  const t = turnoDe(ahora);
  const filas: FilaListaDia[] = CAMAS_UNIDAD.flatMap((cama) => camas.filter((c) => c.ep.cama === cama)).map((c) => {
    const pac = pacDe(c.ep);
    const a = apkVigente(c.apks, c.ep.id, ahora);
    return {
      cama: nombreCama(c.ep.cama), nombre: pac?.nombre ?? "", edad: pac?.edad ?? null, diaEstadia: diaDeEstadia(c.ep.ingresadoEn, ahora),
      via: textoViaCama(c.ep, horasDeVm(c.ep, c.eventos, null, ahora)),
      ultimo: resumenControl(c.ultimo),
      apk: a ? `${a.resultado === "CUMPLE" ? "Cumple" : "No cumple"} ${a.hora} ${a.siglas}` : "Pendiente",
      alertas: alertasCama(c, ahora)
    };
  });
  const [yy, mm, dd] = t.fecha.split("-");
  return listaDelDiaHtml(filas, `${dd}-${mm}-${yy}`, t.tipo === "DIA" ? "día" : "noche");
}

/** «TET 7,5 · 22 cm · TOT 4 d», «TQT 8 · TQT 11 d» o «Vía aérea natural». */
export function textoViaCama(ep: Episodio, h: HorasVm | null): string {
  if (ep.viaAereaActual === "NATURAL") return "Vía aérea natural";
  const via = ep.viaAereaActual === "TET"
    ? [`TET ${ep.calibreVia ?? ""}`.trim(), ep.fijacionCm ? `${ep.fijacionCm}${/\d$/.test(ep.fijacionCm) ? " cm" : ""}` : null]
    : [`TQT ${ep.calibreVia ?? ""}`.trim(), ep.tipoCanula || null];
  const dias = h ? `${ep.viaAereaActual === "TET" ? "TOT" : "TQT"} ${Math.floor(h.horas / 24)} d` : null;
  // 30-nov-2026: los días de vía aérea artificial antes de la UCI (anotados en el PC).
  const previos = ep.diasViaPrevios ? `+${ep.diasViaPrevios} d previos` : null;
  return [...via, dias, previos].filter(Boolean).join(" · ");
}

const p2 = (n: number): string => String(n).padStart(2, "0");
/** «28-11-2026 14:05». */
export function fechaIngreso(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : `${p2(d.getDate())}-${p2(d.getMonth() + 1)}-${d.getFullYear()} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
}
