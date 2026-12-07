/** Entrar con correo y PIN (R14); primer ingreso con código de activación de un uso (R15). */

import { useState } from "react";
import type { FormEvent } from "react";
import { LogIn } from "lucide-react";
import type { ApiTens, RespuestaEntrar } from "../datos/api";

const MENSAJES: Record<string, string> = {
  PIN: "Correo o PIN incorrecto. Tras 5 intentos fallidos el acceso se bloquea.",
  BLOQUEADA: "Tu acceso está bloqueado por PIN errados. Pide a coordinación que lo desbloquee.",
  SIN_ACTIVAR: "Aún no defines tu PIN. Marca «Primer ingreso» e ingresa el código que te dio coordinación.",
  CODIGO: "El código de activación no es válido o ya se usó. Pide uno nuevo a coordinación.",
  DESACTIVADA: "Tu acceso está desactivado. Habla con coordinación.",
  LLAVE: "El enlace de este teléfono ya no es válido. Pide a coordinación un enlace nuevo.",
  RED: "Sin conexión con el servicio. Para entrar hace falta señal; revisa el wifi o los datos.",
  RESPUESTA_INVALIDA: "El servicio respondió algo inesperado. Intenta de nuevo en un momento.",
  OCUPADO_REINTENTAR: "El servicio está ocupado. Intenta de nuevo en unos segundos.",
  FORMATO: "Revisa los datos: el PIN es de 4 a 8 números."
};

interface Props {
  api: ApiTens;
  aviso: string | null;
  correoPrevio: string | null;
  alEntrar: (r: RespuestaEntrar, correo: string) => Promise<void>;
  alCambiarEnlace: () => void;
}

export function Entrar({ api, aviso, correoPrevio, alEntrar, alCambiarEnlace }: Props) {
  const [correo, setCorreo] = useState(correoPrevio ?? "");
  const [pin, setPin] = useState("");
  const [primera, setPrimera] = useState(false);
  const [codigo, setCodigo] = useState("");
  const [pin2, setPin2] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const enviar = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!/^\d{4,8}$/.test(pin)) return setError("El PIN es de 4 a 8 números.");
    if (primera && pin !== pin2) return setError("Los dos PIN no coinciden.");
    setEnviando(true);
    try {
      const r = primera ? await api.activar(correo.trim(), codigo.trim(), pin) : await api.entrar(correo.trim(), pin);
      if (r.ok) await alEntrar(r, correo);
      else setError(MENSAJES[r.error] ?? `No se pudo entrar (${r.error}).`);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div className="t-app">
      <form className="t-centro" onSubmit={enviar}>
        <div className="t-marca">
          <img src="./pwa-192.png" alt="" />
          <div>
            <h1>Kaptus TENS</h1>
            <p className="ink2">{primera ? "Primer ingreso: define tu PIN" : "Ingresa con tu PIN"}</p>
          </div>
        </div>
        {aviso && <div className="t-aviso warn" role="status">{aviso}</div>}
        <div className="t-campo">
          <label htmlFor="correo">Correo</label>
          <input id="correo" type="email" inputMode="email" autoComplete="username" autoCapitalize="off"
            value={correo} onChange={(e) => setCorreo(e.target.value)} required />
        </div>
        {primera && (
          <div className="t-campo">
            <label htmlFor="codigo">Código de activación</label>
            <input id="codigo" autoComplete="one-time-code" autoCapitalize="characters"
              value={codigo} onChange={(e) => setCodigo(e.target.value)} required />
          </div>
        )}
        <div className="t-campo">
          <label htmlFor="pin">{primera ? "PIN nuevo (4 a 8 números)" : "PIN"}</label>
          <input id="pin" type="password" inputMode="numeric" pattern="[0-9]*" maxLength={8}
            autoComplete={primera ? "new-password" : "current-password"}
            className="mono" value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} required />
        </div>
        {primera && (
          <div className="t-campo">
            <label htmlFor="pin2">Repite el PIN</label>
            <input id="pin2" type="password" inputMode="numeric" pattern="[0-9]*" maxLength={8} autoComplete="new-password"
              className="mono" value={pin2} onChange={(e) => setPin2(e.target.value.replace(/\D/g, ""))} required />
          </div>
        )}
        {error && <div className="t-aviso crit" role="alert">{error}</div>}
        <button type="submit" className="t-btn prim ancho" disabled={enviando}>
          <LogIn size={20} aria-hidden /> {enviando ? "Entrando…" : primera ? "Activar y entrar" : "Entrar"}
        </button>
        <button type="button" className="t-btn ancho" onClick={() => { setPrimera(!primera); setError(null); }}>
          {primera ? "Ya tengo PIN" : "Primer ingreso (tengo un código)"}
        </button>
        {error === MENSAJES["LLAVE"] && (
          <button type="button" className="t-btn peligro ancho" onClick={alCambiarEnlace}>Usar otro enlace</button>
        )}
      </form>
    </div>
  );
}
