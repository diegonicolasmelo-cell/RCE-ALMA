/**
 * 📋 Pautas de supervisión IAAS (PCIAAS v0.6) — perfil Supervisión · Enfermería (PRD_PAUTAS_IAAS.md, 7-dic-2026).
 * Una pauta aplicada = UNA observación = una columna de la hoja de papel.
 */

/** Respuesta a un requisito: Sí, No o N/A (N/A solo en las pautas cuyo papel lo trae). */
export type Respuesta = "S" | "N" | "NA";

/** Lo que el celular manda a guardar. El servidor recalcula «Cumple» y pone quién la aplicó. */
export interface RegistroPauta {
  readonly id: string;
  readonly pagina: number;
  /** «yyyy-MM-dd» */
  readonly fecha: string;
  readonly supervisado?: string;
  readonly estamento?: string;
  readonly cama?: number;
  readonly producto?: string;
  readonly respuestas: readonly Respuesta[];
  readonly observacion?: string;
}

/** Lo que devuelve el servidor al listar un mes. `paciente` es la «RUT o CP» resuelta en el RCE (solo para la hoja). */
export interface PautaAplicada {
  readonly id: string;
  readonly fecha: string;
  readonly registrado: string;
  readonly pagina: number;
  readonly version: string;
  readonly aplico: string;
  readonly supervisado: string;
  readonly estamento: string;
  readonly cama: string;
  readonly paciente: string;
  readonly producto: string;
  readonly respuestas: readonly Respuesta[];
  /** "SI" | "NO" | "" (todo N/A: sin veredicto) */
  readonly cumple: string;
  readonly observacion: string;
  readonly anulada: boolean;
  /** "supervision" (este perfil) o "kinesiologia" (pág. 26 aplicada como evento desde la ficha). */
  readonly origen: string;
}
