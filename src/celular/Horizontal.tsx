import { useEffect, useState } from "react";
import { useApp } from "../app/store";

/**
 * «⟳ Horizontal» (2-dic-2026, Diego: «que la pantalla pueda rotar a horizontal para ver la historia o la sábana, solo
 * para esos momentos»; el equipo usa Android y iPhone). En Android la app pasa a pantalla completa y se gira sola; al
 * volver o al cerrar esa vista, vuelve a vertical. En iPhone el navegador no deja girar desde la página: se avisa que
 * gire el teléfono (con el bloqueo de rotación desactivado); la vista se acomoda al ancho igual.
 */
type Orientacion = { lock?: (o: string) => Promise<void>; unlock?: () => void };
const orientacion = (): Orientacion | null => (typeof screen !== "undefined" && "orientation" in screen ? (screen.orientation as unknown as Orientacion) : null);

async function soltar(): Promise<void> {
  try { orientacion()?.unlock?.(); } catch { /* sin bloqueo */ }
  try { if (document.fullscreenElement) await document.exitFullscreen(); } catch { /* ya salió */ }
}

export function BotonHorizontal() {
  const avisar = useApp((s) => s.avisar);
  const [activo, setActivo] = useState(false);
  // Al cerrar la sábana o la entrega, la pantalla vuelve a vertical.
  useEffect(() => () => { void soltar(); }, []);
  useEffect(() => {
    const f = (): void => { if (!document.fullscreenElement) setActivo(false); };
    document.addEventListener("fullscreenchange", f);
    return () => document.removeEventListener("fullscreenchange", f);
  }, []);
  const alternar = async (): Promise<void> => {
    if (activo) { await soltar(); setActivo(false); return; }
    const o = orientacion();
    try {
      if (!document.documentElement.requestFullscreen || !o?.lock) throw new Error("sin bloqueo");
      await document.documentElement.requestFullscreen();
      await o.lock("landscape");
      setActivo(true);
    } catch {
      await soltar();
      avisar("Gira el teléfono para verla en horizontal (desactiva el bloqueo de rotación si no gira).");
    }
  };
  return (
    <button type="button" className="btn sm btn-horizontal" aria-pressed={activo} onClick={() => void alternar()} title="Ver en horizontal">
      ⟳ {activo ? "Vertical" : "Horizontal"}
    </button>
  );
}
