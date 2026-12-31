/** Fabricas para las pruebas del nucleo (no se usa fuera de *.test.ts). */
import type { PacienteTens, RegistroTens } from "./tipos";

export const f = (d: number, h: number, min = 0): Date => new Date(2026, 11, d, h, min);
export const iso = (d: number, h: number, min = 0): string => f(d, h, min).toISOString();

export function reg(p: Partial<RegistroTens> & { id: string }): RegistroTens {
  return {
    pid: "pid-01",
    cama: 7,
    tipo: "PERDIDA",
    horaControl: iso(8, 9),
    tempC: null,
    clase: "DIURESIS",
    ml: 100,
    noMedida: null,
    detalle: null,
    obs: null,
    autor: "tens1@ensayo.cl",
    corrige: null,
    anulado: false,
    motivo: null,
    recibidoEn: null,
    revisar: false,
    ...p
  };
}

export const PACIENTE: PacienteTens = {
  pid: "pid-01", cama: 7, ingreso: iso(5, 14), sexo: "F", rangoEdad: "60–64", ocupando: true, vistoEn: iso(8, 10)
};
