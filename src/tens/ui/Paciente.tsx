/**
 * Paciente: arriba, las casillas directas «Temperatura °C» (con el foco al abrir) y «Diuresis mL»;
 * tres totales (turno, 24 h, desde el ingreso) con desglose y frescura (R4–R9), curva (oculta en
 * teléfonos), lo anotado (lo más reciente primero) con corregir y anular sobre el vigente (R12), lo
 * que el servidor no aceptó, y el botón «Otras pérdidas» con su hoja de clases. Fuera del censo:
 * solo lectura (R19), sin casillas ni botones.
 */

import { useState } from "react";
import { Briefcase, ChevronLeft, ChevronRight, ClipboardList, Droplet } from "lucide-react";
import { CLASES_PERDIDA, diaBalance, estadoPertenencias, itemsDeTexto, turnoTens, validar, vigentes } from "../core";
import type { ClasePerdida, PacienteTens, RegistroTens, Suma } from "../core";
import type { BaseTens } from "../datos/db";
import { anotar } from "../datos/db";
import { armarAnulacion } from "./anotacion";
import { Casilla } from "./Casilla";
import { Curva } from "./Curva";
import type { DatosTens, TotalesMostrados } from "./formato";
import {
  NOMBRE_CLASE, autorCorto, cuando, demografia, hhmm, ml, motivoRechazo, nombreDe, sinMedirTexto, totalesMostrados, valorRegistro
} from "./formato";

interface Props {
  paciente: PacienteTens;
  datos: DatosTens;
  /** Las pérdidas que se ofrecen: Diuresis tiene su casilla y las demás van en «Otras pérdidas». */
  clases: readonly ClasePerdida[];
  ahora: Date;
  yo: string | null;
  db: BaseTens;
  alVolver: () => void;
  alAnotar: (tipo: "TEMPERATURA" | "PERDIDA", corrige: RegistroTens | null, clase?: ClasePerdida) => void;
  alResumen: () => void;
  alPertenencias: () => void;
  alGuardado: () => void;
}

function Total({ titulo, rango, suma, tm }: { titulo: string; rango: string; suma: Suma; tm: TotalesMostrados }) {
  // R6: la diuresis del turno va siempre, también en 0: es lo que se busca primero.
  const clases = CLASES_PERDIDA.filter((c) => suma.porClase[c] > 0 || (titulo === "Turno" && c === "DIURESIS"));
  const sinMedir = CLASES_PERDIDA.filter((c) => suma.sinMedir[c] > 0);
  const f = tm.frescura;
  return (
    <section className="t-total" aria-label={`Pérdidas ${titulo}`}>
      <div className="t-total-cab">
        <h3>{titulo}</h3>
        <span className="muted" style={{ fontSize: 13 }}>{rango}</span>
      </div>
      <div className="t-total-ml">{ml(suma.ml)}<small>mL</small></div>
      {clases.length > 0 && (
        <div className="t-desglose">
          {clases.map((c) => <span key={c}>{NOMBRE_CLASE[c]} <b>{ml(suma.porClase[c])}</b></span>)}
        </div>
      )}
      {sinMedir.length > 0 && (
        <div className="t-sinmedir">
          {sinMedir.map((c) => sinMedirTexto(c, suma.sinMedir[c])).join(" · ")} <span className="muted">(no están en la suma)</span>
        </div>
      )}
      <div className="t-sello">
        <span>Datos hasta {f.hasta ? hhmm(f.hasta) : "—"}</span>
        {f.incompleto && (
          <span className="t-incompleto">
            {f.motivo === "PENDIENTES" ? "Puede estar incompleto: hay anotaciones por subir" : "Puede estar incompleto: sin novedades recientes"}
          </span>
        )}
        {tm.origen === "SERVIDOR" && <span>· total del servidor</span>}
      </div>
    </section>
  );
}

