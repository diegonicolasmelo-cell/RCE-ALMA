/**
 * Base local (IndexedDB) del telefono de TENS: `kaptus-tens`, separada de la de kinesiologia.
 *
 * Todo se guarda aqui PRIMERO y despues se sincroniza: la app nunca espera al servidor para
 * guardar ni para sumar (PRD §7, carga en el cambio de turno).
 */

import Dexie from "dexie";
import type { Table } from "dexie";
import type { PacienteTens, RegistroTens } from "../core";

/** Lo que llena la pantalla de anotar. `id`, `recibidoEn` y `revisar` los pone `anotar`; el servidor fija el autor. */
export type BorradorTens = Omit<RegistroTens, "id" | "autor" | "recibidoEn" | "revisar">;

/**
 * Entrada de la cola de subida. Solo apunta al registro (que vive en `registros`).
 * `rechazado`: el servidor lo rechazo con `motivo`; no se reintenta.
 */
export interface EntradaColaTens {
  n?: number;
  id: string;
  estado: "pendiente" | "rechazado";
  motivo: string | null;
}

export interface MetaTens {
  clave: string;
  valor: unknown;
}

/** Claves de `meta` que escribe el sincronizador. */
export type ClaveMetaTens = "desde" | "ultima" | "servidorEn" | "censoEn" | "config" | "totales" | "error";

export class BaseTens extends Dexie {
  registros!: Table<RegistroTens, string>;
  pacientes!: Table<PacienteTens, string>;
  cola!: Table<EntradaColaTens, number>;
  meta!: Table<MetaTens, string>;

  constructor(nombre = "kaptus-tens") {
    super(nombre);
    this.version(1).stores({
      registros: "id,pid,horaControl",
      pacientes: "pid,cama",
      cola: "++n,id",
      meta: "clave"
    });
  }
}

export async function leerMetaTens<T = unknown>(db: BaseTens, clave: ClaveMetaTens): Promise<T | undefined> {
  const m = await db.meta.get(clave);
  return m?.valor as T | undefined;
}

export async function guardarMetaTens(db: BaseTens, clave: ClaveMetaTens, valor: unknown): Promise<void> {
  await db.meta.put({ clave, valor });
}

/**
 * Guarda un registro nuevo y lo encola para subir, en UNA transaccion: o quedan los dos, o ninguno.
 * No valida: la pantalla ya paso el borrador por `validar` y la confirmacion.
 */
export async function anotar(db: BaseTens, borrador: BorradorTens, quien: string): Promise<RegistroTens> {
  const registro: RegistroTens = {
    ...borrador,
    id: crypto.randomUUID(),
    autor: quien,
    recibidoEn: null,
    revisar: false
  };
  await db.transaction("rw", db.registros, db.cola, async () => {
    await db.registros.add(registro);
    await db.cola.add({ id: registro.id, estado: "pendiente", motivo: null });
  });
  return registro;
}
