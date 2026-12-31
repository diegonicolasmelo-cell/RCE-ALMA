/** La tabla de la «Hoja de registro» de Kaptus con los controles TENS: lo más nuevo a la izquierda, el día sobre las horas y «--» sin dato. */

import { Fragment } from "react";
import { minutoDe } from "../core";
import type { Sabana } from "../core";
import { dos } from "../core/texto";
import { hhmm } from "../ui/formato";

interface Props {
  s: Sabana;
  titulo: string;
  /** Total del turno, o máxima y mínima, bajo el nombre de cada fila. */
  conTotales?: boolean;
  /** Minutos (`minutoDe`) con algo que falta subir. */
  porSubir?: ReadonlySet<number>;
  /** Quién anotó, por minuto. */
  firmas?: ReadonlyMap<number, string>;
  /** Tocar la hora: el detalle de ese control. */
  alTocar?: (minuto: number) => void;
}

const dia = (t: Date): string => `${dos(t.getDate())}-${dos(t.getMonth() + 1)}`;

export function TablaHoja({ s, titulo, conTotales = false, porSubir, firmas, alTocar }: Props) {
  const cols = s.horas.map((h, i) => ({ h, i, m: minutoDe(h) })).reverse();
  const nuevoDia = (k: number): string => (k > 0 && dia(cols[k]!.h) !== dia(cols[k - 1]!.h) ? "dia" : "");
  const dias = [...new Set(cols.map((c) => dia(c.h)))];
  const grupo = (unidad: string): string => (unidad === "°C" ? "Signos vitales" : unidad === "mL" ? "Pérdidas" : "Notas");
  return (
    <section className="sabana-vista" aria-label={titulo}>
      <div className="scroll-x" tabIndex={0} role="region" aria-label={titulo}>
        <table className="sab sab-plana t-hoja-reg">
          <thead>
            <tr>
              <th rowSpan={2}>Parámetro</th>
              {dias.map((d, i) => <th key={d} colSpan={cols.filter((c) => dia(c.h) === d).length} className={`sv-dia ${i > 0 ? "dia" : ""}`}>{d}</th>)}
            </tr>
            <tr>
              {cols.map((c, k) => (
                <th key={c.m} className={nuevoDia(k)}>
                  {alTocar ? <button type="button" className="linkbtn t-hora-col" aria-label={`Control de las ${hhmm(c.h)}: quién anotó, corregir o anular`} onClick={() => alTocar(c.m)}>{hhmm(c.h)}</button> : hhmm(c.h)}
                  {porSubir?.has(c.m) && <div><span className="pill warn">por subir</span></div>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {s.filas.map((f, i) => (
              <Fragment key={`${i}-${f.nombre}`}>
                {grupo(f.unidad) !== grupo(s.filas[i - 1]?.unidad ?? "?") || i === 0
                  ? <tr className="sv-grupo"><td colSpan={cols.length + 1}><span>{grupo(f.unidad)}</span></td></tr> : null}
                <tr>
                  <td>{f.nombre}{f.unidad && <span className="small muted"> {f.unidad}</span>}{conTotales && f.resumen && <div className="small">{f.resumen}</div>}</td>
                  {cols.map((c, k) => <td key={c.m} className={`v ${nuevoDia(k)}`}>{f.celdas[c.i] || "--"}</td>)}
                </tr>
              </Fragment>
            ))}
            {firmas && (
              <tr className="sv-firma">
                <td>Firma</td>
                {cols.map((c, k) => <td key={c.m} className={`v ${nuevoDia(k)}`}>{firmas.get(c.m) ?? "--"}</td>)}
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
