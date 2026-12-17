import type { EstadoHojas } from "./apkDocumento";

/** Lo que impide que las hojas APK se guarden en la carpeta de este PC, o null. */
export function problemaDeHojas(h: Pick<EstadoHojas, "carpeta" | "permiso" | "errores">): string | null {
  if (h.carpeta === null) return "no hay carpeta elegida";
  if (h.permiso === false) return "falta confirmar el permiso de la carpeta";
  if (h.errores.length > 0) return "la carpeta no responde";
  return null;
}

const hora = (ms: number): string => new Date(ms).toLocaleTimeString("es-CL", { hour: "2-digit", minute: "2-digit", hour12: false });

/**
 * Lo que dice el PC de respaldo con la pantalla cerrada. Solo afirma que guarda si la última lectura resultó y la carpeta
 * está bien: la unidad confía en ese aviso.
 */
export function avisoPuerta(lectura: { readonly bien: number | null; readonly error: string | null }, problema: string | null): { readonly mal: boolean; readonly texto: string } {
  if (lectura.bien === null && !lectura.error) return { mal: false, texto: "Revisando las hojas APK de este PC…" };
  if (problema) return { mal: true, texto: `Este PC NO está guardando las hojas APK: ${problema}. Tiene que entrar alguien.` };
  if (lectura.error) {
    const desde = lectura.bien === null ? "" : ` Última vez que pudo: ${hora(lectura.bien)}.`;
    const que = ["ACCION_DESCONOCIDA", "FALTA_ENTRAR", "PERMISO_INVALIDO"].includes(lectura.error) ? "el servidor no lo permite. Tiene que entrar alguien" : "el servidor no responde. Se reintenta solo";
    return { mal: true, texto: `Este PC NO está recibiendo las hojas APK nuevas: ${que}.${desde}` };
  }
  return { mal: false, texto: `Este PC sigue guardando las hojas APK. Última revisión: ${hora(lectura.bien ?? 0)}.` };
}
