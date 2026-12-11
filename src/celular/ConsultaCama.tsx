import { X } from "lucide-react";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { FILAS_EXAMEN, LARGO_MAX_HISTORIA_MEDICA, PARECE_RUT_HISTORIA, flechaExamen, nombreCama, puedeRegistrar, tomasDelCelular, unirTomas } from "@core/index";
import type { Control, Episodio, EventoClinico, TomaExamen } from "@core/index";
import { SabanaVista } from "../estacion/SabanaVista";
import { nombreProfesional } from "../estacion/util";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { baseEvento } from "./eventos-ui";
import { BotonHorizontal } from "./Horizontal";
import { usePellizco } from "./pellizco";

export interface PacienteConsulta {
  readonly ep: Episodio;
  readonly controles: readonly Control[];
  readonly eventos: readonly EventoClinico[];
}

export type PestanaConsulta = "hoja" | "examenes" | "evaluaciones" | "historia";
const PESTANAS: readonly (readonly [PestanaConsulta, string])[] = [["hoja", "Hoja de registro"], ["examenes", "Exámenes"], ["evaluaciones", "Evaluaciones"], ["historia", "Historia clínica"]];

/**
 * Consulta por cama (6-dic-2026): la misma para el médico y la kinesiología. «Hoja de registro» (los controles de toda
 * la estadía; antes «sábana»), «Exámenes» (gases y laboratorio con su tendencia), «Evaluaciones» y «Historia clínica».
 * Todo cuelga del EPISODIO, nunca del número de cama: una cama reutilizada no muestra registros de otro paciente.
 * Solo se escribe en la historia clínica, y solo el médico. Se abre aunque la cama no tenga controles.
 */
export function ConsultaCama({ pacientes, inicial, pestanaInicial = "hoja", ahora, medico, onCerrar, extra }: {
  pacientes: readonly PacienteConsulta[]; inicial: string; pestanaInicial?: PestanaConsulta; ahora: Date; medico: boolean; onCerrar: () => void; extra?: (ep: Episodio) => ReactNode;
}) {
  const [idx, setIdx] = useState(() => Math.max(0, pacientes.findIndex((p) => p.ep.id === inicial)));
  const [pestana, setPestana] = useState<PestanaConsulta>(pestanaInicial);
  // Para el médico los exámenes se llaman «Laboratorio», como el botón de su tarjeta (Diego, 7-dic-2026).
  const etiquetaPestana = (k: PestanaConsulta, t: string): string => (medico && k === "examenes" ? "Laboratorio" : t);
  const pellizco = usePellizco<HTMLDivElement>(pestana !== "historia");
  // 11-dic-2026 (Diego): «lo que necesito que me aparezca primero es la hoja». Al pasar a otra cama se parte siempre
  // en la Hoja de registro, aunque en la anterior se estuviera mirando la Historia o el Laboratorio.
  const irACama = (i: number): void => { setIdx(i); setPestana("hoja"); };
  const pac = pacientes[idx];
  if (!pac) return null;
  const { ep, controles, eventos } = pac;
  const anterior = pacientes[idx - 1];
  const siguiente = pacientes[idx + 1];
  const capa = (nodo: JSX.Element): JSX.Element => createPortal(nodo, document.querySelector(".app-cel") ?? document.body);
  return capa(
    <div className="sabana-cel fa-capa consulta-cama" role="dialog" aria-label={`Consulta · ${nombreCama(ep.cama)}`}>
      <div className="sabana-cel-cab">
        <button type="button" className="fa-flecha fa-cerrar" aria-label="Volver" onClick={onCerrar}><X size={18} aria-hidden /></button>
        <h2>{etiquetaPestana(pestana, PESTANAS.find(([k]) => k === pestana)?.[1] ?? "")} · {nombreCama(ep.cama)}</h2>
        <BotonHorizontal />
      </div>
      {extra && <div className="sabana-cel-extra">{extra(ep)}</div>}
      <div className="fa-pestanas" role="tablist" aria-label="Qué ver">
        {PESTANAS.map(([k, t]) => <button key={k} type="button" role="tab" aria-selected={pestana === k} onClick={() => setPestana(k)}>{etiquetaPestana(k, t)}</button>)}
      </div>
      <div className="sabana-cel-cuerpo" ref={pellizco.ref}>
        <div className="sabana-zoom" style={{ zoom: pestana === "historia" ? 1 : pellizco.zoom }}>
          {pestana === "hoja" && (controles.length
            ? <SabanaVista ep={ep} controles={controles} eventos={eventos} ahora={ahora} fija="sabana" />
            : <p className="consulta-vacia" role="status">Esta estadía todavía no tiene controles. El primero que se registre aparecerá aquí.</p>)}
          {pestana === "examenes" && <ExamenesCama ep={ep} eventos={eventos} />}
          {pestana === "evaluaciones" && <SabanaVista ep={ep} controles={controles} eventos={eventos} ahora={ahora} fija="evaluaciones" />}
          {pestana === "historia" && <HistoriaMedica ep={ep} eventos={eventos} medico={medico} />}
        </div>
        {pestana !== "historia" && (
          <div className="zoom-ctrl" role="group" aria-label="Tamaño">
            <button type="button" aria-label="Alejar" onClick={() => pellizco.setZoom(pellizco.zoom - 0.25)}>−</button>
            <button type="button" aria-label="Tamaño normal" onClick={() => pellizco.setZoom(1)}>{Math.round(pellizco.zoom * 100)} %</button>
            <button type="button" aria-label="Acercar" onClick={() => pellizco.setZoom(pellizco.zoom + 0.25)}>+</button>
          </div>
        )}
      </div>
      {pacientes.length > 1 && (
        <div className="fa-pie">
          <button type="button" className="btn sm" aria-label={anterior ? `Cama anterior · ${nombreCama(anterior.ep.cama)}` : "Cama anterior"} disabled={!anterior} onClick={() => irACama(idx - 1)}>{anterior ? `‹ ${nombreCama(anterior.ep.cama)}` : "‹"}</button>
          <button type="button" className="btn sm primary" aria-label={siguiente ? `Cama siguiente · ${nombreCama(siguiente.ep.cama)}` : "Cama siguiente"} disabled={!siguiente} onClick={() => irACama(idx + 1)}>{siguiente ? `Siguiente: ${nombreCama(siguiente.ep.cama)} ›` : "›"}</button>
        </div>
      )}
    </div>
  );
}

