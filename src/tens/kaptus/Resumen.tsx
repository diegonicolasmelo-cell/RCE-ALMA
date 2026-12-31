/** Resumen para ALMA (R9): el turno en curso y el anterior, en la tabla de Kaptus, con sus pertenencias. Lo que copia no lleva el nombre. */

import { Copy } from "lucide-react";
import { noIncluidos, sabana, textoVacio, tituloBloque } from "../core";
import type { BloqueAlma, PacienteTens } from "../core";
import type { DatosTens } from "../ui/formato";
import { armarResumen, observacionesDe, textoHasta, textoResumen } from "../ui/textoResumen";
import { TablaHoja } from "./TablaHoja";

interface Props { paciente: PacienteTens; datos: DatosTens; ahora: Date; avisar: (t: string) => void }

export function Resumen({ paciente, datos, ahora, avisar }: Props) {
  const r = armarResumen(datos, paciente, ahora);
  const copiar = () => navigator.clipboard.writeText(textoResumen(paciente.cama, r)).then(
    () => avisar("Copiado. Pégalo donde lo necesites."), () => avisar("Este teléfono no dejó copiar. Transcribe desde la pantalla."));

  const turno = (b: BloqueAlma, cual: string) => {
    const { titulo, rango } = tituloBloque(b);
    const hoja = sabana(b, observacionesDe(datos, paciente, b));
    const { vigente, cambiaronEnTurno, entregadas } = b.pertenencias;
    const salieron = cambiaronEnTurno.filter((x) => !vigente.includes(x));
    return (
      <section className="card stack" style={{ padding: 12, gap: 8 }} aria-label={cual}>
        <div className="row" style={{ justifyContent: "space-between" }}><b>{titulo}</b><span className="small muted">{cual} · {rango}</span></div>
        {noIncluidos(b).map((x) => <div key={x} className="notice warn small">{x}</div>)}
        {hoja.horas.length > 0 ? <TablaHoja s={hoja} titulo={`Controles, ${titulo}`} conTotales /> : <p className="small muted" style={{ margin: 0 }}>{textoVacio("controles", r.incompleto)}</p>}
        <b className="small">Pertenencias</b>
        {!entregadas && vigente.length + salieron.length === 0 ? <p className="small muted" style={{ margin: 0 }}>{textoVacio("registro", r.incompleto)}</p> : (
          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 14, overflowWrap: "anywhere" }}>
            {entregadas && <li className="ink2">Entregadas al egreso</li>}
            {vigente.map((x, i) => <li key={i}>{x} {cambiaronEnTurno.includes(x) && <span className="pill warn">cambió en el turno</span>}</li>)}
            {salieron.map((x, i) => <li key={`s${i}`} className="ink2">{x}</li>)}
          </ul>
        )}
      </section>
    );
  };
  return (
    <div className="stack" style={{ padding: 10 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span className="small ink2">{textoHasta(r)}{r.incompleto && <b style={{ color: "var(--warn-ink)" }}> · Puede estar incompleto</b>}</span>
        <button type="button" className="btn sm" onClick={() => void copiar()}><Copy size={15} aria-hidden /> Copiar</button>
      </div>
      {r.avisos.map((a) => <div key={a} className="notice warn small">{a}</div>)}
      {turno(r.alma.actual, "Turno actual")}
      {turno(r.alma.anterior, "Turno anterior")}
    </div>
  );
}
