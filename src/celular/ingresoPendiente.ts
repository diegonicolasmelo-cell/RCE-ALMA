/**
 * Ingreso al RCE que no llegó por falta de señal (13-dic-2026, Diego: «Guardar el RUT»).
 *
 * El celular guarda SOLO lo que identifica al paciente (RUT o, en NN, el código de paciente o el número de ficha),
 * el residente, la edad y quién ingresó, hasta que el RCE lo recibe. Nombre y diagnóstico no se guardan.
 * Se reintenta solo con señal y se borra en cuanto el RCE da una respuesta definitiva (lo acepta o lo rechaza), si el
 * paciente ya no está activo o a las 12 h (un turno), con aviso. Un RCE ocupado no lo borra.
 * El resto del ingreso (hora, vía aérea, soporte) se vuelve a armar del episodio: la hora es la del celular.
 * Vive en la tabla `meta` del dispositivo: no se sube a la nube, no va en respaldos ni exportaciones.
 */

import type { BaseLocal } from "../datos/db";
import { borrarMeta, guardarMeta, leerMeta } from "../datos/db";

export const PREFIJO_INGRESO_PENDIENTE = "ingresoRcePendiente:";

export const VENCE_INGRESO_MS = 12 * 3600 * 1000;

export interface IngresoPendiente {
  readonly episodioId: string;
  /** Quien hizo el ingreso: el envío sale a su nombre aunque después entre otro colega en el celular. */
  readonly autor: string;
  readonly rut: string;
  readonly codHospital: string;
  readonly residente: string;
  readonly edad: number | null;
  readonly guardadoEn: number;
}

export const claveIngresoPendiente = (episodioId: string): string => `${PREFIJO_INGRESO_PENDIENTE}${episodioId}`;

export async function guardarIngresoPendiente(db: BaseLocal, p: IngresoPendiente): Promise<void> {
  await guardarMeta(db, claveIngresoPendiente(p.episodioId), p);
}

export async function borrarIngresoPendiente(db: BaseLocal, episodioId: string): Promise<void> {
  await borrarMeta(db, claveIngresoPendiente(episodioId));
}

export async function leerIngresoPendiente(db: BaseLocal, episodioId: string): Promise<IngresoPendiente | undefined> {
  return leerMeta<IngresoPendiente>(db, claveIngresoPendiente(episodioId));
}

export async function ingresosPendientes(db: BaseLocal): Promise<readonly IngresoPendiente[]> {
  const filas = await db.meta.where("clave").startsWith(PREFIJO_INGRESO_PENDIENTE).toArray();
  return filas.map((f) => f.valor as IngresoPendiente).sort((a, b) => a.guardadoEn - b.guardadoEn);
}

/** Lo que vuelve de un intento: `sinSenal` y `espera` (el RCE no pudo recibirlo ahora) lo dejan para el próximo; lo demás lo borra. */
export interface ResultadoEnvio { readonly ok: boolean; readonly texto: string; readonly sinSenal: boolean; readonly espera?: boolean }

/**
 * Reintenta cada ingreso pendiente. `enviar` arma y manda el ingreso de ese episodio. Devuelve los avisos
 * (cama y texto) de los que el RCE respondió, para mostrarlos a quien tiene el celular.
 */
export async function reintentarIngresosPendientes(
  db: BaseLocal,
  enviar: (p: IngresoPendiente) => Promise<ResultadoEnvio>,
  ahora: number = Date.now()
): Promise<readonly { episodioId: string; texto: string; ok: boolean }[]> {
  const avisos: { episodioId: string; texto: string; ok: boolean }[] = [];
  for (const p of await ingresosPendientes(db)) {
    const ep = await db.episodios.get(p.episodioId);
    // Alta, traslado o limpieza: el ingreso ya no corresponde y el RUT no se queda en el celular.
    if (!ep || !ep.activo) { await borrarIngresoPendiente(db, p.episodioId); continue; }
    if (Math.abs(ahora - p.guardadoEn) >= VENCE_INGRESO_MS) {
      await borrarIngresoPendiente(db, p.episodioId);
      avisos.push({ episodioId: p.episodioId, ok: false, texto: "pasaron 12 horas y el ingreso no llegó al RCE. Toca «Completar en el RCE» en la tarjeta." });
      continue;
    }
    const r = await enviar(p).catch((): ResultadoEnvio => ({ ok: false, texto: "", sinSenal: true }));
    if (r.sinSenal) break; // sin señal para uno, sin señal para todos: se espera al próximo intento
    if (r.espera) continue;
    await borrarIngresoPendiente(db, p.episodioId);
    avisos.push({ episodioId: p.episodioId, texto: r.texto, ok: r.ok });
  }
  return avisos;
}
