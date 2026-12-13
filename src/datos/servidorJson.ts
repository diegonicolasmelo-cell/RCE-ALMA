/**
 * `servidor.json`: qué servidor usa el teléfono (diseño de la mudanza, 6.10).
 *
 * Un archivo chico publicado junto a la app. La app lo lee al arrancar y cada cierto tiempo. Cambiarlo es un PR;
 * volver atrás es revertirlo. Así el corte a Django no obliga a mandar un enlace nuevo a cada teléfono.
 *
 *   { "formato": "kaptus-servidor/1", "usar": "enlace", "direcciones": { "django": "https://…/movil/exec" } }
 *
 * - `usar: "enlace"`: la dirección del enlace de configuración de cada teléfono (el Apps Script de hoy).
 * - `usar: "<nombre>"`: la dirección `direcciones[<nombre>]`.
 *
 * Un `servidor.json` alterado no debe poder mandar los datos a otro lado. Por eso solo se acepta una dirección
 * `https:` de la lista fija de abajo (dominio y ruta exactos, sin usuario, puerto, consulta ni fragmento), el archivo
 * tiene un tope de tamaño y, si algo no calza, se ignora entero y la app sigue con la última dirección buena.
 * El Apps Script no va en la lista: cualquiera puede publicar uno en script.google.com, así que solo se usa el del
 * enlace que entregó coordinación. La llave de la app NO viaja en este archivo (es público): sigue la del enlace. Con
 * Django elegido, un teléfono sin enlace entra igual, solo con correo y contraseña (MOVIL_SIN_LLAVE en el servidor).
 *
 * El patrón (validar, guardar lo último bueno en un almacén inyectable, caer a lo guardado) es el de
 * `src/tens/datos/conexion.ts`.
 */

import { almacenPorDefecto } from "../tens/datos/sesion";
import type { AlmacenClaves } from "../tens/datos/sesion";

export const FORMATO_SERVIDOR = "kaptus-servidor/1";
/** Tope del archivo: lo de verdad pesa unos 200 bytes. */
export const TOPE_SERVIDOR_JSON = 4096;
/** La última elección buena, en este navegador. */
export const CLAVE_SERVIDOR = "kaptus:servidor";
/** Cada cuánto se vuelve a leer con la app abierta. */
export const CADA_SERVIDOR_MS = 10 * 60 * 1000;

/**
 * La dirección del servidor Django que usa la app publicada. ÚNICO lugar del código donde vive: las pruebas y la lista
 * de abajo la toman de aquí. Desde el 11-dic-2026 es el host propio de Kaptus (cuenta `kaptus` de DirectAdmin,
 * `kaptus.kaironda.com`); antes era `kaptus.ficli.nexsecure.cl`. Si cambia, se cambia esta línea, la misma dirección
 * en `public/servidor.json` (`direcciones.django`) y el valor fijado en `servidorJson.test.ts` (ver
 * `servidor/despliegue/GUION.md`, «Cambio de la dirección de la app»).
 */
export const HOST_DJANGO = "kaptus.kaironda.com";
/** La ruta del puente móvil en Django. */
export const RUTA_DJANGO = "/movil/exec";
/** `https://` + host + ruta: la dirección completa que puede traer `servidor.json`. */
export const DIRECCION_DJANGO = `https://${HOST_DJANGO}${RUTA_DJANGO}`;

/** Los únicos destinos que acepta `servidor.json`: dominio y ruta exactos. Cambiar esto es un cambio de código. */
export const DESTINOS_PERMITIDOS: readonly { readonly host: string; readonly ruta: string }[] = [
  { host: HOST_DJANGO, ruta: RUTA_DJANGO }
];

export type EleccionServidor =
  | { readonly tipo: "enlace" }
  | { readonly tipo: "direccion"; readonly nombre: string; readonly url: string };

export interface OpcionesServidor {
  /**
   * Solo para pruebas en este equipo (build con `VITE_SERVIDOR_LOCAL=1`): acepta además `http://127.0.0.1` y
   * `http://localhost` con cualquier puerto y la misma ruta. El build publicado no lo enciende.
   */
  readonly permitirLocal?: boolean;
}

const HOSTS_LOCALES = new Set(["127.0.0.1", "localhost"]);

/** ¿Puede la app mandar datos a esta dirección si la pide `servidor.json`? */
export function direccionPermitida(texto: unknown, op: OpcionesServidor = {}): boolean {
  if (typeof texto !== "string" || texto.length > 300 || /\s/.test(texto)) return false;
  let u: URL;
  try {
    u = new URL(texto);
  } catch {
    return false;
  }
  if (u.username || u.password || u.search || u.hash || texto.includes("?") || texto.includes("#")) return false;
  const local = op.permitirLocal === true && u.protocol === "http:" && HOSTS_LOCALES.has(u.hostname);
  if (local) return DESTINOS_PERMITIDOS.some((d) => d.ruta === u.pathname);
  if (u.protocol !== "https:" || u.port !== "") return false;
  return DESTINOS_PERMITIDOS.some((d) => d.host === u.hostname && d.ruta === u.pathname);
}

export type ResultadoValidacion =
  | { readonly ok: true; readonly eleccion: EleccionServidor }
  | { readonly ok: false; readonly motivo: string };

const NOMBRE = /^[a-z][a-z0-9-]{0,31}$/;

