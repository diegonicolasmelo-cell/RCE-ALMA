import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { camaRce, faltaIdentificacion, horaLocal, nombreCama, validarRut } from "@core/index";
import type { CamaCensoRce, Episodio } from "@core/index";
import type { DatosIngresoRce } from "../datos/api";
import { useServicios } from "../app/contexto";
import { guardarMeta, leerMeta } from "../datos/db";
import { pidRceDe } from "../datos/sync";
import type { Servicios } from "../datos/servicios";
import { useApp } from "../app/store";
import { anotarErrorPendiente, borrarIngresoPendiente, guardarIngresoPendiente, ingresosPendientes } from "./ingresoPendiente";
import type { IngresoPendiente } from "./ingresoPendiente";
import { VISTA_LIBRE, esElDeLaCama, vistaDeIngreso } from "./pacienteALaVista";
import { usePacientesRce } from "./pacientesRce";
import { useConexionServidor } from "../datos/conexionServidor";

/** El nombre provisorio que pone el RCE a un ingreso hecho en el celular sin nombre. */
export const esNombreProvisorio = (n: string | undefined): boolean => !n || n.startsWith("Sin nombre · cama ");

/**
 * Lo que el RCE necesita para abrir la cama (28-nov-2026): la hora real del ingreso, la vía aérea con su
 * tubo, el soporte que da el equipo EN USO de la sala, sexo y talla. Sin nombre ni RUT (van aparte).
 */
export function datosIngresoDe(ep: Episodio, edad: number | null = null): DatosIngresoRce {
  const n = camaRce(ep.cama) ?? 0;
  const uso = ep.equipos.find((e) => e.enUso && (e.tipo === "VENTILADOR" || e.tipo === "VMNI" || e.tipo === "ALTO_FLUJO"));
  const soporte = uso?.tipo === "VENTILADOR" ? { soporte: "VM", modo: "" }
    : uso?.tipo === "VMNI" ? { soporte: "VNI", modo: "" }
    : uso?.tipo === "ALTO_FLUJO" ? { soporte: "Oxigenoterapia/OAF", modo: "CNAF" }
    : { soporte: "Ambiente", modo: "Sin soporte" };
  return {
    cama: n, ts: ep.ingresadoEn ? horaLocal(ep.ingresadoEn) : "", via: ep.viaAereaActual === "TET" ? "TOT" : ep.viaAereaActual === "TQT" ? "TQT" : "Natural",
    ...soporte, sexo: ep.sexo ?? "", talla: ep.tallaCm ?? null, edad,
    calibre: ep.calibreVia ?? "", fijacionCm: ep.fijacionCm ?? ""
  };
}

/** Qué decir si el RCE no aceptó el ingreso o la identificación. */
export function textoIngresoRechazado(e: string): string {
  if (/OTRO_PACIENTE_EN_CAMA/.test(e)) return "En esa cama ahora hay otro paciente en el RCE: no se guardó nada. Si el anterior ya se fue, dale el alta en el RCE; cuando aquí la cama se actualice (unos 3 minutos), toca «Completar en el RCE» en la tarjeta para ingresar al tuyo.";
  if (/FALTA_IDENTIFICACION/.test(e)) return "El RCE pide el RUT o, si es NN, el código de paciente o número de ficha: toca «Completar en el RCE» en la tarjeta.";
  if (/YA_HOSPITALIZADO/.test(e)) return "El RCE ya tiene a este paciente (mismo RUT o código) en otra cama: no se ingresó de nuevo. Si cambió de cama, muévelo en el RCE; si es otro, revisa el RUT.";
  return /RUT_INVALIDO/.test(e) ? "El RUT no es válido: revisa el dígito verificador." : /ENLACE_APAGADO/.test(e) ? "El enlace con el RCE está apagado: el ingreso queda solo en Kaptus." : /SOLO_LECTURA/.test(e) ? "Tu perfil es de solo lectura." : `El RCE no lo aceptó (${e}).`;
}

/** El RCE recibió el envío y no lo va a aceptar así: insistir con lo mismo no sirve. Lo demás (sin señal, RCE ocupado, sesión vencida) se reintenta. */
const DEFINITIVO = /FALTA_IDENTIFICACION|RUT_INVALIDO|OTRO_PACIENTE_EN_CAMA|SOLO_LECTURA|CAMA_INVALIDA|YA_HOSPITALIZADO/;

