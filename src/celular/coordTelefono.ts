/**
 * Entrar a Coordinación en el PC confirmando en el teléfono (Manuel, 17-dic-2026; servidor: `servidor/movil/coord_telefono.py`).
 * Sin pantalla, para poder probarlo. El PC muestra un número de dos cifras; aquí se elige entre tres y se confirma SOLO con la
 * huella o Face ID (Manuel, 18-dic-2026): no hay camino por contraseña. Si este teléfono no tiene la huella activada (o el
 * servidor no la tiene encendida), se avisa que hay que entrar en el PC con clave + código. «No fui yo» rechaza la
 * solicitud; un número equivocado también: los dos cuentan como intento fallido de Coordinación.
 */
import type { ClienteApi, SolicitudCoordinacion } from "../datos/api";
import { firmar, motivo } from "./huellaServidor";

/** Cada cuánto se mira si hay una solicitud, con la app a la vista. */
export const SONDEO_MS = 5_000;

export type ResultadoConfirmar = { readonly ok: true } | { readonly ok: false; readonly error: string };

/** La llave de este teléfono, si el servidor la reconoce como viva de esta persona. */
export const llaveUsable = (s: SolicitudCoordinacion, credencial: string | null | undefined): string | null =>
  credencial && s.llaves.includes(credencial) ? credencial : null;

/**
 * Aprueba con el número elegido: pide el desafío de ESTA solicitud y firma con la llave del teléfono. CANCELADO (la persona
 * cerró el diálogo de la huella) no es un error que haya que mostrar.
 */
export async function aprobar(api: ClienteApi, s: SolicitudCoordinacion, numero: string, credencial: string | null | undefined): Promise<ResultadoConfirmar> {
  const llave = llaveUsable(s, credencial);
  if (!llave) return { ok: false, error: "SIN_HUELLA" };
  const p = await api.coordOpcionesHuella(s.id);
  if (!p.ok) return p;
  let respuesta: object;
  try {
    respuesta = await firmar(p.opciones, [llave]);
  } catch (e) {
    return { ok: false, error: motivo(e) };
  }
  return api.coordAprobar(s.id, { numero, flujo: p.flujo, respuesta });
}

export const ENTRA_CON_CLAVE = "Para entrar a Coordinación en el PC usa tu clave y el código de tu aplicación de autenticación.";

export function textoError(codigo: string): string | null {
  switch (codigo) {
    case "CANCELADO": return null;
    case "SIN_HUELLA": return `Este teléfono no tiene tu huella o Face ID activada en Kaptus. ${ENTRA_CON_CLAVE}`;
    case "NUMERO_EQUIVOCADO": return "Ese no era el número del PC: la solicitud se rechazó. Si fuiste tú, vuelve a pedirla en el PC.";
    case "SOLICITUD_VENCIDA": return "La solicitud ya no está vigente. Pídela de nuevo en el PC.";
    case "HUELLA_NO_RECONOCIDA": return "No pudimos confirmar tu huella. Vuelve a intentarlo.";
    case "SESION_INVALIDA": return "Tu sesión terminó. Vuelve a entrar.";
    case "SIN_CONEXION": return "Sin conexión con el servidor: revisa la señal y vuelve a intentar.";
    case "OCUPADO_REINTENTAR": return "El servidor está ocupado. Espera un momento y vuelve a intentar.";
    default: return "No se pudo confirmar. Vuelve a intentarlo.";
  }
}

/** Errores con los que no vale la pena seguir preguntando (no es Django, o no hay sesión). */
export const dejarDePreguntar = (codigo: string): boolean => codigo === "ACCION_DESCONOCIDA" || codigo === "SESION_INVALIDA";