const fmt = (x: number, d: number): string => x.toFixed(d).replace(".", ",");
const ETIQUETA_ORIGEN: Record<TomaExamen["origen"], string> = { lab: "Laboratorio", pegado: "Pegado en el RCE", evolucion: "Evolución del RCE", celular: "Celular" };

/** Curva mínima de una fila (sin ejes): solo la forma de la tendencia. */
function Curva({ vals }: { vals: readonly (number | null)[] }) {
  const v = vals.filter((x): x is number => x !== null);
  if (v.length < 2) return null;
  const mn = Math.min(...v), mx = Math.max(...v), r = mx - mn || 1, W = 64, H = 16;
  const pts = vals.map((x, i) => (x === null ? null : `${((i / Math.max(1, vals.length - 1)) * W).toFixed(1)},${(H - 2 - ((x - mn) / r) * (H - 4)).toFixed(1)}`)).filter(Boolean).join(" ");
  return <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} aria-hidden="true"><polyline fill="none" stroke="currentColor" strokeWidth={1.5} points={pts} /></svg>;
}

/**
 * «Exámenes»: gases y laboratorio de TODA la estadía, una columna por toma, con flecha respecto de la anterior, en
 * negrita lo fuera de rango y una curva al final. Del RCE se piden por el episodio (pid); del celular, los gases
 * anotados como evaluación. Si el episodio no está vinculado al RCE, se dice y se muestran solo los del celular.
 */