export interface ResultadoIngreso {
  readonly ok: boolean;
  readonly texto: string;
  /** El RUT o el código quedó guardado en el celular y se manda solo. */
  readonly espera?: boolean;
  /** No hubo respuesta: con los demás pasaría lo mismo. */
  readonly sinSenal?: boolean;
}

/**
 * El Apps Script de Diego, si no puede comparar los dos RUT, todavía une por la hora de ingreso (± 36 h). Contra él, antes
 * de mandar a un paciente sin vínculo se lee la cama en ese momento (el último censo puede tener horas): si allá hay
 * alguien y falta el RUT en cualquiera de los dos lados, no se manda y decide quien responde la pregunta.
 * Django compara RUT y código, y rechaza lo que no calza: ahí se manda siempre.
 */
async function puedeUnirPorHora(api: Servicios["api"], cama: number, conRut: boolean): Promise<"no" | "si" | "sinSenal"> {
  if (useConexionServidor.getState().django || api.local) return "no";
  const r = await api.leerHistorias([cama]).catch(() => null);
  if (!r) return "sinSenal";
  if (!r.ok) return /ENLACE_APAGADO/.test(r.error ?? "") ? "no" : "sinSenal";
  const c = r.censo?.find((x) => x.cama === cama);
  if (c && !c.ocupada) return "no";
  return c && conRut && r.pacientes?.find((p) => p.cama === cama)?.rut ? "no" : "si";
}

/** Lo retenido va como historia (sync.ts, SIN_RELLENO): no cambia la vía, los filtros ni los equipos de la cama del RCE. */
const REVISA_EN_EL_PC = "revisa en el PC la vía aérea, los filtros y los equipos.";

/** Episodios con un envío en curso: el reintento no manda encima el mismo ingreso. */
const enViaje = new Set<string>();

/**
 * Manda el ingreso (o la identificación) al RCE y devuelve el texto para avisar. Lo que identifica al paciente espera en
 * el celular hasta que el RCE responda (ingresoPendiente.ts); el nombre y el diagnóstico no se guardan.
 */
export async function enviarIngresoRce({ api, repo, db }: Pick<Servicios, "api" | "repo" | "db">, autor: string, datos: DatosIngresoRce, ep?: Episodio, pendiente?: IngresoPendiente): Promise<ResultadoIngreso> {
  const rut = (datos.rut ?? "").trim();
  const codHospital = (datos.codHospital ?? "").trim();
  const p: IngresoPendiente | undefined = pendiente ?? (ep && (rut || codHospital)
    ? { episodioId: ep.id, autor, rut, codHospital, residente: datos.residente ?? "", edad: datos.edad ?? null, pidVisto: datos.pidVisto ?? "", guardadoEn: Date.now() }
    : undefined);
  if (p && !pendiente) await guardarIngresoPendiente(db, p);
  if (ep) enViaje.add(ep.id);
  try {
    const pid = pidRceDe(ep);
    const porHora = ep && !pid ? await puedeUnirPorHora(api, datos.cama, rut !== "") : "no";
    if (porHora === "si") return { ok: false, espera: !!p, texto: "El RCE tiene a alguien en esta cama y no hay RUT para comparar: no se envió. Responde «¿Es el mismo?» en la tarjeta." };
    const r = porHora === "sinSenal" ? null : await api.ingresoRce(autor, { ...datos, ...(pid ? { pid } : {}) }).catch(() => null);
    const queda = p ? "Quedó guardado en este celular y se manda solo (hasta 12 horas). El nombre y el diagnóstico no se guardan: complétalos después." : "Vuelve a intentarlo con señal (botón «Completar en el RCE» de la tarjeta).";
    if (!r) return { ok: false, sinSenal: true, espera: !!p, texto: `Sin señal: el RCE no recibió la identificación. ${queda}` };
    if (!r.ok && p && !DEFINITIVO.test(r.error ?? "")) await anotarErrorPendiente(db, p, textoIngresoRechazado(r.error ?? ""));
    if (!r.ok && !DEFINITIVO.test(r.error ?? "")) return { ok: false, espera: !!p, texto: `${textoIngresoRechazado(r.error ?? "")} ${queda}` };
    if (p) await borrarIngresoPendiente(db, p);
    if (!r.ok) return { ok: false, texto: textoIngresoRechazado(r.error ?? "") };
    usePacientesRce.getState().ponerIngresado(r.paciente, r.pid ?? "", rut ? false : r.estado === "ingresado" ? true : undefined);
    // Queda vinculado con el episodio del RCE: el alta, el cambio de cama y la vía aérea se reflejan.
    if (ep && r.pid) {
      const actual = await db.episodios.get(ep.id);
      if (actual && actual.pidRce !== r.pid) await repo.guardarEpisodio({ ...actual, pidRce: r.pid });
    }
    const base = r.estado === "ingresado" ? "Ingresado también en el RCE. En el PC, toca 🔄 (o recarga la página) para verlo." : r.estado === "completado" ? "Identificación completada en el RCE." : "El RCE ya tenía esos datos.";
    return { ok: true, texto: [base, ...r.avisos, ...(!pid && r.estado !== "ingresado" ? [`Queda vinculada: ${REVISA_EN_EL_PC}`] : [])].join(" ") };
  } finally { if (ep) enViaje.delete(ep.id); }
}

