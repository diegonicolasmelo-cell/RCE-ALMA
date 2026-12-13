/**
 * Reglas y textos del ingreso contra Django (entrar solo con correo y contraseña, sin enlace). Sin pantalla, para
 * poder probarlas. Contra el Apps Script los textos siguen en `Login.tsx`, igual que siempre.
 */

/** El mismo mínimo que exige el servidor con MOVIL_SIN_LLAVE (`ingreso.LARGO_MINIMO_SIN_LLAVE`). */
export const LARGO_MINIMO_CLAVE = 8;

/** El correo escrito, limpio y en minúsculas; null si no parece un correo. */
export function correoEscrito(texto: string): string | null {
  const c = texto.trim().toLowerCase();
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(c) ? c : null;
}

const ESPERA = "Después de 5 intentos fallidos hay que esperar 15 minutos.";

/** Lo que le pasa a cualquiera de los dos formularios. */
function textoComun(codigo: string): string {
  switch (codigo) {
    case "SIN_CONEXION":
      return "Sin conexión con el servidor: revisa la señal o el wifi y vuelve a intentar.";
    case "OCUPADO_REINTENTAR":
      return "Hubo demasiados intentos o el servidor está ocupado. Espera unos minutos y vuelve a intentar.";
    case "USUARIO_BLOQUEADO":
      return "Hubo demasiados intentos fallidos. Espera 15 minutos y vuelve a intentar.";
    case "PUERTA_CERRADA":
    case "TOKEN_INVALIDO":
      return "El servidor todavía no deja entrar a este celular. Avísale a Coordinación.";
    case "SERVIDOR_CAMBIO":
      return "La app cambió de servidor mientras entrabas. Vuelve a intentar.";
    case "FALTA_ENLACE":
      return "Este celular no está conectado a la unidad. Cierra la app y vuelve a abrirla.";
    default:
      return `El servidor respondió un error (${codigo}). Avísale a Coordinación.`;
  }
}

/**
 * Por qué no entró. El servidor no dice si el correo existe, si le falta contraseña o si está bloqueado (para no
 * delatar quién es de la unidad): el mismo texto sirve para todo eso.
 */
export function textoErrorIngreso(codigo: string): string {
  return codigo === "PIN_INCORRECTO" || codigo === "USUARIO_NO_ENCONTRADO"
    ? `Correo o contraseña incorrectos. Si nunca has entrado, toca «Es mi primera vez». ${ESPERA}`
    : textoComun(codigo);
}

export function textoErrorPrimeraVez(codigo: string): string {
  if (codigo === "PIN_ACTUAL_INCORRECTO" || codigo === "USUARIO_NO_ENCONTRADO")
    return `El correo o el PIN temporal no son correctos, o el PIN ya venció (dura 24 horas). Pide uno nuevo a Coordinación. ${ESPERA}`;
  if (codigo === "PIN_DEMASIADO_CORTO") return `La contraseña debe tener al menos ${LARGO_MINIMO_CLAVE} caracteres.`;
  return textoComun(codigo);
}

export interface DatosPrimeraVez {
  readonly correo: string;
  readonly temporal: string;
  readonly nueva: string;
  readonly repetida: string;
}

/** Qué falta corregir antes de mandar el formulario, o null si está bien. */
export function revisarPrimeraVez(d: DatosPrimeraVez): string | null {
  if (!correoEscrito(d.correo)) return "Escribe tu correo completo.";
  if (!d.temporal.trim()) return "Escribe el PIN temporal que te dio Coordinación.";
  if (d.nueva.length < LARGO_MINIMO_CLAVE) return `La contraseña debe tener al menos ${LARGO_MINIMO_CLAVE} caracteres.`;
  if (d.nueva !== d.repetida) return "Las dos contraseñas no coinciden.";
  if (d.nueva === d.temporal.trim()) return "La contraseña nueva no puede ser el PIN temporal.";
  return null;
}
