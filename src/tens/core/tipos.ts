/**
 * Contrato compartido de Kaptus TENS (docs/prd/PLAN_KAPTUS_TENS.md, «Contrato compartido»).
 * Ningun tipo lleva nombre, RUT, edad exacta ni diagnostico (PRD NO4).
 */

export type ClasePerdida = "DIURESIS" | "VOMITO" | "DEPOSICION" | "DRENAJE" | "SNG" | "OTRA";
export interface RegistroTens {
  id: string;                    // uuid creado en el teléfono
  pid: string;                   // identificador del paciente según el censo
  cama: number;                  // cama al anotar, solo referencia
  tipo: "TEMPERATURA" | "PERDIDA";
  horaControl: string;           // ISO; decide turno y día
  tempC: number | null;          // un decimal
  clase: ClasePerdida | null;
  ml: number | null;             // entero > 0 si fue medida
  noMedida: string | null;       // cantidad o aspecto, máx. 60 caracteres
  detalle: string | null;        // qué pérdida es; solo con OTRA, máx. 40 (los guardados antes no lo traen)
  obs: string | null;            // máx. 140
  autor: string;                 // lo fija el servidor desde la sesión
  corrige: string | null;        // id del registro que reemplaza
  anulado: boolean;              // true = este registro anula a `corrige`
  motivo: string | null;
  recibidoEn: string | null;     // ISO del servidor; null mientras no sube
  revisar: boolean;              // R23
}
export interface PacienteTens {
  pid: string; cama: number; ingreso: string; sexo: "M" | "F" | null;
  rangoEdad: string; ocupando: boolean; vistoEn: string;
}
export interface ConfigTens {
  horaDia: number; horaNoche: number; tempMin: number; tempMax: number; mlMax: number;
  minutosDoble: number; minutosReloj: number; horasAtras: number;
}
export const CONFIG_POR_DEFECTO: ConfigTens =
  { horaDia: 8, horaNoche: 20, tempMin: 34, tempMax: 41, mlMax: 2000, minutosDoble: 30, minutosReloj: 5, horasAtras: 24 };

/** Clases de pérdida en el orden en que se muestran (P04, valor por defecto). */
export const CLASES_PERDIDA: readonly ClasePerdida[] = ["DIURESIS", "VOMITO", "DEPOSICION", "DRENAJE", "SNG", "OTRA"];
/** Las que se anotan dentro de Kaptus (R6). La entrada suelta `/app/tens/` sigue ofreciendo las seis. */
export const CLASES_NUEVAS: readonly ClasePerdida[] = ["DIURESIS", "OTRA"];
/** Largo máximo de `detalle`, en unidades UTF-16 (el mismo del servidor). */
export const MAX_DETALLE = 40;