export function useEnviarIngresoRce(): (datos: DatosIngresoRce, ep?: Episodio) => Promise<ResultadoIngreso> {
  const servicios = useServicios();
  const sesion = useApp((s) => s.sesion)!;
  return (datos, ep) => enviarIngresoRce(servicios, sesion.rut, datos, ep);
}

/** Manda lo que espera. Con sesión del servidor, solo lo de esa persona: lo de otra espera a que ella vuelva, o vence. */
export async function reintentarIngresosRce(s: Pick<Servicios, "api" | "repo" | "db">, ahora: number): Promise<readonly { readonly cama: string; readonly texto: string }[]> {
  const avisos: { cama: string; texto: string }[] = [];
  const correo = s.api.correoSesion();
  for (const p of await ingresosPendientes(s.db, ahora)) {
    if (enViaje.has(p.episodioId) || (correo !== null && correo !== p.autor.toLowerCase())) continue;
    const ep = await s.db.episodios.get(p.episodioId);
    if (!ep) continue;
    const r = await enviarIngresoRce(s, p.autor, { ...datosIngresoDe(ep, p.edad), rut: p.rut, codHospital: p.codHospital, residente: p.residente, pidVisto: p.pidVisto }, ep, p);
    if (r.sinSenal) break;
    if (!r.espera) avisos.push({ cama: ep.cama, texto: r.texto });
  }
  return avisos;
}

/** Al abrir, al volver la señal y cada minuto. Sin señal solo se borra lo vencido. */
export function useReintentarIngresosRce(online: boolean): void {
  const servicios = useServicios();
  const avisar = useApp((s) => s.avisar);
  const corriendo = useRef(false);
  useEffect(() => {
    const pasada = async (): Promise<void> => {
      if (corriendo.current) return;
      corriendo.current = true;
      try {
        if (!online) { await ingresosPendientes(servicios.db, Date.now()); return; }
        for (const a of await reintentarIngresosRce(servicios, Date.now())) avisar(`${nombreCama(a.cama)}: ${a.texto}`);
      } catch { /* la próxima pasada lo intenta de nuevo */ } finally { corriendo.current = false; }
    };
    void pasada();
    const t = setInterval(() => void pasada(), 60_000);
    return () => clearInterval(t);
  }, [online, servicios, avisar]);
}

