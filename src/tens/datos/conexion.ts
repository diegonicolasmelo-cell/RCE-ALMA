/**
 * Conexion del telefono con el servicio de TENS: URL y llave de la unidad.
 *
 * Llega una vez en el enlace `#config?u=<url>&a=<llave>` (se reutiliza `parsearHash` del Kaptus
 * actual), se guarda en localStorage con el prefijo `kaptus-tens:` y se borra de la barra de
 * direcciones. El fragmento (#...) nunca viaja al servidor que sirve la app.
 */

import { parsearHash } from "../../datos/config";
import { almacenPorDefecto } from "./sesion";
import type { AlmacenClaves } from "./sesion";

export interface ConexionTens {
  url: string;
  llave: string;
}

export const CLAVE_CONEXION = "kaptus-tens:conexion";

export interface EntornoConexion {
  /** Por defecto, `location.hash`. */
  hash?: string;
  /** Por defecto, localStorage. */
  almacen?: AlmacenClaves | undefined;
  /** Deja `limpio` en la barra de direcciones. Por defecto, `history.replaceState`. */
  limpiarHash?: (limpio: string) => void;
}

const urlValida = (u: string): boolean => /^https?:\/\/[^\s]+$/i.test(u);

function limpiarEnNavegador(limpio: string): void {
  if (typeof history === "undefined" || typeof location === "undefined") return;
  history.replaceState(null, "", `${location.pathname}${location.search}${limpio}`);
}

function leerGuardada(almacen: AlmacenClaves | undefined): ConexionTens | null {
  if (!almacen) return null;
  try {
    const c: unknown = JSON.parse(almacen.getItem(CLAVE_CONEXION) ?? "null");
    if (typeof c !== "object" || c === null) return null;
    const { url, llave } = c as Record<string, unknown>;
    return typeof url === "string" && urlValida(url) && typeof llave === "string" && llave !== "" ? { url, llave } : null;
  } catch {
    return null;
  }
}

/** La conexion del enlace (si trae `u` y `a` validos, y entonces se guarda) o la guardada; null si no hay. */
export function leerConexion(entorno: EntornoConexion = {}): ConexionTens | null {
  const hash = entorno.hash ?? (typeof location === "undefined" ? "" : location.hash);
  const almacen = "almacen" in entorno ? entorno.almacen : almacenPorDefecto();
  if (hash) {
    const p = parsearHash(hash);
    // Un enlace con secretos se borra de la barra aunque venga incompleto.
    if (p.apiUrl !== null || p.appToken !== null) (entorno.limpiarHash ?? limpiarEnNavegador)(p.limpio);
    if (p.apiUrl !== null && p.appToken !== null && urlValida(p.apiUrl)) {
      const nueva: ConexionTens = { url: p.apiUrl, llave: p.appToken };
      almacen?.setItem(CLAVE_CONEXION, JSON.stringify(nueva));
      return nueva;
    }
  }
  return leerGuardada(almacen);
}

/**
 * El enlace que se reparte a los telefonos. `sitio` es la direccion de la app (con o sin `#...`).
 * La llave va en el fragmento: no viaja al servidor que sirve la app.
 */
export function armarEnlace(sitio: string, c: ConexionTens): string | null {
  const base = sitio.trim().split("#")[0] ?? "";
  const url = c.url.trim();
  const llave = c.llave.trim();
  if (!urlValida(base) || !urlValida(url) || llave === "") return null;
  return `${base}#config?u=${encodeURIComponent(url)}&a=${encodeURIComponent(llave)}`;
}

export function borrarConexion(almacen: AlmacenClaves | undefined = almacenPorDefecto()): void {
  almacen?.removeItem(CLAVE_CONEXION);
}
