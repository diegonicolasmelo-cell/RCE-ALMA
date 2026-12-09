/**
 * Base local (IndexedDB) del telefono de TENS: `kaptus-tens`, separada de la de kinesiologia.
 *
 * Todo se guarda aqui PRIMERO y despues se sincroniza: la app nunca espera al servidor para
 * guardar ni para sumar (PRD §7, carga en el cambio de turno).
 */

import Dexie from "dexie";
import type { Table } from "dexie";
import type { PacienteTens, PertenenciaTens, RegistroTens } from "../core";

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

/**
 * Fila de pertenencias en el teléfono: la del servidor (`subida`) o una propia aún sin subir
 * (`pendiente`) o que el servidor no aceptó (`rechazada`, con `motivo`; no se reintenta).
 */
export interface PertenenciaLocal extends PertenenciaTens {
  estadoLocal: "subida" | "pendiente" | "rechazada";
  motivo: string | null;
}

/** Lo que arma la pantalla de pertenencias; el resto lo pone `guardarPertenencia` o el servidor. */
export type BorradorPertenencia = Pick<PertenenciaTens, "pid" | "cama" | "tipo" | "texto" | "entrega" | "recibe" | "anticipada" | "previo">;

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
  pertenencias!: Table<PertenenciaLocal, string>;

  constructor(nombre = "kaptus-tens") {
    super(nombre);
    this.version(1).stores({
      registros: "id,pid,horaControl",
      pacientes: "pid,cama",
      cola: "++n,id",
      meta: "clave"
    });
    // v2 (8-dic-2026): pertenencias. Solo agrega la tabla; lo anterior queda igual.
    this.version(2).stores({
      registros: "id,pid,horaControl",
      pacientes: "pid,cama",
      cola: "++n,id",
      meta: "clave",
      pertenencias: "id,pid"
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

/** Guarda una versión o una entrega de pertenencias en el teléfono, pendiente de subir. */
export async function guardarPertenencia(db: BaseTens, borrador: BorradorPertenencia, autor: string, ahora: Date = new Date()): Promise<PertenenciaLocal> {
  const fila: PertenenciaLocal = {
    ...borrador,
    id: crypto.randomUUID(),
    version: 0,
    cerrada: borrador.tipo === "ENTREGA",
    autor,
    escritoEn: ahora.toISOString(),
    en: null,
    estadoLocal: "pendiente",
    motivo: null
  };
  await db.pertenencias.add(fila);
  return fila;
}
