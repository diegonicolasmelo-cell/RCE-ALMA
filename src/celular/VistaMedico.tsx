import { Calculator, FileText, FlaskConical, Sheet } from "lucide-react";
import { Fragment, useState } from "react";
import {
  CAMAS_UNIDAD, ordenPorResidente, apkVigente, columnasApk, documentoApkHtml, bnmEnCurso, bnmVigente, calcularPbw, camaRce, diaDeEstadia, estadoProno, horasDeVm, nombreCama
} from "@core/index";
import { unEpisodioPorCama } from "@core/index";
import type { Control, Episodio, EventoClinico, ValidacionApk } from "@core/index";
import { AbrirConRut } from "./AbrirConRut";
import { VisorHoja } from "./VisorHoja";
import { useServicios } from "../app/contexto";
import { useAhora, useConsulta } from "../app/hooks";
import { X } from "lucide-react";
import { createPortal } from "react-dom";
import { ConsultaCama } from "./ConsultaCama";
import type { PacienteConsulta, PestanaConsulta } from "./ConsultaCama";
import { Evaluaciones } from "./Evaluaciones";
import { useAtras } from "./Inicio";
import { fechaIngreso, textoViaCama } from "./listaDia";
import { MetasChips } from "./MetasCama";
import { Pildora } from "./componentes";
import { usePacientesRce } from "./pacientesRce";
import { useApp } from "../app/store";

