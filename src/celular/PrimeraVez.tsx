import { useState } from "react";
import { KeyRound, Lock, Mail } from "lucide-react";
import { useServicios } from "../app/contexto";
import { LARGO_MINIMO_CLAVE, correoEscrito, revisarPrimeraVez, textoErrorPrimeraVez } from "./ingreso";

const CAMPO = { textAlign: "left", fontFamily: "var(--font-ui)" } as const;

/**
 * Primer ingreso contra Django (o contraseña olvidada): la persona prueba que es ella con el PIN temporal que le da
 * Coordinación y elige su contraseña.
 *
 * El PIN temporal es hoy la única prueba. Un código por correo iría en su lugar, en el bloque «Prueba de que eres tú»:
 * lo demás del formulario no cambia, porque el servidor lo recibe en el mismo campo (`pinActual` de definirPin).
 */
export function PrimeraVez({ correoInicial, onLista, onVolver }: {
  readonly correoInicial: string;
  /** La contraseña quedó guardada: entrar con ella. */
  readonly onLista: (correo: string, clave: string, destino: string | null) => Promise<void>;
  readonly onVolver: () => void;
}) {
  const { api } = useServicios();
  const [correo, setCorreo] = useState(correoInicial);
  const [temporal, setTemporal] = useState("");
  const [nueva, setNueva] = useState("");
  const [repetida, setRepetida] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);

  const guardar = async (): Promise<void> => {
    const falta = revisarPrimeraVez({ correo, temporal, nueva, repetida });
    setError(falta);
    const limpio = correoEscrito(correo);
    if (falta || !limpio) return;
    setCargando(true);
    const destino = api.destino();
    const r = await api.definirPin(limpio, temporal.trim(), nueva);
    if (!r.ok) {
      setCargando(false);
      return setError(textoErrorPrimeraVez(r.error ?? "ERROR_DESCONOCIDO"));
    }
    await onLista(limpio, nueva, destino);
  };

  return (
    <form className="acceso-tarjeta" aria-label="Primera vez" onSubmit={(e) => { e.preventDefault(); void guardar(); }}>
      <div className="acceso-titulo">
        <span className="ico"><KeyRound size={28} aria-hidden /></span>
        <div>
          <h1>Primera vez</h1>
          <p>Crea tu contraseña</p>
        </div>
      </div>
      <div className="notice acc">Pide a Coordinación tu PIN temporal: son 6 números y dura 24 horas. También sirve si olvidaste tu contraseña.</div>
      <div className="f">
        <label htmlFor="pv-correo"><Mail size={16} aria-hidden /> Tu correo</label>
        <input id="pv-correo" type="text" inputMode="email" autoComplete="username" autoCapitalize="none" spellCheck={false} value={correo} onChange={(e) => setCorreo(e.target.value)} style={CAMPO} />
      </div>
      {/* Prueba de que eres tú: hoy, el PIN temporal de Coordinación. */}
      <div className="f">
        <label htmlFor="pv-temporal"><KeyRound size={16} aria-hidden /> PIN temporal</label>
        <input id="pv-temporal" type="text" inputMode="numeric" autoComplete="one-time-code" value={temporal} onChange={(e) => setTemporal(e.target.value)} style={CAMPO} />
      </div>
      <div className="f">
        <label htmlFor="pv-nueva"><Lock size={16} aria-hidden /> Contraseña nueva</label>
        <input id="pv-nueva" type="password" autoComplete="new-password" placeholder={`${LARGO_MINIMO_CLAVE} caracteres o más`} value={nueva} onChange={(e) => setNueva(e.target.value)} style={CAMPO} />
      </div>
      <div className="f">
        <label htmlFor="pv-repetida"><Lock size={16} aria-hidden /> Repite la contraseña</label>
        <input id="pv-repetida" type="password" autoComplete="new-password" value={repetida} onChange={(e) => setRepetida(e.target.value)} style={CAMPO} />
      </div>
      {error && <div className="notice crit" role="alert">{error}</div>}
      <button type="submit" className="btn primary grande" disabled={cargando}>{cargando ? "Guardando…" : "Guardar contraseña e ingresar"}</button>
      <button type="button" className="btn" disabled={cargando} onClick={onVolver}>Volver</button>
    </form>
  );
}
