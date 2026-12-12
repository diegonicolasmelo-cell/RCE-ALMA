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
const pidDelCenso = (cama: string, censo: CensoPorCama): string => {
  const n = camaRce(cama);
  const c = n === null ? undefined : censo.get(n);
  return c?.ocupada ? c.pid ?? "" : "";
};

/**
 * El paciente de una tarjeta de Entrega. `censo` es el de la MISMA lectura que trajo las historias: si su paciente no
 * es el del episodio, la historia que llegó es de otro y no se muestra ni se edita en esta tarjeta.
 */
export function pacienteDeEntrega(ep: Ep, censo: CensoPorCama): { readonly estado: "ok"; readonly pid: string } | { readonly estado: "otro" | "desconocido" } {
  const propio = pidRceDe(ep);
  const leido = pidDelCenso(ep.cama, censo);
  if (propio && leido && propio !== leido) return { estado: "otro" };
  const pid = propio || leido;
  return pid ? { estado: "ok", pid } : { estado: "desconocido" };
}

/** Lo que tenía a la vista quien abre «Completar en el RCE»: el paciente del episodio, el de la cama, o la cama libre. */
export function vistaDeIngreso(ep: Ep, censo: CensoPorCama): string {
  return pidRceDe(ep) || pidDelCenso(ep.cama, censo) || VISTA_LIBRE;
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
