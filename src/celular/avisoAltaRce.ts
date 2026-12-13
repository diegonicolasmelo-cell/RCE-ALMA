import type { Sincronizador } from "../datos/sync";

/** Fallas de paso: el alta queda en la cola del celular y vuelve a salir sola. Con las demás hay que mirar el PC. */
const SE_REINTENTA: ReadonlySet<string> = new Set([
  "SIN_CONEXION", "RESPUESTA_INVALIDA", "RESPUESTA_NO_ES_LA_APP", "RCE_SIN_RESPUESTA", "OCUPADO_REINTENTAR", "RCE_OCUPADO", "SESION_INVALIDA", "FALTAN_REGISTROS"
]);

type Resultado = { readonly ok: true; readonly estado: string } | { readonly ok: false; readonly error: string };

/**
 * El alta en el RCE, por una sola vía a la vez: primero sube lo que quede del paciente, luego la llamada directa (que
 * responde al tiro) y, solo si no llegó, la cola.
 */
export async function altaEnRce(sync: Sincronizador, episodioId: string, directa: () => Promise<Resultado>): Promise<Resultado> {
  const falta = await sync.subirAntesDelAlta(episodioId).catch(() => "SIN_CONEXION");
  const r: Resultado = falta === null ? await directa().catch(() => ({ ok: false, error: "SIN_CONEXION" })) : { ok: false, error: SE_REINTENTA.has(falta) ? falta : "FALTAN_REGISTROS" };
  if (!r.ok && SE_REINTENTA.has(r.error)) await sync.altaPorLaCola(episodioId);
  else await sync.altaResuelta(episodioId);
  return r;
}

/** Qué pasó en el RCE con el alta dada en el celular, dicho para quien la dio. */
export function avisoAltaRce(cama: string, r: Resultado): string {
  if (r.ok) return `${cama}: ${r.estado === "ya_estaba" ? "el RCE ya la tenía libre." : "dada de alta también en el RCE."}`;
  if (r.error === "FALTAN_REGISTROS") return `${cama}: el alta llegará al RCE cuando se suban los registros anteriores de este paciente. Si la cama sigue ocupada allá, dala en el PC.`;
  if (SE_REINTENTA.has(r.error)) return `${cama}: el alta aún no llega al RCE. Queda guardada y se envía sola cuando vuelva la señal.`;
  return `${cama}: el RCE no la dio de alta (${r.error}); revísala en el PC.`;
}
