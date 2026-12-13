import { useState } from "react";
import { fechaCorta, formatearRut, soloLectura } from "@core/index";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { Aviso } from "../celular/componentes";
import { useConexionServidor } from "../datos/conexionServidor";
import type { EstadoHojas } from "./apkDocumento";
import { useClaveUnidad } from "./claveUnidad";
import { revisarRun } from "./hojasApk";
import type { HojaSinRun, ResultadoCompletar } from "./hojasApk";

const dia = (iso: string | undefined): string => {
  const d = new Date(iso ?? "");
  return Number.isNaN(d.getTime()) ? "sin fecha" : d.toLocaleDateString("es-CL", { day: "2-digit", month: "2-digit", year: "numeric" });
};
const estadia = (h: HojaSinRun): string => `${dia(h.ep.ingresadoEn)} al ${dia(h.ep.egreso?.en)}`;

const ERROR: Record<Extract<ResultadoCompletar, { ok: false }>["error"], string> = {
  RUN_INVALIDO: "Revisa el RUN: el dígito verificador no cuadra.",
  OTRA_PERSONA: "Ese RUN no es de este paciente: no coincide con el que tenía su episodio. No se guardó nada.",
  YA_NO_ESTA: "Esa hoja ya no está pendiente.",
  NO_SE_PUDO: "No se pudo guardar la hoja en la carpeta. Revisa la carpeta y el permiso, y vuelve a intentarlo."
};

/** El RUN de UNA hoja: se escribe, se revisa junto a la cama y las fechas, y recién ahí se guarda. Vive solo aquí. */
function Completar({ h, hojas, alGuardar }: { readonly h: HojaSinRun; readonly hojas: EstadoHojas; readonly alGuardar: (archivo: string) => void }) {
  const clave = useClaveUnidad();
  const [run, setRun] = useState("");
  const [confirmando, setConfirmando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = `run-${h.ep.id}`;

  const revisar = async (): Promise<void> => {
    const r = await revisarRun(h.ep, run, clave);
    if (!r.ok) return setError(ERROR[r.error]);
    setError(null);
    setRun(formatearRut(r.run));
    setConfirmando(true);
  };
  const guardar = async (): Promise<void> => {
    setGuardando(true);
    const r = await hojas.completar(h.ep.id, run).catch((): ResultadoCompletar => ({ ok: false, error: "NO_SE_PUDO" }));
    setGuardando(false);
    if (r.ok) return alGuardar(r.archivo);
    setConfirmando(false);
    setError(ERROR[r.error]);
  };

  return (
    <>
      {confirmando ? (
        <div className="stack" role="group" aria-label={`Confirmar RUN ${h.ep.cama}`} style={{ gap: 6 }}>
          <span>¿El RUN <b className="num">{run}</b> es del paciente que estuvo en <b>{h.ep.cama}</b> del {estadia(h)}?</span>
          {h.ep.huellaPersona && !clave && <span className="small muted">Este PC no tiene la contraseña de la unidad: no se pudo comparar con el RUN original.</span>}
          <div className="row">
            <button type="button" className="btn sm primary" disabled={guardando} onClick={() => void guardar()}>Sí, guardar en la hoja</button>
            <button type="button" className="btn sm" disabled={guardando} onClick={() => setConfirmando(false)}>Corregir</button>
          </div>
        </div>
      ) : (
        <form className="row" onSubmit={(e) => { e.preventDefault(); void revisar(); }}>
          <label htmlFor={id} className="small">RUN del paciente</label>
          <input id={id} value={run} onChange={(e) => { setRun(e.target.value); setError(null); }} autoComplete="off" spellCheck={false} maxLength={14} placeholder="12.345.678-5" style={{ textAlign: "left", width: 150 }} />
          <button type="submit" className="btn sm" disabled={run.trim() === ""}>Revisar</button>
        </form>
      )}
      {error && <div role="alert"><Aviso tipo="crit" pequeno>{error}</Aviso></div>}
    </>
  );
}

/** Las hojas APK que dicen «FALTA RUN»: las de pacientes en cama se completan solas; las de egresados, a mano. */
export function HojasSinRun({ hojas }: { readonly hojas: EstadoHojas }) {
  const { local } = useServicios();
  const django = useConexionServidor((c) => c.django);
  const rol = useApp((s) => s.sesion?.rol);
  const avisar = useApp((s) => s.avisar);
  // La última guardada, por si el RUN estaba mal: el nombre del archivo lleva el RUN y no se guarda en ninguna parte.
  const [ultima, setUltima] = useState<{ h: HojaSinRun; archivo: string } | null>(null);
  if (local || (hojas.sinRun.length === 0 && !ultima)) return null;
  const enCama = hojas.sinRun.filter((h) => h.ep.activo);
  const egresados = hojas.sinRun.filter((h) => !h.ep.activo);
  // Con el Apps Script la estación no tiene ingreso; contra Django, solo quien puede escribir.
  const escribe = rol === undefined ? !django : !soloLectura(rol);

  const corregir = async (): Promise<void> => {
    if (!ultima) return;
    const ok = await hojas.corregir(ultima.h.ep.id, ultima.archivo);
    avisar(ok ? "La hoja volvió a quedar sin RUN: escríbelo de nuevo." : "No se pudo deshacer. Revisa la carpeta.");
    if (ok) setUltima(null);
  };

  return (
    <div className="stack" role="group" aria-label="Hojas sin RUN">
      {ultima && escribe && (
        <Aviso tipo="good" pequeno>
          Hoja de {ultima.h.ep.cama} ({estadia(ultima.h)}) guardada con su RUN. <button type="button" className="btn sm" onClick={() => void corregir()}>El RUN estaba mal</button>
        </Aviso>
      )}
      {enCama.length > 0 && (
        <p className="small ink2">
          <b>En cama, sin RUN: {enCama.map((h) => h.ep.cama).join(", ")}.</b> Se completan solas cuando el RCE entregue su RUN: revisa que el paciente tenga el RUT en el RCE. «Rehacer hojas faltantes» pregunta de nuevo ahora.
        </p>
      )}
      {egresados.length > 0 && (
        <>
          <h3>Egresados sin RUN ({egresados.length})</h3>
          <p className="small ink2">
            {escribe ? "El RCE ya no entrega su RUN. Búscalo en la ficha y escríbelo aquí: queda solo en la hoja de la carpeta, no en este programa ni en el servidor." : "El RUN lo completa un kinesiólogo con su sesión."}
          </p>
          <ul className="small" style={{ margin: 0, padding: 0, listStyle: "none", display: "grid", gap: 12, maxHeight: 420, overflowY: "auto" }}>
            {egresados.map((h) => (
              <li key={h.ep.id} className="stack" style={{ gap: 6 }} aria-label={`Hoja sin RUN ${h.ep.cama}`}>
                <span><b>{h.ep.cama}</b> · {estadia(h)} · firmas: {h.firmas.map((a) => `${fechaCorta(a.fecha)} ${a.siglas}`).join(", ")}</span>
                {escribe && <Completar h={h} hojas={hojas} alGuardar={(archivo) => setUltima({ h, archivo })} />}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
