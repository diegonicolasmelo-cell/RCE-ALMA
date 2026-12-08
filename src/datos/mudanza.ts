/**
 * Baja del servidor antiguo de Kaptus (8-dic-2026, Diego: «demoslo de baja… que ofrezca ahí mismo instalar el nuevo»).
 *
 * Con la Propiedad MUDADO_A puesta, el servidor antiguo responde SERVIDOR_MUDADO a TODO (también al login) junto con
 * el enlace para celulares del servidor nuevo. Aquí se anota ese enlace; el aviso (app/AvisoMudanza) ofrece
 * «Cambiar ahora». Lo que el celular tenía sin subir sigue en su cola y sale hacia el servidor nuevo.
 */
import { create } from "zustand";

export const ERROR_MUDADO = "SERVIDOR_MUDADO";
const CLAVE = "kaptus.mudanza";

function leerGuardado(): string | null {
  try { return localStorage.getItem(CLAVE); } catch { return null; }
}

export const useMudanza = create<{ enlace: string | null }>(() => ({ enlace: leerGuardado() }));

/** Lo llama el cliente de la API cuando el servidor dice que se mudó. */
export function anotarMudanza(enlace: string): void {
  if (useMudanza.getState().enlace === enlace) return;
  try { localStorage.setItem(CLAVE, enlace); } catch { /* sin almacenamiento: el aviso vale hasta cerrar la app */ }
  useMudanza.setState({ enlace });
}

/** Al cambiarse (o si el aviso quedó de antes y el servidor ya no lo dice): se olvida. */
export function olvidarMudanza(): void {
  try { localStorage.removeItem(CLAVE); } catch { /* nada que borrar */ }
  useMudanza.setState({ enlace: null });
}
