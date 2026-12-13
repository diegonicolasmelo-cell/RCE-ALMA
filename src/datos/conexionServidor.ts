/**
 * Con qué servidor habla la app ahora, para las pantallas. Lo mantiene `servicios.ts` cada vez que lee `servidor.json`
 * (al arrancar, cada 10 minutos y al volver a la app), así que puede cambiar con la app abierta.
 */
import { create } from "zustand";

export interface ConexionServidor {
  /** Django: se entra con correo y contraseña, y la primera vez con el PIN temporal de Coordinación. */
  readonly django: boolean;
  /** Sin enlace guardado y `servidor.json` no elige Django: solo queda conectar el celular con el enlace. */
  readonly faltaEnlace: boolean;
  /**
   * De quién es la sesión que este equipo tiene en ese servidor. Vencida pero sin señal, sigue aquí: solo la quitan el
   * servidor (al rechazarla), salir o cambiar de servidor. La mira el PC de estación, que sin ella no muestra nada.
   */
  readonly correoSesion: string | null;
  /** El servidor rechazó la sesión: se pide la contraseña sobre lo que está abierto, sin cerrarlo. */
  readonly sesionRechazada: boolean;
}

export const useConexionServidor = create<ConexionServidor>(() => ({ django: false, faltaEnlace: false, correoSesion: null, sesionRechazada: false }));
