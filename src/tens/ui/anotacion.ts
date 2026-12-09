/**
 * Reglas para armar y revisar una anotación antes de guardarla, compartidas por la pantalla Anotar
 * y por las casillas directas de la ficha del paciente (Temperatura y Diuresis). Una sola fuente:
 * los textos de error y de confirmación son los mismos en los dos caminos.
 */

import { CLASES_PERDIDA, posibleDoble, validar } from "../core";
import type { ClasePerdida, PacienteTens, RegistroTens } from "../core";
import type { BorradorTens } from "../datos/db";
import type { DatosTens } from "./formato";
import { autorCorto, hhmm, valorRegistro } from "./formato";

/** Las pérdidas que no son diuresis: se eligen en la hoja «Otras pérdidas» de la ficha. */
export const OTRAS_PERDIDAS: readonly ClasePerdida[] = CLASES_PERDIDA.filter((c) => c !== "DIURESIS");

export const ERROR_GUARDAR = "No se pudo guardar en el teléfono. Intenta de nuevo.";

export interface EntradaAnotacion {
  paciente: Pick<PacienteTens, "pid" | "cama">;
  tipo: "TEMPERATURA" | "PERDIDA";
  /** Lo tecleado: temperatura con coma o punto decimal, o mL enteros. */
  valor: string;
  clase: ClasePerdida;
  /** Pérdida medida en mL (true) o «sin medir» (false). Se ignora en temperatura. */
  medida: boolean;
  noMedida: string;
  hora: Date;
  obs: string | null;
  corrige: string | null;
}

/** El borrador listo para validar, o el texto que explica qué falta. */
export function armarBorrador(e: EntradaAnotacion): BorradorTens | string {
  const valor = e.valor.trim();
  const comun = {
    pid: e.paciente.pid,
    cama: e.paciente.cama,
    horaControl: e.hora.toISOString(),
    obs: e.obs !== null && e.obs.trim() !== "" ? e.obs.trim() : null,
    corrige: e.corrige,
    anulado: false,
    motivo: null
  };
  if (e.tipo === "TEMPERATURA") {
    if (valor === "") return "Anota la temperatura.";
    return { ...comun, tipo: "TEMPERATURA", tempC: Number(valor.replace(",", ".")), clase: null, ml: null, noMedida: null };
  }
  if (e.medida) {
    if (valor === "") return "Anota los mL.";
    return { ...comun, tipo: "PERDIDA", tempC: null, clase: e.clase, ml: Number(valor), noMedida: null };
  }
  if (e.noMedida.trim() === "") return "Describe la cantidad o el aspecto.";
  return { ...comun, tipo: "PERDIDA", tempC: null, clase: e.clase, ml: null, noMedida: e.noMedida.trim() };
}

export type Revision =
  | { tipo: "ERROR"; motivo: string }
  | { tipo: "CONFIRMAR"; avisos: string[]; doble: RegistroTens | null; borrador: BorradorTens }
  | { tipo: "GUARDAR"; borrador: BorradorTens };

/**
 * Validación (R10, R11, R25) y aviso de doble anotación (R24, solo pérdidas nuevas, no correcciones).
 * ERROR no se guarda; CONFIRMAR pide un «sí» explícito; GUARDAR va directo.
 */
export function revisarBorrador(b: BorradorTens, datos: Pick<DatosTens, "registros" | "config">, yo: string | null, ahora = new Date()): Revision {
  const v = validar(b, ahora, datos.config);
  if (v.tipo === "RECHAZO") return { tipo: "ERROR", motivo: v.motivo };
  const avisos = v.tipo === "CONFIRMAR" ? v.avisos : [];
  const doble = b.tipo === "PERDIDA" && b.corrige === null ? posibleDoble(datos.registros, b, yo ?? "", datos.config) : null;
  if (avisos.length > 0 || doble) return { tipo: "CONFIRMAR", avisos, doble, borrador: b };
  return { tipo: "GUARDAR", borrador: b };
}

/** Texto del aviso de doble anotación (R24). */
export function textoDoble(doble: RegistroTens, yo: string | null): string {
  return `${autorCorto(doble.autor, yo)} anotó ${valorRegistro(doble)} a las ${hhmm(doble.horaControl)} en este paciente. ¿Es otra pérdida?`;
}