export function Paciente({ paciente, datos, clases, ahora, yo, db, alVolver, alAnotar, alResumen, alPertenencias, alGuardado }: Props) {
  const [anulando, setAnulando] = useState<RegistroTens | null>(null);
  const [motivo, setMotivo] = useState("");
  const [errorAnular, setErrorAnular] = useState<string | null>(null);
  const [otras, setOtras] = useState(false);

  const nombre = nombreDe(datos, paciente);
  const otrasClases = clases.filter((x) => x !== "DIURESIS");
  const soloLectura = !paciente.ocupando;
  const c = datos.config;
  const regs = datos.registros.filter((r) => r.pid === paciente.pid);
  const vig = new Set(vigentes(regs).map((r) => r.id));
  const porId = new Map(regs.map((r) => [r.id, r]));
  const tm = totalesMostrados(datos, paciente, ahora);
  const dia = diaBalance(ahora, c);
  const turno = turnoTens(ahora, c);
  const rechazados = datos.rechazados.filter((x) => x.registro?.pid === paciente.pid);
  const pert = estadoPertenencias(datos.pertenencias.filter((f) => f.pid === paciente.pid && f.estadoLocal !== "rechazada"));
  const nCosas = pert.vigente ? itemsDeTexto(pert.vigente.texto).length : 0;
  const estadoPert = pert.cerrada
    ? "Entregadas · lista cerrada"
    : pert.vigente
      ? `${nCosas} ${nCosas === 1 ? "cosa" : "cosas"}${soloLectura ? " · falta la entrega" : ""}`
      : "Sin lista";

  const lista = [...regs].sort(
    (a, b) => Date.parse(b.horaControl) - Date.parse(a.horaControl) || (b.recibidoEn ?? "~").localeCompare(a.recibidoEn ?? "~")
  );

  const confirmarAnular = async () => {
    if (!anulando) return;
    const borrador = armarAnulacion(anulando, paciente.cama, motivo);
    const v = validar(borrador, new Date(), c);
    if (v.tipo === "RECHAZO") return setErrorAnular(v.motivo);
    await anotar(db, borrador, yo ?? "");
    setAnulando(null);
    setMotivo("");
    setErrorAnular(null);
    alGuardado();
  };

  return (
    <>
      <main className={`t-cuerpo${soloLectura ? "" : " con-pie"}`}>
        <div className="t-cab">
          <button type="button" className="t-volver" onClick={alVolver}><ChevronLeft size={24} aria-hidden /> Camas</button>
          <button type="button" className="t-btn chico" onClick={alResumen}><ClipboardList size={18} aria-hidden /> Resumen</button>
        </div>
        <div>
          <h2 style={{ fontSize: 26, fontWeight: 800 }}>Cama <span className="mono">{paciente.cama}</span></h2>
          {nombre && <p className="t-nombre">{nombre}</p>}
          <p className="ink2">{demografia(paciente)} · ingreso {cuando(paciente.ingreso, ahora)}</p>
        </div>
        {soloLectura && <div className="t-aviso warn">Este paciente ya no aparece en el censo: sus registros son de solo lectura.</div>}

        <button type="button" className="t-fila t-fila-pert" onClick={alPertenencias}>
          <span className="t-fila-pert-txt">
            <Briefcase size={20} aria-hidden /> <b>Pertenencias</b> <span className="muted">{estadoPert}</span>
          </span>
          <ChevronRight size={20} aria-hidden />
        </button>

        {!soloLectura && (
          <div className="t-casillas">
            <Casilla
              paciente={paciente} tipo="TEMPERATURA" titulo="Temperatura" unidad="°C" enlace="Otra hora"
              datos={datos} yo={yo} db={db} enfocar alGuardado={alGuardado}
              alOtraHora={() => alAnotar("TEMPERATURA", null)}
            />
            <Casilla
              paciente={paciente} tipo="PERDIDA" clase="DIURESIS" titulo="Diuresis" unidad="mL" enlace="Otra hora / sin medir"
              datos={datos} yo={yo} db={db} alGuardado={alGuardado}
              alOtraHora={() => alAnotar("PERDIDA", null, "DIURESIS")}
            />
          </div>
        )}

        {rechazados.length > 0 && (
          <section className="t-tarjeta t-rechazos" aria-label="No se guardaron">
            <h3 className="t-titulo-sec" style={{ color: "var(--crit-ink)" }}>No se guardaron</h3>
            <div className="t-lista">
              {rechazados.map((x) => (
                <div className="t-item" key={x.id}>
                  <div className="t-item-fila">
                    <span className="t-item-hora">{x.registro ? hhmm(x.registro.horaControl) : "--:--"}</span>
                    <span className="t-item-valor">{x.registro ? valorRegistro(x.registro) : "Registro"}</span>
                  </div>
                  <div className="t-item-meta">{motivoRechazo(x.motivo)} No suma ni aparece en la curva.</div>
                </div>
              ))}
            </div>
          </section>
        )}

        <div className="t-totales">
          <Total titulo="Turno" rango={`${hhmm(turno.inicio)} a ${hhmm(turno.fin)}`} suma={tm.t.turno} tm={tm} />
          <Total titulo="24 horas" rango={`${hhmm(dia.inicio)} a ${hhmm(dia.fin)} del día siguiente`} suma={tm.t.dia} tm={tm} />
          <Total titulo="Desde el ingreso" rango={cuando(paciente.ingreso, ahora)} suma={tm.t.ingreso} tm={tm} />
        </div>

        <section className="t-tarjeta t-sec-curva" aria-label="Curva de temperatura">
          <h3 className="t-titulo-sec" style={{ marginBottom: 6 }}>Temperatura °C</h3>
          <Curva regs={regs} ingreso={paciente.ingreso} ahora={ahora} config={c} />
        </section>

        <section className="t-tarjeta" aria-label="Anotaciones">
          <h3 className="t-titulo-sec">Anotaciones</h3>
          {lista.length === 0 && <p className="muted" style={{ marginTop: 8 }}>Aún no hay nada anotado.</p>}
          <div className="t-lista">
            {lista.map((r) => {
              const vigente = vig.has(r.id);
              const reemplazo = regs.find((o) => o.corrige === r.id && vig.has(o.id)) ?? regs.find((o) => o.corrige === r.id);
              const corregido = r.corrige ? porId.get(r.corrige) : undefined;
              let valor = valorRegistro(r);
              let nota = "";
              if (r.anulado) {
                valor = `Anulación${corregido ? ` de ${valorRegistro(corregido)}` : ""}`;
                nota = r.motivo ? `Motivo: ${r.motivo}` : "";
              } else if (!vigente) {
                nota = reemplazo?.anulado ? "Anulado" : "Reemplazado por una corrección";
              } else if (r.corrige) {
                nota = corregido ? `Corrige ${valorRegistro(corregido)}` : "Corrección";
              }
              return (
                <div className={`t-item${!vigente && !r.anulado ? " viejo" : ""}`} key={r.id}>
                  <div className="t-item-fila">
                    <span className="t-item-hora">{hhmm(r.horaControl)}</span>
                    <span className="t-item-valor">{valor}</span>
                    {datos.porSubir.has(r.id) && <span className="t-pendiente">por subir</span>}
                    {r.revisar && <span className="t-revisar">revisar</span>}
                  </div>
                  <div className="t-item-meta">
                    {cuando(r.horaControl, ahora)} · {autorCorto(r.autor, yo)}
                    {r.recibidoEn ? ` · recibido ${hhmm(r.recibidoEn)}` : ""}
                    {nota ? ` · ${nota}` : ""}
                    {r.obs ? ` · ${r.obs}` : ""}
                  </div>
                  {vigente && !r.anulado && !soloLectura && (
                    <div className="t-item-acciones">
                      <button type="button" className="t-btn chico" onClick={() => alAnotar(r.tipo, r)}>Corregir</button>
                      <button type="button" className="t-btn chico peligro" onClick={() => { setAnulando(r); setMotivo(""); setErrorAnular(null); }}>Anular</button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      </main>

      {!soloLectura && (
        <div className="t-pie">
          <div className="t-pie-in" style={{ gridTemplateColumns: "1fr" }}>
            <button type="button" className="t-btn prim" {...(otrasClases.length === 1 ? {} : { "aria-haspopup": "dialog" as const })} onClick={() => (otrasClases.length === 1 ? alAnotar("PERDIDA", null, otrasClases[0]) : setOtras(true))}>
              <Droplet size={22} aria-hidden /> {otrasClases.length === 1 ? "Otra pérdida" : "Otras pérdidas"}
            </button>
          </div>
        </div>
      )}

      {otras && (
        <div className="t-velo" onClick={() => setOtras(false)}>
          <section className="t-dialogo t-hoja" role="dialog" aria-modal="true" aria-labelledby="titulo-otras" onClick={(e) => e.stopPropagation()}>
            <div className="t-asa" aria-hidden />
            <h3 id="titulo-otras">Otras pérdidas</h3>
            <div className="t-filas">
              {otrasClases.map((c) => (
                <button key={c} type="button" className="t-fila" onClick={() => { setOtras(false); alAnotar("PERDIDA", null, c); }}>
                  <b>{NOMBRE_CLASE[c]}</b><ChevronRight size={20} aria-hidden />
                </button>
              ))}
            </div>
            <button type="button" className="t-btn" onClick={() => setOtras(false)}>Cancelar</button>
          </section>
        </div>
      )}

      {anulando && (
        <div className="t-velo" role="dialog" aria-modal="true" aria-labelledby="titulo-anular">
          <div className="t-dialogo">
            <h3 id="titulo-anular">Anular {valorRegistro(anulando)} de las {hhmm(anulando.horaControl)}</h3>
            {nombre && <p className="t-nombre">{nombre}</p>}
            <p className="ink2">El registro queda en el historial con tu nombre y deja de sumar.</p>
            <div className="t-campo">
              <label htmlFor="motivo">Motivo (corto)</label>
              <input id="motivo" maxLength={60} value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Ej.: cama equivocada" autoFocus />
            </div>
            {errorAnular && <div className="t-aviso crit" role="alert">{errorAnular}</div>}
            <div className="t-dialogo-botones">
              <button type="button" className="t-btn" onClick={() => setAnulando(null)}>Volver</button>
              <button type="button" className="t-btn prim" style={{ background: "var(--crit)", borderColor: "var(--crit)", color: "#fff" }}
                disabled={motivo.trim() === ""} onClick={() => void confirmarAnular()}>Anular</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
