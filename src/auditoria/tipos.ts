/**
 * 🛡️ Auditoría en Kaptus (PRD_AUDITORIA_EN_KAPTUS.md del RCE, 9-dic-2026). Lo que entrega `auditoriaLeer`: solo
 * para ubicar el problema (cama, tipo, hora, motivo, quién), nunca contenido clínico ni RUT.
 */
export interface RegistroCelular {
  readonly id: string;
  readonly cama: string;
  readonly tipo: string;
  readonly evento: string;
  readonly hora: string;
  readonly firma: string;
  readonly motivo?: string;
  /** Cuándo se anotó el problema. */
  readonly ts?: string;
  /** Desde cuándo espera (solo «en espera»). */
  readonly creado?: string;
  /** El detalle venía truncado y no se pudo leer entero. */
  readonly incompleto?: boolean;
}

export interface EventoVm {
  readonly cama: string;
  readonly episodio: string;
  readonly codigo: string;
  readonly fecha: string;
  readonly hora: string;
  readonly firma: string;
  readonly estado: string;
  readonly recibido: string;
}

export interface FilaRegistro {
  readonly ts: string;
  readonly fuente: "celular" | "rce";
  readonly quien: string;
  readonly accion: string;
  readonly detalle: string;
  readonly entidad?: string;
}

export interface DatosAuditoria {
  readonly dias: number;
  readonly generado: string;
  readonly noLlego: readonly RegistroCelular[];
  readonly vinculo: readonly RegistroCelular[];
  readonly enEspera: readonly RegistroCelular[];
  readonly identidad: readonly { readonly ts: string; readonly quien: string; readonly campos: string }[];
  readonly claves: readonly { readonly ts: string; readonly quien: string }[];
  readonly cambios: readonly FilaRegistro[];
  readonly vm: readonly EventoVm[];
  readonly registro: readonly FilaRegistro[];
}
