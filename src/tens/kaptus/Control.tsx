/**
 * El control de un paciente con la hoja, el teclado y la barra de guardar de Kaptus. Una sola hora para todo lo que se anota y,
 * abajo, «Guardar y anterior», «Guardar» y «Guardar y siguiente». Se guarda todo o nada, con las reglas de `anotacion.ts`.
 * Lo escrito vive en `Pantallas` por paciente: ir a mirar otra pantalla no lo borra.
 */

import { useEffect, useRef, useState } from "react";
import { Fila, Num } from "../../celular/ControlSimple";
import { CLASES_PERDIDA, MAX_DETALLE, diaBalance, turnoTens, vigentes } from "../core";
import type { PacienteTens, RegistroTens, Suma } from "../core";
import type { BaseTens, BorradorTens } from "../datos/db";
import { anotarVarios } from "../datos/db";
import { CONTROL_VACIO, ERROR_GUARDAR, RAPIDAS, armarControl, controlVacio, horaNoPermitida, horaVencida, resolverControl, revisarControl } from "../ui/anotacion";
import type { ControlTens } from "../ui/anotacion";
import type { DatosTens } from "../ui/formato";
import { NOMBRE_CLASE, cuando, hhmm, ml, sinMedirTexto, temp, totalesMostrados } from "../ui/formato";
import { Dialogo } from "./Dialogo";

interface Props {
  paciente: PacienteTens;
  datos: DatosTens;
  ahora: Date;
  yo: string | null;
  db: BaseTens;
  valor: ControlTens;
  alCambiar: (c: ControlTens) => void;
  anterior: PacienteTens | null;
  siguiente: PacienteTens | null;
  /** Va a otro paciente sin guardar: no había nada escrito. */
  alIr: (p: PacienteTens) => void;
  /** Quedó guardado; sigue el paciente `destino`, o la lista de camas. */
  alGuardado: (aviso: string, destino: PacienteTens | null) => void;
}

const decimal = (t: string): string => t.replace(/[^\d.,]/g, "").slice(0, 4);
const entero = (t: string): string => t.replace(/\D/g, "").slice(0, 5);