/** Campos de identificación: van directo al RCE. `obligatoria`: un ingreso, que pide RUT o, en NN, código o ficha. */
export function CamposIdentidad({ idBase, nombre, rut, diagnostico, onNombre, onRut, onDiagnostico, codigo = "", onCodigo, residente = "", onResidente, obligatoria = false }: {
  idBase: string; nombre: string; rut: string; diagnostico: string; onNombre: (v: string) => void; onRut: (v: string) => void; onDiagnostico: (v: string) => void;
  codigo?: string; onCodigo?: (v: string) => void; residente?: string; onResidente?: (v: string) => void; obligatoria?: boolean;
}) {
  return (
    <fieldset className="ident-rce">
      <legend>Identificación <span className="muted">· {obligatoria ? "el RUT es obligatorio; si es NN, el código o la ficha" : "va al RCE y no queda en el celular"}</span></legend>
      <div className="f"><label htmlFor={`${idBase}-nom`}>Nombre</label><input id={`${idBase}-nom`} autoComplete="off" autoCapitalize="words" maxLength={80} value={nombre} onChange={(e) => onNombre(e.target.value)} /></div>
      <div className="f"><label htmlFor={`${idBase}-rut`}>RUT</label><input id={`${idBase}-rut`} autoComplete="off" inputMode="text" maxLength={12} placeholder="12.345.678-5" value={rut} onChange={(e) => onRut(e.target.value)} /></div>
      {rut.trim() && !validarRut(rut) && <p className="aviso-etiqueta" role="alert">Revisa el RUT: el dígito verificador no cuadra.</p>}
      {onCodigo && <div className="f"><label htmlFor={`${idBase}-cod`}>Código paciente o N° de ficha</label><input id={`${idBase}-cod`} autoComplete="off" maxLength={20} placeholder="Para NN o sin RUT chileno" value={codigo} onChange={(e) => onCodigo(e.target.value)} /></div>}
      {onResidente && <div className="f"><label htmlFor={`${idBase}-res`}>Residente a cargo</label><select id={`${idBase}-res`} value={residente} onChange={(e) => onResidente(e.target.value)}><option value="">—</option>{["R1", "R2", "R3", "R4"].map((r) => <option key={r} value={r}>{r}</option>)}</select></div>}
      <div className="f"><label htmlFor={`${idBase}-dx`}>Diagnóstico</label><input id={`${idBase}-dx`} autoComplete="off" maxLength={200} value={diagnostico} onChange={(e) => onDiagnostico(e.target.value)} /></div>
      {obligatoria && <p className="small muted" style={{ margin: 0 }}>Va al RCE y no queda en el celular. Sin señal, el RUT o el código espera aquí hasta que el RCE lo recibe (12 horas como máximo) y se borra.</p>}
    </fieldset>
  );
}

/**
 * «Completar en el RCE» desde la tarjeta de la cama (28-nov-2026): nombre, RUT y diagnóstico cuando faltan.
 * Si el RCE aún no tiene al paciente, lo ingresa con los datos del celular.
 */
export function CompletarRce({ ep: epAbierto, onCerrar }: { ep: Episodio; onCerrar: () => void }) {
  // Fijado al abrir: un censo que llegue con el formulario abierto no cambia a quién se le escribe.
  const [vista] = useState(() => vistaDeIngreso(epAbierto, usePacientesRce.getState().censo));
  const [confirmado, setConfirmado] = useState<string | null>(null);
  const titulo = `Completar en el RCE · ${nombreCama(epAbierto.cama)}`;
  if ("confirmar" in vista && confirmado === null) {
    return (
      <div className="fondo-flotante centrado">
        <form className="panel-flotante" role="dialog" aria-modal="true" aria-label={titulo} onSubmit={(e) => e.preventDefault()}>
          <header className="pf-cabeza">
            <b>{titulo}</b>
            <button type="button" className="pf-cerrar" aria-label="Cerrar" onClick={onCerrar}><X size={20} aria-hidden /></button>
          </header>
          <div className="pf-cuerpo"><PreguntaMismo ep={epAbierto} ingresoRce={vista.confirmar} onVinculada={setConfirmado} /></div>
        </form>
      </div>
    );
  }
  const ep = confirmado ? { ...epAbierto, pidRce: confirmado } : epAbierto;
  return <FormularioCompletar ep={ep} pidVisto={"pidVisto" in vista ? vista.pidVisto : confirmado ?? ""} onCerrar={onCerrar} />;
}

