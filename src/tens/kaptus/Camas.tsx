/** Las camas con las tarjetas de Kaptus: «Mis pacientes» primero, después las otras y, al final, los egresados recientes. */

import { BedDouble, ClipboardList, Briefcase, Info, Sheet, Stethoscope } from "lucide-react";
import { diaDeEstadia } from "@core/index";
import { Pildora } from "../../celular/componentes";
import { vigentes } from "../core";
import type { PacienteTens } from "../core";
import type { DatosTens } from "../ui/formato";
import { camasEnOrden, cuando, demografia, ml, nombreDe, temp, totalesMostrados, ultimaTemperatura } from "../ui/formato";

export type Pestana = "hoja" | "resumen" | "pertenencias";

interface Props {
  datos: DatosTens;
  ahora: Date;
  /** Pacientes con un control a medio escribir. */
  sinGuardar: ReadonlySet<string>;
  /** Pacientes con la lista de pertenencias a medio escribir. */
  listaSinGuardar: ReadonlySet<string>;
  alControl: (pid: string) => void;
  alConsultar: (pid: string, pestana: Pestana) => void;
  alElegir: () => void;
}

function Tarjeta({ p, datos, ahora, sinGuardar, listaSinGuardar, alControl, alConsultar }: { p: PacienteTens } & Omit<Props, "alElegir">) {
  const ultT = ultimaTemperatura(datos.registros, p.pid);
  const { t } = totalesMostrados(datos, p, ahora);
  const ultimo = vigentes(datos.registros).filter((r) => r.pid === p.pid).map((r) => r.horaControl).sort((a, b) => Date.parse(b) - Date.parse(a))[0];
  const min = ultimo ? Math.round((ahora.getTime() - Date.parse(ultimo)) / 60_000) : 0;
  const estadia = diaDeEstadia(p.ingreso, ahora);
  const rechazados = datos.rechazados.filter((x) => x.registro?.pid === p.pid).length;
  return (
    <article className="card stack tarjeta-cama t-tarjeta-cama" style={{ padding: 14, gap: 8 }} aria-label={`Cama ${p.cama}`}>
      <b className="cama-num">Cama {p.cama}</b>
      <div className="paciente-rce"><b>{nombreDe(datos, p)}</b></div>
      <div className="small ink2">{estadia !== null && <b className="dia-estadia">Día {estadia} · </b>}{demografia(p)}</div>
      <div className="row" style={{ gap: 6 }}>
        <Pildora>{ultT?.tempC != null ? `${temp(ultT.tempC)} °C` : "Sin temperatura"}</Pildora>
        <Pildora>Pérdidas del turno {ml(t.turno.ml)} mL</Pildora>
        {sinGuardar.has(p.pid) && <Pildora tipo="warn">Control sin guardar</Pildora>}
        {listaSinGuardar.has(p.pid) && <Pildora tipo="warn">Pertenencias sin guardar</Pildora>}
        {rechazados > 0 && <Pildora tipo="crit">{rechazados === 1 ? "1 anotación no se guardó" : `${rechazados} anotaciones no se guardaron`}</Pildora>}
      </div>
      <div className="ultimo-control">
        <span className="small muted">Último control</span>
        {ultimo ? <b>{cuando(ultimo, ahora).replace("hoy ", "")}{min >= 60 && min < 24 * 60 && <span className="hace"> · hace {Math.floor(min / 60)} h {min % 60} min</span>}</b> : <b className="muted">sin controles</b>}
        <button type="button" className="linkbtn ver-sabana-cama" aria-label={`Hoja de registro · Cama ${p.cama}`} onClick={() => alConsultar(p.pid, "hoja")}><Sheet size={14} aria-hidden /> Hoja de registro</button>
      </div>
      <div className="botones-cama">
        {(p.ocupando || sinGuardar.has(p.pid)) && <button type="button" className="btn primary" onClick={() => alControl(p.pid)}><Stethoscope size={15} aria-hidden /> Control</button>}
        <button type="button" className="btn" onClick={() => alConsultar(p.pid, "resumen")}><ClipboardList size={15} aria-hidden /> Resumen</button>
        <button type="button" className="btn" onClick={() => alConsultar(p.pid, "pertenencias")}><Briefcase size={15} aria-hidden /> Pertenencias</button>
      </div>
    </article>
  );
}

