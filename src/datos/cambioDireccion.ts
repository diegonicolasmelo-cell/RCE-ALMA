import Dexie from "dexie";
import type { BaseLocal } from "./db";
import { loSube } from "./sync";
import { PREFIJO_INGRESO_PENDIENTE } from "../celular/ingresoPendiente";

/**
 * «Kaptus cambió de dirección» (30-dic-2026, Diego): la app se publica en kaptus.kaironda.com/app/ y la página de GitHub
 * se deja de usar. Lo que no se ha subido vive en ESTE sitio y no pasa solo al otro: por eso el aviso no redirige, dice
 * qué falta por subir y recién con todo arriba ofrece cambiarse.
 */
export const HOST_ANTIGUO = "diegonicolasmelo-cell.github.io";
export const DIRECCION_NUEVA = "https://kaptus.kaironda.com/app/";

export const enDireccionAntigua = (host: string): boolean => host === HOST_ANTIGUO;

export interface PorSubir {
  /** Lo de quien tiene la sesión: sube solo con señal. */
  readonly mios: number;
  /** De otra persona del equipo: sube cuando ella entra en este teléfono. */
  readonly deOtros: number;
  /** El servidor los rechazó: no se reintentan y solo están en este teléfono. */
  readonly rechazados: number;
}

/** Lo que solo está en este teléfono. Solo lee: corre dentro de una consulta viva. `correo` null = nadie ha entrado. */
export async function contarPorSubir(db: BaseLocal, correo: string | null): Promise<PorSubir> {
  const cola = await db.cola.toArray();
  const pendientes = cola.filter((e) => e.estado === "pendiente");
  const mios = correo === null ? 0 : pendientes.filter((e) => loSube(e, correo)).length;
  // La identificación de un ingreso que espera señal sale a nombre de quien lo hizo.
  const ingresos = (await db.meta.where("clave").startsWith(PREFIJO_INGRESO_PENDIENTE).toArray()).map((m) => String((m.valor as { autor?: unknown }).autor ?? "").toLowerCase());
  const ingresosMios = correo === null ? 0 : ingresos.filter((a) => a === correo.toLowerCase()).length;
  return {
    mios: mios + ingresosMios,
    deOtros: pendientes.length - mios + ingresos.length - ingresosMios,
    rechazados: cola.length - pendientes.length
  };
}

/** Lo que TENS dejó sin subir: vive en otra base del mismo teléfono y puede no existir. */
export async function contarTens(): Promise<number> {
  if (!(await Dexie.exists("kaptus-tens"))) return 0;
  const db = new Dexie("kaptus-tens");
  try {
    await db.open();
    return db.tables.some((t) => t.name === "cola") ? await db.table("cola").count() : 0;
  } finally { db.close(); }
}

export type Paso = "guardar" | "subiendo" | "sin-senal" | "otros" | "listo";

/** Qué se le dice a la persona. Primero lo suyo; con lo propio arriba puede cambiarse aunque quede algo de otra. */
export function pasoDelCambio(p: PorSubir, hayBorrador: boolean, online: boolean): Paso {
  if (hayBorrador) return "guardar";
  if (p.mios > 0) return online ? "subiendo" : "sin-senal";
  return p.deOtros + p.rechazados > 0 ? "otros" : "listo";
}
