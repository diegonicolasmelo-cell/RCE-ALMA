/**
 * «¿Entrar a Coordinación en el PC?» (Manuel, 17-dic-2026). Con la app a la vista pregunta cada 5 s (y al volver a primer plano)
 * si esta persona pidió entrar a Coordinación desde un PC; si sí, muestra tres números, «Confirmar con mi huella» y «No fui
 * yo». Solo huella o Face ID (Manuel, 18-dic-2026): sin ella en este teléfono, avisa que se entra en el PC con clave + código.
 * La lógica está en `coordTelefono.ts`; el candado, en el servidor.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ShieldCheck } from "lucide-react";
import type { SolicitudCoordinacion } from "../datos/api";
import { useServicios } from "../app/contexto";
import { leerHuellaServidor } from "./huellaServidor";
import { SONDEO_MS, aprobar, dejarDePreguntar, llaveUsable, textoError } from "./coordTelefono";

export function ConfirmarCoordinacion() {
  const { api, db } = useServicios();
  const [sol, setSol] = useState<SolicitudCoordinacion | null>(null);
  const [credencial, setCredencial] = useState<string | null>(null);
  const [elegido, setElegido] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const apagado = useRef(false);
  const ocupadoRef = useRef(false);
  ocupadoRef.current = ocupado;
  const idVisto = useRef<number | null>(null);
  const avisado = useRef(false);

  const mirar = useCallback(async () => {
    if (apagado.current || ocupadoRef.current || api.local || typeof document === "undefined" || document.visibilityState !== "visible") return;
    const correo = api.correoSesion();
    if (!correo) return;
    const h = await leerHuellaServidor(db);
    const mia = h && h.correo === correo && h.destino === api.destino() ? h.credencial : null;
    const r = await api.coordPendiente();
    if (!r.ok) { if (dejarDePreguntar(r.error)) apagado.current = true; return; }
    setCredencial(mia);
    // Hay una solicitud, pero esta persona no tiene huella activa: se avisa una vez.
    if (r.aviso === "SIN_HUELLA" && !avisado.current) setMsg(textoError("SIN_HUELLA"));
    avisado.current = r.aviso === "SIN_HUELLA";
    const id = r.solicitud?.id ?? null;
    if (id !== idVisto.current) { setElegido(null); if (id !== null) setMsg(null); }
    idVisto.current = id;
    setSol(r.solicitud);
  }, [api, db]);

  useEffect(() => {
    void mirar();
    const t = setInterval(() => void mirar(), SONDEO_MS);
    const alVolver = (): void => void mirar();
    document.addEventListener("visibilitychange", alVolver);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", alVolver); };
  }, [mirar]);

  if (!sol) {
    return msg ? (
      <div className="coord-tel-aviso" role="status">
        <span>{msg}</span>
        <button type="button" className="btn" onClick={() => setMsg(null)}>Cerrar</button>
      </div>
    ) : null;
  }
  const llave = llaveUsable(sol, credencial);
  const cerrar = (texto: string | null): void => { setSol(null); setElegido(null); setMsg(texto); };

  const confirmar = async (): Promise<void> => {
    if (!elegido) return;
    setOcupado(true); setMsg(null);
    const r = await aprobar(api, sol, elegido, llave);
    setOcupado(false);
    if (r.ok) { cerrar(null); return; }
    if (r.error === "NUMERO_EQUIVOCADO" || r.error === "SOLICITUD_VENCIDA") { setSol(null); setElegido(null); }
    setMsg(textoError(r.error));
  };
  const noFuiYo = async (): Promise<void> => {
    setOcupado(true);
    await api.coordRechazar(sol.id);
    setOcupado(false);
    cerrar(null);
  };

  return (
    <div className="velo-inicio fijo coord-tel" role="dialog" aria-label="¿Entrar a Coordinación en el PC?">
      <section className="hoja-mas">
        <div className="asa" aria-hidden />
        <h2><ShieldCheck size={20} aria-hidden /> ¿Entrar a Coordinación en el PC?</h2>
        <p className="muted" style={{ margin: 0, textAlign: "center" }}>Toca el número que muestra la pantalla del PC. Si no estás entrando tú, toca «No fui yo».</p>
        {llave && <div className="coord-tel-numeros">
          {sol.numeros.map((n) => (
            <button key={n} type="button" className={`btn coord-tel-numero${elegido === n ? " primary" : ""}`} aria-pressed={elegido === n} disabled={ocupado} onClick={() => setElegido(n)}>{n}</button>
          ))}
        </div>}
        {!llave && <p role="alert" style={{ margin: 0, color: "var(--crit-ink)" }}>{textoError("SIN_HUELLA")}</p>}
        {msg && <p role="alert" style={{ margin: 0, color: "var(--crit-ink)" }}>{msg}</p>}
        {llave && (
          <button type="button" className="btn primary" disabled={!elegido || ocupado} onClick={() => void confirmar()}>
            Confirmar con mi huella
          </button>
        )}
        <button type="button" className="btn" disabled={ocupado} onClick={() => void noFuiYo()}>No fui yo</button>
      </section>
    </div>
  );
}
