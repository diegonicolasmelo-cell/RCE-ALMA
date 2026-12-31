/** Textos y formatos compartidos por las pantallas de Kaptus TENS. */

import type { PertenenciaLocal } from "../datos/db";
import { CLASES_PERDIDA, diaBalance, frescura, totales, turnoTens, vigentes } from "../core";
import type { ClasePerdida, ConfigTens, Frescura, PacienteTens, RegistroTens, Suma, Totales } from "../core";
import { NOMBRE_CLASE, dos, hhmm, ml, temp } from "../core/texto";

export { NOMBRE_CLASE, hhmm, ml, temp };

/** Todo lo que las pantallas leen de la base local, en una foto que se recarga al cambiar algo. */
export interface DatosTens {
  pacientes: PacienteTens[];
  /** Registros locales SIN los rechazados por el servidor (esos no suman ni se dibujan). */
  registros: RegistroTens[];
  rechazados: { registro: RegistroTens | null; id: string; motivo: string }[];
  /** ids de la cola aún sin subir. */
  porSubir: Set<string>;
  pendientes: number;
  /** De esos, los que esperan a que entre otra persona; y sus listas de pertenencias. */
  deOtros: number;
  pertenenciasDeOtros: number;
  /** Listas de pertenencias de esta persona sin subir (dentro de Kaptus). */
  pertenenciasMias: number;
  ultima: string | null;
  servidorEn: string | null;
  /** La última bajada se cortó entre páginas (o hay que bajar todo de nuevo): faltan registros en el teléfono. */
  bajadaAMedias: boolean;
  censoEn: string | null;
  config: ConfigTens;
  totalesServidor: Record<string, Totales>;
  error: { codigo: string; en: string } | null;
  /** Filas de pertenencias del teléfono (subidas, por subir y rechazadas). */
  pertenencias: PertenenciaLocal[];
  /** Nombre por pid, solo en memoria (dentro de Kaptus, R4). null o ausente: esta entrada no muestra nombres. */
  nombres?: ReadonlyMap<string, string> | null;
  /** pid de «Mis pacientes». null: esta entrada no los ofrece. */
  mios?: ReadonlySet<string> | null;
}

/** El nombre del paciente, «Sin nombre · cama N» si no llegó, o null en la entrada que no los muestra. */
export function nombreDe(datos: Pick<DatosTens, "nombres">, p: Pick<PacienteTens, "pid" | "cama">): string | null {
  return datos.nombres ? datos.nombres.get(p.pid) ?? `Sin nombre · cama ${p.cama}` : null;
}

const PLURAL_CLASE: Record<ClasePerdida, string> = {
  DIURESIS: "diuresis",
  VOMITO: "vómitos",
  DEPOSICION: "deposiciones",
  DRENAJE: "drenajes",
  SNG: "SNG",
  OTRA: "otras"
};

export function sinMedirTexto(clase: ClasePerdida, n: number): string {
  return `${n} ${n === 1 ? NOMBRE_CLASE[clase].toLowerCase() : PLURAL_CLASE[clase]} sin medir`;
}

/** «hoy 14:05», «ayer 23:10» o «05-12 08:00». */
export function cuando(iso: string, ahora: Date): string {
  const d = new Date(iso);
  const dia = (x: Date): number => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const dif = Math.round((dia(ahora) - dia(d)) / 86_400_000);
  if (dif === 0) return `hoy ${hhmm(d)}`;
  if (dif === 1) return `ayer ${hhmm(d)}`;
  return `${dos(d.getDate())}-${dos(d.getMonth() + 1)} ${hhmm(d)}`;
}

/** El autor es el correo que fija el servidor; se muestra la parte antes de la @, o «tú». */
export function autorCorto(autor: string, yo: string | null): string {
  if (yo !== null && autor.toLowerCase() === yo.toLowerCase()) return "tú";
  const i = autor.indexOf("@");
  return i > 0 ? autor.slice(0, i) : autor || "—";
}

/** Motivo de rechazo del servidor en palabras simples. */
export function motivoRechazo(motivo: string): string {
  switch (motivo) {
    case "PACIENTE":
      return "El paciente ya no estaba en la lista de camas cuando se envió.";
    case "ANULADO":
      return "Corregía un registro que otra persona ya había anulado.";
    case "CORRIGE":
      return "Corregía un registro que el servidor no encontró.";
    case "FORMATO":
      return "El servidor no reconoció el registro (datos incompletos o con otro formato).";
    default:
      return `El servidor no lo aceptó (${motivo}).`;
  }
}

