import { Printer } from "lucide-react";
import { useState } from "react";
import {
  CAMAS_UNIDAD, apkVigente, columnasApk, documentoApkHtml, bnmEnCurso, bnmVigente, calcularDerivados, calcularPbw, camaRce, chipsMetas, diaDeEstadia, estadoProno, horasDeVm, metasVigentes, nombreCama
} from "@core/index";
import type { Control, Episodio, EventoClinico, ValidacionApk } from "@core/index";
import { AbrirConRut } from "./AbrirConRut";
import { VisorHoja } from "./VisorHoja";
import { useServicios } from "../app/contexto";
import { useAhora, useConsulta } from "../app/hooks";
import { FichaAlma } from "./FichaAlma";
import type { PacienteFicha } from "./FichaAlma";
import { useAtras } from "./Inicio";
import { fechaIngreso, htmlListaDelDia, textoViaCama } from "./listaDia";
import { resumenControl } from "./listaDia";
import { usePacientesRce } from "./pacientesRce";
import { useApp } from "../app/store";

interface FilaMed { readonly ep: Episodio; readonly controles: readonly Control[]; readonly eventos: readonly EventoClinico[]; readonly apks: readonly ValidacionApk[] }

/**
 * 🩺 Vista médica (30-nov-2026, Diego: «que no sea el acceso enredado de antes»). Una sola pantalla, en el celular
 * y en el PC: todas las camas, una línea cada una, con lo fuera de meta en rojo. Tocar una cama abre la sábana.
 * Sin menú, sin entrega, sin ronda: el médico no registra nada.
 */
export function VistaMedico() {
  const { repo } = useServicios();
  const ahora = useAhora(30_000);
  const pacientesRce = usePacientesRce((s) => s.porCama);
  const enlaces = usePacientesRce((s) => s.enlaces);
  const [hoja, setHoja] = useState<{ titulo: string; html: string } | null>(null);
  const vistaMed = useApp((s) => s.medicoVista);
  const setVistaMed = useApp((s) => s.setMedicoVista);
  const [sabana, setSabana] = useState<{ episodioId: string; controlId: string } | null>(null);
  useAtras(sabana !== null || hoja !== null, () => { setSabana(null); setHoja(null); });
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
  const pacientes: PacienteFicha[] = ocupadas.map((c) => porCama.get(c)!).map((f) => ({ ep: f.ep, controles: f.controles, eventos: f.eventos }));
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

  return (
    <div className="cel-cuerpo vista-medico">
      <button type="button" className="linkbtn" style={{ justifySelf: "start" }} onClick={() => setVistaMed("listado")}>‹ Listado de pacientes</button>
      <p className="small muted" style={{ margin: 0 }}>{ocupadas.length} pacientes · toca una cama para ver su sábana. En rojo, lo que está fuera de la meta fijada por kinesiología.</p>
      <button type="button" className="btn imprimir-lista" onClick={() => setHoja({ titulo: "Lista de pacientes del día", html: htmlListaDelDia(filas.map((f) => ({ ep: f.ep, ultimo: f.controles.at(-1) ?? null, eventos: f.eventos, apks: f.apks })), pacientesRce, ahora) })}>
        <Printer size={15} aria-hidden /> Lista del día para imprimir
      </button>
      <div className="vm-lista">
        {ocupadas.map((cama) => {
          const { ep, controles, eventos, apks } = porCama.get(cama)!;
          const apk = apkVigente(apks, ep.id, ahora);
          const ultimo = controles.at(-1) ?? null;
          const pac = pacientesRce.get(Number(camaRce(cama)));
          const dia = diaDeEstadia(ep.ingresadoEn, ahora);
          const d = ultimo ? calcularDerivados(ultimo, calcularPbw(ep.tallaCm, ep.sexo)) : null;
          const fuera = chipsMetas(metasVigentes(ep, eventos), ultimo, d).filter((c) => c.cumple === false);
          const prono = estadoProno(eventos, ahora);
          const bnm = bnmVigente(eventos) || bnmEnCurso(ultimo?.infusiones);
          return (
            <div key={cama} className={`vm-cama${fuera.length ? " fuera" : ""}`}>
            <button type="button" className="vm-abrir" disabled={!ultimo} aria-label={`Sábana · ${nombreCama(cama)}`}
              onClick={() => ultimo && setSabana({ episodioId: ep.id, controlId: ultimo.id })}>
              <span className="vm-l1"><b>{nombreCama(cama)}</b>{pac?.nombre ? <span> · {pac.nombre}{pac.edad ? `, ${pac.edad} a` : ""}</span> : null}{dia !== null ? <span className="muted"> · día {dia}</span> : null}</span>
              <span className="vm-l2">{textoViaCama(ep, horasDeVm(ep, eventos, null, ahora))}{bnm ? " · BNM" : ""}{prono.enProno ? ` · prono ${prono.horasAcumuladas} h` : ""}</span>
              <span className="vm-l3 muted">{resumenControl(ultimo)}</span>
              {fuera.length > 0 && <span className="vm-l4">{fuera.map((c) => `${c.etiqueta}: ${c.valor !== null ? fmt(c.valor) : "—"}`).join(" · ")}</span>}
            </button>
            {/* Lo que el médico pidió el 28-nov: RUT, ingreso, la APK, y Synapse/cobas con el RUT copiado. */}
            <div className="vm-extra small">
              <span className="muted">{[pac?.rut ? `RUT ${pac.rut}` : null, `Ingreso ${fechaIngreso(ep.ingresadoEn)}`].filter(Boolean).join(" · ")}</span>
              {apks.length > 0 && <button type="button" className="linkbtn" aria-label={`Ver APK · ${nombreCama(cama)}`} onClick={() => setHoja({ titulo: `APK · ${nombreCama(cama)}`, html: documentoApkHtml({ apks: columnasApk(apks, ep.id), runPaciente: "", servicio: "UCI Adulto" }) })}>{apk ? (apk.resultado === "CUMPLE" ? "APK firmada" : "APK no cumple") : "APK"} ›</button>}
              <AbrirConRut rut={pac?.rut ?? ""} enlaces={enlaces} cama={nombreCama(cama)} />
            </div>
            </div>
          );
        })}
      </div>
      {hoja && <VisorHoja titulo={hoja.titulo} html={hoja.html} onCerrar={() => setHoja(null)} />}
      {sabana && (
        <FichaAlma pacientes={pacientes} inicial={sabana} ahora={ahora} vistaInicial="sabana" onCerrar={() => setSabana(null)} />
      )}
    </div>
  );
}
