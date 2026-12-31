/**
 * Estado de la interfaz: sesion, cama seleccionada, borradores y avisos.
 * Los datos clinicos NO viven aqui: estan en IndexedDB y se leen con useConsulta.
 */

import { create } from "zustand";
import type { BorradorControl } from "@core/index";
import type { SegmentoId } from "../celular/pasos";

/** La PVE no es una pestana del control: se abre desde la tarjeta de la cama (vista "pve"). */
export type TabCelular = "control" | "kine" | "motora" | "eventos";
/** "camas": tarjetas de las camas. "cama": el control de una cama. "evaluacion": evaluaciones puntuales. "pve": la PVE directa, sin pasar por el control. "eventos": registrar un evento directo desde la tarjeta. */
export type VistaCelular = "elegir" | "camas" | "cama" | "evaluacion" | "pve" | "eventos" | "controles" | "ayuda" | "entrega" | "ronda" | "pcr" | "paisaje" | "supervision" | "auditoria";
/** Apariencia: "auto" sigue al turno (claro de dia, oscuro en turno noche). */
export type Tema = "auto" | "dia" | "noche";
/** Aspecto de las pantallas del paciente: "nuevo" (el diseño de Sleek) o "clasico" (el de antes). */
export type Estilo = "nuevo" | "clasico";
/** Color de acento que cada persona elige para su Kápta. */
export type Acento = "kaptus" | "azul" | "rosado" | "verde" | "amarillo";
export const ACENTOS: readonly (readonly [Acento, string])[] = [["kaptus", "Turquesa Kaptus"], ["azul", "Azul profesional"], ["rosado", "Rosado"], ["verde", "Verde clínico"], ["amarillo", "Amarillo pato"]];

export interface Sesion {
  readonly rut: string;
  readonly nombre: string;
  readonly rol: "KINE_CLINICO" | "COORDINACION" | "INTERNO" | "MEDICO" | "SUPERVISION" | "TENS";
}

export interface Aviso {
  readonly id: number;
  readonly texto: string;
  readonly deshacer?: () => void;
}

/** Un borrador es de quien lo escribió: en un teléfono compartido, cada persona tiene el suyo por paciente. */
export const claveBorrador = (episodioId: string, autor: string): string => `${episodioId}|${autor}`;

interface EstadoApp {
  sesion: Sesion | null;
  setSesion: (s: Sesion | null) => void;

  camaId: string | null;
  setCama: (id: string) => void;
  tab: TabCelular;
  setTab: (t: TabCelular) => void;
  /** Segmento al que hay que llevar la pantalla cuando se muestre la pestana (p. ej. un dato que falta). */
  segPedido: SegmentoId | null;
  pedirSegmento: (s: SegmentoId | null) => void;
  vista: VistaCelular;
  /** Supervisión (9-dic-2026): `true` mientras mira el registro de los pacientes (solo lectura) en vez de sus pautas. */
  verRegistro: boolean;
  /** Camas (UCI-01...) que este usuario atiende hoy. `null` = aun no lo ha dicho. */
  misCamas: readonly string[] | null;
  setMisCamas: (c: readonly string[] | null) => void;
  /** Médico (30-nov-2026): «listado» de los pacientes actuales o «monitoreo» (tarjetas → sábana). */
  /** Abre una cama en la vista indicada (o vuelve a las tarjetas). */
  irA: (vista: VistaCelular, camaId?: string) => void;
  /** Evento que Eventos debe abrir al mostrarse (p. ej. la extubacion fuera de protocolo desde la tarjeta). */
  eventoPedido: string | null;
  /** Evento recien registrado que se monitoriza con el control de esa cama (queda ligado a el). */
  eventoMonitorizar: { readonly episodioId: string; readonly eventoId: string; readonly texto: string; readonly hora: string } | null;
  monitorizarEvento: (e: { episodioId: string; eventoId: string; texto: string; hora: string } | null) => void;
  pedirEvento: (k: string | null) => void;
  /** Episodio cuya PVE debe abrirse con el control inmediato post extubacion a la vista. */
  postExtubPedido: string | null;
  pedirPostExtub: (episodioId: string | null) => void;
  /** Pedidos del menu «+» a la lista de camas: ingresar en una cama libre o cambiar a un paciente de cama. */
  ingresoPedido: string | null;
  trasladoPedido: string | null;
  pedirIngreso: (cama: string | null) => void;
  pedirTraslado: (episodioId: string | null) => void;
  tema: Tema;
  setTema: (t: Tema) => void;
  estilo: Estilo;
  setEstilo: (e: Estilo) => void;
  /** Dictado por voz en el control: en prueba, cada persona lo activa en su celular. */
  dictado: boolean;
  setDictado: (activo: boolean) => void;
  acento: Acento;
  setAcento: (a: Acento) => void;

  /** Un borrador por cama: se conserva al cambiar de cama y de pestana. */
  /** Por `claveBorrador(episodio, autor)`. */
  borradores: Record<string, BorradorControl>;
  /** Cuando se edito por ultima vez cada borrador (ms). */
  editados: Record<string, number>;
  editar: (episodioId: string, base: BorradorControl, fn: (b: BorradorControl) => BorradorControl) => void;
  descartar: (episodioId: string) => void;

  aviso: Aviso | null;
  avisar: (texto: string, deshacer?: () => void) => void;
  cerrarAviso: () => void;
}

