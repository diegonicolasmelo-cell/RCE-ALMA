/**
 * Sabana del turno: una fila por parametro y una columna por control.
 * Funcion pura sobre el dominio, separada de la pantalla para poder probarla.
 */

import {
  CAMPOS_POR_MODALIDAD,
  OPCIONES_DEGLUCION,
  etiquetaAspecto,
  ETIQUETA_MODALIDAD,
  calcularDerivados,
  calcularGlasgow,
  infusionesActivas,
  esModalidadControlada,
  esReintubacion,
  mecanicaBloqueadaPorAsincronia,
  sedoanalgesiaActiva
} from "@core/index";
import type { Control, EventoClinico, MonitoreoEpisodio } from "@core/index";
import { iniciales } from "./util";

export interface Celda {
  readonly texto: string;
  /** Dato invalidado (candado de mecanica): se muestra bloqueado, nunca un numero falso. */
  readonly bloqueado?: boolean;
}

export type GrupoSabana = "Monitorización" | "Terapia ventilatoria" | "Kinesiología" | "Firma";

export interface FilaSabana {
  readonly grupo: GrupoSabana;
  readonly etiqueta: string;
  readonly celda: (c: Control) => Celda;
}

const n = (v: number | string | null | undefined, vacio = "--"): string => (v === null || v === undefined ? vacio : String(v));
const t = (texto: string): Celda => ({ texto });
/** Porcentaje: «96 %»; sin dato, «--». */
const pct = (v: number | null | undefined): string => (v === null || v === undefined ? "--" : `${v} %`);

/**
 * Abreviaturas de la unidad para la sabana (Diego, 21-nov-2026): NAD, AD, VSP, y el bloqueo
 * neuromuscular R, V, A. Lo que no esta aqui sale con su nombre. El texto de la evolucion no cambia.
 */
export const ABREVIATURA_INFUSION: Readonly<Partial<Record<string, string>>> = {
  noradrenalina: "NAD", adrenalina: "AD", vasopresina: "VSP", rocuronio: "R", vecuronio: "V", atracurio: "A"
};
const corto = (a: { id: string; nombre: string }): string => ABREVIATURA_INFUSION[a.id] ?? a.nombre;

/** Sedacion en la sabana: cada droga con su dosis, igual que las DVA («Fentanilo 1.2 · Propofol 2»). 9-dic-2026 (Diego:
 *  «que salga la dosis igual de los sedantes en la hoja de registro»): antes salía solo el escalón («Fentanilo E2»). */
export function sedacionCorta(c: Control): string {
  const l = infusionesActivas(c.infusiones, "SEDANTE").map((a) => `${corto(a)} ${a.dosis ?? ""}`.trim());
  return l.length > 0 ? l.join(" · ") : "—";
}

/** DVA e inotropicos en la sabana: solo el numero de la dosis, sin la unidad («NAD 0.08»). */
export function dvaCorta(c: Control): string {
  const l = [...infusionesActivas(c.infusiones, "DVA"), ...infusionesActivas(c.infusiones, "INOTROPO")].map((a) => `${corto(a)} ${a.dosis ?? ""}`.trim());
  return l.length > 0 ? l.join(" · ") : "—";
}

/** Las demás bombas en la sabana (9-dic-2026): antiarrítmicos y vasodilatadores con su dosis («Amiodarona 30 · Nitroglicerina 20»). */
export function otrasBombasCorta(c: Control): string {
  const l = [...infusionesActivas(c.infusiones, "ANTIARRITMICO"), ...infusionesActivas(c.infusiones, "VASODILATADOR")].map((a) => `${corto(a)} ${a.dosis ?? ""}`.trim());
  return l.length > 0 ? l.join(" · ") : "—";
}

