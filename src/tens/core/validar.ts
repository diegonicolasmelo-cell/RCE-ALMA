/**
 * Validacion antes de guardar (PRD R10, R11, R24, R25; limites de P04 en ConfigTens).
 *
 * RECHAZO: hora futura o ilegible; mas de `horasAtras` horas atras; temperatura sin valor, fuera
 * de 25–45 °C o con mas de un decimal; perdida sin clase, sin `ml` ni `noMedida`, con los dos a
 * la vez, o con `ml` no entero o ≤ 0; textos mas largos que el contrato (60 y 140).
 * CONFIRMAR: temperatura bajo `tempMin` o sobre `tempMax`, `ml` sobre `mlMax`, hora anterior al
 * turno en curso (cuenta para el turno al que pertenece esa hora).
 * OTRA (R6): exige `detalle` (hasta 40, sin RUT) y `ml`; no vale «sin medir». Ningun otro registro
 * lleva `detalle`.
 * Una anulacion no lleva valores: necesita `corrige` y `motivo`, y respeta las reglas de hora.
 */

import type { ClasePerdida, ConfigTens, RegistroTens } from "./tipos";
import { CLASES_PERDIDA, MAX_DETALLE } from "./tipos";
import { pareceRut } from "./pertenencias";
import { turnoTens } from "./tiempo";
import { vigentes } from "./vigentes";

export type Veredicto = { tipo: "OK" } | { tipo: "CONFIRMAR"; avisos: string[] } | { tipo: "RECHAZO"; motivo: string };

/** Limites fisicos: fuera de ellos no es un dato creible, se rechaza (no se confirma). */
export const TEMP_RECHAZO_MIN = 25;
export const TEMP_RECHAZO_MAX = 45;
export const MAX_NO_MEDIDA = 60;
export const MAX_OBS = 140;

const MIN = 60_000;
const rechazo = (motivo: string): Veredicto => ({ tipo: "RECHAZO", motivo });
/** Tambien undefined: los registros guardados antes de existir un campo no lo traen. */
const vacio = (s: string | null | undefined): boolean => (s ?? "").trim() === "";

/** Lo que tiene de malo el nombre de la perdida para esa clase, o null si el servidor lo acepta. */
export function problemaDetalle(clase: ClasePerdida | null, detalle: string | null | undefined): string | null {
  if (clase !== "OTRA") return vacio(detalle) ? null : "Solo «Otra» pérdida lleva nombre.";
  const texto = (detalle ?? "").trim();
  if (texto === "") return "Escribe qué pérdida es";
  if (pareceRut(texto)) return "No escribas datos del paciente";
  if (texto.length > MAX_DETALLE) return `El nombre de la pérdida admite hasta ${MAX_DETALLE} caracteres.`;
  return null;
}