export function ExamenesCama({ ep, eventos }: { ep: Episodio; eventos: readonly EventoClinico[] }) {
  const { api } = useServicios();
  const [rce, setRce] = useState<{ estado: "cargando" | "listo" | "sin_vinculo" | "error"; tomas: readonly TomaExamen[] }>({ estado: ep.pidRce ? "cargando" : "sin_vinculo", tomas: [] });
  useEffect(() => {
    let vivo = true;
    if (!ep.pidRce) { setRce({ estado: "sin_vinculo", tomas: [] }); return; }
    setRce({ estado: "cargando", tomas: [] });
    void api.leerExamenes(ep.pidRce).then((r) => { if (vivo) setRce(r.ok ? { estado: "listo", tomas: r.tomas } : { estado: "error", tomas: [] }); })
      .catch(() => { if (vivo) setRce({ estado: "error", tomas: [] }); });
    return () => { vivo = false; };
  }, [api, ep.pidRce]);
  const tomas = unirTomas(rce.tomas, tomasDelCelular(eventos));
  const aviso = rce.estado === "cargando" ? "Buscando los exámenes del RCE…"
    : rce.estado === "sin_vinculo" ? "Este paciente aún no está vinculado al RCE: se muestran solo los gases anotados en el celular."
    : rce.estado === "error" ? "No se pudieron traer los exámenes del RCE (sin señal o sin enlace): se muestran los del celular." : null;
  const filas = FILAS_EXAMEN.map(([k, et, u, d, fuera]) => ({ k, et, u, d, fuera, vals: tomas.map((t) => (t.v[k] ?? null)) })).filter((f) => f.vals.some((x) => x !== null));
  return (
    <section className="sv-otros examenes-cama" aria-label="Exámenes">
      {aviso && <p className="small muted" role="status" style={{ margin: "0 0 6px" }}>{aviso}</p>}
      {tomas.length === 0 ? (
        rce.estado !== "cargando" && <p className="consulta-vacia" role="status">Sin exámenes registrados en esta estadía.</p>
      ) : (
        <div className="scroll-x">
          <table className="sab sab-plana">
            <thead>
              <tr><th>Examen</th>{tomas.map((t, i) => <th key={i} title={ETIQUETA_ORIGEN[t.origen]}>{t.fecha.slice(8, 10)}-{t.fecha.slice(5, 7)}{t.hora ? ` ${t.hora}` : ""}<div className="small muted">{ETIQUETA_ORIGEN[t.origen]}</div></th>)}<th>Tendencia</th></tr>
            </thead>
            <tbody>
              {filas.map((f) => (
                <tr key={f.k}>
                  <td>{f.et}{f.u ? <span className="small muted"> {f.u}</span> : null}</td>
                  {f.vals.map((x, i) => {
                    if (x === null) return <td key={i} className="v">--</td>;
                    const fl = flechaExamen(f.vals, i);
                    const txt = `${fmt(x, f.d)}${fl ? ` ${fl}` : ""}`;
                    return <td key={i} className="v">{f.fuera(x) ? <b title="Fuera de rango">{txt}</b> : txt}</td>;
                  })}
                  <td className="v"><Curva vals={f.vals} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="small muted" style={{ margin: "6px 0 0" }}>Una columna por toma, desde el ingreso · ↑↓ respecto de la toma anterior · en negrita lo fuera de rango.</p>
    </section>
  );
}

/**
 * Historia clínica del médico (6-dic-2026): ligada al episodio, con autor y fecha. Se guarda como un evento más
 * (se anota en el teléfono, sube al servidor y queda con su firma); nunca se borra ni se reescribe: una corrección es
 * una entrada nueva. La leen todos los perfiles clínicos; la escribe solo el médico (el servidor lo exige también).
 */
export function HistoriaMedica({ ep, eventos, medico }: { ep: Episodio; eventos: readonly EventoClinico[]; medico: boolean }) {
  const { repo } = useServicios();
  const sesion = useApp((s) => s.sesion);
  const avisar = useApp((s) => s.avisar);
  const [texto, setTexto] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [nuevas, setNuevas] = useState<readonly Extract<EventoClinico, { tipo: "HISTORIA_MEDICA" }>[]>([]);
  // El candado de perfil manda sobre la bandera de la vista: Supervisión entra por la vista del médico y solo lee.
  const escribe = medico && puedeRegistrar(sesion?.rol, { tipo: "HISTORIA_MEDICA" });
  const previas = eventos.filter((e): e is Extract<EventoClinico, { tipo: "HISTORIA_MEDICA" }> => e.tipo === "HISTORIA_MEDICA");
  const lista = [...previas, ...nuevas.filter((n) => !previas.some((p) => p.id === n.id))].sort((a, b) => b.registradoEn.localeCompare(a.registradoEn));
  const guardar = async (): Promise<void> => {
    const t = texto.trim();
    if (t.length < 3) return setError("Escribe la historia antes de guardar.");
    if (t.length > LARGO_MAX_HISTORIA_MEDICA) return setError(`Hasta ${LARGO_MAX_HISTORIA_MEDICA} caracteres.`);
    if (PARECE_RUT_HISTORIA.test(t)) return setError("Sin RUT en la historia: el RUT vive solo en el RCE.");
    if (!sesion || !escribe) return;
    setGuardando(true); setError(null);
    try {
      const ev = { ...baseEvento(ep, sesion.rut, new Date()), tipo: "HISTORIA_MEDICA" as const, texto: t };
      await repo.registrarEvento(ev);
      setNuevas((x) => [...x, ev]);
      setTexto("");
      avisar("Historia clínica guardada.");
    } finally { setGuardando(false); }
  };
  const fecha = (iso: string): string => { const d = new Date(iso); const p = (n: number): string => String(n).padStart(2, "0"); return `${p(d.getDate())}-${p(d.getMonth() + 1)}-${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`; };
  return (
    <section className="historia-medica" aria-label="Historia clínica">
      {escribe && (
        <div className="card stack" style={{ gap: 8 }}>
          <label htmlFor={`hm-${ep.id}`}><b>Nueva entrada de historia clínica</b></label>
          <textarea id={`hm-${ep.id}`} rows={6} maxLength={LARGO_MAX_HISTORIA_MEDICA} value={texto} onChange={(e) => { setTexto(e.target.value); setError(null); }} placeholder="Motivo de ingreso, antecedentes, evolución, plan…" />
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <span className="small muted">{texto.length}/{LARGO_MAX_HISTORIA_MEDICA} · queda con tu nombre y la hora</span>
            <button type="button" className="btn primary" disabled={guardando} onClick={() => void guardar()}>{guardando ? "Guardando…" : "Guardar"}</button>
          </div>
          {error && <p className="small" role="alert" style={{ color: "var(--crit, #b42318)", margin: 0 }}>{error}</p>}
        </div>
      )}
      {lista.length === 0
        ? <p className="consulta-vacia" role="status">Sin historia clínica registrada en esta estadía.</p>
        : lista.map((h) => (
          <article key={h.id} className="card historia-entrada">
            <div className="small muted">{nombreProfesional(h.rutAutor)} · {fecha(h.registradoEn)}</div>
            <p style={{ whiteSpace: "pre-wrap", margin: "4px 0 0" }}>{h.texto}</p>
          </article>
        ))}
    </section>
  );
}
