import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { ESCALAS, calcularEscala, calcularPbw, describirEvento } from "@core/index";
import type { Control, Episodio, EventoClinico } from "@core/index";
import { columnasSabana, evaluacionesDe, filasSabana, masNuevoPrimero, otrosEventos } from "./sabana";
import type { RangoSabana } from "./sabana";
import { nombreProfesional } from "./util";

const p2 = (n: number): string => String(n).padStart(2, "0");
const fechaHora = (iso: string): string => {
  const d = new Date(iso);
  return `${p2(d.getDate())}-${p2(d.getMonth() + 1)} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
};

/**
 * La sabana de la estacion: plana, en el orden de la hoja de registro kinesico. Una columna
 * por control (24 h, o toda la estadia), una linea gruesa entre dia y dia, y sobre la columna
 * los hitos de via aerea que generaron ese control. Los demas eventos van en una lista aparte
 * y las evaluaciones en su propia pestana.
 */
export function SabanaVista({ ep, controles, eventos, ahora, resaltar, fija }: { ep: Episodio; controles: readonly Control[]; eventos: readonly EventoClinico[]; ahora: Date; /** Control a destacar y mostrar (p. ej. el que se toco en el celular). */ resaltar?: string; /** Muestra solo esa pestana (el celular pone las suyas arriba). */ fija?: "sabana" | "evaluaciones" }) {
  const [estaPestana, setPestana] = useState<"sabana" | "evaluaciones">("sabana");
  const pestana = fija ?? estaPestana;
  // 2-dic-2026 (Diego): «saca la visión de últimas 24 horas y deja solo la de toda la estadía».
  const rango: RangoSabana = "ESTADIA";
  const pbw = calcularPbw(ep.tallaCm, ep.sexo);
  const filas = useMemo(() => filasSabana(pbw, ep.monitoreo), [pbw, ep.monitoreo]);
  // El control más nuevo a la izquierda (7-dic-2026): la hoja abre en lo último, sin desplazarse.
  const columnas = masNuevoPrimero(columnasSabana(controles, eventos, rango, ahora));
  const otros = otrosEventos(eventos, rango, ahora, controles);
  const evaluaciones = evaluacionesDe(eventos);
  // Los dias del rango, con cuantas columnas ocupa cada uno (encabezado agrupado).
  const dias = columnas.reduce<{ dia: string; n: number }[]>((acc, c) => {
    const ult = acc[acc.length - 1];
    if (ult && ult.dia === c.dia) ult.n += 1;
    else acc.push({ dia: c.dia, n: 1 });
    return acc;
  }, []);
  const borde = (nuevoDia: boolean): string => (nuevoDia ? "dia" : "");
  // La columna de un control que monitoriza un evento lleva una linea roja a la izquierda.
  const clase = (c: { nuevoDia: boolean; hitos: readonly string[]; categoria: string | null; control: Control }): string => `${borde(c.nuevoDia)}${c.hitos.length ? ` con-evento ev-${c.categoria ?? "otro"}` : ""}${c.control.id === resaltar ? " sel" : ""}`;
  // El control destacado queda a la vista (en el celular la tabla se desplaza de lado).
  const tabla = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const th = tabla.current?.querySelector<HTMLElement>("thead th.sel");
    const caja = tabla.current;
    if (th && caja) caja.scrollLeft = Math.max(0, th.offsetLeft - caja.clientWidth / 2 + th.offsetWidth / 2);
  }, [resaltar, rango, pestana, columnas.length]);
  // El nombre del evento baja en vertical a lo largo de toda la columna (28-nov-2026, Diego: «atravesando
  // las casillas… para que el horario no se desplace»): se le da el alto del cuerpo de la tabla. Después de
  // cada pintado (cambiar de cama, de rango o de pestaña cambia el alto).
  useEffect(() => {
    const t = tabla.current?.querySelector<HTMLElement>("table");
    const cuerpo = t?.querySelector<HTMLElement>("tbody");
    if (t && cuerpo) t.style.setProperty("--alto-cuerpo", `${cuerpo.offsetHeight}px`);
  });

  return (
    <section className="sabana-vista" aria-label="Hoja de registro">
      <div className="sv-barra">
        {!fija && <div className="sv-pestanas" role="tablist" aria-label="Hoja de registro o evaluaciones">
          <button type="button" role="tab" aria-selected={pestana === "sabana"} onClick={() => setPestana("sabana")}>Hoja de registro</button>
          <button type="button" role="tab" aria-selected={pestana === "evaluaciones"} onClick={() => setPestana("evaluaciones")}>Evaluaciones ({evaluaciones.length})</button>
        </div>}
      </div>

      {pestana === "sabana" ? (
        <>
          {columnas.length === 0 ? (
            <p className="muted" style={{ padding: "10px 14px", margin: 0 }}>Todavía no hay controles de esta cama.</p>
          ) : (
            <div className="scroll-x" ref={tabla}>
              <table className="sab sab-plana">
                <thead>
                  <tr>
                    <th rowSpan={2}>Parámetro</th>
                    {dias.map((d, i) => <th key={d.dia} colSpan={d.n} className={`sv-dia ${i > 0 ? "dia" : ""}`}>{d.dia}</th>)}
                  </tr>
                  <tr>
                    {columnas.map((c) => (
                      <th key={c.control.id} className={clase(c)}>
                        {c.control.hora}
                        {c.hitos.length > 0 && <div className="sv-evento" title={c.hitos.join(" · ")} aria-label={`Evento: ${c.hitos.join(" · ")}`}>{c.hitos.join(" · ")}</div>}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filas.map((f, i) => (
                    <Fragment key={f.etiqueta}>
                      {f.grupo !== filas[i - 1]?.grupo && f.grupo !== "Firma" && (
                        <tr className="sv-grupo"><td colSpan={columnas.length + 1}><span>{f.grupo}</span></td></tr>
                      )}
                      <tr className={f.grupo === "Firma" ? "sv-firma" : undefined}>
                        <td>{f.etiqueta}</td>
                        {columnas.map((c) => {
                          const x = f.celda(c.control);
                          return (
                            <td key={c.control.id} className={`v ${clase(c)}`}>
                              {x.bloqueado ? <span className="lockc" title="Invalidado: asincronía en modalidad controlada">bloq.</span> : x.texto}
                            </td>
                          );
                        })}
                      </tr>
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="small muted" style={{ margin: 0, padding: "6px 14px" }}>«--» sin dato · «bloq.» mecánica invalidada por asincronía en modo controlado · * Glasgow bajo sedación · La línea gruesa separa los días.</p>

          {/* 6-dic-2026: la tendencia de gases y laboratorio pasó a la pestaña «Exámenes» (ConsultaCama). */}
          <div className="sv-otros" aria-label="Otros eventos">
            <h3>Otros eventos · toda la estadía</h3>
            {otros.length === 0 ? (
              <p className="small muted" style={{ margin: 0 }}>Sin otros eventos.</p>
            ) : (
              <ul>
                {otros.map((e) => (
                  <li key={e.id}>
                    <span className="mono">{fechaHora(e.registradoEn)}</span> {describirEvento(e, eventos)}{e.comentario ? `. ${e.comentario}` : ""} <span className="muted">· {nombreProfesional(e.rutAutor)}</span>
                    {e.tipo === "PCR" && e.bitacora && e.bitacora.length > 0 && (
                      <ol className="sv-bitacora" aria-label="Bitácora de la reanimación">
                        {e.bitacora.map((b, i) => <li key={i}><span className="mono">{b.hora} +{b.transcurrido}</span> {b.texto}</li>)}
                      </ol>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      ) : (
        <div className="sv-evaluaciones">
          {evaluaciones.length === 0 ? (
            <p className="muted" style={{ margin: 0 }}>Sin evaluaciones registradas en este episodio.</p>
          ) : (
            <div className="scroll-x">
              <table className="sab sab-plana">
                <thead>
                  <tr><th>Fecha</th><th>Escala</th><th>Resultado</th><th>Firma</th></tr>
                </thead>
                <tbody>
                  {evaluaciones.map((e) => {
                    if (e.tipo !== "EVALUACION_PUNTUAL") return null;
                    const def = ESCALAS.find((d) => d.id === e.escala);
                    const r = def ? calcularEscala(def.id, e.valores) : null;
                    const resultado = r ? [r.lineas.join(" · "), r.interpretacion].filter(Boolean).join(" · ") : describirEvento(e);
                    return (
                      <tr key={e.id}>
                        <td className="mono">{fechaHora(e.registradoEn)}</td>
                        <td>{def?.nombre ?? e.escala}</td>
                        <td style={{ textAlign: "left", whiteSpace: "normal" }}>{resultado || "registrada"}{e.comentario ? ` · ${e.comentario}` : ""}</td>
                        <td>{nombreProfesional(e.rutAutor)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

/** Filas de la tendencia: [clave de la GSA, etiqueta, decimales, fuera de rango]. */
const FILAS_GSA: readonly (readonly [string, string, number, (x: number) => boolean])[] = [
  ["ph", "pH", 2, (x) => x < 7.3 || x > 7.5], ["paco2", "PaCO₂", 1, (x) => x > 50], ["pao2", "PaO₂", 0, () => false], ["hco3", "HCO₃⁻", 1, () => false],
  ["eb", "EB", 1, () => false], ["sao2", "SaO₂", 0, () => false], ["fio2", "FiO₂", 0, () => false], ["pafi", "PaFi", 0, (x) => x < 200],
  ["lact", "Lactato", 1, (x) => x > 2], ["hb", "Hb", 1, (x) => x < 7], ["k", "K⁺", 1, (x) => x < 3.5 || x > 5.5], ["pcr", "PCR", 0, () => false], ["leuco", "Leucocitos", 1, () => false]
];

/** Curva mínima de una fila (sin ejes): solo la forma de la tendencia. */
function Curva({ vals }: { vals: readonly (number | null)[] }) {
  const v = vals.filter((x): x is number => x !== null);
  if (v.length < 2) return null;
  const mn = Math.min(...v), mx = Math.max(...v), r = mx - mn || 1, W = 64, H = 16;
  const pts = vals.map((x, i) => (x === null ? null : `${((i / Math.max(1, vals.length - 1)) * W).toFixed(1)},${(H - 2 - ((x - mn) / r) * (H - 4)).toFixed(1)}`)).filter(Boolean).join(" ");
  return <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} aria-hidden="true"><polyline fill="none" stroke="currentColor" strokeWidth={1.5} points={pts} /></svg>;
}

/**
 * La tendencia de la gasometría y los exámenes en la sábana (2-dic-2026, Diego: «para la GSA igual la tendencia me debe
 * aparecer en Kaptus al meterme en la sábana»). Una columna por GSA anotada en el episodio, con ↑↓ respecto de la anterior,
 * en negrita lo fuera de rango y una curva al final.
 */
export function TendenciaGsa({ eventos }: { eventos: readonly EventoClinico[] }) {
  const gsa = eventos.filter((e): e is Extract<EventoClinico, { tipo: "EVALUACION_PUNTUAL" }> => e.tipo === "EVALUACION_PUNTUAL" && e.escala === "GSA")
    .slice().sort((a, b) => a.registradoEn.localeCompare(b.registradoEn));
  if (gsa.length === 0) return null;
  const num = (x: unknown): number | null => (typeof x === "number" && Number.isFinite(x) ? x : null);
  const fmt = (x: number, d: number): string => x.toFixed(d).replace(".", ",");
  const filas = FILAS_GSA.map(([k, et, d, fuera]) => ({ k, et, d, fuera, vals: gsa.map((e) => num((e.valores as Record<string, unknown>)[k])) })).filter((f) => f.vals.some((x) => x !== null));
  return (
    <div className="sv-otros" aria-label="Gasometría y exámenes">
      <h3>Gasometría y exámenes · tendencia</h3>
      <div className="scroll-x">
        <table className="sab sab-plana">
          <thead><tr><th>Examen</th>{gsa.map((e) => <th key={e.id}>{fechaHora(e.registradoEn)}</th>)}<th>Tendencia</th></tr></thead>
          <tbody>
            {filas.map((f) => (
              <tr key={f.k}>
                <td>{f.et}</td>
                {f.vals.map((x, i) => {
                  if (x === null) return <td key={i} className="v">--</td>;
                  const ant = f.vals.slice(0, i).reverse().find((y) => y !== null);
                  const fl = ant === undefined || ant === null ? "" : x > ant ? " ↑" : x < ant ? " ↓" : "";
                  return <td key={i} className="v">{f.fuera(x) ? <b>{fmt(x, f.d)}{fl}</b> : `${fmt(x, f.d)}${fl}`}</td>;
                })}
                <td className="v"><Curva vals={f.vals} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
