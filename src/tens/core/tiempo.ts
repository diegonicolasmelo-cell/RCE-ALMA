/**
 * Turnos y dia de balance de Kaptus TENS, en hora local del dispositivo (como src/core/turnos.ts).
 * La madrugada pertenece a la noche que empezo el dia anterior. Las horas vienen de ConfigTens
 * (P02: 08:00 y 20:00 mientras no se decida), no de constantes.
 */

import type { ConfigTens } from "./tipos";

export interface TurnoTens {
  /** `YYYY-MM-DD:DIA` o `YYYY-MM-DD:NOCHE`, con la fecha en que empezo el turno. */
  clave: string;
  tipo: "DIA" | "NOCHE";
  /** Inicio incluido. */
  inicio: Date;
  /** Fin excluido: es el inicio del turno siguiente. */
  fin: Date;
}

function ymd(d: Date): string {
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${mm}-${dd}`;
}

/** La fecha `f` (o la del dia anterior) a la hora `h` en punto, hora local. */
function aLas(f: Date, h: number, diasAntes = 0): Date {
  return new Date(f.getFullYear(), f.getMonth(), f.getDate() - diasAntes, h, 0, 0, 0);
}

export function turnoTens(f: Date, c: ConfigTens): TurnoTens {
  const inicioDiaHoy = aLas(f, c.horaDia);
  const inicioNocheHoy = aLas(f, c.horaNoche);

  if (f >= inicioDiaHoy && f < inicioNocheHoy) {
    return { clave: `${ymd(inicioDiaHoy)}:DIA`, tipo: "DIA", inicio: inicioDiaHoy, fin: inicioNocheHoy };
  }

  // Noche: desde horaNoche hasta el horaDia siguiente. Antes de horaDia es la noche de ayer.
  const inicio = f < inicioDiaHoy ? aLas(f, c.horaNoche, 1) : inicioNocheHoy;
  const fin = aLas(inicio, c.horaDia, -1);
  return { clave: `${ymd(inicio)}:NOCHE`, tipo: "NOCHE", inicio, fin };
}

/** Dia de balance (P03, por defecto): del inicio del turno dia al inicio del turno dia siguiente. */
export function diaBalance(f: Date, c: ConfigTens): { inicio: Date; fin: Date } {
  const inicioHoy = aLas(f, c.horaDia);
  const inicio = f < inicioHoy ? aLas(f, c.horaDia, 1) : inicioHoy;
  return { inicio, fin: aLas(inicio, c.horaDia, -1) };
}