function FormularioCompletar({ ep, pidVisto, onCerrar }: { ep: Episodio; pidVisto: string; onCerrar: () => void }) {
  const enviar = useEnviarIngresoRce();
  const avisar = useApp((s) => s.avisar);
  // Lo que el RCE sabe de la cama, solo si es del paciente de esta tarjeta (nombre, RUT y edad de otro no se precargan).
  const [pac] = useState(() => { const s = usePacientesRce.getState(); return esElDeLaCama(ep, s.censo) ? s.porCama.get(Number(camaRce(ep.cama))) : undefined; });
  const [nombre, setNombre] = useState(esNombreProvisorio(pac?.nombre) ? "" : pac?.nombre ?? "");
  const [rut, setRut] = useState(pac?.rut ?? "");
  const [dx, setDx] = useState("");
  const [cod, setCod] = useState("");
  const [res, setRes] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Sin vínculo, este envío es el ingreso al RCE: pide RUT o código. Ya ingresado, se puede completar lo que se tenga.
  const ingresa = pidVisto === VISTA_LIBRE;
  const guardar = async (): Promise<void> => {
    const falta = ingresa || rut.trim() ? faltaIdentificacion(rut, cod) : null;
    if (falta) return setError(falta);
    setOcupado(true); setError(null);
    try {
      const r = await enviar({ ...datosIngresoDe(ep, pac?.edad ?? null), nombre: nombre.trim(), rut: rut.trim(), diagnostico: dx.trim(), codHospital: cod.trim(), residente: res, pidVisto }, ep);
      if (!r.ok && !r.espera) return setError(r.texto);
      avisar(`${nombreCama(ep.cama)}: ${r.texto}`);
      onCerrar();
    } finally { setOcupado(false); }
  };
  return (
    <div className="fondo-flotante centrado">
      <form className="panel-flotante" role="dialog" aria-modal="true" aria-label={`Completar en el RCE · ${nombreCama(ep.cama)}`} onSubmit={(e) => { e.preventDefault(); void guardar(); }}>
        <header className="pf-cabeza">
          <b>Completar en el RCE · {nombreCama(ep.cama)}</b>
          <button type="button" className="pf-cerrar" aria-label="Cerrar" onClick={onCerrar}><X size={20} aria-hidden /></button>
        </header>
        <div className="pf-cuerpo">
          <CamposIdentidad idBase="cr" nombre={nombre} rut={rut} diagnostico={dx} onNombre={setNombre} onRut={setRut} onDiagnostico={setDx} codigo={cod} onCodigo={setCod} residente={res} onResidente={setRes} obligatoria={ingresa} />
          <p className="small muted" style={{ margin: 0 }}>Si el RCE ya tiene otro nombre o RUT en esta cama, no se pisa: se corrige en el RCE. Si el RCE aún no tiene al paciente, se ingresa con lo anotado en el celular.</p>
          {error && <div className="notice crit small" role="alert">{error}</div>}
        </div>
        <div className="pie-inf">
          <button type="submit" className="btn primary" disabled={ocupado}>{ocupado ? "Enviando…" : "Enviar al RCE"}</button>
        </div>
      </form>
    </div>
  );
}

/** Meta del celular: a qué paciente del RCE (pid) se respondió «No» para ese episodio. */
const CLAVE_NO_ES = "noEsElMismo:";

/**
 * «¿Es el mismo paciente?» (28-nov-2026): el RCE tiene en esta cama a un paciente que ingresó a una hora
 * que no calza con la del celular. Puede ser el mismo (se anotó tarde en uno de los dos) u otro que nadie
 * egresó en el RCE. No se adivina: lo decide quien está en la cama.
 * 13-dic-2026: se pregunta siempre que el RCE no lo reconozca por RUT o código, calcen o no las horas. El «No» se
 * recuerda en este celular (por paciente del RCE) y nada lo convierte después en una unión: solo un «Sí» o su RUT.
 */

