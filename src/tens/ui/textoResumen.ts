/** Lo que muestra y copia la pantalla Resumen: el resumen para ALMA más su sello de frescura. Nunca nombre ni RUT. */

import { CLASES_PERDIDA, resumenAlma, textoAlma, totales, vigentes } from "../core";
import type { BloqueAlma, PacienteTens, ResumenAlma, Suma } from "../core";
import type { DatosTens } from "./formato";
import { hhmm, totalesMostrados } from "./formato";

export interface ResumenMostrado {
  alma: ResumenAlma;
  /** Hora de la última sincronización, o null. */
  hasta: string | null;
  incompleto: boolean;
  /** Lo de este paciente que el servidor rechazó, y las pertenencias que aún no tiene. */
  avisos: string[];
}

/** Las observaciones de los controles que cuentan en el bloque, para la tabla. No van en lo que se copia. */
export function observacionesDe(datos: Pick<DatosTens, "registros">, p: PacienteTens, b: Pick<BloqueAlma, "inicio" | "fin">): { t: Date; texto: string }[] {
  return vigentes(datos.registros)
    .filter((r) => r.pid === p.pid && r.obs && !r.revisar && Date.parse(r.horaControl) >= Math.max(Date.parse(p.ingreso), b.inicio.getTime()) && Date.parse(r.horaControl) < b.fin.getTime())
    .map((r) => ({ t: new Date(r.horaControl), texto: r.obs ?? "" }));
}

const mismaSuma = (a: Suma, b: Suma): boolean =>
  a.ml === b.ml && CLASES_PERDIDA.every((c) => a.porClase[c] === b.porClase[c] && a.sinMedir[c] === b.sinMedir[c]);

/**
 * El resumen se arma con los registros del teléfono. Si la ficha muestra otro total porque el servidor
 * mandó uno distinto (turno, día o desde el ingreso, que es el único que alcanza a la noche anterior),
 * al teléfono le falta algo: se marca incompleto. También si la bajada quedó a medias, porque las
 * temperaturas que falten no se notan en ningún total.
 */
export function armarResumen(datos: DatosTens, p: PacienteTens, ahora: Date): ResumenMostrado {
  const tm = totalesMostrados(datos, p, ahora);
  const local = totales(datos.registros, p, ahora, datos.config);
  const difiere = !mismaSuma(tm.t.turno, local.turno) || !mismaSuma(tm.t.dia, local.dia) || !mismaSuma(tm.t.ingreso, local.ingreso);
  const pert = datos.pertenencias.filter((x) => x.pid === p.pid);
  const rechazados = datos.rechazados.filter((x) => x.registro?.pid === p.pid).length;
  return {
    alma: resumenAlma(datos.registros, pert.filter((x) => x.estadoLocal !== "rechazada"), p, ahora, datos.config),
    hasta: tm.frescura.hasta,
    incompleto: tm.frescura.incompleto || datos.bajadaAMedias || difiere,
    avisos: [
      ...(rechazados > 0 ? [`${rechazados} ${rechazados === 1 ? "control que no se guardó y no está" : "controles que no se guardaron y no están"} en este resumen.`] : []),
      ...(pert.some((x) => x.estadoLocal === "pendiente") ? ["Pertenencias: hay cambios por subir."] : []),
      ...(pert.some((x) => x.estadoLocal === "rechazada")
        ? ["Pertenencias: hay cambios que no se guardaron y no están en este resumen."]
        : [])
    ]
  };
}

export const textoHasta = (r: ResumenMostrado): string => `Datos hasta ${r.hasta ? hhmm(r.hasta) : "—"}`;

/** El texto que se copia: el sello primero, después el turno en curso y el anterior. */
export function textoResumen(cama: number, r: ResumenMostrado): string {
  const cabeza = `Cama ${cama} · ${textoHasta(r)}${r.incompleto ? " · Puede estar incompleto" : ""}`;
  return [
    [cabeza, ...r.avisos].join("\n"),
    textoAlma(r.alma.actual, r.incompleto),
    textoAlma(r.alma.anterior, r.incompleto)
  ].join("\n\n");
}
