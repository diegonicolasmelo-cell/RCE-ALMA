/**
 * Sumas de perdidas (PRD R4–R7) y serie de temperatura (R20).
 *
 * Solo suman las PERDIDA vigentes con `ml` entero > 0 y sin `noMedida`. Una perdida con
 * `noMedida` se cuenta aparte en `sinMedir` y nunca suma (si ademas trae `ml`, ante la duda
 * no se suma). Ningun registro anterior a `p.ingreso` suma en ninguna ventana, para que el
 * turno o el dia nunca superen al acumulado «desde el ingreso».
 * R5: un registro con `revisar` (el censo del servidor no dice que sea de ese paciente) no suma ni
 * se dibuja. Se filtra despues de `vigentes`, para que una correccion o anulacion a revisar siga
 * reemplazando a su original.
 */

import { CLASES_PERDIDA } from "./tipos";
import type { ClasePerdida, ConfigTens, PacienteTens, RegistroTens } from "./tipos";
import { diaBalance, turnoTens } from "./tiempo";
import { vigentes } from "./vigentes";

export interface Suma { ml: number; porClase: Record<ClasePerdida, number>; sinMedir: Record<ClasePerdida, number> }
export interface Totales { turno: Suma; dia: Suma; ingreso: Suma }

function porClaseEnCero(): Record<ClasePerdida, number> {
  return { DIURESIS: 0, VOMITO: 0, DEPOSICION: 0, DRENAJE: 0, SNG: 0, OTRA: 0 };
}

function sumaVacia(): Suma {
  return { ml: 0, porClase: porClaseEnCero(), sinMedir: porClaseEnCero() };
}

function esClase(x: unknown): x is ClasePerdida {
  return typeof x === "string" && (CLASES_PERDIDA as readonly string[]).includes(x);
}

function acumular(s: Suma, r: RegistroTens): void {
  if (!esClase(r.clase)) return;
  if (r.noMedida !== null && r.noMedida.trim() !== "") {
    s.sinMedir[r.clase] += 1;
    return;
  }
  if (typeof r.ml === "number" && Number.isInteger(r.ml) && r.ml > 0) {
    s.ml += r.ml;
    s.porClase[r.clase] += r.ml;
  }
}

export function totales(regs: readonly RegistroTens[], p: PacienteTens, ahora: Date, c: ConfigTens): Totales {
  const t = { turno: sumaVacia(), dia: sumaVacia(), ingreso: sumaVacia() };
  const turno = turnoTens(ahora, c);
  const dia = diaBalance(ahora, c);
  const desdeIngreso = Date.parse(p.ingreso);

  for (const r of vigentes(regs)) {
    if (r.revisar === true) continue;
    if (r.pid !== p.pid || r.tipo !== "PERDIDA") continue;
    const h = Date.parse(r.horaControl);
    // NaN en cualquiera de los dos lados deja la comparacion en falso: no suma.
    if (!(h >= desdeIngreso)) continue;
    acumular(t.ingreso, r);
    if (h >= dia.inicio.getTime() && h < dia.fin.getTime()) acumular(t.dia, r);
    if (h >= turno.inicio.getTime() && h < turno.fin.getTime()) acumular(t.turno, r);
  }
  return t;
}

/** Temperaturas vigentes con hora del control en [desde, hasta], de la mas antigua a la mas nueva. */
export function serieTemperatura(regs: readonly RegistroTens[], desde: Date, hasta: Date): { t: Date; tempC: number }[] {
  const d = desde.getTime();
  const h = hasta.getTime();
  return vigentes(regs)
    .filter((r) => r.revisar !== true && r.tipo === "TEMPERATURA" && typeof r.tempC === "number" && Number.isFinite(r.tempC))
    .map((r) => ({ t: new Date(Date.parse(r.horaControl)), tempC: r.tempC as number }))
    .filter((x) => x.t.getTime() >= d && x.t.getTime() <= h)
    .sort((a, b) => a.t.getTime() - b.t.getTime());
}
