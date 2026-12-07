/** Sin conexión guardada y sin enlace: se pega el enlace de configuración que entrega coordinación. */

import { useState } from "react";
import { Link2 } from "lucide-react";
import { leerConexion } from "../datos/conexion";
import type { ConexionTens } from "../datos/conexion";

export function Conectar({ alConectar }: { alConectar: (c: ConexionTens) => void }) {
  const [texto, setTexto] = useState("");
  const [error, setError] = useState<string | null>(null);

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
      </div>
    </div>
  );
}
