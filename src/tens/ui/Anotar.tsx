/**
 * Anotar una temperatura o una pérdida (también corregir: la misma pantalla precargada, R12).
 * Teclado numérico propio, hora por defecto ahora y editable, clase, «medida en mL / sin medir»,
 * aviso de doble anotación (R24) y confirmación de valores fuera de rango (R10, R11).
 */

import { useState } from "react";
import { ChevronLeft, Delete } from "lucide-react";
import { CLASES_PERDIDA, posibleDoble, validar } from "../core";
import type { ClasePerdida, PacienteTens, RegistroTens } from "../core";
import type { BaseTens, BorradorTens } from "../datos/db";
import { anotar } from "../datos/db";
import type { DatosTens } from "./formato";
import { NOMBRE_CLASE, autorCorto, hhmm, temp, valorRegistro } from "./formato";

interface Props {
  paciente: PacienteTens;
  tipo: "TEMPERATURA" | "PERDIDA";
  corrige: RegistroTens | null;
  datos: DatosTens;
  yo: string | null;
  db: BaseTens;
  alVolver: () => void;
  alGuardado: () => void;
}

const RAPIDAS = ["Escasa", "Moderada", "Abundante", "Líquida"];

/** «HH:MM» en la fecha de `base`; si queda en el futuro respecto de `ahora`, el día anterior. */
function resolverHora(texto: string, base: Date, ahora: Date): Date | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(texto);
  if (!m) return null;
  const d = new Date(base.getFullYear(), base.getMonth(), base.getDate(), Number(m[1]), Number(m[2]), 0, 0);
  if (d.getTime() > ahora.getTime()) d.setDate(d.getDate() - 1);
  return d;
}

