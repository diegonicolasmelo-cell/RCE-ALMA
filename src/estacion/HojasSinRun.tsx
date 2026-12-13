import { useState } from "react";
import { fechaCorta, formatearRut, soloLectura } from "@core/index";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { Aviso } from "../celular/componentes";
import { useConexionServidor } from "../datos/conexionServidor";
import type { EstadoHojas } from "./apkDocumento";
import { useClaveUnidad } from "./claveUnidad";
import { TEXTO_EXTRANJERO, revisarRun } from "./hojasApk";
import type { HojaSinRun, ResultadoCompletar } from "./hojasApk";

const dia = (iso: string | undefined): string => {
  const d = new Date(iso ?? "");
  return Number.isNaN(d.getTime()) ? "sin fecha" : d.toLocaleDateString("es-CL", { day: "2-digit", month: "2-digit", year: "numeric" });
};
const estadia = (h: HojaSinRun): string => (h.ep.activo ? `desde el ${dia(h.ep.ingresadoEn)}` : `${dia(h.ep.ingresadoEn)} al ${dia(h.ep.egreso?.en)}`);
const LISTA = { margin: 0, padding: 0, listStyle: "none", display: "grid", gap: 12, maxHeight: 420, overflowY: "auto" } as const;

function textoError(r: Extract<ResultadoCompletar, { ok: false }>): string {
  switch (r.error) {
    case "RUN_INVALIDO": return "Revisa el RUN: el dígito verificador no cuadra.";
    case "OTRA_PERSONA": return "Ese RUN no es de este paciente: no coincide con el que tenía su episodio. No se guardó nada.";
    case "TIENE_RUN": return "Este paciente tiene RUT: su episodio trae la huella de uno. No se puede cerrar como documento extranjero.";
    case "YA_NO_ESTA": return "Esa hoja ya no está pendiente.";
    case "FALTA_BORRAR": return `Primero hay que sacar de la carpeta la hoja equivocada «${r.archivo}»: no se pudo borrar sola. Ciérrala si está abierta, o bórrala a mano, y vuelve a intentarlo.`;
    case "OTRO_RUN": return `Este paciente ya tiene una hoja con otro RUN: «${r.archivo}». No se guardó nada. Compara con la ficha.`;
    case "NO_SE_PUDO": return "No se pudo guardar la hoja en la carpeta. Revisa la carpeta y el permiso, y vuelve a intentarlo.";
  }
}

/** Un botón que deshace algo: pregunta antes. */
function ConPregunta({ texto, pregunta, si, alConfirmar }: { readonly texto: string; readonly pregunta: string; readonly si: string; readonly alConfirmar: () => Promise<void> }) {
  const [abierta, setAbierta] = useState(false);
  if (!abierta) return <button type="button" className="btn sm" onClick={() => setAbierta(true)}>{texto}</button>;
  return (
    <span role="group" aria-label={texto}>
      <b>{pregunta}</b>{" "}
      <button type="button" className="btn sm danger" onClick={() => { setAbierta(false); void alConfirmar(); }}>{si}</button>{" "}
      <button type="button" className="btn sm" onClick={() => setAbierta(false)}>No</button>
    </span>
  );
}

/** Termina UNA hoja: se escribe el RUN (o se declara documento extranjero), se revisa junto a la cama y las fechas, y recién ahí se guarda. */
function Completar({ h, hojas }: { readonly h: HojaSinRun; readonly hojas: EstadoHojas }) {
  const clave = useClaveUnidad();
  const [run, setRun] = useState("");
  const [paso, setPaso] = useState<"escribir" | "run" | "extranjero">("escribir");
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<{ readonly texto: string; readonly otroRun: boolean } | null>(null);
  const id = `run-${h.ep.id}`;
  const falla = (r: Extract<ResultadoCompletar, { ok: false }>): void => setError({ texto: textoError(r), otroRun: r.error === "OTRO_RUN" });

  const revisar = async (): Promise<void> => {
    const r = await revisarRun(h.ep, run, clave);
    if (!r.ok) return falla(r);
    setError(null);
    setRun(formatearRut(r.run));
    setPaso("run");
  };
  const guardar = async (): Promise<void> => {
    setGuardando(true);
    const r = await hojas.completar(h.ep.id, paso === "extranjero" ? null : run).catch((): ResultadoCompletar => ({ ok: false, error: "NO_SE_PUDO" }));
    setGuardando(false);
    setPaso("escribir");
    if (!r.ok) falla(r);
  };
  const quitarLaAnterior = async (): Promise<void> => {
    const r = await hojas.corregir(h.ep.id);
    setError(r.queda ? { texto: textoError({ ok: false, error: "FALTA_BORRAR", archivo: r.queda }), otroRun: false } : r.ok ? null : { texto: textoError({ ok: false, error: "NO_SE_PUDO" }), otroRun: false });
  };

  return (
    <>
      {paso !== "escribir" ? (
        <div className="stack" role="group" aria-label={`Confirmar ${h.ep.cama}`} style={{ gap: 6 }}>
          {paso === "run"
            ? <span>¿El RUN <b className="num">{run}</b> es del paciente que estuvo en <b>{h.ep.cama}</b> del {estadia(h)}?</span>
            : <span>¿El paciente de <b>{h.ep.cama}</b> ({estadia(h)}) no tiene RUN? La hoja dirá <b>{TEXTO_EXTRANJERO}</b> y dejará de estar pendiente.</span>}
          {paso === "run" && h.ep.huellaPersona && !clave && <span className="small muted">Este PC no tiene la contraseña de la unidad: no se pudo comparar con el RUN original.</span>}
          <div className="row">
            <button type="button" className="btn sm primary" disabled={guardando} onClick={() => void guardar()}>{paso === "run" ? "Sí, guardar en la hoja" : "Sí, cerrar sin RUN"}</button>
            <button type="button" className="btn sm" disabled={guardando} onClick={() => setPaso("escribir")}>Corregir</button>
          </div>
        </div>
      ) : (
        <form className="row" onSubmit={(e) => { e.preventDefault(); void revisar(); }}>
          {!h.ep.activo && (
            <>
              <label htmlFor={id} className="small">RUN del paciente</label>
              <input id={id} value={run} onChange={(e) => { setRun(e.target.value); setError(null); }} autoComplete="off" spellCheck={false} maxLength={14} placeholder="12.345.678-5" style={{ textAlign: "left", width: 150 }} />
              <button type="submit" className="btn sm" disabled={run.trim() === ""}>Revisar</button>
            </>
          )}
          {!h.ep.huellaPersona && <button type="button" className="btn sm" onClick={() => { setError(null); setPaso("extranjero"); }}>No tiene RUN (documento extranjero)</button>}
        </form>
      )}
      {error && (
        <div role="alert">
          <Aviso tipo="crit" pequeno>{error.texto} {error.otroRun && <ConPregunta texto="La anterior está mal: quitarla" pregunta="¿Borrar esa hoja? Quedará una «FALTA RUN» con todas las firmas." si="Sí, quitarla" alConfirmar={quitarLaAnterior} />}</Aviso>
        </div>
      )}
      {!error && h.equivocada && <Aviso tipo="crit" pequeno>{textoError({ ok: false, error: "FALTA_BORRAR", archivo: h.equivocada })}</Aviso>}
    </>
  );
}

