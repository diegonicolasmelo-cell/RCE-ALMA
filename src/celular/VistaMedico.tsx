import { Printer } from "lucide-react";
import { useState } from "react";
import {
  CAMAS_UNIDAD, ordenPorResidente, apkVigente, columnasApk, documentoApkHtml, bnmEnCurso, bnmVigente, calcularDerivados, calcularPbw, camaRce, chipsMetas, diaDeEstadia, estadoProno, horasDeVm, metasVigentes, nombreCama
} from "@core/index";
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
import { fechaIngreso, htmlListaDelDia, textoViaCama } from "./listaDia";
import { resumenControl } from "./listaDia";
import { usePacientesRce } from "./pacientesRce";
import { useApp } from "../app/store";

/** Asignación del médico (R1, R2, R3): se elige al entrar y se puede cambiar; vive solo en este equipo. */
const RS = ["R1", "R2", "R3"];
const CLAVE_R = "kaptus:medico:r";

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
  const vistaMed = useApp((s) => s.medicoVista);
  const setVistaMed = useApp((s) => s.setMedicoVista);
  const residentePorPid = usePacientesRce((s) => s.residentePorPid);
  const sesion = useApp((s) => s.sesion);
  const [consultaAbierta, setConsulta] = useState<{ episodioId: string; pestana: PestanaConsulta } | null>(null);
  const [evaluando, setEvaluando] = useState<string | null>(null);
  const [miR, setMiR] = useState<string | null>(() => { try { const r = localStorage.getItem(CLAVE_R); return r && RS.includes(r) ? r : null; } catch { return null; } });
  useAtras(consultaAbierta !== null || hoja !== null || evaluando !== null, () => { setConsulta(null); setHoja(null); setEvaluando(null); });
  const filas = useConsulta<readonly FilaMed[] | null>(
    async () => {
      const eps = await repo.episodiosActivos();
      return Promise.all(eps.map(async (ep) => ({ ep, controles: await repo.controlesDe(ep.id), eventos: await repo.eventosDe(ep.id), apks: await repo.apkDe(ep.id) })));
    },
    [repo],
    null
  );
  if (!filas) return <div className="cel-cuerpo"><p className="muted">Cargando camas…</p></div>;
  const porCama = new Map(filas.map((f) => [f.ep.cama, f] as const));
  const ocupadas = CAMAS_UNIDAD.filter((c) => porCama.has(c));
  const fmt = (x: number): string => String(Math.round(x * 10) / 10).replace(".", ",");

  if (vistaMed === "listado") {
    // 30-nov-2026 (Diego): la misma lista del «Listado de pacientes» del Registro del RCE: los pacientes ACTUALES,
    // con la fecha arriba y los días de estadía. El «Monitoreo» (tarjetas → sábana) está en el menú lateral.
    const dd = (n: number): string => String(n).padStart(2, "0");
    const fecha = `${dd(ahora.getDate())}/${dd(ahora.getMonth() + 1)}/${ahora.getFullYear()}`;
    const hora = `${dd(ahora.getHours())}:${dd(ahora.getMinutes())}`;
    const ingresoTxt = (t?: string): string => (t ? t.slice(0, 10).split("-").reverse().join("-") + (t.length > 10 ? ` ${t.slice(11, 16)}` : "") : "");
    return (
      <div className="cel-cuerpo vista-medico">
        <div className="ld-med">
          <div className="ld-med-h1">CUIDADOS RESPIRATORIOS — PACIENTES DEL DÍA</div>
          <div className="ld-med-h2"><span>Unidad de Paciente Crítico Adulto</span><b>FECHA {fecha} · {hora} h</b><span>{ocupadas.length} pacientes</span></div>
          {ocupadas.map((cama) => {
            const { ep } = porCama.get(cama)!;
            const pac = pacientesRce.get(Number(camaRce(cama)));
            const dias = pac?.dias ?? (diaDeEstadia(ep.ingresadoEn, ahora) !== null ? (diaDeEstadia(ep.ingresadoEn, ahora) ?? 1) - 1 : null);
            return (
              <div key={cama} className="ld-med-pac">
                <div className="ld-med-fila">
                  <span className="c"><small>CAMA</small><b>{camaRce(cama)}</b></span>
                  <span className="c"><small>EDAD</small><b>{pac?.edad ?? ""}</b></span>
                  <span className="n"><small>NOMBRE DE PACIENTE</small><b>{(pac?.nombre ?? "").toUpperCase()}</b></span>
                  <span className="r"><small>RUT</small><b>{pac?.rut ?? ""}</b></span>
                  <span className="i"><small>INGRESO</small><b>{ingresoTxt(pac?.ingreso) || fechaIngreso(ep.ingresadoEn)}</b></span>
                  <span className="c"><small>DÍAS</small><b>{dias ?? ""}</b></span>
                </div>
                <div className="ld-med-dx"><b>DIAGNÓSTICO:</b> {pac?.diagnostico || "—"}</div>
              </div>
            );
          })}
        </div>
      </div>
    );
  }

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
      <button type="button" className="linkbtn" style={{ justifySelf: "start" }} onClick={() => setVistaMed("listado")}>‹ Listado de pacientes</button>
      <div className="mi-r" role="group" aria-label="Mi asignación de hoy">
        <span className="small"><b>Hoy soy</b></span>
        {RS.map((r) => <button key={r} type="button" className={`btn sm${miR === r ? " primary" : ""}`} aria-pressed={miR === r} onClick={() => elegirR(miR === r ? null : r)}>{r}</button>)}
        {miR && <span className="small muted">{deMiR ? `${deMiR} cama${deMiR === 1 ? "" : "s"} tuya${deMiR === 1 ? "" : "s"} arriba` : "Sin camas asignadas a " + miR + " en el RCE"} · ves todas</span>}
      </div>
      <button type="button" className="btn imprimir-lista" onClick={() => setHoja({ titulo: "Lista de pacientes del día", html: htmlListaDelDia(filas.map((f) => ({ ep: f.ep, ultimo: f.controles.at(-1) ?? null, eventos: f.eventos, apks: f.apks })), pacientesRce, ahora) })}>
        <Printer size={15} aria-hidden /> Lista del día para imprimir
      </button>
      <div className="vm-lista">
        {ordenadas.map((f) => {
          const { ep, controles, eventos, apks } = f;
          const cama = ep.cama;
          const r = rDe(f);
          const apk = apkVigente(apks, ep.id, ahora);
          const ultimo = controles.at(-1) ?? null;
          const pac = pacientesRce.get(Number(camaRce(cama)));
          const dia = diaDeEstadia(ep.ingresadoEn, ahora);
          const d = ultimo ? calcularDerivados(ultimo, calcularPbw(ep.tallaCm, ep.sexo)) : null;
          const fuera = chipsMetas(metasVigentes(ep, eventos), ultimo, d).filter((c) => c.cumple === false);
          const prono = estadoProno(eventos, ahora);
          const bnm = bnmVigente(eventos) || bnmEnCurso(ultimo?.infusiones);
          return (
            <article key={ep.id} className={`vm-cama tarjeta-medico${fuera.length ? " fuera" : ""}${miR && r === miR ? " mia" : ""}`} aria-label={`Cama ${camaRce(cama)}`}>
              <div className="vm-l1"><b>{nombreCama(cama)}</b>{r ? <span className="chip-r" title="Residente a cargo (asignación del RCE)">{r}</span> : null}{pac?.nombre ? <span> · {pac.nombre}{pac.edad ? `, ${pac.edad} a` : ""}</span> : null}{dia !== null ? <span className="muted"> · día {dia}</span> : null}</div>
              <div className="vm-l2">{textoViaCama(ep, horasDeVm(ep, eventos, null, ahora))}{bnm ? " · BNM" : ""}{prono.enProno ? ` · prono ${prono.horasAcumuladas} h` : ""}</div>
              <div className="vm-l3 muted">{ultimo ? resumenControl(ultimo) : "Sin controles todavía"}</div>
              {fuera.length > 0 && <div className="vm-l4">{fuera.map((c) => `${c.etiqueta}: ${c.valor !== null ? fmt(c.valor) : "—"}`).join(" · ")}</div>}
              <div className="vm-botones">
                <button type="button" className="btn sm primary" aria-label={`Hoja de registro · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "hoja" })}>Hoja de registro</button>
                <button type="button" className="btn sm" aria-label={`Exámenes · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "examenes" })}>Exámenes</button>
                <button type="button" className="btn sm" aria-label={`Evaluaciones · ${nombreCama(cama)}`} onClick={() => setEvaluando(cama)}>APACHE II · SOFA · Charlson</button>
                <button type="button" className="btn sm" aria-label={`Historia clínica · ${nombreCama(cama)}`} onClick={() => setConsulta({ episodioId: ep.id, pestana: "historia" })}>Historia clínica</button>
              </div>
              {/* Lo que el médico pidió el 28-nov: RUT, ingreso, la APK, y Synapse/cobas con el RUT copiado. */}
              <div className="vm-extra small">
                <span className="muted">{[pac?.rut ? `RUT ${pac.rut}` : null, `Ingreso ${fechaIngreso(ep.ingresadoEn)}`].filter(Boolean).join(" · ")}</span>
                {apks.length > 0 && <button type="button" className="linkbtn" aria-label={`Ver APK · ${nombreCama(cama)}`} onClick={() => setHoja({ titulo: `APK · ${nombreCama(cama)}`, html: documentoApkHtml({ apks: columnasApk(apks, ep.id), runPaciente: "", servicio: "UCI Adulto" }) })}>{apk ? (apk.resultado === "CUMPLE" ? "APK firmada" : "APK no cumple") : "APK"} ›</button>}
                <AbrirConRut rut={pac?.rut ?? ""} enlaces={enlaces} cama={nombreCama(cama)} />
              </div>
            </article>
          );
        })}
      </div>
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
