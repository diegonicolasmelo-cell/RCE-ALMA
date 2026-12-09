/**
 * Carga `backend/tens-apps-script/Logica.gs` en Node para probarla.
 *
 * Logica.gs es JavaScript puro (sin import/export ni globales de Apps Script): se evalúa en un
 * contexto aislado de `node:vm` y se devuelven sus funciones. Las respuestas se clonan por JSON,
 * igual que viajan por HTTP, para que las pruebas vean exactamente lo que vería un teléfono.
 * El servidor de ensayo (`scripts/tens-servidor-ensayo.cjs`) la carga del mismo modo.
 */

import { readFileSync } from "node:fs";
import { createHash, randomUUID } from "node:crypto";
import vm from "node:vm";

export type Fila = Record<string, unknown>;

/** Almacén que recibe la lógica: en Apps Script son hojas y propiedades; aquí, memoria. */
export interface AlmacenTens {
  leer(hoja: string): Fila[];
  agregar(hoja: string, filas: Fila[]): void;
  reemplazar(hoja: string, filas: Fila[]): void;
  prop(clave: string): string | null;
  ponerProp(clave: string, valor: string): void;
}

export interface UtilTens {
  sha256(texto: string): string;
  uuid(): string;
}

export type RespuestaTens = { ok: true } & Record<string, unknown> | { ok: false; error: string };

export interface LogicaTens {
  tensProcesar(cuerpo: unknown, almacen: AlmacenTens, ahora: Date, util: UtilTens): RespuestaTens;
  tensRefrescarCenso(almacen: AlmacenTens, ahora: Date, filasOrigen: unknown): RespuestaTens;
  tensTotales(registros: readonly unknown[], paciente: unknown, ahora: Date, config: unknown): unknown;
  tensArchivar(almacen: AlmacenTens, ahora: Date): RespuestaTens;
  tensCodigoActivacion(almacen: AlmacenTens, correo: string, util: UtilTens, ahora?: Date): string | null;
  tensDesbloquear(almacen: AlmacenTens, correo: string, ahora?: Date): boolean;
  tensDesactivar(almacen: AlmacenTens, correo: string, ahora?: Date): boolean;
  tensColumnas(): Record<string, [string, string][]>;
  // Censo real (P01): puente de solo lectura. `zona` = desfase en minutos o función (msUtc) -> minutos.
  tensLocalAIso(texto: string, zona: Zona): string | null;
  tensCensoDesdeHistorias(respuesta: unknown, zona: Zona, camasPedidas?: number[]): RespuestaTens;
  tensCensoDesdeHoja(filas: unknown, zona: Zona, numCamas?: number): RespuestaTens;
  tensCensoDesdePuente(respuesta: unknown): RespuestaTens;
  tensAplicarCensoPuente(almacen: AlmacenTens, censo: unknown): RespuestaTens;
  tensPuenteAtender(cuerpo: unknown, almacen: AlmacenTens, util: UtilTens): RespuestaTens;
  tensPuenteGuardar(almacen: AlmacenTens, ahora: Date, resultado: unknown): RespuestaTens;
  tensPuenteToca(origen: string, ultimaConsulta: string | null, ahora: Date): boolean;
  // Pertenencias (R27–R35).
  tensPareceRut(texto: string): boolean;
  tensItemsDeTexto(texto: string): string[];
}

export type Zona = number | ((msUtc: number) => number);

const RUTA_LOGICA = new URL("../../../backend/tens-apps-script/Logica.gs", import.meta.url);

const NOMBRES: readonly (keyof LogicaTens)[] = [
  "tensProcesar",
  "tensRefrescarCenso",
  "tensTotales",
  "tensArchivar",
  "tensCodigoActivacion",
  "tensDesbloquear",
  "tensDesactivar",
  "tensColumnas",
  "tensLocalAIso",
  "tensCensoDesdeHistorias",
  "tensCensoDesdeHoja",
  "tensCensoDesdePuente",
  "tensAplicarCensoPuente",
  "tensPuenteAtender",
  "tensPuenteGuardar",
  "tensPuenteToca",
  "tensPareceRut",
  "tensItemsDeTexto"
];

function clonar<T>(v: T): T {
  return v === undefined ? v : (JSON.parse(JSON.stringify(v)) as T);
}

export function cargarLogica(): LogicaTens {
  const contexto = vm.createContext({});
  vm.runInContext(readFileSync(RUTA_LOGICA, "utf8"), contexto, { filename: "Logica.gs" });
  const salida: Partial<Record<keyof LogicaTens, unknown>> = {};
  for (const nombre of NOMBRES) {
    const fn: unknown = (contexto as Record<string, unknown>)[nombre];
    if (typeof fn !== "function") throw new Error(`Logica.gs no define ${nombre}`);
    salida[nombre] = (...args: unknown[]) => clonar((fn as (...a: unknown[]) => unknown)(...args));
  }
  return salida as LogicaTens;
}

/** Almacén en memoria para las pruebas. */
export function almacenMemoria(props: Record<string, string> = {}): AlmacenTens & {
  hojas: Record<string, Fila[]>;
  props: Record<string, string>;
} {
  const hojas: Record<string, Fila[]> = {};
  const p: Record<string, string> = { ...props };
  return {
    hojas,
    props: p,
    leer: (hoja) => clonar(hojas[hoja] ?? []),
    agregar: (hoja, filas) => {
      hojas[hoja] = (hojas[hoja] ?? []).concat(clonar(filas));
    },
    reemplazar: (hoja, filas) => {
      hojas[hoja] = clonar(filas);
    },
    prop: (clave) => p[clave] ?? null,
    ponerProp: (clave, valor) => {
      p[clave] = valor;
    }
  };
}

export const utilNode: UtilTens = {
  sha256: (texto) => createHash("sha256").update(texto, "utf8").digest("hex"),
  uuid: () => randomUUID()
};
