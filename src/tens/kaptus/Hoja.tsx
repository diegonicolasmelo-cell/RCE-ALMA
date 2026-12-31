/**
 * «Hoja de registro» del paciente, como la de Kaptus: toda la estadía, una columna por control y la firma al final. Al tocar la
 * hora se ve quién anotó y se corrige o anula sobre el vigente (R12). Fuera del censo: solo lectura (R19).
 */

import { useRef, useState } from "react";
import { bloqueAlma, minutoDe, noIncluidos, pareceRut, sabana, textoVacio, validar, vigentes } from "../core";
import type { PacienteTens, RegistroTens } from "../core";
import type { BaseTens } from "../datos/db";
import { anotar } from "../datos/db";
import { ERROR_GUARDAR, armarAnulacion } from "../ui/anotacion";
import type { DatosTens } from "../ui/formato";
import { autorCorto, cuando, hhmm, motivoRechazo, valorRegistro } from "../ui/formato";
import { armarResumen, observacionesDe, textoHasta } from "../ui/textoResumen";
import { Corregir } from "./Corregir";
import { Dialogo } from "./Dialogo";
import { TablaHoja } from "./TablaHoja";

interface Props { paciente: PacienteTens; datos: DatosTens; ahora: Date; yo: string | null; db: BaseTens; alGuardado: () => void }

const minuto = (r: RegistroTens): number => minutoDe(new Date(r.horaControl));