export function Control({ paciente, datos, ahora, yo, db, valor: c, alCambiar, anterior, siguiente, alIr, alGuardado }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [confirmar, setConfirmar] = useState<{ avisos: string[]; borradores: BorradorTens[]; destino: PacienteTens | null } | null>(null);
  const [guardando, setGuardando] = useState(false);
  const enCurso = useRef(false);
  const mensaje = useRef<HTMLDivElement>(null);
  /** El segundo toque de un doble toque cae en la pantalla del paciente siguiente: no cuenta. */
  const abierto = useRef(performance.now());
  /** Última vez que se escribió: borrar un número para corregirlo no cambia la hora. */
  const toque = useRef(0);
  useEffect(() => { void mensaje.current?.scrollIntoView({ block: "center" }); }, [error]);   // con llaves: ver Pantallas.tsx
  useEffect(() => {
    if (horaVencida(c, ahora, toque.current)) alCambiar({ ...c, hora: null, base: null });
  }, [c, ahora, alCambiar]);

  const vacio = controlVacio(c);
  const hora = c.hora ?? hhmm(ahora);
  const base = c.base ? new Date(c.base) : ahora;
  const momento = resolverControl(hora, base, ahora, datos.config);
  const noPermitida = momento && horaNoPermitida(momento, base, new Date(), paciente.ingreso, datos.config);

  /** Con el primer dato la hora queda fija: es la del control, no la del momento en que se aprieta «Guardar». */
  const poner = (p: Partial<ControlTens>) => {
    setError(null);
    const n = new Date();
    toque.current = n.getTime();
    const x = { ...c, ...p };
    alCambiar(x.hora === null && !controlVacio(x) ? { ...x, hora: hhmm(n), base: n.toISOString() } : x);
  };

  const guardar = async (borradores: BorradorTens[], destino: PacienteTens | null) => {
    if (enCurso.current) return;
    enCurso.current = true;
    setGuardando(true);
    try {
      await anotarVarios(db, borradores, yo ?? "");
      setConfirmar(null);
      alCambiar(CONTROL_VACIO);
      alGuardado(`Guardado Cama ${paciente.cama} ${hhmm(borradores[0]?.horaControl ?? null)}.${destino ? ` Sigue Cama ${destino.cama}.` : ""}`, destino);
    } catch {
      setConfirmar(null);
      setError(ERROR_GUARDAR);
    } finally {
      enCurso.current = false;
      setGuardando(false);
    }
  };

  const intentar = (destino: PacienteTens | null) => {
    if (confirmar || performance.now() - abierto.current < 400) return;
    if (vacio && destino) return alIr(destino);
    const t = new Date();
    const h = c.base ? resolverControl(hora, new Date(c.base), t, datos.config) : t;
    if (!h) return setError("La hora no es válida.");
    const noVale = horaNoPermitida(h, c.base ? new Date(c.base) : t, t, paciente.ingreso, datos.config);
    if (noVale) return setError(noVale);
    const b = armarControl(paciente, c, h);
    if (typeof b === "string") return setError(b);
    const r = revisarControl(b, datos, yo, t);
    if (r.tipo === "ERROR") return setError(r.motivo);
    if (r.tipo === "CONFIRMAR") return setConfirmar({ avisos: r.avisos, borradores: b, destino });
    void guardar(b, destino);
  };

  const ultimo = (que: (r: RegistroTens) => boolean): RegistroTens | undefined => vigentes(datos.registros)
    .filter((r) => r.pid === paciente.pid && !r.revisar && que(r)).sort((a, b) => Date.parse(b.horaControl) - Date.parse(a.horaControl))[0];
  const previo = (r: RegistroTens | undefined, valor: string | null | undefined): { previo?: string } => (r && valor ? { previo: `${valor} · ${cuando(r.horaControl, ahora).replace("hoy ", "")}` } : {});
  const ultT = ultimo((r) => r.tempC !== null);
  const ultD = ultimo((r) => r.clase === "DIURESIS");

  const tm = totalesMostrados(datos, paciente, ahora);
  const turno = turnoTens(ahora, datos.config);
  const dia = diaBalance(ahora, datos.config);
  const total = (id: string, titulo: string, rango: string, s: Suma) => (
    <Fila etiqueta={titulo} unidad="mL" ayuda={<>
      {rango}
      {/* R6: la diuresis del turno va siempre, también en 0: es lo que se busca primero. */}
      <span className="ayuda">{CLASES_PERDIDA.filter((x) => s.porClase[x] > 0 || (id === "turno" && x === "DIURESIS")).map((x) => `${NOMBRE_CLASE[x]} ${ml(s.porClase[x])}`).join(" · ")}</span>
      {CLASES_PERDIDA.some((x) => s.sinMedir[x] > 0) && <span className="ayuda">{CLASES_PERDIDA.filter((x) => s.sinMedir[x] > 0).map((x) => sinMedirTexto(x, s.sinMedir[x])).join(" · ")} (no están en la suma)</span>}
    </>}>
      <div className="calc" id={`total-${id}`}>{ml(s.ml)}</div>
    </Fila>
  );

  return (
    <>
      <div id="cuerpo" className="cel-cuerpo">
        <div className="hoja-simple">
          <section aria-label="Control">
            <h2>Control</h2>
            <Fila etiqueta="Hora del control" ayuda={noPermitida ?? (momento ? `Se guarda: ${cuando(momento.toISOString(), ahora)}` : "Revisa la hora")}>
              <input id="ctl-hora" type="time" aria-label="Hora del control" value={hora} onChange={(e) => { setError(null); alCambiar({ ...c, hora: e.target.value, base: new Date().toISOString() }); }} />
            </Fila>
            <Fila etiqueta="Temperatura" unidad="°C" {...previo(ultT, ultT && temp(ultT.tempC ?? 0))}>
              <Num id="ctl-temp" etiqueta="Temperatura" valor={c.temp} onCambio={(v) => poner({ temp: decimal(v) })} />
            </Fila>
            <Fila etiqueta="Diuresis" unidad="mL" {...(c.sinMedir ? { ayuda: "Sin medir: no se suma" } : {})} {...previo(ultD, ultD && (ultD.ml !== null ? ml(ultD.ml) : ultD.noMedida))}>
              {c.sinMedir ? <div className="calc">--</div> : <Num id="ctl-diuresis" etiqueta="Diuresis" valor={c.diuresis} onCambio={(v) => poner({ diuresis: entero(v) })} />}
            </Fila>
            <div className="fila bar">
              <div className="sw" role="group" aria-label="Cómo se anota la diuresis">
                <button type="button" aria-pressed={!c.sinMedir} onClick={() => poner({ sinMedir: false, noMedida: "" })}>En mL</button>
                <button type="button" aria-pressed={c.sinMedir} onClick={() => poner({ sinMedir: true, diuresis: "" })}>Sin medir</button>
              </div>
              {c.sinMedir && <>
                <div className="ops txt" role="group" aria-label="Cantidad o aspecto">
                  {RAPIDAS.map((r) => <button key={r} type="button" aria-pressed={c.noMedida === r} onClick={() => poner({ noMedida: r })}>{r}</button>)}
                </div>
                <input id="ctl-nomedida" className="texto" style={{ gridColumn: "1 / -1" }} aria-label="Diuresis sin medir: cantidad o aspecto" maxLength={60} autoComplete="off" value={c.noMedida} onChange={(e) => poner({ noMedida: e.target.value })} placeholder="Cantidad o aspecto" />
              </>}
            </div>
          </section>

          <section aria-label="Otra pérdida">
            <h2>Otra pérdida</h2>
            <div className="fila bar">
              <label className="et" htmlFor="ctl-otra">¿Qué pérdida es?</label>
              <input id="ctl-otra" className="texto" maxLength={MAX_DETALLE} autoComplete="off" value={c.otra} onChange={(e) => poner({ otra: e.target.value })} placeholder="Ej.: vómito" />
            </div>
            <Fila etiqueta="Cantidad" unidad="mL">
              <Num id="ctl-otra-ml" etiqueta="Otra pérdida, mL" valor={c.otraMl} onCambio={(v) => poner({ otraMl: entero(v) })} />
            </Fila>
          </section>

          <section aria-label="Observación">
            <h2>Observación</h2>
            <div className="fila bar">
              <input id="ctl-obs" className="texto" style={{ gridColumn: "1 / -1" }} aria-label="Observación, sin nombre ni RUT" maxLength={140} autoComplete="off" value={c.obs} onChange={(e) => poner({ obs: e.target.value })} placeholder="Opcional · sin nombre ni RUT" />
            </div>
          </section>

          {error && <div className="notice crit" role="alert" ref={mensaje}>{error}</div>}

          <section aria-label="Pérdidas acumuladas">
            <h2>Pérdidas acumuladas</h2>
            {total("turno", turno.tipo === "DIA" ? "Turno día" : "Turno noche", `${hhmm(turno.inicio)} a ${hhmm(turno.fin)}`, tm.t.turno)}
            {total("dia", "24 horas", `Desde las ${hhmm(dia.inicio)}`, tm.t.dia)}
            {total("ingreso", "Desde el ingreso", cuando(paciente.ingreso, ahora), tm.t.ingreso)}
            <div className="resumen small ink2">
              <span>Datos hasta {tm.frescura.hasta ? hhmm(tm.frescura.hasta) : "—"}{tm.origen === "SERVIDOR" ? " · total del servidor" : ""}</span>
              {tm.frescura.incompleto && <b style={{ color: "var(--warn-ink)" }}>Puede estar incompleto: {tm.frescura.motivo === "PENDIENTES" ? "hay anotaciones por subir" : "sin novedades recientes"}</b>}
            </div>
          </section>
        </div>
      </div>

      <div className="cel-pie">
        <div className="cel-guardar" style={{ display: "flex", gap: 8 }}>
          {anterior && <button type="button" className="btn guardar-lado" disabled={guardando} onClick={() => intentar(anterior)}>‹ {vacio ? "Anterior" : "Guardar y anterior"} · {anterior.cama}</button>}
          <button type="button" data-guardar className="btn guardar-principal" disabled={vacio || guardando} onClick={() => intentar(null)}>{guardando ? "Guardando…" : "Guardar"}</button>
          {siguiente && <button type="button" className="btn primary guardar-lado" disabled={guardando} onClick={() => intentar(siguiente)}>{vacio ? "Siguiente" : "Guardar y siguiente"} · {siguiente.cama} ›</button>}
        </div>
      </div>

      {confirmar && (
        <Dialogo titulo={`Revisa antes de guardar · Cama ${paciente.cama}`} alCerrar={() => setConfirmar(null)} botones={<>
          <button type="button" className="btn" autoFocus onClick={() => setConfirmar(null)}>Revisar</button>
          <button type="button" className="btn primary" disabled={guardando} onClick={() => void guardar(confirmar.borradores, confirmar.destino)}>Sí, guardar</button>
        </>}>
          <ul style={{ margin: 0, paddingLeft: 18 }}>{confirmar.avisos.map((a) => <li key={a}>{a}</li>)}</ul>
        </Dialogo>
      )}
    </>
  );
}
