import { Settings } from "lucide-react";
import { useState } from "react";
import { createPortal } from "react-dom";
import { calcularDerivados, chipsMetas, hayMetas, metasVigentes, nombreCama } from "@core/index";
import type { Control, Episodio, EventoClinico, MetasPaciente } from "@core/index";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { baseEvento } from "./eventos-ui";

/** Las fases de la unidad (las mismas que siembra el RCE en CATALOGOS). */
const FASES_UNIDAD = ["Reanimación inicial", "Protección pulmonar", "Neuroprotección", "Postoperatorio inmediato", "Espera de second look", "Weaning", "Consolidación de weaning", "Rehabilitación", "Cuidados postparo"];

/**
 * 🎯 Metas por paciente en la tarjeta (30-nov-2026, Diego): el engranaje las fija para el episodio y los chips
 * las comparan con el último control (rojo = no cumple). Se guardan como evento METAS, que viaja al RCE;
 * las que se fijan en el RCE vuelven al celular. Las fija quien evoluciona (el médico solo las ve).
 */
export function MetasChips({ ep, eventos, ultimo, pbw }: { ep: Episodio; eventos: readonly EventoClinico[]; ultimo: Control | null; pbw: number }) {
  const m = metasVigentes(ep, eventos);
  if (!hayMetas(m)) return null;
  const d = ultimo ? calcularDerivados(ultimo, pbw) : null;
  const chips = chipsMetas(m, ultimo, d);
  const fmt = (x: number): string => String(Math.round(x * 10) / 10).replace(".", ",");
  return (
    <div className="metas-chips" aria-label="Metas">
      {chips.map((c) => (
        <span key={c.clave} className={`meta-chip${c.cumple === false ? " mal" : c.cumple ? " ok" : ""}`}>{c.etiqueta}{c.valor !== null ? <b> {fmt(c.valor)}</b> : null}</span>
      ))}
      {m.otra?.trim() && <span className="meta-chip otra">📌 {m.otra}</span>}
      {m.fase?.trim() && <span className="meta-chip fase">Fase: {m.fase}</span>}
    </div>
  );
}

export function MetasEngranaje({ ep, eventos }: { ep: Episodio; eventos: readonly EventoClinico[] }) {
  const [abierto, setAbierto] = useState(false);
  return (
    <>
      <button type="button" className="btn-metas" aria-label={`Metas · ${ep.cama}`} title="Metas del paciente" onClick={() => setAbierto(true)}><Settings size={17} aria-hidden /></button>
      {abierto && <MetasEditor ep={ep} actual={metasVigentes(ep, eventos)} onCerrar={() => setAbierto(false)} />}
    </>
  );
}

function MetasEditor({ ep, actual, onCerrar }: { ep: Episodio; actual: MetasPaciente | null; onCerrar: () => void }) {
  const { repo } = useServicios();
  const sesion = useApp((s) => s.sesion)!;
  const avisar = useApp((s) => s.avisar);
  const t = (x: number | null | undefined): string => (x == null ? "" : String(x));
  const [f, setF] = useState({ pamMin: t(actual?.pamMin), spo2Min: t(actual?.spo2Min), spo2Max: t(actual?.spo2Max), sasMin: t(actual?.sasMin), sasMax: t(actual?.sasMax), picMax: t(actual?.picMax), otra: actual?.otra ?? "", fase: actual?.fase || ep.faseClinica || "", plan: actual?.plan ?? "" });
  const [prot, setProt] = useState(!!actual?.protPulm);
  const [ocupado, setOcupado] = useState(false);
  const num = (s: string): number | null => (s.trim() === "" || Number.isNaN(Number(s.replace(",", "."))) ? null : Number(s.replace(",", ".")));
  // 1-dic-2026 (Diego: «casilleros»): cuadritos con el número adentro, como las casillas del control.
  const caja = (k: "pamMin" | "spo2Min" | "spo2Max" | "sasMin" | "sasMax" | "picMax", et: string): JSX.Element => (
    <label className="meta-caja"><span>{et}</span><input inputMode="decimal" aria-label={et} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>
  );
  const fases = [...new Set([...FASES_UNIDAD, f.fase].filter(Boolean))];
  const guardar = async (): Promise<void> => {
    if (ocupado) return;
    setOcupado(true);
    try {
      const ahora = new Date();
      const metas: MetasPaciente = { pamMin: num(f.pamMin), spo2Min: num(f.spo2Min), spo2Max: num(f.spo2Max), sasMin: num(f.sasMin), sasMax: num(f.sasMax), picMax: num(f.picMax), protPulm: prot, otra: f.otra.trim().slice(0, 80), fase: f.fase.trim(), plan: f.plan.trim().slice(0, 300), en: ahora.toISOString() };
      await repo.registrarEvento({ ...baseEvento(ep, sesion.rut, ahora), tipo: "METAS", metas } as EventoClinico);
      avisar("Metas guardadas.");
      onCerrar();
    } finally { setOcupado(false); }
  };
  return (
    // 1-dic-2026 (Diego: «excede todos los límites»): hoja que sube desde abajo, sobre la pantalla y del tamaño de
    // ésta (con scroll si no cabe), en vez de crecer dentro de la tarjeta.
    createPortal(
    <div className="velo-inicio" onClick={onCerrar}>
    <div className="hoja-mas metas-editor" role="dialog" aria-label="Metas del paciente" onClick={(e) => e.stopPropagation()}>
      <span className="asa" aria-hidden />
      <h2>Metas · {nombreCama(ep.cama)}</h2>
      <div className="meta-grilla">
        {caja("pamMin", "PAM ≥")}{caja("spo2Min", "SpO₂ desde")}{caja("spo2Max", "SpO₂ hasta")}
        {caja("sasMin", "SAS desde")}{caja("sasMax", "SAS hasta")}{ep.monitoreo.pic && caja("picMax", "PIC ≤")}
      </div>
      <label className="small" style={{ display: "flex", gap: 6, alignItems: "center" }}>
        <input type="checkbox" checked={prot} onChange={(e) => setProt(e.target.checked)} /> Protección pulmonar (Vt ≤ 6 ml/kg · Pplat ≤ 30 · ΔP ≤ 15)
      </label>
      <label className="meta-campo ancho"><span>Otra</span><input aria-label="Otra meta" maxLength={80} value={f.otra} placeholder="Ej.: no sentar hasta TAC" onChange={(e) => setF({ ...f, otra: e.target.value })} /></label>
      {/* Fase y plan: van y vuelven con el RCE (manda el último cambio). */}
      <label className="meta-campo ancho"><span>Fase</span>
        <select aria-label="Fase clínica" value={f.fase} onChange={(e) => setF({ ...f, fase: e.target.value })}>
          <option value="">—</option>
          {fases.map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
      </label>
      <label className="meta-campo ancho"><span>Plan</span><textarea aria-label="Plan" rows={2} maxLength={300} value={f.plan} placeholder="Plan para el próximo turno" onChange={(e) => setF({ ...f, plan: e.target.value })} /></label>
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="btn primary" disabled={ocupado} onClick={() => void guardar()}>Guardar</button>
        <button type="button" className="btn" onClick={onCerrar}>Cancelar</button>
      </div>
    </div>
    </div>,
    document.querySelector(".app-cel") ?? document.body)
  );
}
