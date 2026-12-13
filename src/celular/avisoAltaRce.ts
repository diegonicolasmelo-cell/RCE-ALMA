/** Fallas de paso: el alta queda en la cola del celular y vuelve a salir sola. Con las demás hay que mirar el PC. */
const SE_REINTENTA: ReadonlySet<string> = new Set([
  "SIN_CONEXION", "RESPUESTA_INVALIDA", "RESPUESTA_NO_ES_LA_APP", "RCE_SIN_RESPUESTA", "OCUPADO_REINTENTAR", "RCE_OCUPADO"
]);

/** Qué pasó en el RCE con el alta dada en el celular, dicho para quien la dio. */
export function avisoAltaRce(cama: string, r: { readonly ok: true; readonly estado: string } | { readonly ok: false; readonly error: string }): string {
  if (r.ok) return `${cama}: ${r.estado === "ya_estaba" ? "el RCE ya la tenía libre." : "dada de alta también en el RCE."}`;
  if (SE_REINTENTA.has(r.error)) return `${cama}: el alta aún no llega al RCE. Queda guardada y se envía sola cuando vuelva la señal.`;
  return `${cama}: el RCE no la dio de alta (${r.error}); revísala en el PC.`;
}
