/** La ficha de entrega de una cama (antes en la Entrega del PC; desde el 28-nov-2026 solo la usa el celular). */
import {
  ETIQUETA_ELEMENTO,
  ETIQUETA_MODALIDAD,
  calcularGlasgow,
  describirEvento,
  estadoFlujoPve,
  filtrosPorCambiar,
  contextoFiltros,
  horasDeVm,
  nombreCama,
  periodoDe,
  sedoanalgesiaActiva,
  textoCategoriaRem,
  textoVm
} from "@core/index";
import type { Control, Episodio, EventoClinico, IdentidadPaciente } from "@core/index";
import { evaluacionesDe } from "../estacion/sabana";
import { iniciales } from "../estacion/util";

const p2 = (n: number): string => String(n).padStart(2, "0");
const ddmm = (iso: string): string => { const d = new Date(iso); return `${p2(d.getDate())}-${p2(d.getMonth() + 1)}`; };

/** Pasos internos de un flujo que no se listan como eventos del turno. */
const INTERNOS = new Set<EventoClinico["tipo"]>(["CONTROL_PVE", "INICIO_PVE", "EVALUACION_PVE", "REEVAL_POST_EXTUB", "EVALUACION_PUNTUAL", "NOTA_ENTREGA", "METAS", "SUPERVISION_SUCCION", "HISTORIA_MEDICA"]);

export interface FichaEntrega {
  readonly ep: Episodio;
  readonly titulo: string;
  readonly subtitulo: string;
  readonly resumen: string;
  readonly comoQueda: readonly string[];
  readonly eventos: readonly string[];
  readonly atencion: readonly string[];
}

/** La ficha de una cama, armada solo con lo registrado. */
export function fichaDe(ep: Episodio, controles: readonly Control[], eventos: readonly EventoClinico[], identidad: IdentidadPaciente | undefined, ahora: Date): FichaEntrega {
  const ultimo = controles[controles.length - 1];
  const turno = periodoDe("TURNO", ahora);
  const comoQueda: string[] = [];
  if (ultimo) {
    const v = ultimo.ventilacion;
    const params = [
      v.fio2 !== null ? `FiO₂ ${v.fio2} %` : "",
      v.peep !== null ? `PEEP ${v.peep}` : "",
      v.presion !== null ? `P ${v.presion}` : "",
      v.flujo !== null ? `${v.flujo} L/min` : ""
    ].filter(Boolean).join(" · ");
    comoQueda.push(`${ETIQUETA_MODALIDAD[v.modalidad] ?? ""}${params ? ` · ${params}` : ""}`);
    comoQueda.push([ultimo.fc !== null ? `FC ${ultimo.fc}` : "", ultimo.pas !== null && ultimo.pad !== null ? `PA ${ultimo.pas}/${ultimo.pad}` : "", ultimo.spo2 !== null ? `SpO₂ ${ultimo.spo2} %` : ""].filter(Boolean).join(" · "));
    const gcs = ultimo.glasgow ? `Glasgow ${calcularGlasgow(ultimo.glasgow, ultimo.viaAerea).display}` : "";
    const sed = sedoanalgesiaActiva(ultimo.infusiones) ? `SAS ${ultimo.sas ?? "—"} · con sedación` : "sin sedación";
    comoQueda.push([gcs, sed].filter(Boolean).join(" · "));
    comoQueda.push(`Último control ${ultimo.hora} · ${iniciales(ultimo.rutAutor)}`);
  } else comoQueda.push("Sin controles registrados");

  const delTurno = eventos.filter((e) => Date.parse(e.registradoEn) >= turno.desde.getTime() && Date.parse(e.registradoEn) < turno.hasta.getTime());
  const evs: string[] = delTurno.filter((e) => !INTERNOS.has(e.tipo)).map((e) => `${e.hora} ${e.tipo === "FIN_PVE" ? (e.exitosa ? "PVE tolerada" : "PVE no tolerada") : describirEvento(e, eventos)}`);
  const flujo = estadoFlujoPve(eventos, ahora);
  if (flujo.bloque) {
    const hechos = flujo.bloque.momentos.filter((m) => m.registrado).map((m) => (m.id === "EXTUB" ? "inmediato" : m.etiqueta));
    evs.push(`Post extubación: ${hechos.length ? hechos.join(" · ") + " ✓" : "sin controles aún"}`);
  }
  if (evs.length === 0) evs.push("Sin eventos en el turno");

  const atencion: string[] = [];
  if (flujo.bloque) {
    for (const m of flujo.bloque.momentos.filter((x) => x.estado === "TOCA" || x.estado === "PROXIMO")) {
      const t = new Date(m.venceEn);
      atencion.push(`Control post extub. ${m.id === "EXTUB" ? "inmediato" : m.etiqueta}: ${m.minutosFaltantes <= 0 ? "pendiente" : `${ddmm(m.venceEn)} ${p2(t.getHours())}:${p2(t.getMinutes())}`}`);
    }
  }
  if (flujo.fase === "EN_CURSO") atencion.push(`PVE en curso desde las ${flujo.pve.inicioEn ? new Date(flujo.pve.inicioEn).toTimeString().slice(0, 5) : "—"}`);
  for (const f of filtrosPorCambiar(eventos, ahora, contextoFiltros(ep, controles))) atencion.push(`${ETIQUETA_ELEMENTO[f.elemento]} ${f.estado === "VENCIDO" ? "vencido" : "vence hoy"}${f.cambiadoEn ? ` (etiqueta ${ddmm(f.cambiadoEn)})` : ""}`);
  for (const e of evaluacionesDe(eventos).slice(0, 2)) atencion.push(`${describirEvento(e, eventos)} · ${ddmm(e.registradoEn)} · ${iniciales(e.rutAutor)}`);
  if (atencion.length === 0) atencion.push("Nada pendiente registrado");

  const dias = ep.ingresadoEn ? Math.max(0, Math.floor((ahora.getTime() - Date.parse(ep.ingresadoEn)) / 86_400_000)) : null;
  const vm = textoVm(horasDeVm(ep, eventos, controles[0]?.registradoEn ?? null, ahora));
  return {
    ep,
    titulo: nombreCama(ep.cama).toUpperCase(),
    subtitulo: [identidad?.nombre, ep.rangoEdad ? `${ep.rangoEdad} años` : "", ep.sexo, textoCategoriaRem(ep.categoriaRem)].filter(Boolean).join(" · "),
    resumen: [dias !== null ? `Estadía ${dias} d` : "", vm ?? ""].filter(Boolean).join(" · "),
    comoQueda: comoQueda.filter(Boolean),
    eventos: evs,
    atencion
  };
}
