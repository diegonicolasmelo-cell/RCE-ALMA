import { Calculator, FileText, FlaskConical, Sheet } from "lucide-react";
import { Fragment, useState } from "react";
import {
  CAMAS_UNIDAD, ordenPorResidente, bnmEnCurso, bnmVigente, calcularPbw, camaRce, diaDeEstadia, estadoProno, horasDeVm, nombreCama, puedeRegistrar
} from "@core/index";
import type { Control, Episodio, EventoClinico, ValidacionApk } from "@core/index";
import { AbrirConRut } from "./AbrirConRut";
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
import { datosDeLaTarjeta, faltaRutEnRce } from "./pacienteALaVista";
import { useApp } from "../app/store";

/** Asignación del médico (R1, R2, R3): se elige al entrar y se puede cambiar; vive solo en este equipo. */
const RS = ["R1", "R2", "R3"];
const CLAVE_R = "kaptus:medico:r";
const haceTexto = (min: number): string => (min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`);

interface FilaMed { readonly ep: Episodio; readonly controles: readonly Control[]; readonly eventos: readonly EventoClinico[]; readonly apks: readonly ValidacionApk[] }

/**
 * 🩺 Vista médica (30-nov-2026; tarjetas por cama el 6-dic-2026). Todas las camas, con las del R elegido arriba. Cada
 * tarjeta abre la Hoja de registro, el Laboratorio y la Historia clínica, y Synapse con su logo (7-dic-2026), y deja registrar APACHE II, SOFA y Charlson.
 * Sin control, sin eventos, sin entrega ni ronda: el médico no toca nada del registro de kinesiología ni de ALMA.
 */
export function VistaMedico() {
  const { repo } = useServicios();
  const ahora = useAhora(30_000);
  const pacientesRce = usePacientesRce((s) => s.porCama);
  const censoRce = usePacientesRce((s) => s.censo);
  const enlaces = usePacientesRce((s) => s.enlaces);
  const residentePorPid = usePacientesRce((s) => s.residentePorPid);
  const sesion = useApp((s) => s.sesion);
  const [consultaAbierta, setConsulta] = useState<{ episodioId: string; pestana: PestanaConsulta } | null>(null);
  const [evaluando, setEvaluando] = useState<string | null>(null);
  const [miRGuardado, setMiR] = useState<string | null>(() => { try { const r = localStorage.getItem(CLAVE_R); return r && RS.includes(r) ? r : null; } catch { return null; } });
  // 9-dic-2026 (Manuel): Supervisión abre esta misma vista para MIRAR el registro. No es residente (sin «Hoy soy R»)
  // y no registra escalas ni historia: esos botones solo existen para quien puede registrarlas.
  const esMedico = sesion?.rol === "MEDICO";
  const conEscalas = puedeRegistrar(sesion?.rol, { tipo: "EVALUACION_PUNTUAL", escala: "APACHE_II" });
  const miR = esMedico ? miRGuardado : null;
  useAtras(consultaAbierta !== null || evaluando !== null, () => { setConsulta(null); setEvaluando(null); });
  const filas = useConsulta<readonly FilaMed[] | null>(
    async () => {
      return (await repo.camasActivas()).map((c) => ({ ep: c.ep, controles: c.controles, eventos: c.eventos, apks: c.apks ?? [] }));
    },
    [repo],
    null
  );
  if (!filas) return <div className="cel-cuerpo"><p className="muted">Cargando camas…</p></div>;
  const porCama = new Map(filas.map((f) => [f.ep.cama, f] as const));
  // Una cama puede traer dos tarjetas mientras no se sepa si son el mismo paciente (juntarPorCama): se ven las dos.
  const ocupadas = CAMAS_UNIDAD.flatMap((c) => filas.filter((f) => f.ep.cama === c));

  // --- Tarjetas por cama (6-dic-2026) ---
  // Prioridad visual por el R elegido; se ven TODAS las camas. El R de cada cama es la asignación vigente del RCE
  // para ESE episodio (por pid): sin asignación no se inventa nada.
  const rDe = (f: FilaMed): string | undefined => (f.ep.pidRce ? residentePorPid.get(f.ep.pidRce) : undefined);
  const ordenadas = ordenPorResidente(ocupadas, rDe, miR);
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
      {esMedico && (
        <div className="mi-r" role="group" aria-label="Mi asignación de hoy">
          <span className="small"><b>Hoy soy</b></span>
          {RS.map((r) => <button key={r} type="button" className={`btn sm${miR === r ? " primary" : ""}`} aria-pressed={miR === r} onClick={() => elegirR(miR === r ? null : r)}>{r}</button>)}
        </div>
      )}
      {esMedico && !miR && <p className="small muted" style={{ margin: 0 }}>Elige tu R para ver primero tus camas. Las demás siguen abiertas.</p>}
      {miR && deMiR === 0 && <p className="small muted" style={{ margin: 0 }}>El RCE no tiene camas asignadas a {miR}. Se ven todas.</p>}
      {ordenadas.map((f, i) => {
        const { ep, controles, eventos } = f;
        const cama = ep.cama;
        const r = rDe(f);
        const ultimo = controles.at(-1) ?? null;
        const minutos = ultimo ? Math.max(0, Math.round((ahora.getTime() - Date.parse(ultimo.registradoEn)) / 60000)) : null;
        const pac = datosDeLaTarjeta(ep, censoRce, pacientesRce);
        const sinRut = faltaRutEnRce(ep, censoRce, pac?.rut, enlaces !== null);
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
              {/* 7-dic-2026 (Diego): Synapse con su logo, en la esquina de la tarjeta. */}
              <AbrirConRut logo rut={pac?.rut ?? ""} enlaces={enlaces} cama={nombreCama(cama)} />
            </header>
            {pac?.nombre && <div className="paciente-rce"><b>{pac.nombre}</b>{pac.edad ? <span className="small muted"> · {pac.edad} años</span> : null}</div>}
            <div className="small ink2 ficha-medico">{[pac?.rut ? `RUT ${pac.rut}` : sinRut ? "Falta RUT" : null, `Ingreso ${fechaIngreso(ep.ingresadoEn)}`].filter(Boolean).join(" · ")}</div>
            <div className="small ink2">
              {dia !== null && <b className="dia-estadia">Día {dia} · </b>}
              {textoViaCama(ep, horasDeVm(ep, eventos, null, ahora))}
            </div>
            <MetasChips ep={ep} eventos={eventos} ultimo={ultimo} pbw={calcularPbw(ep.tallaCm, ep.sexo)} />
            {/* La APK no va para el médico (Diego, 7-dic-2026). */}
            <div className="row" style={{ gap: 6 }}>
              {prono.enProno && <Pildora tipo="warn">Prono {prono.horasAcumuladas} h</Pildora>}
              {bnm && <Pildora tipo="crit">BNM</Pildora>}
            </div>
            <div className="ultimo-control">
              <span className="small muted">Último control</span>
              {ultimo ? (
                <b>{ultimo.hora}{minutos !== null && minutos >= 60 && <span className="hace"> · hace {haceTexto(minutos)}</span>}</b>
              ) : <b className="muted">sin controles</b>}
              {/* 7-dic-2026 (Diego): la Historia va donde estaba la Hoja de registro, que pasa a ser el primer botón. */}
              <button type="button" className="linkbtn ver-sabana-cama" aria-label={`Historia clínica · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "historia" })}>
                <FileText size={14} aria-hidden /> Historia
              </button>
            </div>
            <div className="botones-cama">
              <button type="button" className="btn primary" aria-label={`Hoja de registro · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "hoja" })}>
                <Sheet size={15} aria-hidden /> Hoja de registro
              </button>
              <button type="button" className="btn" aria-label={`Laboratorio · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "examenes" })}>
                <FlaskConical size={15} aria-hidden /> Laboratorio
              </button>
              {conEscalas && (
                <button type="button" className="btn" aria-label={`Escalas · ${nombreCama(cama)}`} onClick={() => setEvaluando(cama)}>
                  <Calculator size={15} aria-hidden /> Escalas
                </button>
              )}
            </div>
          </article>
          </Fragment>
        );
      })}
      {consultaAbierta && (
        <ConsultaCama pacientes={consulta} inicial={consultaAbierta.episodioId} pestanaInicial={consultaAbierta.pestana} ahora={ahora} medico onCerrar={() => setConsulta(null)} />
      )}
      {fEval && sesion && conEscalas && createPortal(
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
