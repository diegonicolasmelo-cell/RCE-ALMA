/**
 * Copia local de las hojas APK en una carpeta del disco de ESTE PC (File System
 * Access API: Chrome y Edge). Va en paralelo a Drive, nunca en su lugar.
 *
 * El navegador no deja escribir en una carpeta sin que alguien la elija una vez;
 * la carpeta elegida se recuerda (IndexedDB). Tras reiniciar el navegador puede
 * pedir confirmar el permiso con un clic. Solo escribe mientras la estacion esta abierta.
 */

import type { BaseLocal } from "../datos/db";
import { guardarMeta, leerMeta } from "../datos/db";

interface ArchivoEscribible { write(d: string): Promise<void>; close(): Promise<void> }
interface ArchivoHandle { createWritable(): Promise<ArchivoEscribible>; getFile(): Promise<File> }
interface EntradaCarpeta {
  readonly kind: "file" | "directory";
  readonly name: string;
  getFile?(): Promise<File>;
}
export interface CarpetaHandle {
  readonly name: string;
  values(): AsyncIterable<EntradaCarpeta>;
  removeEntry(nombre: string): Promise<void>;
  getFileHandle(nombre: string, op: { create: boolean }): Promise<ArchivoHandle>;
  queryPermission(d: { mode: "readwrite" }): Promise<PermissionState>;
  requestPermission(d: { mode: "readwrite" }): Promise<PermissionState>;
}

export const CLAVE_CARPETA_APK = "carpetaApk";

export const archivoLocalSoportado = (): boolean => typeof window !== "undefined" && "showDirectoryPicker" in window;

export async function elegirCarpeta(db: BaseLocal): Promise<CarpetaHandle | null> {
  try {
    const w = window as unknown as { showDirectoryPicker(o: { mode: "readwrite" }): Promise<CarpetaHandle> };
    const h = await w.showDirectoryPicker({ mode: "readwrite" });
    await guardarMeta(db, CLAVE_CARPETA_APK, h);
    return h;
  } catch {
    return null; // el usuario cancelo
  }
}

export const leerCarpeta = (db: BaseLocal): Promise<CarpetaHandle | undefined> => leerMeta<CarpetaHandle>(db, CLAVE_CARPETA_APK);

export async function permisoConcedido(h: CarpetaHandle): Promise<boolean> {
  try {
    return (await h.queryPermission({ mode: "readwrite" })) === "granted";
  } catch {
    return false;
  }
}

/** Requiere un gesto del usuario (un clic). */
export async function pedirPermiso(h: CarpetaHandle): Promise<boolean> {
  try {
    return (await h.requestPermission({ mode: "readwrite" })) === "granted";
  } catch {
    return false;
  }
}

const nombreSeguro = (n: string): string => n.replace(/[\\/:*?"<>|]/g, "_").slice(0, 80);

/** Escribe la hoja y la relee: si lo que quedó en el disco no es lo que se mandó, lanza. */
export async function escribirHtml(h: CarpetaHandle, nombre: string, html: string): Promise<void> {
  const f = await h.getFileHandle(`${nombreSeguro(nombre)}.html`, { create: true });
  const w = await f.createWritable();
  await w.write(html);
  await w.close();
  if ((await (await f.getFile()).text()) !== html) throw new Error("La hoja no quedó bien escrita.");
}

const noExiste = (e: unknown): boolean => (e as { name?: string } | null)?.name === "NotFoundError";

/** Cada hoja dice de qué episodio es (un id al azar): así este PC no pisa ni borra la de otra estadía. */
export const marcaDeHoja = (episodioId: string): string => `<meta name="kaptus-episodio" content="${encodeURIComponent(episodioId)}">`;
async function leerMarca(f: File): Promise<string> {
  return decodeURIComponent(/<meta name="kaptus-episodio" content="([^"]*)">/.exec(await f.slice(0, 2048).text())?.[1] ?? "");
}

/** De qué episodio es el archivo: null si no existe (o quedó vacío), "" si es una hoja anterior a la marca. */
export async function duenoDeHoja(h: CarpetaHandle, nombre: string): Promise<string | null> {
  try {
    const f = await (await h.getFileHandle(`${nombreSeguro(nombre)}.html`, { create: false })).getFile();
    return f.size === 0 ? null : await leerMarca(f);
  } catch (e) {
    if (noExiste(e)) return null;
    throw e;
  }
}

/** Borra una hoja solo si es de ese episodio. Si ya no está, no hay nada que hacer. */
export async function borrarHojaPropia(h: CarpetaHandle, nombre: string, episodioId: string): Promise<void> {
  if ((await duenoDeHoja(h, nombre)) === episodioId) await borrarArchivos(h, [`${nombreSeguro(nombre)}.html`]);
}

export interface HojaEnCarpeta {
  /** Sin la extensión. */
  readonly nombre: string;
  readonly archivo: string;
  /** De qué episodio es, o "" si es anterior a la marca. */
  readonly dueno: string;
  leer(): Promise<string>;
}

/** Qué hojas hay y de quién, leyendo solo el comienzo de cada archivo. */
export async function indiceDeHojas(h: CarpetaHandle): Promise<readonly HojaEnCarpeta[]> {
  const out: HojaEnCarpeta[] = [];
  for await (const e of h.values()) {
    if (e.kind !== "file" || !e.name.toLowerCase().endsWith(".html") || !e.getFile) continue;
    try {
      const f = await e.getFile();
      out.push({ nombre: e.name.slice(0, -5), archivo: e.name, dueno: await leerMarca(f), leer: () => f.text() });
    } catch (x) {
      if (!noExiste(x)) throw x;   // la borraron mientras se leía
    }
  }
  return out;
}

/** Las hojas APK (.html) que hay en la carpeta, para armar el respaldo. */
export async function leerHojasHtml(h: CarpetaHandle): Promise<{ nombre: string; html: string }[]> {
  const out: { nombre: string; html: string }[] = [];
  for await (const e of h.values()) {
    if (e.kind === "file" && e.name.toLowerCase().endsWith(".html") && e.getFile) out.push({ nombre: e.name, html: await (await e.getFile()).text() });
  }
  return out;
}

/** Borra de la carpeta solo los archivos indicados (el que ya no está, no cuenta como error). */
export async function borrarArchivos(h: CarpetaHandle, nombres: readonly string[]): Promise<void> {
  for (const n of nombres) {
    try {
      await h.removeEntry(n);
    } catch (e) {
      if (!noExiste(e)) throw e;
    }
  }
}
