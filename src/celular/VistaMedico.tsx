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

  return (
    <div className="cel-cuerpo vista-medico">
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
