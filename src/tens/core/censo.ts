/**
 * Copia del censo: convierte una fila del origen en PacienteTens, descartando todo lo demas
 * (nombre, RUT, edad exacta, diagnostico: PRD NO4). Una forma inesperada devuelve null, para
 * avisar en vez de mostrar camas equivocadas (PRD §7, dependencia del formato del censo).
 */

import { RANGOS_EDAD, rangoDeEdad } from "@core/catalogos";
import type { PacienteTens } from "./tipos";

/** Tramos del REM de src/core. Sin edad conocida devuelve "" (la pantalla decide como mostrarlo). */
export function rangoEdad(edad: number | null): string {
  if (edad === null || !Number.isFinite(edad) || edad < 0) return "";
  return rangoDeEdad(edad);
}

function esObjeto(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

export function pacienteDesdeCenso(fila: unknown, vistoEn: string): PacienteTens | null {
  if (!esObjeto(fila)) return null;
  const { pid, cama, ingreso, sexo, edad, rangoEdad: rango, ocupando } = fila;

  if (typeof pid !== "string" || pid.trim() === "") return null;
  if (typeof cama !== "number" || !Number.isInteger(cama) || cama <= 0) return null;
  if (typeof ingreso !== "string" || !Number.isFinite(Date.parse(ingreso))) return null;
  if (!(sexo === "M" || sexo === "F" || sexo === null || sexo === undefined)) return null;
  if (!(ocupando === undefined || typeof ocupando === "boolean")) return null;

  let r = "";
  if (typeof edad === "number") r = rangoEdad(edad);
  else if (typeof rango === "string" && (RANGOS_EDAD as readonly string[]).includes(rango)) r = rango;

  return {
    pid,
    cama,
    ingreso,
    sexo: sexo ?? null,
    rangoEdad: r,
    ocupando: ocupando ?? true,
    vistoEn
  };
}