/** Bloqueo neuromuscular en la sabana: abreviado y con su dosis («R 0.6»). */
export function bnmCorta(c: Control): string {
  const l = infusionesActivas(c.infusiones, "BNM").map((a) => `${corto(a)} ${a.dosis ?? ""}`.trim());
  return l.length > 0 ? l.join(" · ") : "—";
}

export function filasSabana(pbw: number, monitoreo: MonitoreoEpisodio): readonly FilaSabana[] {
  const d = (c: Control) => calcularDerivados(c, pbw);
  const bloq = (c: Control): boolean => mecanicaBloqueadaPorAsincronia(c.ventilacion);
  const mec = (c: Control, valor: string): Celda => (bloq(c) ? { texto: "bloq.", bloqueado: true } : t(valor));

  const glasgowDe = (c: Control): Celda => {
    if (!c.glasgow) return t("--");
    const g = calcularGlasgow(c.glasgow, c.viaAerea);
    return t(`${g.display}${d(c).glasgowBajoSedacion ? "*" : ""}`);
  };
  const dve = (c: Control): Celda => {
    const x = c.neuro;
    if (!x || x.dveAlturaCmH2O === null) return t("--");
    return t(`${x.dveAlturaCmH2O} cmH₂O ${x.dveAbierta === null ? "" : x.dveAbierta ? "abierta" : "cerrada"}`.trim());
  };

  // Mismo orden que la hoja de registro kinesico: Monitorizacion, Terapia ventilatoria,
  // Kinesiologia y la firma. Cada fila sabe a que bloque pertenece.
  const M = "Monitorización" as const;
  const V = "Terapia ventilatoria" as const;
  const K = "Kinesiología" as const;
  const filas: FilaSabana[] = [
    { grupo: M, etiqueta: "Frec. cardiaca", celda: (c) => t(n(c.fc)) },
    { grupo: M, etiqueta: "P. arterial (PAM)", celda: (c) => t(`${n(c.pas)}/${n(c.pad)} (${n(d(c).pam)})`) }
  ];
  if (monitoreo.pic) filas.push({ grupo: M, etiqueta: "PIC / PPC", celda: (c) => t(`${n(c.neuro?.pic)} / ${n(d(c).ppc)}`) });
  filas.push(
    { grupo: M, etiqueta: "SpO₂", celda: (c) => t(pct(c.spo2)) },
    { grupo: M, etiqueta: "Glasgow", celda: glasgowDe },
    { grupo: M, etiqueta: "SAS / vigilia", celda: (c) => t(sedoanalgesiaActiva(c.infusiones) ? `SAS ${n(c.sas)}` : c.vigilia ? c.vigilia.toLowerCase().replace("_", " ") : "--") },
    { grupo: M, etiqueta: "Sedación", celda: (c) => t(sedacionCorta(c)) },
    { grupo: M, etiqueta: "DVA / inotrópicos", celda: (c) => t(dvaCorta(c)) },
    { grupo: M, etiqueta: "Antiarrítmicos / vasodilatadores", celda: (c) => t(otrasBombasCorta(c)) },
    { grupo: M, etiqueta: "Bloqueo neuromuscular", celda: (c) => t(bnmCorta(c)) }
  );
  if (monitoreo.capnografia) filas.push({ grupo: M, etiqueta: "EtCO₂", celda: (c) => t(n(c.neuro?.etco2)) });
  if (monitoreo.dve) filas.push({ grupo: M, etiqueta: "DVE", celda: dve });

  filas.push(
    { grupo: V, etiqueta: "Modo", celda: (c) => t(`${ETIQUETA_MODALIDAD[c.ventilacion.modalidad]}${c.ventilacion.asincronico ? " (asinc.)" : ""}`) },
    { grupo: V, etiqueta: "Vol. tidal prog.", celda: (c) => t(n(c.ventilacion.vtProgramado)) },
    { grupo: V, etiqueta: "Vol. tidal esp. (ml/kg)", celda: (c) => t(c.ventilacion.vtEspirado === null ? "--" : `${c.ventilacion.vtEspirado} (${n(d(c).vtEspiradoPorKg)})`) },
    { grupo: V, etiqueta: "F max / T ins", celda: (c) => t(`${n(c.ventilacion.flujo)} / ${n(c.ventilacion.ti)}`) },
    { grupo: V, etiqueta: "Frecuencia prog.", celda: (c) => t(n(c.ventilacion.frProgramada)) },
    { grupo: V, etiqueta: "Frecuencia total", celda: (c) => t(n(c.ventilacion.frTotal)) },
    { grupo: V, etiqueta: "PEEP / EPAP", celda: (c) => t(n(c.ventilacion.peep)) },
    { grupo: V, etiqueta: "P. sop / IPAP / control", celda: (c) => t(n(c.ventilacion.presion)) },
    { grupo: V, etiqueta: "P. máxima", celda: (c) => t(n(c.ventilacion.pPico)) },
    { grupo: V, etiqueta: "P. media", celda: (c) => t(n(c.ventilacion.pMedia)) },
    { grupo: V, etiqueta: "P. plateau", celda: (c) => mec(c, n(c.ventilacion.pPlateau)) },
    { grupo: V, etiqueta: "P. distensión (ΔP)", celda: (c) => mec(c, `${n(d(c).drivingPressure)}${d(c).origenDriving === "PICO" ? " (pico)" : ""}`) },
    { grupo: V, etiqueta: "Compliance", celda: (c) => mec(c, n(d(c).compliance)) },
    { grupo: V, etiqueta: "Auto PEEP", celda: (c) => t(esModalidadControlada(c.ventilacion.modalidad) ? n(c.ventilacion.autoPeep) : "—") },
    { grupo: V, etiqueta: "Relación I:E", celda: (c) => t(n(d(c).relacionIE)) },
    { grupo: V, etiqueta: "I. Tobin", celda: (c) => t(n(d(c).tobin)) },
    { grupo: V, etiqueta: "Vol. minuto", celda: (c) => t(n(d(c).volumenMinuto)) },
    { grupo: V, etiqueta: "FiO₂", celda: (c) => t(pct(c.ventilacion.fio2)) },
    { grupo: V, etiqueta: "Temperatura (CNAF)", celda: (c) => t(c.ventilacion.modalidad === "CNAF" || c.ventilacion.modalidad === "CNAF_TQT" ? n(c.ventilacion.temperatura) : "—") },
    { grupo: V, etiqueta: "Musc. accesoria", celda: (c) => t(c.ventilacion.musculaturaAccesoria === null ? "--" : c.ventilacion.musculaturaAccesoria ? "Sí" : "No") },
    { grupo: K, etiqueta: "Auscultación", celda: (c) => t(c.kineResp.auscultacion.trim() === "" ? "--" : c.kineResp.auscultacion) },
    { grupo: K, etiqueta: "Secreciones", celda: (c) => { const k = c.kineResp; if (!k.aspecto) return t("--"); if (k.aspecto === "NINGUNA") return t("sin secreciones"); return t([etiquetaAspecto(k.aspecto).toLowerCase(), k.cantidad === "TOSE_DEGLUTE" ? "tose, moviliza y deglute" : k.cantidad?.toLowerCase(), k.reologia?.toLowerCase()].filter(Boolean).join(", ")); } },
    { grupo: K, etiqueta: "Tos / PEF", celda: (c) => t(c.kineResp.tos === null && c.kineResp.flujoPicoTos === null ? "--" : `${c.kineResp.tos === "EFICIENTE" ? "eficiente" : c.kineResp.tos === "DEFICIENTE" ? "deficiente" : "—"}${c.kineResp.flujoPicoTos !== null ? ` · ${c.kineResp.flujoPicoTos} L/min` : ""}`) },
    { grupo: K, etiqueta: "Deglución", celda: (c) => t(OPCIONES_DEGLUCION.find((d) => d.val === c.kineResp.deglucion)?.label ?? "--") },
    { grupo: K, etiqueta: "Terapia física", celda: (c) => t(c.terapiaFisica.estado === "REALIZADA" ? `Sí${c.terapiaFisica.ims !== null ? ` · IMS ${c.terapiaFisica.ims}` : ""}` : c.terapiaFisica.estado === "CONTRAINDICADA" ? "Contraind." : "--") },
    { grupo: "Firma", etiqueta: "Firma", celda: (c) => t(iniciales(c.rutAutor)) }
  );
  return filas;
}