/** Un control a medio llenar se retoma solo si se toco hace menos de esto (una interrupcion). */
export const RETOMAR_BORRADOR_MS = 20 * 60 * 1000;

let contadorAvisos = 0;

const CLAVE_TEMA = "kapta:tema";
function leerTema(): Tema {
  try {
    const t = globalThis.localStorage?.getItem(CLAVE_TEMA);
    return t === "dia" || t === "noche" ? t : "auto";
  } catch {
    return "auto";
  }
}
const CLAVE_ESTILO = "kapta:estilo";
const CLAVE_DICTADO = "kapta:dictado";
const CLAVE_ACENTO = "kapta:acento";
function leerAcento(): Acento {
  try {
    const a = globalThis.localStorage?.getItem(CLAVE_ACENTO);
    return a === "azul" || a === "rosado" || a === "verde" || a === "amarillo" ? a : "kaptus";
  } catch {
    return "kaptus";
  }
}
function leerBandera(clave: string): boolean {
  try {
    return globalThis.localStorage?.getItem(clave) === "1";
  } catch {
    return false;
  }
}
/** Solo queda el diseño nuevo: lo que alguien haya elegido antes (el clásico) ya no se aplica. */
function leerEstilo(): Estilo {
  return "nuevo";
}
function guardarTema(t: Tema): void {
  try {
    globalThis.localStorage?.setItem(CLAVE_TEMA, t);
  } catch {
    /* sin almacenamiento: vale solo para esta sesion */
  }
}
/** El tema que se ve: en "auto", oscuro durante el turno noche y claro en el de dia. */
export const temaEfectivo = (tema: Tema, turno: "DIA" | "NOCHE"): "light" | "dark" =>
  tema === "noche" || (tema === "auto" && turno === "NOCHE") ? "dark" : "light";

export const useApp = create<EstadoApp>((set) => ({
  sesion: null,
  setSesion: (sesion) => set({ sesion, vista: "camas", verRegistro: false }),

  camaId: null,
  setCama: (camaId) => set({ camaId, tab: "control", segPedido: null }),
  tab: "control",
  setTab: (tab) => set({ tab }),
  segPedido: null,
  pedirSegmento: (segPedido) => set({ segPedido }),
  vista: "camas",
  verRegistro: false,
  misCamas: null,
  setMisCamas: (misCamas) => set({ misCamas }),
  eventoPedido: null,
  eventoMonitorizar: null,
  monitorizarEvento: (eventoMonitorizar) => set({ eventoMonitorizar }),
  pedirEvento: (eventoPedido) => set({ eventoPedido }),
  postExtubPedido: null,
  pedirPostExtub: (postExtubPedido) => set({ postExtubPedido }),
  ingresoPedido: null,
  trasladoPedido: null,
  pedirIngreso: (ingresoPedido) => set({ ingresoPedido }),
  pedirTraslado: (trasladoPedido) => set({ trasladoPedido }),
  tema: leerTema(),
  setTema: (tema) => {
    guardarTema(tema);
    set({ tema });
  },
  acento: leerAcento(),
  setAcento: (acento) => {
    try { globalThis.localStorage?.setItem(CLAVE_ACENTO, acento); } catch { /* vale solo para esta sesion */ }
    set({ acento });
  },
  dictado: leerBandera(CLAVE_DICTADO),
  setDictado: (dictado) => {
    try { globalThis.localStorage?.setItem(CLAVE_DICTADO, dictado ? "1" : "0"); } catch { /* vale solo para esta sesion */ }
    set({ dictado });
  },
  estilo: leerEstilo(),
  setEstilo: (estilo) => {
    try { globalThis.localStorage?.setItem(CLAVE_ESTILO, estilo); } catch { /* vale solo para esta sesion */ }
    set({ estilo });
  },
  irA: (vista, camaId) =>
    set((s) => {
      if (!camaId) return { vista, camaId: s.camaId };
      // Un control nuevo parte en blanco. Solo se retoma lo que se dejo a medio llenar hace poco
      // (una interrupcion), nunca lo de un control anterior.
      const clave = claveBorrador(camaId, s.sesion?.rut ?? "");
      const reciente = (s.editados[clave] ?? 0) > Date.now() - RETOMAR_BORRADOR_MS;
      if (reciente || vista !== "cama") return { vista, camaId, tab: "control", segPedido: null };
      const { [clave]: _b, ...borradores } = s.borradores;
      const { [clave]: _e, ...editados } = s.editados;
      void _b;
      void _e;
      return { vista, camaId, tab: "control", segPedido: null, borradores, editados };
    }),

  borradores: {},
  editados: {},
  editar: (episodioId, base, fn) =>
    set((s) => {
      const clave = claveBorrador(episodioId, base.rutAutor);
      return { borradores: { ...s.borradores, [clave]: fn(s.borradores[clave] ?? base) }, editados: { ...s.editados, [clave]: Date.now() } };
    }),
  descartar: (episodioId) =>
    set((s) => {
      const { [claveBorrador(episodioId, s.sesion?.rut ?? "")]: _quitado, ...resto } = s.borradores;
      void _quitado;
      return { borradores: resto };
    }),

  aviso: null,
  avisar: (texto, deshacer) => set({ aviso: { id: ++contadorAvisos, texto, ...(deshacer ? { deshacer } : {}) } }),
  cerrarAviso: () => set({ aviso: null })
}));
