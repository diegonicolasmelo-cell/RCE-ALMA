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
      return "El servidor todavía no deja entrar a este equipo. Avísale a Coordinación.";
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

// ---------------------------------------------------------------------------
// Código por correo (MOVIL_CODIGO_CORREO)
// ---------------------------------------------------------------------------

export const CODIGO_VIGENCIA_MS = 30 * 60_000;
/** Cada cuánto se puede pedir otro: antes, el anterior puede venir en camino. */
export const CODIGO_OTRO_MS = 2 * 60_000;
/** Cuánto se espera la respuesta del servidor antes de mostrar el formulario del PIN. */
export const CODIGO_SONDA_MS = 3000;
/** Dónde se recuerda en el celular el pedido en curso (el correo y la hora; nunca el código). */
export const CLAVE_CODIGO_PEDIDO = "codigoPedido";

export interface CodigoPedido {
  readonly correo: string;
  readonly en: number;
  /** El servidor al que se le pidió. */
  readonly destino: string | null;
}

/** El pedido recordado, si todavía puede servir aquí y es de quien está entrando (`correo` vacío: no lo ha escrito). */
export function pedidoVigente(x: unknown, destino: string | null, correo: string, ahora = Date.now()): CodigoPedido | null {
  const p = x as Partial<CodigoPedido> | null | undefined;
  if (!p || typeof p.correo !== "string" || typeof p.en !== "number" || p.destino !== destino) return null;
  if (ahora < p.en || ahora - p.en >= CODIGO_VIGENCIA_MS || (correo && correo !== p.correo)) return null;
  return p as CodigoPedido;
}

export type PasoPrimeraVez = "pin" | "pedir" | "codigo";

/**
 * Con qué se abre la pantalla, según lo que respondió `pedirCodigo` con el correo vacío (`null`: no respondió a tiempo):
 * CORREO_INVALIDO quiere decir que el servidor envía códigos. A quien ya pidió uno solo lo devuelve al PIN un servidor
 * que dice que no los atiende, no la falta de señal.
 */
export function pasoInicial(respuesta: string | null, pedido: CodigoPedido | null): PasoPrimeraVez {
  if (pedido && respuesta !== "ACCION_DESCONOCIDA") return "codigo";
  return respuesta === "CORREO_INVALIDO" ? "pedir" : "pin";
}

/** Lo que falta para pedir otro, como «1:05»; null si ya se puede. */
export function esperaOtroCodigo(en: number, ahora = Date.now()): string | null {
  const s = Math.ceil((en + CODIGO_OTRO_MS - ahora) / 1000);
  return s > 0 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : null;
}

export const codigoEscrito = (texto: string): string => texto.replace(/\s/g, "");

export function revisarCodigo(d: { readonly codigo: string; readonly nueva: string; readonly repetida: string }): string | null {
  const codigo = codigoEscrito(d.codigo);
  if (!/^[0-9]{8}$/.test(codigo)) return "Escribe los 8 números del código que llegó a tu correo.";
  if (d.nueva.length < LARGO_MINIMO_CLAVE) return `La contraseña debe tener al menos ${LARGO_MINIMO_CLAVE} caracteres.`;
  if (d.nueva !== d.repetida) return "Las dos contraseñas no coinciden.";
  if (d.nueva === codigo) return "La contraseña nueva no puede ser el código.";
  return null;
}

export function textoErrorCodigo(codigo: string): string {
  if (codigo === "CODIGO_INCORRECTO") return "El código no es correcto o ya venció. Pide otro.";
  if (codigo === "CORREO_INVALIDO") return "Escribe tu correo completo.";
  if (codigo === "PIN_DEMASIADO_CORTO") return `La contraseña debe tener al menos ${LARGO_MINIMO_CLAVE} caracteres.`;
  return textoComun(codigo);
}