export function Camas(props: Props) {
  const { datos, alElegir } = props;
  const { mios, otras } = camasEnOrden(datos);
  const fuera = datos.pacientes.filter((p) => !p.ocupando).sort((a, b) => a.cama - b.cama);
  const lista = (nombre: string, pacientes: PacienteTens[], titulo: string | null) => pacientes.length > 0 && (
    <section aria-label={nombre} style={{ display: "grid", gap: 12 }}>
      {titulo && <h3 style={{ margin: "8px 0 0" }}>{titulo}</h3>}
      {pacientes.map((p) => <Tarjeta key={p.pid} p={p} {...props} />)}
    </section>
  );
  return (
    <div className="cel-cuerpo" style={{ display: "grid", gap: 12, alignContent: "start" }}>
      {datos.pacientes.length === 0 && (
        <p className="consulta-vacia" role="status">{datos.ultima ? "No hay camas ocupadas en la lista." : "Cargando la lista de camas… hace falta señal la primera vez."}</p>
      )}
      {mios.length + otras.length > 0 && (
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 style={{ margin: 0 }}>Mis pacientes ({mios.length})</h3>
          <button type="button" className="linkbtn" onClick={alElegir}>{mios.length > 0 ? "Cambiar mis pacientes" : "Elegir mis pacientes"}</button>
        </div>
      )}
      {lista("Mis pacientes", mios, null)}
      {lista("Otras camas", otras, mios.length > 0 ? "Otras camas" : null)}
      {lista("Egresados recientes", fuera, "Egresados recientes (solo lectura)")}
    </div>
  );
}

/** «¿Cuáles son tus pacientes hoy?», con la grilla de Kaptus. Se guarda por paciente al tocar: si cambia de cama, sigue siendo suyo. */
export function ElegirPacientes({ datos, alMarcar, alListo }: { datos: DatosTens; alMarcar: (pid: string) => void; alListo: () => void }) {
  const { mios, otras } = camasEnOrden(datos);
  const n = mios.length;
  return (
    <div className="cel-cuerpo elegir-camas">
      <div>
        <h2 style={{ margin: 0 }}>¿Cuáles son tus pacientes hoy?</h2>
        <p className="small ink2" style={{ margin: "4px 0 0" }}>Quedan primero en tu lista. Los demás igual se pueden abrir para ayudar a un colega.</p>
      </div>
      <div className="resumen-camas">
        <BedDouble size={30} strokeWidth={1.6} aria-hidden />
        <span>{n === 0 ? "Aún no eliges pacientes" : <>Tienes <b>{n}</b> {n === 1 ? "paciente" : "pacientes"} a tu cargo en este turno</>}</span>
      </div>
      <section>
        <h3>Camas con paciente</h3>
        <div className="grilla-camas" role="group" aria-label="Camas con paciente">
          {[...mios, ...otras].sort((a, b) => a.cama - b.cama).map((p) => (
            <button key={p.pid} type="button" className="chip" aria-label={`Cama ${p.cama} · ${nombreDe(datos, p)}`} aria-pressed={mios.includes(p)} onClick={() => alMarcar(p.pid)}>{String(p.cama).padStart(2, "0")}</button>
          ))}
        </div>
      </section>
      {n > 0 && <ul className="small" aria-label="Elegidos" style={{ margin: 0, paddingLeft: 18 }}>{mios.map((p) => <li key={p.pid}><b>Cama {p.cama}</b> · {nombreDe(datos, p)}</li>)}</ul>}
      <p className="nota-camas"><Info size={18} aria-hidden /> Puedes cambiarlos cuando quieras desde la lista de camas.</p>
      <button type="button" className="btn primary grande" id="btn-ver-camas" onClick={alListo}>{n > 0 ? `Continuar con ${n} ${n === 1 ? "paciente" : "pacientes"}` : "Continuar sin elegir"}</button>
    </div>
  );
}
