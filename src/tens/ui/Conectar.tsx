/**
 * Sin conexión guardada y sin enlace: se pega el enlace de configuración que entrega coordinación.
 * Coordinación arma ese enlace aquí mismo, con la dirección del servicio y la llave de la unidad:
 * todo ocurre en este teléfono o computador; nada se envía a ninguna parte.
 */

import { useState } from "react";
import { Copy, Link2 } from "lucide-react";
import { armarEnlace, leerConexion } from "../datos/conexion";
import type { ConexionTens } from "../datos/conexion";

export function Conectar({ alConectar }: { alConectar: (c: ConexionTens) => void }) {
  const [texto, setTexto] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [armando, setArmando] = useState(false);
  const [servicio, setServicio] = useState("");
  const [llave, setLlave] = useState("");
  const [copiado, setCopiado] = useState(false);

  const conectar = () => {
    const i = texto.indexOf("#");
    const hash = i >= 0 ? texto.slice(i).trim() : "";
    // El enlace pegado no está en la barra de direcciones: no hay nada que limpiar ahí.
    const c = hash ? leerConexion({ hash, limpiarHash: () => undefined }) : null;
    if (!c) {
      setError("Ese enlace no sirve. Debe contener «#config?u=…&a=…». Pide a coordinación el enlace de Kaptus TENS.");
      return;
    }
    setError(null);
    alConectar(c);
  };

  const sitio = typeof location === "undefined" ? "" : `${location.origin}${location.pathname}`;
  const enlace = armarEnlace(sitio, { url: servicio, llave });

  const copiar = () => {
    if (!enlace) return;
    void navigator.clipboard?.writeText(enlace).then(() => setCopiado(true), () => setCopiado(false));
  };

  return (
    <div className="t-app">
      <div className="t-centro">
        <div className="t-marca">
          <img src="./pwa-192.png" alt="" />
          <div>
            <h1>Kaptus TENS</h1>
            <p className="ink2">Temperatura y pérdidas</p>
          </div>
        </div>
        <p>Este teléfono aún no está conectado al servicio de la unidad. Abre el enlace que te entregó coordinación, o pégalo aquí.</p>
        <div className="t-campo">
          <label htmlFor="enlace">Enlace de conexión</label>
          <textarea
            id="enlace"
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            placeholder="https://…/tens/#config?u=…&a=…"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
          />
        </div>
        {error && <div className="t-aviso crit" role="alert">{error}</div>}
        <button type="button" className="t-btn prim ancho" onClick={conectar} disabled={texto.trim() === ""}>
          <Link2 size={20} aria-hidden /> Conectar
        </button>

        {!armando ? (
          <button type="button" className="t-btn ancho" onClick={() => setArmando(true)}>
            Soy coordinación: armar el enlace
          </button>
        ) : (
          <div className="t-tarjeta" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <p className="ink2">
              Con la dirección del servicio (termina en /exec) y la llave de la unidad se arma el enlace que se reparte a
              los teléfonos. Se arma en este equipo: no se envía a ninguna parte.
            </p>
            <div className="t-campo">
              <label htmlFor="servicio">Dirección del servicio</label>
              <input id="servicio" type="url" inputMode="url" value={servicio} placeholder="https://script.google.com/macros/s/…/exec"
                onChange={(e) => { setServicio(e.target.value); setCopiado(false); }}
                autoCapitalize="off" autoCorrect="off" spellCheck={false} />
            </div>
            <div className="t-campo">
              <label htmlFor="llave">Llave de la unidad</label>
              <input id="llave" type="password" value={llave} autoComplete="off"
                onChange={(e) => { setLlave(e.target.value); setCopiado(false); }}
                autoCapitalize="off" autoCorrect="off" spellCheck={false} />
            </div>
            {enlace ? (
              <>
                <button type="button" className="t-btn ancho" onClick={copiar}>
                  <Copy size={20} aria-hidden /> {copiado ? "Enlace copiado" : "Copiar enlace para los teléfonos"}
                </button>
                <button type="button" className="t-btn prim ancho"
                  onClick={() => {
                    // Pasa por leerConexion para que quede guardada igual que con un enlace pegado.
                    const c = leerConexion({ hash: enlace.slice(enlace.indexOf("#")), limpiarHash: () => undefined });
                    if (c) alConectar(c);
                  }}>
                  <Link2 size={20} aria-hidden /> Conectar este equipo
                </button>
              </>
            ) : (
              <p className="ink2">Completa los dos campos. La dirección debe empezar con https://</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
