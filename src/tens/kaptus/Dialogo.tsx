/** La ventana flotante de Kaptus: título, contenido y botones al pie. */

import { useId } from "react";
import type { ReactNode } from "react";
import { X } from "lucide-react";

export function Dialogo({ titulo, alCerrar, botones, children }: { titulo: string; alCerrar: () => void; botones?: ReactNode; children: ReactNode }) {
  const id = useId();
  return (
    <div className="fondo-flotante">
      <div className="panel-flotante" role="dialog" aria-modal="true" aria-labelledby={id}>
        <header className="pf-cabeza">
          <b id={id}>{titulo}</b>
          <button type="button" className="pf-cerrar" aria-label="Cerrar" onClick={alCerrar}><X size={20} aria-hidden /></button>
        </header>
        <div className="pf-cuerpo">{children}</div>
        {botones && <div className="pie-inf">{botones}</div>}
      </div>
    </div>
  );
}
