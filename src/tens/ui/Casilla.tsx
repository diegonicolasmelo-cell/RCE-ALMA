/**
 * Casilla directa de la ficha del paciente: anota Temperatura o Diuresis con la hora de ahora,
 * sin pasar por la pantalla Anotar. Usa las mismas reglas que Anotar (`anotacion.ts`): mismos
 * rechazos, mismas confirmaciones (fuera de rango, doble anotación R24) y el mismo guardado local.
 * Para otra hora o una pérdida «sin medir» queda el enlace que abre Anotar con ese tipo y clase.
 */

import { useEffect, useRef, useState } from "react";
import type { ClasePerdida, PacienteTens, RegistroTens } from "../core";
import type { BaseTens, BorradorTens } from "../datos/db";
import { anotar } from "../datos/db";
import { ERROR_GUARDAR, armarBorrador, revisarBorrador, textoDoble } from "./anotacion";
import type { DatosTens } from "./formato";
import { hhmm, valorRegistro } from "./formato";

interface Props {
  paciente: PacienteTens;
  tipo: "TEMPERATURA" | "PERDIDA";
  /** Clase de la pérdida (la casilla de pérdida es la de Diuresis). */
  clase?: ClasePerdida;
  /** Nombre de la casilla (también su etiqueta accesible) y su unidad, que no se pasa a mayúsculas. */
  titulo: string;
  unidad: string;
  enlace: string;
  datos: DatosTens;
  yo: string | null;
  db: BaseTens;
  enfocar?: boolean;
  alGuardado: () => void;
  alOtraHora: () => void;
}

export function Casilla({ paciente, tipo, clase = "DIURESIS", titulo, unidad, enlace, datos, yo, db, enfocar = false, alGuardado, alOtraHora }: Props) {
  const esTemp = tipo === "TEMPERATURA";
  const id = esTemp ? "casilla-temp" : "casilla-diuresis";
  const [valor, setValor] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [confirmar, setConfirmar] = useState<{ avisos: string[]; doble: RegistroTens | null; borrador: BorradorTens } | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [hecho, setHecho] = useState<string | null>(null);
  const campo = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (enfocar) campo.current?.focus();
  }, [enfocar]);

  useEffect(() => {
    if (!hecho) return;
    const t = setTimeout(() => setHecho(null), 5000);
    return () => clearTimeout(t);
  }, [hecho]);

  const cambiar = (texto: string) => {
    setError(null);
    setConfirmar(null);
    setHecho(null);
    setValor(esTemp ? texto.replace(/[^\d.,]/g, "").slice(0, 4) : texto.replace(/\D/g, "").slice(0, 5));
  };

  const guardar = async (b: BorradorTens) => {
    setGuardando(true);
    try {
      const r = await anotar(db, b, yo ?? "");
      setValor("");
      setConfirmar(null);
      setHecho(`Guardado: ${valorRegistro(r)} a las ${hhmm(r.horaControl)}.`);
      alGuardado();
    } catch {
      setError(ERROR_GUARDAR);
    } finally {
      setGuardando(false);
    }
  };

  const intentar = () => {
    if (guardando) return;
    setHecho(null);
    const b = armarBorrador({
      paciente, tipo, valor, clase, medida: true, noMedida: "", detalle: "", hora: new Date(), obs: null, corrige: null
    });
    if (typeof b === "string") return setError(b);
    const r = revisarBorrador(b, datos, yo);
    if (r.tipo === "ERROR") return setError(r.motivo);
    if (r.tipo === "CONFIRMAR") return setConfirmar({ avisos: r.avisos, doble: r.doble, borrador: r.borrador });
    void guardar(r.borrador);
  };

  return (
    <section className="t-tarjeta t-casilla" aria-label={`${titulo} ${unidad}`}>
      <label htmlFor={id} className="t-titulo-sec">{titulo} <span className="t-unidad">{unidad}</span></label>
      <form className="t-casilla-fila" onSubmit={(e) => { e.preventDefault(); intentar(); }}>
        <input
          ref={campo}
          id={id}
          type="text"
          inputMode={esTemp ? "decimal" : "numeric"}
          enterKeyHint="done"
          autoComplete="off"
          placeholder={esTemp ? "37,0" : "0"}
          value={valor}
          onChange={(e) => cambiar(e.target.value)}
          aria-invalid={error !== null}
          aria-describedby={error ? `${id}-error` : undefined}
        />
        <button type="submit" className="t-btn prim" disabled={valor.trim() === "" || guardando || confirmar !== null}>
          {guardando ? "Guardando…" : "Guardar"}
        </button>
      </form>
      {error && <div id={`${id}-error`} className="t-aviso crit" role="alert">{error}</div>}
      {confirmar && (
        <div className="t-aviso warn t-casilla-confirmar" role="group" aria-label="Revisa antes de guardar">
          <ul>
            {confirmar.doble && <li>{textoDoble(confirmar.doble, yo)}</li>}
            {confirmar.avisos.map((a) => <li key={a}>{a}</li>)}
          </ul>
          <div className="t-dialogo-botones">
            <button type="button" className="t-btn" onClick={() => { setConfirmar(null); campo.current?.focus(); }}>Revisar</button>
            <button type="button" className="t-btn prim" disabled={guardando} onClick={() => void guardar(confirmar.borrador)}>
              {confirmar.doble ? "Sí, es otra" : "Sí, guardar"}
            </button>
          </div>
        </div>
      )}
      {hecho && <div className="t-aviso info" role="status">{hecho}</div>}
      <button type="button" className="t-enlace" onClick={alOtraHora}>{enlace}</button>
    </section>
  );
}
