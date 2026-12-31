/**
 * Reglas para armar y revisar una anotación antes de guardarla, compartidas por la pantalla Anotar
 * y por las casillas directas de la ficha del paciente (Temperatura y Diuresis). Una sola fuente:
 * los textos de error y de confirmación son los mismos en los dos caminos.
 */

import { pareceRut, posibleDoble, problemaDetalle, turnoTens, validar } from "../core";
import type { ClasePerdida, ConfigTens, PacienteTens, RegistroTens } from "../core";
import type { BorradorTens } from "../datos/db";
import type { DatosTens } from "./formato";
import { autorCorto, hhmm, valorRegistro } from "./formato";

export const ERROR_GUARDAR = "No se pudo guardar en el teléfono. Intenta de nuevo.";

export interface EntradaAnotacion {
  paciente: Pick<PacienteTens, "pid" | "cama">;
  tipo: "TEMPERATURA" | "PERDIDA";
  /** Lo tecleado: temperatura con coma o punto decimal, o mL enteros. */
  valor: string;
  clase: ClasePerdida;
  /** Pérdida medida en mL (true) o «sin medir» (false). Se ignora en temperatura y en OTRA, que siempre se mide. */
  medida: boolean;
  noMedida: string;
  /** Qué pérdida es. Solo se usa con OTRA. */
  detalle: string;
  hora: Date;
  obs: string | null;
  /** El registro que se corrige, o null si es una anotación nueva. */
  corrige: Pick<RegistroTens, "id" | "cama" | "revisar"> | null;
}

/**
 * La cama con que va una corrección o una anulación: la del registro original, que es donde se anotó. Si el original
 * está por revisar, su cama no sirvió para ubicarlo: va la actual. De quién es el reemplazo lo decide el servidor
 * (`correccion_de_lo_suyo` y `a_revisar`), también si se corrigió la hora después de un traslado.
 */
function camaDeReemplazo(original: Pick<RegistroTens, "cama" | "revisar">, actual: number): number {
  return original.revisar ? actual : original.cama;
}

/** El borrador listo para validar, o el texto que explica qué falta. */
export function armarBorrador(e: EntradaAnotacion): BorradorTens | string {
  const valor = e.valor.trim();
  if (pareceRut(e.obs ?? "")) return "La observación parece traer un RUT: quítalo para poder guardar.";
  const comun = {
    pid: e.paciente.pid,
    cama: e.corrige ? camaDeReemplazo(e.corrige, e.paciente.cama) : e.paciente.cama,
    horaControl: e.hora.toISOString(),
    obs: e.obs !== null && e.obs.trim() !== "" ? e.obs.trim() : null,
    corrige: e.corrige?.id ?? null,
    anulado: false,
    motivo: null
  };
  if (e.tipo === "TEMPERATURA") {
    if (valor === "") return "Anota la temperatura.";
    return { ...comun, tipo: "TEMPERATURA", tempC: Number(valor.replace(",", ".")), clase: null, ml: null, noMedida: null, detalle: null };
  }
  const esOtra = e.clase === "OTRA";
  const detalle = esOtra && e.detalle.trim() !== "" ? e.detalle.trim() : null;
  if (e.medida || esOtra) {
    if (valor === "") return esOtra ? "Anota la cantidad en mL" : "Anota los mL.";
    return { ...comun, tipo: "PERDIDA", tempC: null, clase: e.clase, ml: Number(valor), noMedida: null, detalle };
  }
  if (e.noMedida.trim() === "") return "Describe la cantidad o el aspecto.";
  if (pareceRut(e.noMedida)) return "La cantidad o el aspecto parece traer un RUT: quítalo para poder guardar.";
  return { ...comun, tipo: "PERDIDA", tempC: null, clase: e.clase, ml: null, noMedida: e.noMedida.trim(), detalle };
}

/**
 * La anulación de `r`, con sus valores para que el historial diga qué se anuló. El nombre de la pérdida
 * solo se copia si el servidor lo acepta: si no, rechazaría la anulación y el registro no se podría anular.
 * `camaActual` es la del paciente ahora (ver `camaDeReemplazo`).
 */