/** Las hojas APK que dicen «FALTA RUN»: las de pacientes en cama se completan solas; las de egresados, a mano. */
export function HojasSinRun({ hojas }: { readonly hojas: EstadoHojas }) {
  const { local } = useServicios();
  const django = useConexionServidor((c) => c.django);
  const rol = useApp((s) => s.sesion?.rol);
  const avisar = useApp((s) => s.avisar);
  const { sinRun, ultima, extranjeras } = hojas;
  if (local || (sinRun.length === 0 && extranjeras.length === 0 && !ultima)) return null;
  const enCama = sinRun.filter((h) => h.ep.activo);
  const egresados = sinRun.filter((h) => !h.ep.activo);
  // Con el Apps Script la estación no tiene ingreso; contra Django, solo quien puede escribir.
  const escribe = rol === undefined ? !django : !soloLectura(rol);

  const corregir = async (h: HojaSinRun): Promise<void> => {
    const r = await hojas.corregir(h.ep.id);
    avisar(!r.ok ? "No se pudo deshacer. Revisa la carpeta." : r.queda ? `La hoja equivocada «${r.queda}» no se pudo borrar: bórrala a mano de la carpeta.` : "La hoja volvió a quedar sin RUN.");
  };

  return (
    <div className="stack" role="group" aria-label="Hojas sin RUN">
      {ultima && escribe && (
        <p className="small ink2">
          Última terminada a mano: {ultima.ep.cama} ({estadia(ultima)}), con su RUN.{" "}
          <ConPregunta texto="El RUN estaba mal" pregunta={`¿Quitar la hoja de ${ultima.ep.cama} y dejarla como «FALTA RUN»?`} si="Sí, quitarla" alConfirmar={() => corregir(ultima)} />
        </p>
      )}
      {extranjeras.length > 0 && (
        <>
          <h3>Cerradas sin RUN, por documento extranjero ({extranjeras.length})</h3>
          <ul className="small" style={LISTA}>
            {extranjeras.map((h) => (
              <li key={h.ep.id} className="row" aria-label={`Cerrada sin RUN ${h.ep.cama}`}>
                <span><b>{h.ep.cama}</b> · {estadia(h)}</span>
                {escribe && <ConPregunta texto="Reabrir" pregunta="¿Dejarla otra vez pendiente, como «FALTA RUN»?" si="Sí, reabrir" alConfirmar={() => corregir(h)} />}
              </li>
            ))}
          </ul>
        </>
      )}
      {enCama.length > 0 && (
        <>
          <p className="small ink2">
            <b>En cama, sin RUN: {enCama.map((h) => h.ep.cama).join(", ")}.</b> Se completan solas cuando el RCE entregue su RUN: revisa que el paciente tenga el RUT en el RCE. «Rehacer hojas faltantes» pregunta de nuevo ahora.
          </p>
          {escribe && (
            <ul className="small" style={LISTA}>
              {enCama.map((h) => <li key={h.ep.id} className="row" aria-label={`Hoja sin RUN ${h.ep.cama}`}><b>{h.ep.cama}</b> <Completar h={h} hojas={hojas} /></li>)}
            </ul>
          )}
        </>
      )}
      {egresados.length > 0 && (
        <>
          <h3>Egresados sin RUN ({egresados.length})</h3>
          <p className="small ink2">
            {escribe ? "El RCE ya no entrega su RUN. Búscalo en la ficha y escríbelo aquí: queda solo en la hoja de la carpeta, no en este programa ni en el servidor." : "El RUN lo completa un kinesiólogo con su sesión."}
          </p>
          <ul className="small" style={LISTA}>
            {egresados.map((h) => (
              <li key={h.ep.id} className="stack" style={{ gap: 6 }} aria-label={`Hoja sin RUN ${h.ep.cama}`}>
                <span><b>{h.ep.cama}</b> · {estadia(h)} · firmas: {h.firmas.map((a) => `${fechaCorta(a.fecha)} ${a.siglas}`).join(", ")}</span>
                {escribe && <Completar h={h} hojas={hojas} />}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
