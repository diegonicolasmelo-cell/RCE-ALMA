import { useState } from "react";
import { LAB_A_GSA, leerInformeLab } from "../core/informe-lab";

/**
 * 📋📷 Llenar la gasometría desde el informe del laboratorio (30-nov-2026, Diego).
 * Dos caminos: pegar el texto copiado del PDF, o fotografiar SOLO el recuadro de los gases.
 * Todo se lee DENTRO del teléfono: el texto y la foto no se guardan ni viajan a ningún servicio;
 * lo que se envía es lo de siempre (los números que el kinesiólogo revisa y guarda).
 * El lector de fotos (Tesseract) se descarga la primera vez desde el CDN: baja el PROGRAMA, no sube la imagen.
 */
const TESSERACT_URL = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";

interface Tess { recognize(img: Blob, lang: string): Promise<{ data: { text: string } }> }
let cargando: Promise<Tess> | null = null;
function cargarTesseract(): Promise<Tess> {
  const w = window as unknown as { Tesseract?: Tess };
  if (w.Tesseract) return Promise.resolve(w.Tesseract);
  cargando ??= new Promise<Tess>((ok, mal) => {
    const s = document.createElement("script");
    s.src = TESSERACT_URL; s.async = true;
    s.onload = () => (w.Tesseract ? ok(w.Tesseract) : mal(new Error("sin lector")));
    s.onerror = () => { cargando = null; mal(new Error("No se pudo descargar el lector de fotos (¿sin internet?).")); };
    document.head.appendChild(s);
  });
  return cargando;
}

export function LectorInforme({ onLeido }: { onLeido: (valores: Record<string, number>, hora: string) => void }) {
  const [abierto, setAbierto] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const aplicar = (texto: string): void => {
    const r = leerInformeLab(texto);
    const v: Record<string, number> = {};
    for (const [k, n] of Object.entries(r.valores)) { const c = LAB_A_GSA[k as keyof typeof LAB_A_GSA]; if (c && n !== undefined) v[c] = n; }
    if (!Object.keys(v).length) { setMsg("No encontré valores. Intenta de nuevo (en la foto, encuadra solo los gases, con buena luz)."); return; }
    onLeido(v, r.hora);
    setMsg(`${r.venoso ? "⚠️ El informe dice gases VENOSOS. " : ""}Leí ${Object.keys(v).length} valores: revísalos antes de guardar.`);
    setAbierto(false);
  };
  const foto = async (f: File | undefined): Promise<void> => {
    if (!f) return;
    setOcupado(true); setMsg("Leyendo la foto…");
    try { const t = await cargarTesseract(); const r = await t.recognize(f, "spa"); aplicar(r.data.text); }
    catch (e) { setMsg(e instanceof Error ? e.message : "No se pudo leer la foto."); }
    finally { setOcupado(false); }
  };

  return (
    <div className="lector-informe">
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <label className={`btn sm${ocupado ? " disabled" : ""}`}>
          📷 Foto del gas
          <input type="file" accept="image/*" capture="environment" hidden disabled={ocupado}
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; void foto(f); }} />
        </label>
        <button type="button" className="btn sm" onClick={() => setAbierto((x) => !x)}>📋 Pegar informe</button>
      </div>
      {abierto && (
        <textarea aria-label="Pegar el texto del informe" rows={5} className="texto" placeholder="Pega aquí el texto copiado del PDF. Se borra al leerlo."
          onChange={(e) => { const t = e.target.value; e.target.value = ""; if (t.trim()) aplicar(t); }} />
      )}
      {msg && <p className="small muted" role="status" style={{ margin: "4px 0 0" }}>{msg}</p>}
    </div>
  );
}