export function Anotar({ paciente, tipo, corrige, datos, yo, db, alVolver, alGuardado }: Props) {
  const esTemp = tipo === "TEMPERATURA";
  const [valor, setValor] = useState(() => {
    if (!corrige) return "";
    if (esTemp) return corrige.tempC !== null ? temp(corrige.tempC) : "";
    return corrige.ml !== null ? String(corrige.ml) : "";
  });
  const [clase, setClase] = useState<ClasePerdida>(corrige?.clase ?? "DIURESIS");
  const [medida, setMedida] = useState(!(corrige?.noMedida));
  const [noMedida, setNoMedida] = useState(corrige?.noMedida ?? "");
  const [base, setBase] = useState(() => (corrige ? new Date(corrige.horaControl) : new Date()));
  const [hora, setHora] = useState(() => hhmm(corrige ? new Date(corrige.horaControl) : new Date()));
  const [conObs, setConObs] = useState(Boolean(corrige?.obs));
  const [obs, setObs] = useState(corrige?.obs ?? "");
  const [error, setError] = useState<string | null>(null);
  const [confirmar, setConfirmar] = useState<{ avisos: string[]; doble: RegistroTens | null; borrador: BorradorTens } | null>(null);
  const [guardando, setGuardando] = useState(false);

  const tecla = (k: string) => {
    setError(null);
    if (k === "borrar") return setValor((v) => v.slice(0, -1));
    setValor((v) => {
      if (esTemp) {
        if (k === ",") return v.includes(",") || v === "" ? v : v + ",";
        const [ent = "", dec] = v.split(",");
        if (dec !== undefined) return dec.length >= 1 ? v : v + k;
        return ent.length >= 2 ? v : v + k;
      }
      if (k === ",") return v;
      if (v === "" && k === "0") return v;
      return v.length >= 5 ? v : v + k;
    });
  };

  const armar = (): BorradorTens | string => {
    const ahora = new Date();
    const h = resolverHora(hora, base, ahora);
    if (!h) return "La hora no es válida.";
    const comun = {
      pid: paciente.pid,
      cama: paciente.cama,
      horaControl: h.toISOString(),
      obs: conObs && obs.trim() !== "" ? obs.trim() : null,
      corrige: corrige?.id ?? null,
      anulado: false,
      motivo: null
    };
    if (esTemp) {
      if (valor === "") return "Anota la temperatura.";
      return { ...comun, tipo: "TEMPERATURA", tempC: Number(valor.replace(",", ".")), clase: null, ml: null, noMedida: null };
    }
    if (medida) {
      if (valor === "") return "Anota los mL.";
      return { ...comun, tipo: "PERDIDA", tempC: null, clase, ml: Number(valor), noMedida: null };
    }
    if (noMedida.trim() === "") return "Describe la cantidad o el aspecto.";
    return { ...comun, tipo: "PERDIDA", tempC: null, clase, ml: null, noMedida: noMedida.trim() };
  };

  const guardar = async (b: BorradorTens) => {
    setGuardando(true);
    try {
      await anotar(db, b, yo ?? "");
      alGuardado();
    } catch {
      setError("No se pudo guardar en el teléfono. Intenta de nuevo.");
      setGuardando(false);
    }
  };

  const intentar = () => {
    const b = armar();
    if (typeof b === "string") return setError(b);
    const v = validar(b, new Date(), datos.config);
    if (v.tipo === "RECHAZO") return setError(v.motivo);
    const avisos = v.tipo === "CONFIRMAR" ? v.avisos : [];
    const doble = !esTemp && !corrige ? posibleDoble(datos.registros, b, yo ?? "", datos.config) : null;
    if (avisos.length > 0 || doble) return setConfirmar({ avisos, doble, borrador: b });
    void guardar(b);
  };

  const titulo = `${corrige ? "Corregir" : esTemp ? "Temperatura" : "Pérdida"} · Cama ${paciente.cama}`;
  const listo = esTemp || medida ? valor !== "" : noMedida.trim() !== "";

  return (
    <>
      <main className="t-cuerpo con-pie">
        <div className="t-cab">
          <button type="button" className="t-volver" onClick={alVolver}><ChevronLeft size={24} aria-hidden /> Cancelar</button>
        </div>
        <h2 style={{ fontSize: 22, fontWeight: 800 }}>{titulo}</h2>
        {corrige && <p className="ink2">Reemplaza: {valorRegistro(corrige)} de las {hhmm(corrige.horaControl)}</p>}

        {!esTemp && (
          <>
            <div className="t-clases" role="group" aria-label="Clase de pérdida">
              {CLASES_PERDIDA.map((c) => (
                <button key={c} type="button" className="t-opcion" aria-pressed={clase === c} onClick={() => setClase(c)}>
                  {NOMBRE_CLASE[c]}
                </button>
              ))}
            </div>
            <div className="t-conmutador" role="group" aria-label="Cómo se registra">
              <button type="button" aria-pressed={medida} onClick={() => { setMedida(true); setError(null); }}>Medida en mL</button>
              <button type="button" aria-pressed={!medida} onClick={() => { setMedida(false); setError(null); }}>Sin medir</button>
            </div>
          </>
        )}

        <div className="t-hora">
          <label htmlFor="hora" style={{ fontWeight: 700, color: "var(--ink-2)" }}>Hora</label>
          <input id="hora" type="time" value={hora} onChange={(e) => { setHora(e.target.value); setError(null); }} required />
          <button type="button" className="t-btn chico" onClick={() => { const n = new Date(); setBase(n); setHora(hhmm(n)); }}>Ahora</button>
        </div>

        {esTemp || medida ? (
          <>
            <div className="t-pantalla" aria-live="polite" aria-label="Valor">
              <b className={valor === "" ? "vacio" : ""}>{valor === "" ? (esTemp ? "--,-" : "0") : valor}</b>
              <span>{esTemp ? "°C" : "mL"}</span>
            </div>
            <div className="t-teclado">
              {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((k) => (
                <button key={k} type="button" onClick={() => tecla(k)}>{k}</button>
              ))}
              <button type="button" onClick={() => tecla(",")} disabled={!esTemp} aria-label="coma">,</button>
              <button type="button" onClick={() => tecla("0")}>0</button>
              <button type="button" onClick={() => tecla("borrar")} aria-label="Borrar"><Delete size={26} aria-hidden /></button>
            </div>
          </>
        ) : (
          <div className="t-campo">
            <label htmlFor="nomedida">Cantidad o aspecto (no se suma)</label>
            <div className="t-rapidas">
              {RAPIDAS.map((r) => (
                <button key={r} type="button" className="t-opcion" style={{ padding: "0 14px" }}
                  aria-pressed={noMedida === r} onClick={() => setNoMedida(r)}>{r}</button>
              ))}
            </div>
            <input id="nomedida" maxLength={60} value={noMedida} onChange={(e) => setNoMedida(e.target.value)} placeholder="Ej.: abundante, líquida" />
          </div>
        )}

        {conObs ? (
          <div className="t-campo">
            <label htmlFor="obs">Observación (sin datos que identifiquen al paciente)</label>
            <input id="obs" maxLength={140} value={obs} onChange={(e) => setObs(e.target.value)} />
          </div>
        ) : (
          <button type="button" className="t-btn chico" style={{ alignSelf: "flex-start" }} onClick={() => setConObs(true)}>+ Observación</button>
        )}

        {error && <div className="t-aviso crit" role="alert">{error}</div>}
      </main>

      <div className="t-pie">
        <div className="t-pie-in" style={{ gridTemplateColumns: "1fr" }}>
          <button type="button" className="t-btn prim" disabled={!listo || guardando} onClick={intentar}>
            {guardando ? "Guardando…" : corrige ? "Guardar corrección" : "Guardar"}
          </button>
        </div>
      </div>

      {confirmar && (
        <div className="t-velo" role="dialog" aria-modal="true" aria-labelledby="titulo-confirmar">
          <div className="t-dialogo">
            <h3 id="titulo-confirmar">Revisa antes de guardar</h3>
            <ul>
              {confirmar.doble && (
                <li>
                  {autorCorto(confirmar.doble.autor, yo)} anotó {valorRegistro(confirmar.doble)} a las {hhmm(confirmar.doble.horaControl)} en
                  este paciente. ¿Es otra pérdida?
                </li>
              )}
              {confirmar.avisos.map((a) => <li key={a}>{a}</li>)}
            </ul>
            <div className="t-dialogo-botones">
              <button type="button" className="t-btn" onClick={() => setConfirmar(null)}>Revisar</button>
              <button type="button" className="t-btn prim" disabled={guardando}
                onClick={() => { const b = confirmar.borrador; setConfirmar(null); void guardar(b); }}>
                {confirmar.doble ? "Sí, es otra" : "Sí, guardar"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
