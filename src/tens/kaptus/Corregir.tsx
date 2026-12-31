/** Corregir un registro (R12), en la ventana flotante de Kaptus. Agrega uno nuevo que reemplaza al vigente, con las reglas de `anotacion.ts`. */

import { useRef, useState } from "react";
import { casillaNumerica } from "../../celular/TecladoPropio";
import { MAX_DETALLE } from "../core";
import type { PacienteTens, RegistroTens } from "../core";
import type { BaseTens, BorradorTens } from "../datos/db";
import { anotar } from "../datos/db";
import { ERROR_GUARDAR, RAPIDAS, armarBorrador, horaNoPermitida, resolverCorreccion, revisarBorrador } from "../ui/anotacion";
import type { DatosTens } from "../ui/formato";
import { NOMBRE_CLASE, cuando, hhmm, temp, valorRegistro } from "../ui/formato";
import { Dialogo } from "./Dialogo";

interface Props { r: RegistroTens; paciente: PacienteTens; datos: DatosTens; yo: string | null; db: BaseTens; alCerrar: () => void; alGuardado: () => void }

export function Corregir({ r, paciente, datos, yo, db, alCerrar, alGuardado }: Props) {
  const esTemp = r.tipo === "TEMPERATURA";
  const clase = r.clase ?? "DIURESIS";
  const [valor, setValor] = useState(esTemp ? (r.tempC !== null ? temp(r.tempC) : "") : r.ml !== null ? String(r.ml) : "");
  const [medida, setMedida] = useState(!r.noMedida);
  const [noMedida, setNoMedida] = useState(r.noMedida ?? "");
  const [detalle, setDetalle] = useState(r.detalle ?? "");
  const [hora, setHora] = useState(hhmm(r.horaControl));
  const [obs, setObs] = useState(r.obs ?? "");
  const [error, setError] = useState<string | null>(null);
  const [confirmar, setConfirmar] = useState<{ avisos: string[]; borrador: BorradorTens } | null>(null);
  const enCurso = useRef(false);
  const mide = esTemp || clase === "OTRA" || medida;

  const guardar = async (b: BorradorTens) => {
    if (enCurso.current) return;
    enCurso.current = true;
    try {
      await anotar(db, b, yo ?? "");
      alGuardado();
    } catch {
      enCurso.current = false;
      setConfirmar(null);
      setError(ERROR_GUARDAR);
    }
  };
  const resolver = (): Date | null => resolverCorreccion(hora, new Date(r.horaControl), new Date(), datos.config);
  const horaFinal = resolver();
  const noPermitida = horaFinal && horaNoPermitida(horaFinal, new Date(r.horaControl), new Date(), paciente.ingreso, datos.config);
  const intentar = () => {
    const h = resolver();
    if (!h) return setError("La hora no es válida.");
    const noVale = horaNoPermitida(h, new Date(r.horaControl), new Date(), paciente.ingreso, datos.config);
    if (noVale) return setError(noVale);
    const b = armarBorrador({ paciente, tipo: r.tipo, valor, clase, medida, noMedida, detalle, hora: h, obs, corrige: r });
    if (typeof b === "string") return setError(b);
    const v = revisarBorrador(b, datos, yo);
    if (v.tipo === "ERROR") return setError(v.motivo);
    if (v.tipo === "CONFIRMAR") return setConfirmar({ avisos: v.avisos, borrador: v.borrador });
    void guardar(v.borrador);
  };

  if (confirmar) {
    return (
      <Dialogo titulo="Revisa antes de guardar" alCerrar={() => setConfirmar(null)} botones={<>
        <button type="button" className="btn" onClick={() => setConfirmar(null)}>Revisar</button>
        <button type="button" className="btn primary" onClick={() => void guardar(confirmar.borrador)}>Sí, guardar</button>
      </>}>
        <ul style={{ margin: 0, paddingLeft: 18 }}>{confirmar.avisos.map((a) => <li key={a}>{a}</li>)}</ul>
      </Dialogo>
    );
  }
  return (
    <Dialogo titulo={`Corregir · Cama ${paciente.cama}`} alCerrar={alCerrar} botones={<>
      <button type="button" className="btn" onClick={alCerrar}>Cancelar</button>
      <button type="button" className="btn primary" onClick={intentar}>Guardar corrección</button>
    </>}>
      <p className="small ink2" style={{ margin: 0 }}>Reemplaza: <b>{valorRegistro(r)}</b> de las {hhmm(r.horaControl)}. El anterior queda en el historial.</p>
      <div className="hoja-simple"><section aria-label="Corrección">
        <div className="fila"><label className="et" htmlFor="cor-hora">Hora del control{horaFinal && <span className="ayuda">{noPermitida ?? `Se guarda: ${cuando(horaFinal.toISOString(), new Date())}`}</span>}</label><input id="cor-hora" type="time" value={hora} onChange={(e) => { setError(null); setHora(e.target.value); }} /></div>
        {clase === "OTRA" && !esTemp && <div className="fila bar"><label className="et" htmlFor="cor-detalle">¿Qué pérdida es?</label><input id="cor-detalle" className="texto" maxLength={MAX_DETALLE} value={detalle} onChange={(e) => { setError(null); setDetalle(e.target.value); }} /></div>}
        {mide && <div className="fila">
          <label className="et" htmlFor="cor-valor">{esTemp ? "Temperatura" : clase === "OTRA" ? "Cantidad" : NOMBRE_CLASE[clase]} <span className="u">{esTemp ? "°C" : "mL"}</span></label>
          <input id="cor-valor" className="num" {...casillaNumerica(esTemp)} autoComplete="off" value={valor} onChange={(e) => { setError(null); setValor(esTemp ? e.target.value.replace(/[^\d.,]/g, "").slice(0, 4) : e.target.value.replace(/\D/g, "").slice(0, 5)); }} />
        </div>}
        {!esTemp && clase !== "OTRA" && <div className="fila bar">
          <div className="sw" role="group" aria-label="Cómo se anota">
            <button type="button" aria-pressed={medida} onClick={() => setMedida(true)}>Medida en mL</button>
            <button type="button" aria-pressed={!medida} onClick={() => setMedida(false)}>Sin medir</button>
          </div>
          {!medida && <>
            <div className="ops txt">{RAPIDAS.map((x) => <button key={x} type="button" aria-pressed={noMedida === x} onClick={() => setNoMedida(x)}>{x}</button>)}</div>
            <input className="texto" aria-label="Cantidad o aspecto" maxLength={60} value={noMedida} onChange={(e) => setNoMedida(e.target.value)} />
          </>}
        </div>}
        <div className="fila bar"><label className="et" htmlFor="cor-obs">Observación</label><input id="cor-obs" className="texto" maxLength={140} value={obs} onChange={(e) => { setError(null); setObs(e.target.value); }} placeholder="Opcional · sin nombre ni RUT" /></div>
      </section></div>
      {error && <div className="notice crit" role="alert">{error}</div>}
    </Dialogo>
  );
}