/** Asignación del médico (R1, R2, R3): se elige al entrar y se puede cambiar; vive solo en este equipo. */
const RS = ["R1", "R2", "R3"];
const CLAVE_R = "kaptus:medico:r";
const haceTexto = (min: number): string => (min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`);

interface FilaMed { readonly ep: Episodio; readonly controles: readonly Control[]; readonly eventos: readonly EventoClinico[]; readonly apks: readonly ValidacionApk[] }

/**
 * 🩺 Vista médica (30-nov-2026; tarjetas por cama el 6-dic-2026). Todas las camas, con las del R elegido arriba. Cada
 * tarjeta abre la Hoja de registro, los Exámenes y la Historia clínica, y deja registrar APACHE II, SOFA y Charlson.
 * Sin control, sin eventos, sin entrega ni ronda: el médico no toca nada del registro de kinesiología ni de ALMA.
 */
export function VistaMedico() {
  const { repo } = useServicios();
  const ahora = useAhora(30_000);
  const pacientesRce = usePacientesRce((s) => s.porCama);
  const enlaces = usePacientesRce((s) => s.enlaces);
  const [hoja, setHoja] = useState<{ titulo: string; html: string } | null>(null);
  const residentePorPid = usePacientesRce((s) => s.residentePorPid);
  const sesion = useApp((s) => s.sesion);
  const [consultaAbierta, setConsulta] = useState<{ episodioId: string; pestana: PestanaConsulta } | null>(null);
  const [evaluando, setEvaluando] = useState<string | null>(null);
  const [miR, setMiR] = useState<string | null>(() => { try { const r = localStorage.getItem(CLAVE_R); return r && RS.includes(r) ? r : null; } catch { return null; } });
  useAtras(consultaAbierta !== null || hoja !== null || evaluando !== null, () => { setConsulta(null); setHoja(null); setEvaluando(null); });
  const filas = useConsulta<readonly FilaMed[] | null>(
    async () => {
      const eps = unEpisodioPorCama(await repo.episodiosActivos());
      return Promise.all(eps.map(async (ep) => ({ ep, controles: await repo.controlesDe(ep.id), eventos: await repo.eventosDe(ep.id), apks: await repo.apkDe(ep.id) })));
    },
    [repo],
    null
  );
  if (!filas) return <div className="cel-cuerpo"><p className="muted">Cargando camas…</p></div>;
  const porCama = new Map(filas.map((f) => [f.ep.cama, f] as const));
  const ocupadas = CAMAS_UNIDAD.filter((c) => porCama.has(c));

  // --- Tarjetas por cama (6-dic-2026) ---
  // Prioridad visual por el R elegido; se ven TODAS las camas. El R de cada cama es la asignación vigente del RCE
  // para ESE episodio (por pid): sin asignación no se inventa nada.
  const rDe = (f: FilaMed): string | undefined => (f.ep.pidRce ? residentePorPid.get(f.ep.pidRce) : undefined);
  const ordenadas = ordenPorResidente(ocupadas.map((c) => porCama.get(c)!), rDe, miR);
  const deMiR = miR ? ordenadas.filter((f) => rDe(f) === miR).length : 0;
  const consulta: PacienteConsulta[] = ordenadas.map((f) => ({ ep: f.ep, controles: f.controles, eventos: f.eventos }));
  const elegirR = (r: string | null): void => { setMiR(r); try { if (r) localStorage.setItem(CLAVE_R, r); else localStorage.removeItem(CLAVE_R); } catch { /* sin almacenamiento */ } };
  const fEval = evaluando ? porCama.get(evaluando) : undefined;
  return (
    <div className="cel-cuerpo vista-medico">
      {/* 6-dic-2026 (Diego): «muy similar a la de Kine pero adaptada». En vez de «Mis camas», el R del día. La lista
          de pacientes no va en el celular (queda en el RCE). */}
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>{miR ? `Mis camas · ${miR} (${deMiR})` : "Camas de la unidad"}</h3>
      </div>
      <div className="mi-r" role="group" aria-label="Mi asignación de hoy">
        <span className="small"><b>Hoy soy</b></span>
        {RS.map((r) => <button key={r} type="button" className={`btn sm${miR === r ? " primary" : ""}`} aria-pressed={miR === r} onClick={() => elegirR(miR === r ? null : r)}>{r}</button>)}
      </div>
      {!miR && <p className="small muted" style={{ margin: 0 }}>Elige tu R para ver primero tus camas. Las demás siguen abiertas.</p>}
      {miR && deMiR === 0 && <p className="small muted" style={{ margin: 0 }}>El RCE no tiene camas asignadas a {miR}. Se ven todas.</p>}
      {ordenadas.map((f, i) => {
        const { ep, controles, eventos, apks } = f;
        const cama = ep.cama;
        const r = rDe(f);
        const apk = apkVigente(apks, ep.id, ahora);
        const ultimo = controles.at(-1) ?? null;
        const minutos = ultimo ? Math.max(0, Math.round((ahora.getTime() - Date.parse(ultimo.registradoEn)) / 60000)) : null;
        const pac = pacientesRce.get(Number(camaRce(cama)));
        const dia = diaDeEstadia(ep.ingresadoEn, ahora);
        const prono = estadoProno(eventos, ahora);
        const bnm = bnmVigente(eventos) || bnmEnCurso(ultimo?.infusiones);
        return (
          <Fragment key={ep.id}>
          {miR && deMiR > 0 && i === deMiR && <h3 style={{ margin: "8px 0 0" }}>Otras camas</h3>}
          <article className={`card stack tarjeta-cama tarjeta-medico${miR && r === miR ? " mia" : ""}`} style={{ padding: 14, gap: 8 }} aria-label={`Cama ${camaRce(cama)}`}>
            <header className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
              <span className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                <b className="cama-num">{nombreCama(cama)}</b>
                {r ? <span className="chip-r" title="Residente a cargo (asignación del RCE)">{r}</span> : null}
              </span>
            </header>
            {pac?.nombre && <div className="paciente-rce"><b>{pac.nombre}</b>{pac.edad ? <span className="small muted"> · {pac.edad} años</span> : null}</div>}
            <div className="small ink2 ficha-medico">{[pac?.rut ? `RUT ${pac.rut}` : null, `Ingreso ${fechaIngreso(ep.ingresadoEn)}`].filter(Boolean).join(" · ")}</div>
            <AbrirConRut rut={pac?.rut ?? ""} enlaces={enlaces} cama={nombreCama(cama)} />
            <div className="small ink2">
              {dia !== null && <b className="dia-estadia">Día {dia} · </b>}
              {textoViaCama(ep, horasDeVm(ep, eventos, null, ahora))}
            </div>
            <MetasChips ep={ep} eventos={eventos} ultimo={ultimo} pbw={calcularPbw(ep.tallaCm, ep.sexo)} />
            <div className="row" style={{ gap: 6 }}>
              {apks.length > 0 ? (
                <button type="button" className="pildora-btn" aria-label={`Ver APK · ${nombreCama(cama)}`} onClick={() => setHoja({ titulo: `APK · ${nombreCama(cama)}`, html: documentoApkHtml({ apks: columnasApk(apks, ep.id), runPaciente: "", servicio: "UCI Adulto" }) })}>
                  <Pildora tipo={apk ? (apk.resultado === "CUMPLE" ? "good" : "crit") : ""}>{apk ? (apk.resultado === "CUMPLE" ? "APK firmada" : "APK no cumple") : "APK pendiente"} ›</Pildora>
                </button>
              ) : <Pildora tipo="">APK pendiente</Pildora>}
              {prono.enProno && <Pildora tipo="warn">Prono {prono.horasAcumuladas} h</Pildora>}
              {bnm && <Pildora tipo="crit">BNM</Pildora>}
            </div>
            <div className="ultimo-control">
              <span className="small muted">Último control</span>
              {ultimo ? (
                <b>{ultimo.hora}{minutos !== null && minutos >= 60 && <span className="hace"> · hace {haceTexto(minutos)}</span>}</b>
              ) : <b className="muted">sin controles</b>}
              <button type="button" className="linkbtn ver-sabana-cama" aria-label={`Hoja de registro · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "hoja" })}>
                <Sheet size={14} aria-hidden /> Hoja de registro
              </button>
            </div>
            <div className="botones-cama">
              <button type="button" className="btn primary" aria-label={`Exámenes · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "examenes" })}>
                <FlaskConical size={15} aria-hidden /> Exámenes
              </button>
              <button type="button" className="btn" aria-label={`Escalas · ${nombreCama(cama)}`} onClick={() => setEvaluando(cama)}>
                <Calculator size={15} aria-hidden /> Escalas
              </button>
              <button type="button" className="btn" aria-label={`Historia clínica · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "historia" })}>
                <FileText size={15} aria-hidden /> Historia
              </button>
            </div>
          </article>
          </Fragment>
        );
      })}
      {hoja && <VisorHoja titulo={hoja.titulo} html={hoja.html} onCerrar={() => setHoja(null)} />}
      {consultaAbierta && (
        <ConsultaCama pacientes={consulta} inicial={consultaAbierta.episodioId} pestanaInicial={consultaAbierta.pestana} ahora={ahora} medico onCerrar={() => setConsulta(null)} />
      )}
      {fEval && sesion && createPortal(
        <div className="sabana-cel fa-capa" role="dialog" aria-label={`Evaluaciones del médico · ${nombreCama(fEval.ep.cama)}`}>
          <div className="sabana-cel-cab">
            <button type="button" className="fa-flecha fa-cerrar" aria-label="Volver" onClick={() => setEvaluando(null)}><X size={18} aria-hidden /></button>
            <h2>{nombreCama(fEval.ep.cama)} · APACHE II, SOFA y Charlson</h2>
          </div>
          <Evaluaciones medico ctx={{ ep: fEval.ep, eventos: fEval.eventos, rutAutor: sesion.rut, ultimo: fEval.controles.at(-1) ?? null, ahora }} />
        </div>,
        document.querySelector(".app-cel") ?? document.body
      )}
    </div>
  );
}