export function validar(
  b: Omit<RegistroTens, "id" | "autor" | "recibidoEn" | "revisar">,
  ahora: Date,
  c: ConfigTens
): Veredicto {
  const h = Date.parse(b.horaControl);
  if (!Number.isFinite(h)) return rechazo("La hora del control no es válida.");
  if (h > ahora.getTime()) return rechazo("La hora del control no puede ser futura.");
  if (ahora.getTime() - h > c.horasAtras * 60 * MIN) {
    return rechazo(`La hora del control no puede ser anterior en más de ${c.horasAtras} horas.`);
  }
  if (b.obs !== null && b.obs.length > MAX_OBS) return rechazo(`La observación admite hasta ${MAX_OBS} caracteres.`);

  if (b.anulado) {
    if (b.corrige === null) return rechazo("Una anulación debe indicar qué registro anula.");
    if (vacio(b.motivo)) return rechazo("Una anulación necesita un motivo.");
    return { tipo: "OK" };
  }

  const avisos: string[] = [];
  const detalleMalo = problemaDetalle(b.tipo === "PERDIDA" ? b.clase : null, b.detalle);
  if (detalleMalo !== null) return rechazo(detalleMalo);

  if (b.tipo === "TEMPERATURA") {
    const t = b.tempC;
    if (t === null || !Number.isFinite(t)) return rechazo("Falta el valor de la temperatura.");
    if (t < TEMP_RECHAZO_MIN || t > TEMP_RECHAZO_MAX) {
      return rechazo(`La temperatura debe estar entre ${TEMP_RECHAZO_MIN} y ${TEMP_RECHAZO_MAX} °C.`);
    }
    if (Math.round(t * 10) / 10 !== t) return rechazo("La temperatura se anota con un decimal.");
    if (t < c.tempMin) avisos.push(`Temperatura bajo ${c.tempMin} °C. ¿Confirmas el valor?`);
    if (t > c.tempMax) avisos.push(`Temperatura sobre ${c.tempMax} °C. ¿Confirmas el valor?`);
  } else {
    if (b.clase === null || !(CLASES_PERDIDA as readonly string[]).includes(b.clase)) {
      return rechazo("Falta la clase de pérdida.");
    }
    const sinMedir = !vacio(b.noMedida);
    if (b.ml === null && b.clase === "OTRA") return rechazo("Anota la cantidad en mL");
    if (b.ml === null && !sinMedir) return rechazo("Anota los mL o describe la pérdida sin medir.");
    if (b.ml !== null && sinMedir) return rechazo("Una pérdida es medida en mL o sin medir, no las dos.");
    if (b.noMedida !== null && b.noMedida.length > MAX_NO_MEDIDA) {
      return rechazo(`La descripción sin medir admite hasta ${MAX_NO_MEDIDA} caracteres.`);
    }
    if (b.ml !== null) {
      if (!Number.isInteger(b.ml) || b.ml <= 0) return rechazo("Los mL deben ser un número entero mayor que cero.");
      if (b.ml > c.mlMax) avisos.push(`Más de ${c.mlMax.toLocaleString("es-CL")} mL en un registro. ¿Confirmas el valor?`);
    }
  }

  if (h < turnoTens(ahora, c).inicio.getTime()) {
    avisos.push("La hora es anterior al turno en curso: el registro contará para el turno de esa hora.");
  }

  return avisos.length > 0 ? { tipo: "CONFIRMAR", avisos } : { tipo: "OK" };
}

/**
 * R24: una perdida vigente de la misma clase y paciente, anotada por otra persona a `minutosDoble`
 * o menos de la hora del nuevo registro (antes o despues). Devuelve la mas cercana, o null.
 */
export function posibleDoble(
  regs: readonly RegistroTens[],
  nuevo: Pick<RegistroTens, "pid" | "clase" | "horaControl">,
  yo: string,
  c: ConfigTens
): RegistroTens | null {
  const h = Date.parse(nuevo.horaControl);
  if (!Number.isFinite(h) || nuevo.clase === null) return null;
  const clase: ClasePerdida = nuevo.clase;
  let mejor: RegistroTens | null = null;
  let mejorDist = Infinity;
  for (const r of vigentes(regs)) {
    if (r.tipo !== "PERDIDA" || r.pid !== nuevo.pid || r.clase !== clase || r.autor === yo) continue;
    const dist = Math.abs(Date.parse(r.horaControl) - h);
    if (dist <= c.minutosDoble * MIN && dist < mejorDist) {
      mejor = r;
      mejorDist = dist;
    }
  }
  return mejor;
}

/** R25: el reloj del telefono difiere del servidor en mas de `minutosReloj`. Ilegible = desfasado. */
export function relojDesfasado(servidorEn: string, ahoraLocal: Date, c: ConfigTens): boolean {
  const s = Date.parse(servidorEn);
  if (!Number.isFinite(s)) return true;
  return Math.abs(s - ahoraLocal.getTime()) > c.minutosReloj * MIN;
}