// ---------------------------------------------------------------------------
// Columnas: una por control, con los hitos de via aerea que lo generaron
// ---------------------------------------------------------------------------

/**
 * Eventos que se marcan en su columna. Los de vía aérea (generan un control) y, desde el 29-nov-2026 (Diego:
 * «lo importante para el clínico son los eventos clínicos… KTM nivel 1, nivel 2»), también prono/supino, KTM,
 * cultivo, traslado, paro y asistencias. Los cambios de equipos y la ronda NO van: quedan en la ronda/bodega.
 */
const TIPOS_VIA: ReadonlySet<EventoClinico["tipo"]> = new Set([
  "REINTUBACION", "EXTUBACION_PROGRAMADA", "AUTOEXTUBACION", "TRAQUEOSTOMIA", "DECANULACION", "CAMBIO_TUBO", "CAMBIO_CANULA",
  "INICIO_PRONO", "SUPINACION", "TERAPIA_FISICA", "TOMA_CULTIVO", "TRASLADO_IMAGEN", "PCR", "ASISTENCIA_FBC", "ASISTENCIA_PROCEDIMIENTO"
]);

/** Color del evento en la sábana: rojo lo crítico, azul la KTM, verde el cultivo, ámbar el destete, gris lo demás. */
export type CategoriaHito = "crit" | "ktm" | "cult" | "pve" | "otro";
export function categoriaHito(ev: EventoClinico): CategoriaHito {
  switch (ev.tipo) {
    case "REINTUBACION": case "EXTUBACION_PROGRAMADA": case "AUTOEXTUBACION": case "TRAQUEOSTOMIA": case "DECANULACION":
    case "INICIO_PRONO": case "SUPINACION": case "PCR": case "TRASLADO_IMAGEN": case "FALLA_POST_EXTUB": case "EVENTO_CENTINELA":
      return "crit";
    case "TERAPIA_FISICA": case "IMT": case "EDUCACION":
      return "ktm";
    case "TOMA_CULTIVO":
      return "cult";
    case "INICIO_PVE": case "FIN_PVE": case "PVE_NO_REALIZADA": case "PVE_SIN_EXTUBAR": case "DESVINCULACION": case "RECONEXION":
      return "pve";
    default:
      return "otro";
  }
}
/** El color que manda en una columna con varios eventos: el más importante. */
const PESO: Readonly<Record<CategoriaHito, number>> = { crit: 4, pve: 3, ktm: 2, cult: 1, otro: 0 };

