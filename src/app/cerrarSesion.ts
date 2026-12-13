import { CLAVE_SESION } from "../celular/Login";
import type { SesionGuardada } from "../celular/Login";
import { useConexionServidor } from "../datos/conexionServidor";
import { CLAVE_SESION_SERVIDOR } from "../datos/servicios";
import type { Servicios } from "../datos/servicios";
import type { EstadoSesionServidor } from "../datos/api";
import { useApp } from "./store";

/**
 * «Cerrar sesión» contra Django: la sesión se va del equipo, de las otras pestañas y del servidor. Con el Apps Script no
 * hay sesión que cerrar y esto no hace nada: cada pantalla sale como siempre.
 */

const CANAL = "kaptus:cierre-de-sesion";
const canal = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(CANAL);

/** Quita del equipo lo de `correo`, y solo lo suyo: en otra pestaña pudo entrar otra persona. */
async function quitar({ db, api }: Servicios, correo: string): Promise<void> {
  // Enseguida, antes de esperar nada: desde aquí esta pestaña ya no manda la sesión.
  void api.cerrarSesion();
  const otra = await db.transaction("rw", db.meta, async () => {
    const local = (await db.meta.get(CLAVE_SESION))?.valor as SesionGuardada | undefined;
    if (local?.rut === correo) await db.meta.delete(CLAVE_SESION);
    const servidor = (await db.meta.get(CLAVE_SESION_SERVIDOR))?.valor as EstadoSesionServidor | undefined;
    if (servidor?.sesion?.correo !== correo.toLowerCase()) return null;
    await db.meta.put({ clave: CLAVE_SESION_SERVIDOR, valor: { ...servidor, sesion: null } });
    return servidor.sesion;
  });
  // La misma persona había entrado además en otra pestaña, con otra sesión: también se cierra.
  if (otra) await api.cerrarSesion(otra);
}

export async function cerrarSesionServidor(servicios: Servicios, correo: string): Promise<void> {
  if (!useConexionServidor.getState().django) return;
  canal?.postMessage(correo);
  await quitar(servicios, correo);
}

/** Esta pestaña sale también cuando esa persona cierra su sesión en otra. Un código PCR en curso no se interrumpe. */
export function seguirCierres(servicios: Servicios): () => void {
  if (!canal) return () => {};
  const alCerrar = (e: MessageEvent): void => {
    const { sesion, vista, setSesion } = useApp.getState();
    if (!useConexionServidor.getState().django || sesion === null || sesion.rut !== e.data) return;
    void quitar(servicios, sesion.rut);
    if (vista === "pcr") useConexionServidor.setState({ sesionRechazada: true });
    else setSesion(null);
  };
  canal.addEventListener("message", alCerrar);
  return () => canal.removeEventListener("message", alCerrar);
}
