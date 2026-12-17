/**
 * El permiso propio del PC que guarda las hojas APK (MOVIL_PC_RESPALDO de Django, `servidor/movil/pc_respaldo.py`). Lo da
 * Coordinación en ese PC; no vence con el turno y solo sirve para leer lo que llevan las hojas. No es una sesión: no abre
 * la pantalla ni firma nada.
 */
import { leerMeta } from "./db";
import type { BaseLocal } from "./db";

export const CLAVE_PERMISO_PC = "permisoPcRespaldo";
/** Lo rechazó el servidor: lo quitaron, o pasó mucho tiempo sin uso. Vale hasta que se dé otro. */
export const CLAVE_PERMISO_PC_CAIDO = "permisoPcRespaldoCaido";

export interface PermisoPc {
  /** La dirección que lo entregó: a otra no se le manda. */
  readonly url: string;
  readonly permiso: string;
  /** Su número en la lista del servidor. */
  readonly id: number;
  readonly nombre: string;
}

/** El permiso de este PC para el servidor con el que habla ahora, o null. */
export async function leerPermisoPc(db: BaseLocal, destino: string | null): Promise<PermisoPc | null> {
  const p = await leerMeta<PermisoPc>(db, CLAVE_PERMISO_PC);
  return p && destino && p.url === destino ? p : null;
}