/** Rotulo corto para el encabezado de la columna. */
export function hitoCorto(ev: EventoClinico, eventos: readonly EventoClinico[]): string {
  switch (ev.tipo) {
    case "REINTUBACION":
      return esReintubacion(ev, eventos) ? "Reintubación" : "Intubación";
    case "EXTUBACION_PROGRAMADA":
      return ev.sinPve ? "Extubación s/PVE" : "Extubación";
    case "AUTOEXTUBACION":
      return ev.accidental ? "Extubación accid." : "Autoextubación";
    case "TRAQUEOSTOMIA":
      return "Traqueostomía";
    case "DECANULACION":
      return ev.accidental ? "Decanulación accid." : "Decanulación";
    case "CAMBIO_TUBO":
      return "Cambio de tubo";
    case "CAMBIO_CANULA":
      return "Cambio de cánula";
    case "AJUSTE_TUBO":
      return "Ajuste de tubo";
    case "INICIO_PRONO":
      return "Prono";
    case "SUPINACION":
      return "Supinación";
    case "ASISTENCIA_FBC":
      return "Fibrobroncoscopía";
    case "ASISTENCIA_PROCEDIMIENTO":
      return ev.procedimiento || "Procedimiento";
    case "TERAPIA_FISICA":
      return ev.realizada ? `KTM${ev.nivel ? ` nivel ${ev.nivel}` : ""}` : "KTM no realizada";
    case "TOMA_CULTIVO":
      return `Cultivo${ev.muestra ? ` ${ev.muestra}` : ""}`;
    case "TRASLADO_IMAGEN":
      return `Traslado${ev.destino ? ` a ${ev.destino}` : ""}`;
    case "PCR":
      return "PCR";
    case "EVENTO_CENTINELA":
      return "Evento adverso";
    case "EVENTO_LIBRE":
      return ev.descripcion;
    default:
      return "";
  }
}

