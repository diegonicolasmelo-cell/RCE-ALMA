import type { BaseLocal } from "../datos/db";
import { guardarMeta, leerMeta } from "../datos/db";

/**
 * Ingreso (o identificación) que todavía no llega al RCE, por falta de señal (13-dic-2026; idea de Diego, RCE-ALMA 11).
 *
 * Se guarda ANTES de enviar y se borra cuando el RCE da una respuesta definitiva. Lo mínimo: lo que identifica al
 * paciente, el residente, la edad y quién lo hizo. El nombre y el diagnóstico no se guardan. Se borra también si el
 * paciente ya no está activo aquí o a las 12 h (un turno): un RUT no se queda en un teléfono que nadie abre.
 * Vive en `meta`, que no se sube, no entra al respaldo ni a la auditoría.
 */
export const PREFIJO_INGRESO_PENDIENTE = "ingresoRcePendiente:";
export const VENCE_INGRESO_MS = 12 * 3600 * 1000;

export interface IngresoPendiente {
  readonly episodioId: string;
  /** Quien lo hizo: sale a su nombre, no al de quien tenga el teléfono después. */
  readonly autor: string;
  readonly rut: string;
  readonly codHospital: string;
  readonly residente: string;
  readonly edad: number | null;
  /** Lo que tenía a la vista al abrir el formulario (pacienteALaVista.ts). */
  readonly pidVisto: string;
  readonly guardadoEn: number;
}

const claveDe = (episodioId: string): string => PREFIJO_INGRESO_PENDIENTE + episodioId;

export const guardarIngresoPendiente = (db: BaseLocal, p: IngresoPendiente): Promise<void> => guardarMeta(db, claveDe(p.episodioId), p);
export const leerIngresoPendiente = (db: BaseLocal, episodioId: string): Promise<IngresoPendiente | undefined> => leerMeta<IngresoPendiente>(db, claveDe(episodioId));

/** Borra ese pendiente y no uno más nuevo del mismo paciente (guardado mientras este viajaba). */
export async function borrarIngresoPendiente(db: BaseLocal, p: Pick<IngresoPendiente, "episodioId" | "guardadoEn">): Promise<void> {
  await db.transaction("rw", db.meta, async () => {
    if ((await leerIngresoPendiente(db, p.episodioId))?.guardadoEn === p.guardadoEn) await db.meta.delete(claveDe(p.episodioId));
  });
}

/** Los que siguen esperando. Los vencidos y los de pacientes que ya no están activos se borran aquí, haya señal o no. */
export async function ingresosPendientes(db: BaseLocal, ahora: number): Promise<readonly IngresoPendiente[]> {
  const todos = (await db.meta.where("clave").startsWith(PREFIJO_INGRESO_PENDIENTE).toArray()).map((m) => m.valor as IngresoPendiente);
  const quedan: IngresoPendiente[] = [];
  for (const p of todos) {
    const vigente = Math.abs(ahora - p.guardadoEn) < VENCE_INGRESO_MS && (await db.episodios.get(p.episodioId))?.activo === true;
    if (vigente) quedan.push(p); else await borrarIngresoPendiente(db, p);
  }
  return quedan.sort((a, b) => a.guardadoEn - b.guardadoEn);
}
