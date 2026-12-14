/**
 * Entrega de turno en el celular (Diego, 22-nov-2026): cada cama de mis camas tiene dos caras.
 * Adelante, cómo está hoy (sale de la entrega de la Estación). Atrás, la historia escrita en el
 * RCE y los hitos del episodio, que salen solos de los eventos ya registrados.
 */

import type { Episodio, EventoClinico } from "./tipos";

/** Historia de la entrega: la escribe el RCE (PC), sin nombre ni RUT; el celular solo la muestra. */
/** Nombre y edad del paciente de una cama, desde el RCE (solo en memoria; 24-nov-2026). */
/** Un equipo del inventario del RCE (hoja VENTILADORES). `cama` solo si está en una cama. */
export interface EquipoRce {
  readonly nombre: string;
  /** VM · VNI · CNAF · APOYO */
  readonly categoria: string;
  /** CAMA · BODEGA · PASILLO · PRESTAMO */
  readonly ubicacion: string;
  readonly cama: number | null;
  readonly enUso: boolean;
  readonly estado: string;
  /** Ficha (28-nov-2026): unidad del préstamo, n.º de serie, marca y modelo, tal como están en el RCE. */
  readonly detalle?: string;
  readonly serie?: string;
  readonly marca?: string;
  readonly modelo?: string;
}

export interface PacienteRce {
  readonly cama: number;
  readonly nombre: string;
  readonly edad: number | null;
  /** RUT (28-nov-2026): solo en memoria, solo para que Synapse y cobas lo copien. Nunca se guarda ni se sube. */
  readonly rut?: string;
  /** 30-nov-2026 (lista del médico, igual al Listado del RCE): diagnóstico, ingreso «yyyy-MM-dd HH:mm» y días como el RCE. */
  readonly diagnostico?: string;
  readonly ingreso?: string;
  readonly dias?: number;
}

/** Una cama del RCE en el censo (28-nov-2026): lo necesario para reflejar aquí lo hecho allá. Sin nombre ni RUT. */
export interface CamaCensoRce {
  readonly cama: number;
  readonly ocupada: boolean;
  readonly pid?: string;
  /** «yyyy-MM-dd HH:mm» hora local. */
  readonly ingreso?: string;
  /** «TOT», «TQT», «Natural», «Full Face», «Oronasal». */
  readonly va?: string;
  readonly calibre?: string;
  readonly cm?: string;
  readonly vaDesde?: string;
  /** 30-nov-2026 (ida y vuelta): tipo de cánula, días de vía aérea previos a la UCI y cuándo el RCE cambió el tubo. */
  readonly tqtTipo?: string;
  readonly vaPrevDias?: number;
  readonly tsDatosVa?: string;
  /** 30-nov-2026: metas del paciente fijadas en el RCE y cuándo («yyyy-MM-dd HH:mm»). */
  readonly metas?: Readonly<Record<string, unknown>>;
  readonly tsMetas?: string;
  readonly sexo?: string;
  readonly talla?: number | null;
  readonly edad?: number | null;
  /** Fecha de etiqueta de cada filtro en el RCE («yyyy-MM-dd»; vacía = sin dato). */
  readonly filtros?: { readonly hme?: string; readonly tc?: string; readonly hepa?: string };
  /** 6-dic-2026: residente a cargo de ESTE episodio en el RCE (R1, R2…); vacío si no se asignó. */
  readonly residente?: string;
  /** 13-dic-2026: al RCE le falta un RUT válido de este paciente. Solo lo dice Django; sin el campo, no se sabe. */
  readonly faltaRut?: boolean;
}

/** Una toma de exámenes (6-dic-2026): gases y laboratorio, del RCE (laboratorio, pegado, evolución) o del celular. */
export interface TomaExamen {
  /** «yyyy-MM-dd». */
  readonly fecha: string;
  /** «HH:MM» o vacío. */
  readonly hora: string;
  readonly origen: "lab" | "pegado" | "evolucion" | "celular";
  /** ph, paco2, pao2, hco3, eb, sao2, fio2, pafi, lact, hb, hto, leuco, plaq, pcr, inr, k, na, glic. */
  readonly v: Readonly<Record<string, number>>;
}

/** Direcciones de Synapse y del laboratorio (cobas), desde la CONFIG del RCE. Vacía = sin botón. */
export interface EnlacesRce {
  readonly synapse: string;
  readonly lis: string;
}

export interface HistoriaEntrega {
  /** Número de cama del RCE (Kaptus «UCI-03» = 3). */
  readonly cama: number;
  /** Texto libre (tope de seguridad 6000 letras, 24-nov-2026); puede venir en punteo. */
  readonly texto: string;
  /** Iniciales de quien la guardó. */
  readonly firma: string;
  /** «yyyy-MM-dd» de la última edición. */
  readonly fecha: string;
  /** Pendientes de la última evolución del RCE («Para el que llega»), uno por línea (v7.15). */
  readonly pendientes?: readonly string[];
  /** Plan kinésico de la última evolución del RCE (v7.15). */
  readonly plan?: string;
}

export interface Hito {
  readonly en: string;
  readonly texto: string;
}

const cuandoDe = (e: EventoClinico): string => ("realizadaEn" in e && typeof e.realizadaEn === "string" ? e.realizadaEn : e.registradoEn);

/**
 * Los hitos del episodio, del más antiguo al más nuevo: ingreso, vía aérea, PVE, prono, cultivos,
 * traslados a imagen y PCR (lo que Diego aprobó el 22-nov-2026). Los cambios de filtro, los controles
 * y las evaluaciones no son hitos.
 */
export function hitosDelEpisodio(ep: Episodio, eventos: readonly EventoClinico[]): readonly Hito[] {
  const out: Hito[] = [];
  if (ep.ingresadoEn) out.push({ en: ep.ingresadoEn, texto: "Ingreso a la UCI" });
  let retiroPrevio = false;
  const orden = [...eventos].sort((a, b) => cuandoDe(a).localeCompare(cuandoDe(b)));
  for (const e of orden) {
    const t = ((): string | null => {
      switch (e.tipo) {
        case "REINTUBACION":
          return `${retiroPrevio ? "Reintubación" : "Intubación"}${e.via === "TQT" ? " por TQT" : ""}`;
        case "EXTUBACION_PROGRAMADA":
          return e.sinPve ? "Extubación fuera de protocolo" : "Extubación con protocolo";
        case "AUTOEXTUBACION":
          return e.accidental ? "Extubación accidental" : "Autoextubación";
        case "FIN_PVE":
          return e.exitosa ? "PVE superada" : "PVE fracasada";
        case "PVE_SIN_EXTUBAR":
          return "PVE superada, sin extubar";
        case "TRAQUEOSTOMIA":
          return "Traqueostomía";
        case "DECANULACION":
          return e.accidental ? "Decanulación accidental" : "Decanulación";
        case "INICIO_PRONO":
          return "Prono";
        case "TOMA_CULTIVO":
          return `Cultivo${e.muestra ? ` · ${e.muestra.toLowerCase()}` : ""}`;
        case "TRASLADO_IMAGEN":
          return `Traslado a ${e.destino ? e.destino.toLowerCase() : "imagen"}`;
        case "PCR":
          return "Paro cardiorrespiratorio";
        default:
          return null;
      }
    })();
    if (e.tipo === "EXTUBACION_PROGRAMADA" || e.tipo === "AUTOEXTUBACION" || e.tipo === "DECANULACION") retiroPrevio = true;
    if (t) out.push({ en: cuandoDe(e), texto: t });
  }
  return out.sort((a, b) => a.en.localeCompare(b.en));
}