export function PreguntaMismo({ ep, ingresoRce: recibido, conRut = false, onVinculada }: {
  ep: Episodio; ingresoRce: CamaCensoRce;
  /** Ofrece confirmar comparando el RUT (solo en la tarjeta de Pacientes, donde las horas no calzan). */
  conRut?: boolean; onVinculada?: (pid: string) => void;
}) {
  // Quien responde, responde por el paciente que se le mostró: queda fijo aunque llegue otro censo.
  const [ingresoRce] = useState(recibido);
  const [nombre] = useState(() => usePacientesRce.getState().porCama.get(recibido.cama)?.nombre ?? "");
  const { repo, db } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const [no, ponerNo] = useState(false);
  const clave = `${CLAVE_NO_ES}${ep.id}`;
  useEffect(() => {
    let vivo = true;
    void leerMeta<string>(db, clave).then((pid) => { if (vivo && pid !== undefined && pid === recibido.pid) ponerNo(true); });
    return () => { vivo = false; };
  }, [db, clave, recibido.pid]);
  const responder = (esOtro: boolean): void => { ponerNo(esOtro); void guardarMeta(db, clave, esOtro ? ingresoRce.pid ?? "" : ""); };
  // Sin RUT en el RCE no hay con qué comparar (y el Apps Script caería en la hora de ingreso).
  const [sinRutAlla] = useState(() => { const s = usePacientesRce.getState(); return recibido.faltaRut ?? (s.enlaces !== null && !s.porCama.get(recibido.cama)?.rut); });
  // 2-dic-2026 (Diego: «vinculemos a través del RUT»): el RUT se escribe solo para comparar; va al RCE y no queda en el celular.
  const enviar = useEnviarIngresoRce();
  const [rut, setRut] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const porRut = async (): Promise<void> => {
    if (!validarRut(rut)) return setMsg("Revisa el RUT: el dígito verificador no cuadra.");
    if (sinRutAlla) return setMsg("El RCE no tiene el RUT de su paciente: no hay con qué comparar. Responde «Sí» o «No».");
    setOcupado(true); setMsg(null);
    try {
      const r = await enviar({ ...datosIngresoDe(ep), rut: rut.trim() }, ep);
      if (r.ok) avisar(`${nombreCama(ep.cama)}: vinculada con el RCE por RUT.`);
      else { setMsg(r.texto); if (/otro paciente/.test(r.texto)) responder(true); }
    } finally { setOcupado(false); }
  };
  const f = ingresoRce.ingreso ? `${ingresoRce.ingreso.slice(8, 10)}-${ingresoRce.ingreso.slice(5, 7)} ${ingresoRce.ingreso.slice(11, 16)}` : "otra fecha";
  if (no) return <p className="small notice warn" style={{ margin: 0 }}>Son pacientes distintos: no se unen. Si el paciente del RCE ya se fue, dale el alta en el RCE. Cuando aquí la cama se actualice (unos 3 minutos), toca «Completar en el RCE» en la tarjeta de Pacientes para ingresar al de aquí. Si el que se fue es el de esta tarjeta, dale el alta aquí. <button type="button" className="linkbtn" onClick={() => responder(false)}>Cambiar la respuesta</button></p>;
  return (
    <div className="notice warn small pregunta-mismo" role="group" aria-label={`¿Es el mismo paciente? · ${nombreCama(ep.cama)}`}>
      El RCE tiene en esta cama a {nombre ? <b>{nombre}</b> : "un paciente"}, que ingresó el {f}{ingresoRce.edad ? ` (${ingresoRce.edad} años)` : ""}. ¿Es el mismo?
      <span className="row" style={{ gap: 6, marginTop: 4 }}>
        <button type="button" className="btn sm primary" onClick={() => void (async () => {
          const actual = await db.episodios.get(ep.id);
          if (actual && ingresoRce.pid) await repo.guardarEpisodio({ ...actual, pidRce: ingresoRce.pid });
          avisar(`${nombreCama(ep.cama)}: vinculada con el RCE. Lo anotado aquí se manda ahora; ${REVISA_EN_EL_PC}`);
          if (ingresoRce.pid) onVinculada?.(ingresoRce.pid);
        })()}>Sí, es el mismo</button>
        <button type="button" className="btn sm" onClick={() => responder(true)}>No</button>
      </span>
      {conRut && <span className="row" style={{ gap: 6, marginTop: 6, flexWrap: "nowrap" }}>
        <input aria-label="RUT del paciente para confirmar" autoComplete="off" inputMode="text" maxLength={12} placeholder="o confirma con su RUT" value={rut} onChange={(e) => { setRut(e.target.value); setMsg(null); }} style={{ flex: 1, minWidth: 0 }} />
        <button type="button" className="btn sm" disabled={ocupado || !rut.trim()} onClick={() => void porRut()}>Confirmar</button>
      </span>}
      {msg && <span role="alert" style={{ display: "block", marginTop: 4 }}>{msg}</span>}
    </div>
  );
}
