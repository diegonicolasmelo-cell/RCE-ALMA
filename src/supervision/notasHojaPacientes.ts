import { CAMAS_UNIDAD, camaRce, diaDeEstadia, nombreCama } from "@core/index";
import type { CamaCensoRce, FilaHojaEnfermeria, IdentidadPaciente, PacienteRce } from "@core/index";
import { enVm } from "../celular/listaDia";
import type { CamaResumen } from "../celular/listaDia";
import { guardarMeta, leerMeta } from "../datos/db";
import type { BaseLocal } from "../datos/db";
import { pidRceDe } from "../datos/sync";

/**
 * Lo que la jefatura de enfermería rellena en la hoja de pacientes (30-dic-2026). Vive SOLO en este equipo y se guarda por
 * paciente, nunca por cama: si la cama cambia de paciente, lo del anterior no aparece. Aquí no van el nombre ni el RUT.
 */
export const KPC = ["N/A", "Positivo", "Negativo", "Pendiente"] as const;
export const AISLAMIENTOS = ["Gotitas", "Aéreo", "Contacto", "Estándar"] as const;

export interface NotaHoja {
  /** Escrito a mano. Solo vale si el RCE no manda el suyo. */
  readonly diagnostico?: string;
  readonly aislamiento?: string;
  readonly kpc?: string;
  readonly cvc?: boolean;
  readonly cup?: boolean;
  /** Corrección a mano. `auto`: lo que decía el último control al corregir; si eso cambia, la corrección ya no vale. */
  readonly vmi?: { readonly valor: boolean; readonly auto: boolean };
  /** TENS y enfermero/a valen solo para `turno`. */
  readonly turno?: string;
  readonly tens?: string;
  readonly enf?: string;
}
export type NotasHoja = Readonly<Record<string, NotaHoja>>;
export interface CambioHoja {
  readonly diagnostico?: string; readonly aislamiento?: string; readonly kpc?: string;
  readonly cvc?: boolean; readonly cup?: boolean; readonly vmi?: boolean; readonly tens?: string; readonly enf?: string;
}

export interface PacienteHoja {
  readonly cama: string;
  /** Con qué se busca su nota; se guarda con la primera. La segunda es la de antes de vincularse al RCE. */
  readonly claves: readonly string[];
  readonly dia: number | null;
  readonly nombre: string;
  readonly rut: string;
  readonly diagnostico: string;
  readonly vmiAuto: boolean;
}

const fechaDe = (t: string | undefined): string | undefined => (t ? t.replace(" ", "T") : undefined);

/**
 * Una fila por cama ocupada. Quién está en la cama lo dice el RCE: si el episodio de la app es de otro paciente (o no se
 * sabe si es el mismo), no se usa nada de ese episodio. Con la cama libre en el RCE, o sin censo, vale el episodio.
 */
export function armarPacientes(
  camas: readonly CamaResumen[], censo: ReadonlyMap<number, CamaCensoRce>, pacientes: ReadonlyMap<number, PacienteRce>,
  identidades: ReadonlyMap<string, IdentidadPaciente>, ahora: Date
): PacienteHoja[] {
  return CAMAS_UNIDAD.flatMap((cama): PacienteHoja[] => {
    const n = camaRce(cama);
    const enRce = n === null ? undefined : censo.get(n);
    const suyos = camas.filter((c) => c.ep.cama === cama);
    if (enRce?.ocupada && enRce.pid) {
      const pid = enRce.pid;
      const c = suyos.find((x) => pidRceDe(x.ep) === pid);
      const pac = pacientes.get(enRce.cama);
      return [{
        cama: nombreCama(cama), claves: c ? [pid, c.ep.id] : [pid],
        dia: diaDeEstadia(fechaDe(enRce.ingreso) ?? c?.ep.ingresadoEn, ahora),
        nombre: pac?.nombre ?? "", rut: pac?.rut ?? "", diagnostico: pac?.diagnostico ?? "", vmiAuto: c ? enVm(c) : false
      }];
    }
    const c = suyos[0];
    if (!c) return [];
    const id = identidades.get(c.ep.id);
    return [{
      cama: nombreCama(cama), claves: [...new Set([pidRceDe(c.ep) || c.ep.id, c.ep.id])],
      dia: diaDeEstadia(c.ep.ingresadoEn, ahora),
      nombre: id?.nombre ?? "", rut: id?.rut ?? "", diagnostico: id?.diagnostico ?? "", vmiAuto: enVm(c)
    }];
  });
}

export function notaDe(notas: NotasHoja, p: PacienteHoja): NotaHoja {
  for (const k of p.claves) if (notas[k]) return notas[k];
  return {};
}

/** Lo que se ve y se imprime de un paciente en este turno. */
export function filaDe(p: PacienteHoja, nota: NotaHoja, turno: string): FilaHojaEnfermeria {
  const delTurno = nota.turno === turno;
  return {
    cama: p.cama, dia: p.dia, nombre: p.nombre, rut: p.rut,
    diagnostico: p.diagnostico || (nota.diagnostico ?? ""), aislamiento: nota.aislamiento ?? "", kpc: nota.kpc ?? "",
    cvc: nota.cvc === true, cup: nota.cup === true,
    vmi: nota.vmi && nota.vmi.auto === p.vmiAuto ? nota.vmi.valor : p.vmiAuto,
    tens: delTurno ? nota.tens ?? "" : "", enf: delTurno ? nota.enf ?? "" : ""
  };
}

export function cambiarNota(notas: NotasHoja, p: PacienteHoja, cambio: CambioHoja, turno: string): NotasHoja {
  const { vmi, tens, enf, ...resto } = cambio;
  const { turno: turnoAntes, tens: tensAntes, enf: enfAntes, ...antes } = notaDe(notas, p);
  const vigente = turnoAntes === turno;
  const nota: NotaHoja = {
    ...antes, ...resto,
    ...(vmi === undefined ? {} : { vmi: { valor: vmi, auto: p.vmiAuto } }),
    turno, tens: tens ?? (vigente ? tensAntes : undefined) ?? "", enf: enf ?? (vigente ? enfAntes : undefined) ?? ""
  };
  const otras = Object.fromEntries(Object.entries(notas).filter(([k]) => !p.claves.includes(k)));
  return { ...otras, [p.claves[0]!]: nota };
}

/** Saca lo de quienes ya no están. Solo con el censo de TODAS las camas: con uno a medias se borraría lo de un presente. */
export function podar(notas: NotasHoja, presentes: readonly PacienteHoja[], censo: ReadonlyMap<number, CamaCensoRce>): NotasHoja {
  if (!CAMAS_UNIDAD.every((c) => { const n = camaRce(c); return n === null || censo.has(n); })) return notas;
  const vivas = new Set(presentes.flatMap((p) => p.claves));
  const quedan = Object.entries(notas).filter(([k]) => vivas.has(k));
  return quedan.length === Object.keys(notas).length ? notas : Object.fromEntries(quedan);
}

const CLAVE = "hojaPacientesEnfermeria";
export const leerNotas = async (db: BaseLocal): Promise<NotasHoja> => (await leerMeta<NotasHoja>(db, CLAVE)) ?? {};

/** Lee, cambia y guarda en una sola transacción: dos pestañas abiertas no se pisan. */
export async function actualizarNotas(db: BaseLocal, f: (n: NotasHoja) => NotasHoja): Promise<void> {
  await db.transaction("rw", db.meta, async () => {
    const antes = await leerNotas(db);
    const despues = f(antes);
    if (despues !== antes) await guardarMeta(db, CLAVE, despues);
  });
}
