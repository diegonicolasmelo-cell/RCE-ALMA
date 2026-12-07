/**
 * Sesion de turno de Kaptus TENS, en localStorage con el prefijo `kaptus-tens:`.
 * Guarda token, vencimiento y persona. El PIN NUNCA se guarda (PRD §5, R14).
 */

import type { PersonaTens } from "./api";

export interface SesionTens {
  token: string;
  /** ISO del servidor. */
  vence: string;
  persona: PersonaTens;
}

/** Lo minimo de `Storage` que se usa; las pruebas pasan uno en memoria. */
export type AlmacenClaves = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export const CLAVE_SESION = "kaptus-tens:sesion";

/** localStorage si existe (navegador); undefined en node o si el navegador lo bloquea. */
export function almacenPorDefecto(): AlmacenClaves | undefined {
  try {
    return typeof localStorage === "undefined" ? undefined : localStorage;
  } catch {
    return undefined;
  }
}

/** La sesion guardada, o null si no hay, esta danada o ya vencio a la hora `ahora`. */
export function leerSesion(ahora: Date = new Date(), almacen: AlmacenClaves | undefined = almacenPorDefecto()): SesionTens | null {
  if (!almacen) return null;
  let s: unknown;
  try {
    s = JSON.parse(almacen.getItem(CLAVE_SESION) ?? "null");
  } catch {
    return null;
  }
  if (typeof s !== "object" || s === null) return null;
  const { token, vence, persona } = s as Record<string, unknown>;
  if (typeof token !== "string" || token === "" || typeof vence !== "string") return null;
  if (typeof persona !== "object" || persona === null) return null;
  const { nombre, rol } = persona as Record<string, unknown>;
  if (typeof nombre !== "string" || typeof rol !== "string") return null;
  const t = Date.parse(vence);
  if (!Number.isFinite(t) || t <= ahora.getTime()) return null;
  return { token, vence, persona: { nombre, rol } };
}

/** Guarda solo token, vence y persona (nombre, rol), aunque llegue algo mas. */
export function guardarSesion(s: SesionTens, almacen: AlmacenClaves | undefined = almacenPorDefecto()): void {
  if (!almacen) return;
  const limpia: SesionTens = { token: s.token, vence: s.vence, persona: { nombre: s.persona.nombre, rol: s.persona.rol } };
  almacen.setItem(CLAVE_SESION, JSON.stringify(limpia));
}

export const CLAVE_EQUIPO = "kaptus-tens:equipo";

/**
 * Identificador aleatorio de este telefono (viaja como `equipo` al entrar, para la auditoria de
 * sesiones). Se crea una vez y se guarda; sin localStorage, uno nuevo en cada llamada.
 */
export function idEquipo(almacen: AlmacenClaves | undefined = almacenPorDefecto()): string {
  const guardado = almacen?.getItem(CLAVE_EQUIPO);
  if (guardado) return guardado;
  const nuevo = `tel-${crypto.randomUUID().slice(0, 8)}`;
  almacen?.setItem(CLAVE_EQUIPO, nuevo);
  return nuevo;
}

/** «Cambiar de persona» / salir. No toca la cola: lo anotado sin subir se sube con la siguiente sesion (R16). */
export function cerrarSesion(almacen: AlmacenClaves | undefined = almacenPorDefecto()): void {
  almacen?.removeItem(CLAVE_SESION);
}
