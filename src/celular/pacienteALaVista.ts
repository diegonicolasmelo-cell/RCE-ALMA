import { camaRce } from "@core/index";
import type { CamaCensoRce, Episodio } from "@core/index";
import { pidRceDe } from "../datos/sync";

/**
 * Qué paciente tenía a la vista quien abrió un formulario (12-dic-2026). Entre abrirlo y guardarlo la cama puede
 * cambiar: P1 egresa e ingresa P2, y lo escrito para P1 no puede quedar en P2. Por eso se calcula AL ABRIR y se guarda
 * con el formulario; volver a calcularlo al guardar diría «P2» y reabriría el defecto. El servidor lo compara con el
 * paciente que la cama tiene en ese momento.
 */

/** Lo que manda un ingreso abierto con la cama libre. No tiene forma de pid. */
export const VISTA_LIBRE = "libre";

type CensoPorCama = ReadonlyMap<number, CamaCensoRce>;
type Ep = Pick<Episodio, "id" | "cama" | "pidRce">;

export const porCamaDe = (censo: readonly CamaCensoRce[]): CensoPorCama => new Map(censo.map((c) => [c.cama, c] as const));
const delCenso = (cama: string, censo: CensoPorCama): CamaCensoRce | undefined => {
  const n = camaRce(cama);
  return n === null ? undefined : censo.get(n);
};

/**
 * El paciente de una tarjeta de Entrega. `censo` es el de la MISMA lectura que trajo las historias.
 *  · ok: se sabe quién es, por el vínculo del episodio.
 *  · otro: el episodio es de un paciente y la cama, en el RCE, de otro: la historia que llegó no es de esta tarjeta.
 *  · confirmar: el episodio no está vinculado y el RCE tiene a alguien en la cama. Que esté ahí no dice que sea el
 *    mismo (puede ser uno que nadie egresó): no se muestra ni se edita su historia hasta que el kine lo confirme.
 *  · sin-ingreso: el RCE tiene la cama libre, todavía no conoce a este paciente.
 *  · desconocido: no llegó el censo de esa cama.
 * `duda`: la pregunta «¿es el mismo?» que el celular ya tuviera pendiente para el episodio.
 */
export type QuienEntrega =
  | { readonly estado: "ok"; readonly pid: string }
  | { readonly estado: "confirmar"; readonly cama: CamaCensoRce }
  | { readonly estado: "otro" | "sin-ingreso" | "desconocido" };
export function pacienteDeEntrega(ep: Ep, censo: CensoPorCama, duda?: CamaCensoRce): QuienEntrega {
  const propio = pidRceDe(ep);
  const c = delCenso(ep.cama, censo);
  if (propio) return c?.ocupada && c.pid && c.pid !== propio ? { estado: "otro" } : { estado: "ok", pid: propio };
  if (c && !c.ocupada) return { estado: "sin-ingreso" };
  const ocupante = c ?? duda;
  return ocupante?.pid ? { estado: "confirmar", cama: ocupante } : { estado: "desconocido" };
}

/**
 * Lo que tenía a la vista quien abre «Completar en el RCE»: el paciente del episodio o la cama libre. Si el episodio no
 * está vinculado y el RCE tiene a alguien en la cama, primero hay que confirmar que es el mismo (`confirmar`).
 */
export function vistaDeIngreso(ep: Ep, censo: CensoPorCama): { readonly pidVisto: string } | { readonly confirmar: CamaCensoRce } {
  const propio = pidRceDe(ep);
  if (propio) return { pidVisto: propio };
  const c = delCenso(ep.cama, censo);
  return c?.ocupada && c.pid ? { confirmar: c } : { pidVisto: VISTA_LIBRE };
}

/** ¿El nombre y el RUT que el RCE da para esa cama son del paciente de esta tarjeta? Solo así se precargan. */
export function esElDeLaCama(ep: Ep, censo: CensoPorCama): boolean {
  const propio = pidRceDe(ep);
  return propio !== "" && delCenso(ep.cama, censo)?.pid === propio;
}

/**
 * El nombre, la edad y el RUT que el RCE da para la cama, solo si son del paciente de esta tarjeta: si la cama allá es de
 * otro (o no se sabe si es el mismo), no se le muestran a este ni se abren los exámenes del otro (13-dic-2026).
 */
export function datosDeLaTarjeta<P>(ep: Ep, censo: CensoPorCama, porCama: ReadonlyMap<number, P>): P | undefined {
  const c = delCenso(ep.cama, censo);
  return c?.ocupada && c.pid !== pidRceDe(ep) ? undefined : porCama.get(Number(camaRce(ep.cama)));
}

/**
 * ¿Falta el RUT de este paciente en el RCE? Django lo dice en el censo. El Apps Script no: se deduce solo si manda los RUT
 * (trae los enlaces de exámenes). Con la cama libre allá, el RCE todavía no tiene al paciente. Si la cama es de otro o no
 * se sabe, aquí no se dice nada: para eso está la pregunta.
 */
export function faltaRutEnRce(ep: Ep, censo: CensoPorCama, rutQueLlego: string | undefined, mandaRut: boolean): boolean {
  const c = delCenso(ep.cama, censo);
  if (!c) return false;
  if (!c.ocupada) return true;
  if (c.pid !== pidRceDe(ep)) return false;
  return c.faltaRut ?? (mandaRut && !rutQueLlego);
}

/** La historia que se está escribiendo. Vive en la pantalla de Entrega y no en la tarjeta, que puede desaparecer. */
export interface BorradorHistoria {
  readonly epId: string;
  readonly cama: string;
  /** El paciente a la vista al abrir el editor («» = no se sabe). */
  readonly pid: string;
  readonly inicial: string;
  readonly texto: string;
}

/** El texto a conservar si la tarjeta que se editaba ya no está (el paciente egresó mientras se escribía). */
export function textoSalvado(b: BorradorHistoria | null, epsALaVista: readonly string[]): string | null {
  if (!b || epsALaVista.includes(b.epId) || !b.texto.trim() || b.texto === b.inicial) return null;
  return b.texto;
}