export function armarAnulacion(r: RegistroTens, camaActual: number, motivo: string): BorradorTens {
  return {
    pid: r.pid,
    cama: camaDeReemplazo(r, camaActual),
    tipo: r.tipo,
    horaControl: r.horaControl,
    tempC: r.tempC,
    clase: r.clase,
    ml: r.ml,
    noMedida: r.noMedida,
    detalle: r.clase === "OTRA" && problemaDetalle(r.clase, r.detalle) === null ? (r.detalle ?? "").trim() : null,
    obs: null,
    corrige: r.id,
    anulado: true,
    motivo: motivo.trim()
  };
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

// ── Control completo (dentro de Kaptus) ──────────────────────────────────────

/** «Cantidad o aspecto» de una pérdida sin medir. */
export const RAPIDAS = ["Escasa", "Moderada", "Abundante", "Líquida"];

/** «HH:MM» en la fecha de `base`; si queda en el futuro respecto de `ahora`, el día anterior. */
export function resolverHora(texto: string, base: Date, ahora: Date): Date | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(texto);
  if (!m) return null;
  const d = new Date(base.getFullYear(), base.getMonth(), base.getDate(), Number(m[1]), Number(m[2]), 0, 0);
  if (d.getTime() > ahora.getTime()) d.setDate(d.getDate() - 1);
  return d;
}

const inicioTurno = (d: Date, config: ConfigTens): number => turnoTens(d, config).inicio.getTime();

/**
 * Qué horas se aceptan (Manuel, 30-dic-2026): se puede cambiar la hora, no el día; solo hacia atrás, y nunca antes del ingreso a la
 * UCI. `referencia` es cuándo se escribió, o el registro que se corrige. El turno de noche cruza la medianoche: dentro de un mismo
 * turno no es otro día. Devuelve el motivo para no guardar, o null.
 */
export function horaNoPermitida(h: Date, referencia: Date, ahora: Date, ingreso: string, config: ConfigTens): string | null {
  const otroDia = h.toDateString() !== referencia.toDateString() && inicioTurno(h, config) !== inicioTurno(referencia, config);
  if (otroDia || h > ahora) return "Esa hora aún no llega o es de otro día. Puedes cambiar la hora, no el día.";
  const i = new Date(Math.floor(Date.parse(ingreso) / 60_000) * 60_000);   // por minuto, como se escribe
  return h < i ? `La hora no puede ser anterior al ingreso a la UCI (${hhmm(i)}).` : null;
}

/** La misma hora del día siguiente, si es la que cae en el turno de `referencia` (a las 23:58, «00:00» es la que viene, no la que pasó). */
function enSuTurno(h: Date, referencia: Date, config: ConfigTens): Date {
  const siguiente = new Date(h);
  siguiente.setDate(siguiente.getDate() + 1);
  return inicioTurno(siguiente, config) === inicioTurno(referencia, config) ? siguiente : h;
}

/** La hora de un control, contra el momento en que se escribió. Si entonces aún no llegaba y ya pasó, es la de ese mismo día. */
export function resolverControl(texto: string, base: Date, ahora: Date, config: ConfigTens): Date | null {
  const r = resolverHora(texto, base, base);
  if (!r) return null;
  const h = enSuTurno(r, base, config);
  return h.toDateString() !== base.toDateString() && inicioTurno(h, config) !== inicioTurno(base, config) ? resolverHora(texto, base, ahora) : h;
}

/** La hora de una corrección: en la fecha del registro, o la del día siguiente si es de su mismo turno de noche (23:50 → 00:10). */
export function resolverCorreccion(texto: string, original: Date, ahora: Date, config: ConfigTens): Date | null {
  const h = resolverHora(texto, original, ahora);
  return h && enSuTurno(h, original, config);
}

/** Lo escrito en el control de un paciente, antes de guardar. */
export interface ControlTens {
  /** «HH:MM», o null mientras no se escribe nada: se muestra la de ahora. */
  hora: string | null;
  /** ISO de cuándo se puso la hora: contra ese momento se decide si es de hoy o de ayer, y no cambia al guardar. */
  base: string | null;
  temp: string;
  diuresis: string;
  sinMedir: boolean;
  noMedida: string;
  otra: string;
  otraMl: string;
  obs: string;
}

