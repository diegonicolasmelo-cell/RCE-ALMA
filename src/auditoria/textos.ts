/** Cómo se dicen en palabras los códigos de la auditoría (9-dic-2026). Funciones puras: se prueban sin pantalla. */
import type { RegistroCelular } from "./tipos";

const MOTIVOS: Readonly<Record<string, string>> = {
  PACIENTE_YA_NO_ESTA: "El paciente ya no estaba en la unidad (egreso o traslado). No se le anotó a quien ocupa la cama ahora.",
  CAMA_VACIA: "La cama figuraba vacía en el RCE.",
  ANTES_DEL_INGRESO: "La hora es anterior al ingreso de ese paciente en el RCE (puede ser del paciente anterior).",
  CAMA_INVALIDA: "El número de cama no existe en el RCE.",
  HORA_FUTURA: "La hora venía en el futuro: el reloj del celular estaba adelantado.",
  HORA_INVALIDA: "La hora venía mal escrita.",
  ID_INVALIDO: "El registro venía sin identificador válido.",
  EVENTO_DESCONOCIDO: "Un evento que el RCE no conoce (versiones distintas de la app y del RCE).",
  TIPO_INVALIDO: "Un tipo de registro que el RCE no conoce.",
  VENCIDO: "Estuvo más de 7 días esperando sin poder entregarse y se soltó.",
  RECHAZADO: "El RCE no lo aceptó."
};
export const motivoEnPalabras = (m?: string): string => (m ? MOTIVOS[m] ?? `El RCE no lo aceptó (${m}).` : MOTIVOS["RECHAZADO"]!);

const EVENTOS: Readonly<Record<string, string>> = {
  DESVINCULACION: "Desvinculación de VM", RECONEXION: "Reconexión a VM", INTUBACION: "Intubación", EXTUBACION: "Extubación",
  AUTOEXTUBACION: "Autoextubación", REINTUBACION: "Reintubación", TQT: "Traqueostomía", DECANULACION: "Decanulación",
  CAMBIO_TUBO: "Cambio de tubo", PRONO: "Prono", SUPINO: "Supino", EGRESO: "Egreso", INGRESO: "Ingreso", PVE: "PVE",
  ASPIRACION: "Aspiración", CAMBIO_HMEF: "Cambio de filtro HME", CAMBIO_FILTRO: "Cambio de filtro", AJUSTE_RCE: "Ajuste desde el RCE"
};
export const nombreEventoCodigo = (c: string): string => {
  const k = c.toUpperCase();
  return EVENTOS[k] ?? (k ? k.charAt(0) + k.slice(1).toLowerCase().replace(/_/g, " ") : "Evento");
};

/** «Control» o el nombre del evento. */
export const queEra = (r: Pick<RegistroCelular, "tipo" | "evento">): string =>
  r.tipo.toUpperCase() === "CONTROL" ? "Control" : r.evento ? nombreEventoCodigo(r.evento) : r.tipo ? nombreEventoCodigo(r.tipo) : "Registro";

/** «07-12 14:32» de un ISO o «yyyy-MM-dd HH:mm». Vacío si no se entiende. */
export function fechaCorta(t: string): string {
  const m = /^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)/.exec(t);
  if (!m) return "";
  // Con zona (Z u offset) se muestra en la hora del teléfono; sin zona, tal cual (ya es hora local).
  if (/[zZ]$|[+-]\d\d:?\d\d$/.test(t)) {
    const d = new Date(t);
    if (!isNaN(d.getTime())) return `${String(d.getDate()).padStart(2, "0")}-${String(d.getMonth() + 1).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }
  return `${m[3]}-${m[2]} ${m[4]}:${m[5]}`;
}

const ACCIONES: Readonly<Record<string, string>> = {
  login: "Entró con contraseña", login_huella: "Entró con huella o Face ID", huella_activada: "Activó la huella o Face ID en un teléfono", huella_quitada: "Quitó la huella o Face ID de un teléfono", huella_rechazada: "Huella o Face ID rechazada", error_celular: "Error en el celular", login_fallido: "Clave mal escrita", pin_definido: "Definió su clave", codigo_enviado: "Se le envió un código por correo", codigo_no_enviado: "No salió el código por correo", codigo_fallido: "Código por correo errado o vencido", rce_rechazo: "El RCE rechazó registros",
  rce_perdido: "Registros vencidos sin entregar", rce_sin_candado: "Entrega al RCE sin candado (se reintenta)",
  rechazo_identidad: "Envío con datos de identidad rechazado", limpieza_paciente: "Limpieza de un paciente",
  limpieza_episodios: "Limpieza de estadías", limpieza_total: "Limpieza total", llaves_registradas: "Llaves de la unidad cambiadas",
  referencia_guardada: "Referencia guardada", referencia_purgada: "Referencias borradas", auditoria_vista: "Abrió la auditoría"
};
/** Una acción del registro en palabras (las del RCE con prefijo COORD_ se dicen como corrección de Coordinación). */
export function accionEnPalabras(a: string): string {
  if (ACCIONES[a]) return ACCIONES[a]!;
  if (a.startsWith("COORD_")) return `Coordinación · ${a.slice(6).toLowerCase().replace(/_/g, " ")}`;
  return a.toLowerCase().replace(/_/g, " ");
}

/** Claves mal escritas agrupadas por cuenta, con la más reciente. Desde 3 seguidas conviene mirarlo. */
export function agruparClaves(cl: readonly { ts: string; quien: string }[]): readonly { quien: string; n: number; ultima: string }[] {
  const m = new Map<string, { quien: string; n: number; ultima: string }>();
  for (const c of cl) {
    const x = m.get(c.quien) ?? { quien: c.quien, n: 0, ultima: c.ts };
    m.set(c.quien, { quien: c.quien, n: x.n + 1, ultima: c.ts > x.ultima ? c.ts : x.ultima });
  }
  return [...m.values()].sort((a, b) => b.n - a.n || b.ultima.localeCompare(a.ultima));
}