export function Hoja({ paciente, datos, ahora, yo, db, alGuardado }: Props) {
  /** El control que se mira: su minuto. */
  const [mirando, setMirando] = useState<number | null>(null);
  const [corrigiendo, setCorrigiendo] = useState<RegistroTens | null>(null);
  const [anulando, setAnulando] = useState<RegistroTens | null>(null);
  const [motivo, setMotivo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const enCurso = useRef(false);

  const regs = datos.registros.filter((r) => r.pid === paciente.pid);
  const vig = new Set(vigentes(regs).map((r) => r.id));
  const porId = new Map(regs.map((r) => [r.id, r]));
  const lista = [...regs].sort((a, b) => Date.parse(b.horaControl) - Date.parse(a.horaControl) || (b.recibidoEn ?? "~").localeCompare(a.recibidoEn ?? "~"));
  const incluidos = lista.filter((r) => vig.has(r.id) && !r.anulado && !r.revisar && Date.parse(r.horaControl) >= Date.parse(paciente.ingreso));
  const estadia = bloqueAlma(datos.registros, [], paciente, { inicio: new Date(0), fin: new Date(8.64e15) });
  const hoja = sabana(estadia, observacionesDe(datos, paciente, estadia));
  const resumen = armarResumen(datos, paciente, ahora);
  const rechazados = datos.rechazados.filter((x) => x.registro?.pid === paciente.pid);
  const firmas = new Map<number, string>();
  for (const m of new Set(incluidos.map(minuto))) firmas.set(m, [...new Set(incluidos.filter((r) => minuto(r) === m).map((r) => autorCorto(r.autor, yo)))].join(", "));

  const anular = async () => {
    if (!anulando || enCurso.current) return;
    if (pareceRut(motivo)) return setError("El motivo parece traer un RUT: quítalo para poder anular.");
    const b = armarAnulacion(anulando, paciente.cama, motivo);
    const v = validar(b, new Date(), datos.config);
    if (v.tipo === "RECHAZO") return setError(v.motivo);
    enCurso.current = true;
    try {
      await anotar(db, b, yo ?? "");
    } catch {
      return setError(ERROR_GUARDAR);
    } finally {
      enCurso.current = false;
    }
    setAnulando(null);
    setMirando(null);
    alGuardado();
  };

  const fichas = (registros: readonly RegistroTens[]) => registros.map((r) => {
    const vigente = vig.has(r.id);
    const reemplazo = regs.find((o) => o.corrige === r.id && vig.has(o.id)) ?? regs.find((o) => o.corrige === r.id);
    const corregido = r.corrige ? porId.get(r.corrige) : undefined;
    const de = corregido ? ` ${valorRegistro(corregido)}` : "";
    const nota = r.anulado ? (r.motivo ? `Motivo: ${r.motivo}` : "")
      : !vigente ? (reemplazo?.anulado ? "Anulado" : "Reemplazado por una corrección")
      : r.corrige ? (corregido ? `Corrige${de}` : "Corrección") : "";
    return (
      <article className="card historia-entrada t-ficha" key={r.id}>
        <div className="small muted">{autorCorto(r.autor, yo)} · {cuando(r.horaControl, ahora)}{r.recibidoEn ? ` · recibido ${hhmm(r.recibidoEn)}` : ""}</div>
        <div className="row">
          <b className={!vigente && !r.anulado ? "t-viejo" : undefined}>{r.anulado ? `Anulación${corregido ? ` de${de}` : ""}` : valorRegistro(r)}</b>
          {datos.porSubir.has(r.id) && <span className="pill warn">por subir</span>}
          {r.revisar && <span className="pill crit">revisar</span>}
        </div>
        {(nota || r.obs) && <div className="small ink2">{[nota, r.obs].filter(Boolean).join(" · ")}</div>}
        {vigente && !r.anulado && paciente.ocupando && (
          <div className="row" style={{ marginTop: 6 }}>
            <button type="button" className="btn sm" onClick={() => setCorrigiendo(r)}>Corregir</button>
            <button type="button" className="btn sm" style={{ color: "var(--crit-ink)" }} onClick={() => { setAnulando(r); setMotivo(""); setError(null); }}>Anular</button>
          </div>
        )}
      </article>
    );
  });

  return (
    <>
      {rechazados.length > 0 && (
        <div className="notice crit" role="alert" aria-label="No se guardaron" style={{ margin: 10 }}>
          <b>No se guardaron</b>
          {rechazados.map((x) => <div key={x.id}>{x.registro ? `${hhmm(x.registro.horaControl)} ${valorRegistro(x.registro)}` : "Registro"}: {motivoRechazo(x.motivo)}</div>)}
        </div>
      )}
      {noIncluidos(estadia).map((x) => <div key={x} className="notice warn small" style={{ margin: 10 }}>{x}</div>)}
      {hoja.horas.length > 0 ? (
        <>
          <TablaHoja s={hoja} titulo="Hoja de registro" firmas={firmas} porSubir={new Set(incluidos.filter((r) => datos.porSubir.has(r.id)).map(minuto))} alTocar={setMirando} />
          <p className="small muted" style={{ margin: 0, padding: "6px 14px" }}>«--» sin dato · Toca la hora para ver quién anotó{paciente.ocupando ? ", corregir o anular" : ""} · La línea gruesa separa los días.</p>
        </>
      ) : <p className="consulta-vacia" role="status">{textoVacio("controles", resumen.incompleto)}</p>}
      <p className="small muted" style={{ margin: 0, padding: "0 14px 8px" }}>{textoHasta(resumen)}{resumen.incompleto && <b style={{ color: "var(--warn-ink)" }}> · Puede estar incompleto</b>}</p>
      {lista.length > 0 && <details className="sv-otros t-todo"><summary>Todo lo anotado, con correcciones y anulaciones ({lista.length})</summary><div className="stack" style={{ gap: 8 }}>{fichas(lista)}</div></details>}

      {mirando !== null && !corrigiendo && !anulando && (
        <Dialogo titulo={`Control de las ${hhmm(new Date(mirando * 60_000))} · Cama ${paciente.cama}`} alCerrar={() => setMirando(null)}>{fichas(lista.filter((r) => minuto(r) === mirando))}</Dialogo>
      )}
      {corrigiendo && <Corregir r={corrigiendo} paciente={paciente} datos={datos} yo={yo} db={db} alCerrar={() => setCorrigiendo(null)} alGuardado={() => { setCorrigiendo(null); setMirando(null); alGuardado(); }} />}
      {anulando && (
        <Dialogo titulo={`Anular ${valorRegistro(anulando)} de las ${hhmm(anulando.horaControl)} · Cama ${paciente.cama}`} alCerrar={() => setAnulando(null)} botones={<>
          <button type="button" className="btn" onClick={() => setAnulando(null)}>Volver</button>
          <button type="button" className="btn danger" disabled={motivo.trim() === ""} onClick={() => void anular()}>Anular</button>
        </>}>
          <p className="small ink2" style={{ margin: 0 }}>El registro queda en el historial con tu nombre y deja de sumar.</p>
          <div className="hoja-simple"><label className="et" htmlFor="motivo">Motivo (corto)</label><input id="motivo" className="texto" maxLength={60} value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Ej.: cama equivocada" /></div>
          {error && <div className="notice crit" role="alert">{error}</div>}
        </Dialogo>
      )}
    </>
  );
}
