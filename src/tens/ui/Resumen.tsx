/**
 * Resumen para ALMA (R9): temperatura, diuresis, otras pérdidas y pertenencias, del turno en curso y
 * del anterior. Con su sello de frescura y un botón de copiar. Los datos los arma `resumenAlma`.
 */

import { useState } from "react";
import type { ReactNode } from "react";
import { ChevronLeft, Copy } from "lucide-react";
import { noIncluidos, textoVacio, tituloBloque } from "../core";
import type { BloqueAlma, PacienteTens, PerdidaAlma } from "../core";
import type { DatosTens } from "./formato";
import { hhmm, ml, nombreDe, temp } from "./formato";
import { armarResumen, textoHasta, textoResumen } from "./textoResumen";

interface Props {
  paciente: PacienteTens;
  datos: DatosTens;
  ahora: Date;
  alVolver: () => void;
}

function Seccion({ titulo, vacio, children }: { titulo: string; vacio: string | null; children: ReactNode }) {
  return (
    <>
      <h4 className="t-titulo-sec" style={{ margin: "14px 0 6px" }}>{titulo}</h4>
      {vacio !== null ? <p className="muted">{vacio}</p> : children}
    </>
  );
}

/** Total, mediciones y, aparte, lo que no se midió. Sin mediciones no hay total: un 0 parecería medido. */
function Perdida({ nombre, p }: { nombre: string; p: PerdidaAlma }) {
  return (
    <div style={{ marginBottom: 8 }}>
      <div className="t-total-cab">
        <b style={{ overflowWrap: "anywhere" }}>{nombre}</b>
        {p.mediciones.length > 0 && <b className="mono" style={{ whiteSpace: "nowrap" }}>{ml(p.total)} mL</b>}
      </div>
      {p.mediciones.length > 0 && (
        <div className="t-temps">
          {p.mediciones.map((m, i) => <span key={i}><span className="ink2">{hhmm(m.t)}</span> {ml(m.ml)} mL</span>)}
        </div>
      )}
      {p.sinMedir.length > 0 && (
        <div className="t-sinmedir">
          Sin medir: {p.sinMedir.map((m) => `${hhmm(m.t)} ${m.texto}`).join("; ")} <span className="muted">(no está en el total)</span>
        </div>
      )}
    </div>
  );
}

function Bloque({ b, cual, incompleto }: { b: BloqueAlma; cual: string; incompleto: boolean }) {
  const { titulo, rango } = tituloBloque(b);
  const { vigente, cambiaronEnTurno, entregadas } = b.pertenencias;
  const salieron = cambiaronEnTurno.filter((x) => !vigente.includes(x));
  const fuera = noIncluidos(b);
  const sinRegistro = textoVacio("registro", incompleto);
  return (
    <section className="t-tarjeta" aria-label={cual}>
      <div className="t-total-cab">
        <h3 style={{ fontSize: 17, fontWeight: 800, whiteSpace: "nowrap" }}>{titulo}</h3>
        <span className="muted" style={{ fontSize: 13 }}>{cual} · {rango}</span>
      </div>

      {fuera.length > 0 && <div className="t-aviso warn" style={{ marginTop: 8 }}>{fuera.map((x) => <div key={x}>{x}</div>)}</div>}

      <Seccion titulo="Temperatura" vacio={b.temperaturas.length === 0 ? textoVacio("controles", incompleto) : null}>
        <div className="t-temps">
          {b.temperaturas.map((x, i) => <span key={i}><span className="ink2">{hhmm(x.t)}</span> <b>{temp(x.tempC)}</b> °C</span>)}
        </div>
        {b.tMax !== null && b.tMin !== null && (
          <p style={{ marginTop: 6 }}>Máxima <b>{temp(b.tMax)}</b> °C · mínima <b>{temp(b.tMin)}</b> °C</p>
        )}
      </Seccion>

      <Seccion titulo="Diuresis" vacio={b.diuresis.mediciones.length + b.diuresis.sinMedir.length === 0 ? sinRegistro : null}>
        <Perdida nombre={b.diuresis.mediciones.length > 0 ? "Total" : "Sin mediciones en mL"} p={b.diuresis} />
      </Seccion>

      <Seccion titulo="Otras pérdidas" vacio={b.otras.length === 0 ? sinRegistro : null}>
        {b.otras.map((g) => <Perdida key={g.nombre} nombre={g.nombre} p={g} />)}
      </Seccion>

      <Seccion titulo="Pertenencias" vacio={!entregadas && vigente.length + salieron.length === 0 ? sinRegistro : null}>
        {entregadas && <p className="ink2">Entregadas al egreso.</p>}
        <ul style={{ margin: 0, paddingLeft: 20, overflowWrap: "anywhere" }}>
          {vigente.map((x, i) => (
            <li key={i}>{cambiaronEnTurno.includes(x) ? <><b>{x}</b> <span className="t-pendiente">cambió en el turno</span></> : x}</li>
          ))}
          {salieron.map((x, i) => <li key={`s${i}`} className="ink2"><b>{x}</b></li>)}
        </ul>
      </Seccion>
    </section>
  );
}

export function Resumen({ paciente, datos, ahora, alVolver }: Props) {
  const [copiado, setCopiado] = useState<string | null>(null);
  const nombre = nombreDe(datos, paciente);
  const r = armarResumen(datos, paciente, ahora);

  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(textoResumen(paciente.cama, r));
      setCopiado("Copiado. Pégalo donde lo necesites.");
    } catch {
      setCopiado("Este teléfono no dejó copiar. Transcribe desde la pantalla.");
    }
  };

  return (
    <main className="t-cuerpo">
      <div className="t-cab">
        <button type="button" className="t-volver" onClick={alVolver}><ChevronLeft size={24} aria-hidden /> Paciente</button>
        <button type="button" className="t-btn chico" onClick={() => void copiar()}><Copy size={18} aria-hidden /> Copiar</button>
      </div>
      <div>
        <h2 style={{ fontSize: 22, fontWeight: 800 }}>Resumen · Cama <span className="mono">{paciente.cama}</span></h2>
        {/* Solo en pantalla: lo que copia el botón no lleva el nombre. */}
        {nombre && <p className="t-nombre">{nombre}</p>}
        <div className="t-sello" style={{ marginTop: 2 }}>
          <span>{textoHasta(r)}</span>
          {r.incompleto && <span className="t-incompleto">Puede estar incompleto</span>}
        </div>
      </div>
      {copiado && <div className="t-aviso info" role="status">{copiado}</div>}
      {r.avisos.map((a) => <div key={a} className="t-aviso warn">{a}</div>)}
      <Bloque b={r.alma.actual} cual="Turno actual" incompleto={r.incompleto} />
      <Bloque b={r.alma.anterior} cual="Turno anterior" incompleto={r.incompleto} />
    </main>
  );
}