export const CONTROL_VACIO: ControlTens = { hora: null, base: null, temp: "", diuresis: "", sinMedir: false, noMedida: "", otra: "", otraMl: "", obs: "" };

export const controlVacio = (c: ControlTens): boolean => [c.temp, c.diuresis, c.noMedida, c.otra, c.otraMl, c.obs].every((x) => x.trim() === "");

/** Un control sin datos no conserva una hora vieja: pasado este rato sin tocarlo (`toque`) vuelve a la de ahora. */
export const MIN_HORA_SIN_DATOS = 10;
export const horaVencida = (c: ControlTens, ahora: Date, toque = 0): boolean =>
  c.base !== null && controlVacio(c) && ahora.getTime() - Math.max(Date.parse(c.base), toque) > MIN_HORA_SIN_DATOS * 60_000;

/** Lo escrito, en una línea, para no perderlo de vista si ya no se puede guardar. */
export const textoControl = (c: ControlTens): string => [
  c.temp && `Temperatura ${c.temp} °C`,
  c.sinMedir ? c.noMedida && `Diuresis sin medir: ${c.noMedida}` : c.diuresis && `Diuresis ${c.diuresis} mL`,
  (c.otra || c.otraMl) && `${c.otra || "Otra pérdida"} ${c.otraMl} mL`,
  c.obs && `Observación: ${c.obs}`
].filter(Boolean).join(" · ");

/** Los registros del control, todos con la misma hora, o qué falta. La observación va en el primero. */
export function armarControl(paciente: Pick<PacienteTens, "pid" | "cama">, c: ControlTens, hora: Date): BorradorTens[] | string {
  const comun = { paciente, hora, medida: true, noMedida: "", detalle: "", obs: null, corrige: null };
  const entradas: EntradaAnotacion[] = [];
  if (c.temp.trim() !== "") entradas.push({ ...comun, tipo: "TEMPERATURA", valor: c.temp, clase: "DIURESIS" });
  if (c.sinMedir || c.diuresis.trim() !== "") {
    entradas.push({ ...comun, tipo: "PERDIDA", valor: c.diuresis, clase: "DIURESIS", medida: !c.sinMedir, noMedida: c.noMedida });
  }
  if (c.otra.trim() !== "" || c.otraMl.trim() !== "") entradas.push({ ...comun, tipo: "PERDIDA", valor: c.otraMl, clase: "OTRA", detalle: c.otra });
  if (entradas.length === 0) return "Anota al menos la temperatura o una pérdida.";
  const salida: BorradorTens[] = [];
  for (const [i, e] of entradas.entries()) {
    const b = armarBorrador(i === 0 ? { ...e, obs: c.obs } : e);
    if (typeof b === "string") return b;
    salida.push(b);
  }
  return salida;
}

/** Revisa el control entero: un error frena todo y los avisos se confirman juntos. */
export function revisarControl(
  bs: readonly BorradorTens[], datos: Pick<DatosTens, "registros" | "config">, yo: string | null, ahora = new Date()
): { tipo: "ERROR"; motivo: string } | { tipo: "CONFIRMAR"; avisos: string[] } | { tipo: "GUARDAR" } {
  const avisos = new Set<string>();
  for (const b of bs) {
    const r = revisarBorrador(b, datos, yo, ahora);
    if (r.tipo === "ERROR") return r;
    if (r.tipo !== "CONFIRMAR") continue;
    if (r.doble) avisos.add(textoDoble(r.doble, yo));
    for (const a of r.avisos) avisos.add(a);
  }
  return avisos.size > 0 ? { tipo: "CONFIRMAR", avisos: [...avisos] } : { tipo: "GUARDAR" };
}

/** Texto del aviso de doble anotación (R24). */
export function textoDoble(doble: RegistroTens, yo: string | null): string {
  return `${autorCorto(doble.autor, yo)} anotó ${valorRegistro(doble)} a las ${hhmm(doble.horaControl)} en este paciente. ¿Es otra pérdida?`;
}