export type RangoSabana = "24H" | "ESTADIA";

export interface ColumnaSabana {
  readonly control: Control;
  /**
   * Eventos de esta columna, con su hora: el que este control monitoriza (ligado) y los de via
   * aerea anteriores al vinculo que ocurrieron desde el control anterior hasta este.
   */
  readonly hitos: readonly string[];
  /** Color de la columna (el del evento más importante). */
  readonly categoria: CategoriaHito | null;
  /** Primera columna de un dia nuevo (se marca con una linea gruesa). */
  readonly nuevoDia: boolean;
  /** «Mié 11-11»: el dia del control. */
  readonly dia: string;
}

const DIAS = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];
const diaDe = (iso: string): string => {
  const d = new Date(iso);
  return `${DIAS[d.getDay()]} ${String(d.getDate()).padStart(2, "0")}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};

/** Las columnas de la sabana: un control cada una, de la mas antigua a la mas nueva. */
export function columnasSabana(controles: readonly Control[], eventos: readonly EventoClinico[], rango: RangoSabana, ahora: Date): readonly ColumnaSabana[] {
  const todos = [...controles].sort((a, b) => a.registradoEn.localeCompare(b.registradoEn));
  const desde = rango === "24H" ? new Date(ahora.getTime() - 24 * 3_600_000).toISOString() : "";
  const via = eventos.filter((e) => TIPOS_VIA.has(e.tipo)).sort((a, b) => a.registradoEn.localeCompare(b.registradoEn));
  const ligados = new Set(controles.map((c) => c.eventoId).filter((x): x is string => Boolean(x)));
  const columnas: ColumnaSabana[] = [];
  todos.forEach((c, i) => {
    if (c.registradoEn < desde) return;
    const anterior = todos[i - 1]?.registradoEn ?? "";
    const lig = c.eventoId ? eventos.find((e) => e.id === c.eventoId) : undefined;
    // Un cambio de equipos o la ronda no son eventos clínicos: no rotulan la columna (29-nov-2026).
    const ligado = lig && !FUERA_DE_SABANA.has(lig.tipo) ? lig : undefined;
    const porHora = via.filter((e) => !ligados.has(e.id) && e.registradoEn > anterior && e.registradoEn <= c.registradoEn);
    const evs = [...(ligado ? [ligado] : []), ...porHora].filter((e) => hitoCorto(e, eventos));
    const hitos = evs.map((e) => `${hitoCorto(e, eventos)} · ${e.hora}`);
    const categoria = evs.length ? evs.map(categoriaHito).reduce((a, b) => (PESO[b] > PESO[a] ? b : a)) : null;
    const dia = diaDe(c.registradoEn);
    columnas.push({ control: c, hitos, categoria, dia, nuevoDia: columnas.length > 0 && columnas[columnas.length - 1]!.dia !== dia });
  });
  return columnas;
}

/**
 * La hoja de registro se lee del control mas nuevo al mas antiguo, de izquierda a derecha (Manuel, 7-dic-2026:
 * «desde el control mas actual al inicial»). La linea gruesa de cada dia queda a la izquierda de su primera
 * columna en este orden.
 */
export function masNuevoPrimero(columnas: readonly ColumnaSabana[]): ColumnaSabana[] {
  const r = [...columnas].reverse();
  return r.map((c, i) => ({ ...c, nuevoDia: i > 0 && r[i - 1]!.dia !== c.dia }));
}

/**
 * Los demas eventos del rango (filtros, cultivos, prono, PVE, procedimientos…): no forman
 * parte del control y van en una lista aparte. Las evaluaciones tienen su propia pestana.
 */
/** Los equipos de la cama viven en la ronda, no en la sábana (Diego, 29-nov-2026). */
const FUERA_DE_SABANA = new Set<EventoClinico["tipo"]>(["CAMBIO_EQUIPOS", "RONDA_EQUIPOS", "METAS", "SUPERVISION_SUCCION", "HISTORIA_MEDICA"]);   // la historia clínica tiene su propia pestaña

export function otrosEventos(eventos: readonly EventoClinico[], rango: RangoSabana, ahora: Date, controles: readonly Control[] = []): readonly EventoClinico[] {
  const desde = rango === "24H" ? new Date(ahora.getTime() - 24 * 3_600_000).toISOString() : "";
  // Los que ya estan en la columna de su control no se repiten aqui.
  const ligados = new Set(controles.map((c) => c.eventoId).filter(Boolean));
  return eventos
    .filter((e) => !TIPOS_VIA.has(e.tipo) && !ligados.has(e.id) && e.tipo !== "EVALUACION_PUNTUAL" && !FUERA_DE_SABANA.has(e.tipo) && e.registradoEn >= desde)
    .sort((a, b) => b.registradoEn.localeCompare(a.registradoEn));
}

/** Las evaluaciones del episodio, de la mas nueva a la mas antigua. */
export function evaluacionesDe(eventos: readonly EventoClinico[]): readonly EventoClinico[] {
  return eventos.filter((e) => e.tipo === "EVALUACION_PUNTUAL").sort((a, b) => b.registradoEn.localeCompare(a.registradoEn));
}

// ---------------------------------------------------------------------------
// La ventilacion de un control en el orden de la hoja (control en grande del celular)
// ---------------------------------------------------------------------------

/** Una fila sin dato en la sabana se ve como «--», «—» o «-- / --»: en la ficha no se muestra. */
const sinDato = (t: string): boolean => t.replace(/--|—|\(pico\)|[\s/()]/g, "") === "";

/** Nombre de la presion y la PEEP como se llaman en ese modo (P. control, P. soporte, IPAP, EPAP, CPAP). */
function etiquetaEnModo(etiqueta: string, c: Control): string {
  const def = (campo: "presion" | "peep"): string | undefined => CAMPOS_POR_MODALIDAD[c.ventilacion.modalidad].find((d) => d.campo === campo)?.etiqueta;
  if (etiqueta.startsWith("P. sop")) return def("presion") ?? etiqueta;
  if (etiqueta.startsWith("PEEP")) return def("peep") ?? etiqueta;
  return etiqueta;
}

/** Las filas de «Terapia ventilatoria» de la sabana para este control, sin las vacias. */
export function ventilacionDeLaHoja(c: Control, pbw: number, monitoreo: MonitoreoEpisodio): readonly { etiqueta: string; valor: string }[] {
  return filasSabana(pbw, monitoreo)
    .filter((f) => f.grupo === "Terapia ventilatoria")
    .map((f) => ({ etiqueta: etiquetaEnModo(f.etiqueta, c), valor: f.celda(c).texto }))
    .filter((f) => !sinDato(f.valor));
}