/** Descripción corta del valor de un registro. */
export function valorRegistro(r: RegistroTens): string {
  if (r.tipo === "TEMPERATURA") return r.tempC === null ? "Temperatura" : `${temp(r.tempC)} °C`;
  const nombre = r.clase === "OTRA" ? (r.detalle ?? "").trim() : "";
  const clase = nombre || (r.clase ? NOMBRE_CLASE[r.clase] : "Pérdida");
  if (r.ml !== null) return `${clase} ${ml(r.ml)} mL`;
  return `${clase} · sin medir${r.noMedida ? `: ${r.noMedida}` : ""}`;
}

export function demografia(p: PacienteTens): string {
  const sexo = p.sexo === "F" ? "Mujer" : p.sexo === "M" ? "Hombre" : "Sexo s/d";
  return p.rangoEdad ? `${sexo} · ${p.rangoEdad}` : sexo;
}

/** Camas ocupadas como las muestra la lista: primero «Mis pacientes», después las demás, por número. */
export function camasEnOrden(datos: Pick<DatosTens, "pacientes" | "mios">): { mios: PacienteTens[]; otras: PacienteTens[] } {
  const ocupadas = datos.pacientes.filter((p) => p.ocupando).sort((a, b) => a.cama - b.cama);
  const esMio = (p: PacienteTens): boolean => datos.mios?.has(p.pid) ?? false;
  return { mios: ocupadas.filter(esMio), otras: ocupadas.filter((p) => !esMio(p)) };
}

// ── Totales que se muestran (R8, R9) ─────────────────────────────────────────

function sumaValida(x: unknown): x is Suma {
  if (typeof x !== "object" || x === null) return false;
  const s = x as Record<string, unknown>;
  const porClase = s["porClase"];
  const sinMedir = s["sinMedir"];
  if (typeof s["ml"] !== "number" || typeof porClase !== "object" || porClase === null) return false;
  if (typeof sinMedir !== "object" || sinMedir === null) return false;
  return CLASES_PERDIDA.every(
    (c) => typeof (porClase as Record<string, unknown>)[c] === "number" && typeof (sinMedir as Record<string, unknown>)[c] === "number"
  );
}

export interface TotalesMostrados {
  t: Totales;
  /** `SERVIDOR` cuando se muestra el total calculado por el servidor (R9). */
  origen: "TELEFONO" | "SERVIDOR";
  frescura: Frescura;
}

/**
 * Los totales del paciente: los del teléfono (sobre sus registros locales, sin rechazados), o los
 * del servidor cuando el teléfono no tiene nada propio por subir, el servidor los mandó, difieren,
 * y fueron calculados en el mismo turno y día de balance que se muestra (si no, ya quedaron viejos).
 */
export function totalesMostrados(datos: DatosTens, p: PacienteTens, ahora: Date): TotalesMostrados {
  const c = datos.config;
  const local = totales(datos.registros, p, ahora, c);
  const fr = frescura(datos.pendientes, datos.ultima, ahora);
  const srv = datos.totalesServidor[p.pid];
  if (datos.pendientes === 0 && srv && datos.servidorEn && sumaValida(srv.turno) && sumaValida(srv.dia) && sumaValida(srv.ingreso)) {
    const enSrv = new Date(datos.servidorEn);
    const mismoTurno = turnoTens(enSrv, c).clave === turnoTens(ahora, c).clave;
    const mismoDia = diaBalance(enSrv, c).inicio.getTime() === diaBalance(ahora, c).inicio.getTime();
    if (mismoTurno && mismoDia && JSON.stringify(srv) !== JSON.stringify(local)) {
      return { t: srv, origen: "SERVIDOR", frescura: fr };
    }
  }
  return { t: local, origen: "TELEFONO", frescura: fr };
}

/** Última temperatura vigente del paciente, o null. */
export function ultimaTemperatura(regs: readonly RegistroTens[], pid: string): RegistroTens | null {
  let mejor: RegistroTens | null = null;
  for (const r of vigentes(regs)) {
    if (r.pid !== pid || r.tipo !== "TEMPERATURA" || r.tempC === null) continue;
    if (!mejor || Date.parse(r.horaControl) > Date.parse(mejor.horaControl)) mejor = r;
  }
  return mejor;
}
