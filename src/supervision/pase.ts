/**
 * El PASE de las pautas (7-dic-2026): lo entrega el servidor al login de Supervisión y Coordinación y vence en 12 h.
 * Vive en este equipo junto a la sesión; sin él (entró con huella o venció) la pantalla pide la clave otra vez.
 */
import type { BaseLocal as Db } from "../datos/db";
import { guardarMeta, leerMeta } from "../datos/db";

export const CLAVE_PASE = "pasePautas";

export interface PaseGuardado { readonly correo: string; readonly pase: string; readonly vence: string }

export async function guardarPase(db: Db, p: PaseGuardado): Promise<void> {
  await guardarMeta(db, CLAVE_PASE, p);
}

/** El pase de este usuario, si sigue vigente (con 5 min de margen). */
export async function leerPase(db: Db, correo: string, ahora = Date.now()): Promise<string | null> {
  const p = await leerMeta<PaseGuardado>(db, CLAVE_PASE);
  if (!p || p.correo !== correo) return null;
  return Date.parse(p.vence) - 5 * 60_000 > ahora ? p.pase : null;
}

export async function borrarPase(db: Db): Promise<void> {
  await db.meta.delete(CLAVE_PASE);
}
