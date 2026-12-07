/**
 * Resumen para ALMA (O6, P07 por defecto): por clase de pérdida y luego temperaturas por hora,
 * para el turno en curso y para el día de balance. Con su sello de frescura y un botón de copiar.
 */

import { useState } from "react";
import { ChevronLeft, Copy } from "lucide-react";
import { CLASES_PERDIDA, diaBalance, serieTemperatura, turnoTens } from "../core";
import type { PacienteTens, Suma } from "../core";
import type { DatosTens } from "./formato";
import { NOMBRE_CLASE, cuando, hhmm, ml, temp, totalesMostrados } from "./formato";

interface Props {
  paciente: PacienteTens;
  datos: DatosTens;
  ahora: Date;
  alVolver: () => void;
}

interface Bloque {
  titulo: string;
  rango: string;
  suma: Suma;
  temps: { t: Date; tempC: number }[];
}

function texto(b: Bloque): string {
  const filas = CLASES_PERDIDA.map((c) => {
    const s = b.suma.sinMedir[c] > 0 ? ` (+${b.suma.sinMedir[c]} sin medir)` : "";
    return `${NOMBRE_CLASE[c]}: ${ml(b.suma.porClase[c])} mL${s}`;
  });
  const temps = b.temps.length ? b.temps.map((x) => `${hhmm(x.t)} ${temp(x.tempC)} °C`).join("; ") : "sin controles";
  return [`${b.titulo} (${b.rango})`, ...filas, `Total pérdidas medidas: ${ml(b.suma.ml)} mL`, `Temperaturas: ${temps}`].join("\n");
}

function TablaBloque({ b }: { b: Bloque }) {
  return (
    <section className="t-tarjeta" aria-label={b.titulo}>
      <div className="t-total-cab">
        <h3 style={{ fontSize: 17, fontWeight: 800 }}>{b.titulo}</h3>
        <span className="muted" style={{ fontSize: 13 }}>{b.rango}</span>
      </div>
      <table className="t-tabla" style={{ marginTop: 8 }}>
        <tbody>
          {CLASES_PERDIDA.map((c) => (
            <tr key={c}>
              <th scope="row">
                {NOMBRE_CLASE[c]}
                {b.suma.sinMedir[c] > 0 && <span className="muted" style={{ fontSize: 13 }}> · {b.suma.sinMedir[c]} sin medir</span>}
              </th>
              <td>{ml(b.suma.porClase[c])} mL</td>
            </tr>
          ))}
          <tr className="total">
            <th scope="row">Total medido</th>
            <td>{ml(b.suma.ml)} mL</td>
          </tr>
        </tbody>
      </table>
      <h4 className="t-titulo-sec" style={{ margin: "14px 0 6px" }}>Temperaturas</h4>
      {b.temps.length === 0 ? (
        <p className="muted">Sin controles.</p>
      ) : (
        <div className="t-temps">
          {b.temps.map((x, i) => (
            <span key={i}><span className="ink2">{hhmm(x.t)}</span> <b>{temp(x.tempC)}</b> °C</span>
          ))}
        </div>
      )}
    </section>
  );
}

export function Resumen({ paciente, datos, ahora, alVolver }: Props) {
  const [copiado, setCopiado] = useState<string | null>(null);
  const c = datos.config;
  const tm = totalesMostrados(datos, paciente, ahora);
  const regs = datos.registros.filter((r) => r.pid === paciente.pid);
  const turno = turnoTens(ahora, c);
  const dia = diaBalance(ahora, c);
  const bloques: Bloque[] = [
    { titulo: turno.tipo === "DIA" ? "Turno día" : "Turno noche", rango: `${hhmm(turno.inicio)} a ${hhmm(turno.fin)}`, suma: tm.t.turno,
      temps: serieTemperatura(regs, turno.inicio, turno.fin) },
    { titulo: "24 horas (día de balance)", rango: `${cuando(dia.inicio.toISOString(), ahora)} a ${hhmm(dia.fin)} del día siguiente`, suma: tm.t.dia,
      temps: serieTemperatura(regs, dia.inicio, dia.fin) }
  ];
  const f = tm.frescura;

  const copiar = async () => {
    const t = `Cama ${paciente.cama} · datos hasta ${f.hasta ? hhmm(f.hasta) : "—"}${f.incompleto ? " (puede estar incompleto)" : ""}\n\n${bloques.map(texto).join("\n\n")}`;
    try {
      await navigator.clipboard.writeText(t);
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
        <div className="t-sello" style={{ marginTop: 2 }}>
          <span>Datos hasta {f.hasta ? hhmm(f.hasta) : "—"}</span>
          {f.incompleto && <span className="t-incompleto">Puede estar incompleto</span>}
          {tm.origen === "SERVIDOR" && <span>· total del servidor</span>}
        </div>
      </div>
      {copiado && <div className="t-aviso info" role="status">{copiado}</div>}
      {bloques.map((b) => <TablaBloque key={b.titulo} b={b} />)}
    </main>
  );
}