/** Revisa la forma de `servidor.json`. Una sola cosa fuera de lugar y se rechaza entero. */
export function validarServidorJson(texto: string, op: OpcionesServidor = {}): ResultadoValidacion {
  if (new TextEncoder().encode(texto).length > TOPE_SERVIDOR_JSON) return { ok: false, motivo: "GRANDE" };
  let d: unknown;
  try {
    d = JSON.parse(texto);
  } catch {
    return { ok: false, motivo: "NO_ES_JSON" };
  }
  if (typeof d !== "object" || d === null || Array.isArray(d)) return { ok: false, motivo: "FORMA" };
  const { formato, usar, direcciones } = d as Record<string, unknown>;
  if (formato !== FORMATO_SERVIDOR) return { ok: false, motivo: "FORMATO" };
  if (typeof direcciones !== "object" || direcciones === null || Array.isArray(direcciones)) return { ok: false, motivo: "FORMA" };
  const lista = Object.entries(direcciones as Record<string, unknown>);
  if (lista.length > 8) return { ok: false, motivo: "FORMA" };
  for (const [nombre, url] of lista) {
    if (!NOMBRE.test(nombre) || nombre === "enlace" || !direccionPermitida(url, op)) return { ok: false, motivo: "DIRECCION" };
  }
  if (usar === "enlace") return { ok: true, eleccion: { tipo: "enlace" } };
  if (typeof usar !== "string" || !Object.hasOwn(direcciones as object, usar)) return { ok: false, motivo: "USAR" };
  return { ok: true, eleccion: { tipo: "direccion", nombre: usar, url: (direcciones as Record<string, string>)[usar]! } };
}

/** La elección guardada, revisada de nuevo (lo guardado también pudo alterarse). */
export function leerEleccionGuardada(almacen: AlmacenClaves | undefined = almacenPorDefecto(), op: OpcionesServidor = {}): EleccionServidor | null {
  if (!almacen) return null;
  try {
    const e: unknown = JSON.parse(almacen.getItem(CLAVE_SERVIDOR) ?? "null");
    if (typeof e !== "object" || e === null) return null;
    const { tipo, nombre, url } = e as Record<string, unknown>;
    if (tipo === "enlace") return { tipo: "enlace" };
    if (tipo === "direccion" && typeof nombre === "string" && NOMBRE.test(nombre) && direccionPermitida(url, op)) return { tipo, nombre, url: url as string };
    return null;
  } catch {
    return null;
  }
}

export interface EntornoServidor extends OpcionesServidor {
  /** Dirección de `servidor.json` (por defecto, junto a la app). */
  readonly url: string;
  readonly fetchImpl?: typeof fetch;
  readonly almacen?: AlmacenClaves | undefined;
  readonly timeoutMs?: number;
}

export interface LecturaServidor {
  /** null: ni el archivo ni lo guardado sirven; se usa el enlace del teléfono. */
  readonly eleccion: EleccionServidor | null;
  readonly fuente: "archivo" | "guardada" | "ninguna";
  /** Por qué no se usó el archivo (SIN_RED, HTTP_404, GRANDE, DIRECCION…). */
  readonly motivo?: string;
}

/** Lee `servidor.json`; si sirve, lo guarda como último bueno. Si no, la última elección buena. Nunca lanza. */
export async function leerServidorJson(entorno: EntornoServidor): Promise<LecturaServidor> {
  const almacen = "almacen" in entorno ? entorno.almacen : almacenPorDefecto();
  const op: OpcionesServidor = { permitirLocal: entorno.permitirLocal === true };
  const plan = (motivo: string): LecturaServidor => {
    const guardada = leerEleccionGuardada(almacen, op);
    return guardada ? { eleccion: guardada, fuente: "guardada", motivo } : { eleccion: null, fuente: "ninguna", motivo };
  };
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), entorno.timeoutMs ?? 8000);
  try {
    // Sin caché ni cookies, y sin seguir redirecciones: el archivo está junto a la app.
    const res = await (entorno.fetchImpl ?? fetch)(entorno.url, { cache: "no-store", credentials: "omit", redirect: "error", signal: ctrl.signal });
    if (!res.ok) return plan(`HTTP_${res.status}`);
    const largo = Number(res.headers.get("content-length") ?? "0");
    if (largo > TOPE_SERVIDOR_JSON) return plan("GRANDE");
    const v = validarServidorJson(await res.text(), op);
    if (!v.ok) return plan(v.motivo);
    almacen?.setItem(CLAVE_SERVIDOR, JSON.stringify(v.eleccion));
    return { eleccion: v.eleccion, fuente: "archivo" };
  } catch {
    return plan("SIN_RED");
  } finally {
    clearTimeout(t);
  }
}

/**
 * La dirección a la que habla la app: la de `servidor.json` si eligió una; si no, la del enlace. Un teléfono sin enlace
 * (`null`) y sin una dirección elegida no tiene a quién hablarle: `null`.
 */
export function direccionEfectiva(eleccion: EleccionServidor | null, urlEnlace: string): string;
export function direccionEfectiva(eleccion: EleccionServidor | null, urlEnlace: string | null): string | null;
export function direccionEfectiva(eleccion: EleccionServidor | null, urlEnlace: string | null): string | null {
  return eleccion?.tipo === "direccion" ? eleccion.url : urlEnlace;
}
