/**
 * El servicio de TENS por la puerta del celular (`/movil/exec`), con la cuenta de Kaptus. Solo sincroniza: entrar, el PIN y
 * salir son de la app. No manda autor ni sesión: la sesión la pone `llamar`, y el autor sale de ella en el servidor.
 */
import { respuestaSincronizar } from "./api";
import type { ApiTens, ErrorTens } from "./api";

/** Los errores de la puerta del celular, en palabras del sincronizador de TENS. Los demás pasan tal cual. */
const ERRORES: Readonly<Record<string, ErrorTens>> = {
  SESION_INVALIDA: "SESION",
  SOLO_TENS: "SOLO_LECTURA",
  SIN_CONEXION: "RED",
  TOKEN_INVALIDO: "LLAVE",
  PUERTA_CERRADA: "LLAVE",
  RESPUESTA_NO_ES_LA_APP: "RESPUESTA_INVALIDA",
  ACCION_DESCONOCIDA: "ACCION"
};

export function crearApiTensMovil(llamar: (cuerpo: Record<string, unknown>) => Promise<unknown>): ApiTens {
  const noEsDeAqui = async (): Promise<{ ok: false; error: ErrorTens }> => ({ ok: false, error: "ACCION" });
  return {
    entrar: noEsDeAqui,
    activar: noEsDeAqui,
    salir: noEsDeAqui,
    async sincronizar(_sesion, registros, desde, pertenencias) {
      let r: unknown;
      try {
        r = await llamar({ accion: "tensSincronizar", registros, desde, ...(pertenencias === undefined ? {} : { pertenencias }) });
      } catch {
        return { ok: false, error: "RED" };
      }
      const s = respuestaSincronizar(r);
      return s.ok ? s : { ok: false, error: ERRORES[s.error] ?? s.error };
    }
  };
}
