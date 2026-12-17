import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { camaRce, faltaIdentificacionIngreso, horaLocal, nombreCama, validarRut } from "@core/index";
import type { Episodio } from "@core/index";
import type { DatosIngresoRce } from "../datos/api";
import { useServicios } from "../app/contexto";
import type { Servicios } from "../datos/servicios";
import type { IngresoPendiente, ResultadoEnvio } from "./ingresoPendiente";
import { borrarIngresoPendiente, guardarIngresoPendiente, leerIngresoPendiente, reintentarIngresosPendientes } from "./ingresoPendiente";
import { useApp } from "../app/store";
import { usePacientesRce } from "./pacientesRce";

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

/** El RCE lo recibió y no lo va a aceptar así: insistir no sirve. Lo demás (RCE ocupado, candado, enlace apagado) se reintenta. */
const DEFINITIVO = /FALTA_IDENTIFICACION|RUT_INVALIDO|OTRO_PACIENTE_EN_CAMA|SOLO_LECTURA|CAMA_INVALIDA/;

/**
 * Manda el ingreso (o la identificación) al RCE y devuelve el texto para avisar.
 * 13-dic-2026 (Diego: «Guardar el RUT»): si no hay señal y es el ingreso de un episodio, el celular guarda el RUT
 * (o el código o la ficha del NN) hasta que el RCE lo recibe, y lo reintenta solo. Al llegar, se borra.
 */
export async function enviarIngresoRce(
  s: Pick<Servicios, "api" | "repo" | "db">, autor: string, datos: DatosIngresoRce, ep?: Episodio
): Promise<ResultadoEnvio> {
  const r = await s.api.ingresoRce(autor, { ...datos, ...(ep?.pidRce ? { pid: ep.pidRce } : {}) }).catch(() => null);
  const ocupado = r !== null && !r.ok && !DEFINITIVO.test(r.error ?? "");
  if (!r || ocupado) {
    const ident = (datos.rut ?? "").trim() || (datos.codHospital ?? "").trim();
    if (ep && ident) {
      const previo = await leerIngresoPendiente(s.db, ep.id);   // un reintento no renueva el plazo
      await guardarIngresoPendiente(s.db, {
        episodioId: ep.id, autor, rut: (datos.rut ?? "").trim(), codHospital: (datos.codHospital ?? "").trim(),
        residente: datos.residente ?? "", edad: datos.edad ?? null, guardadoEn: previo?.guardadoEn ?? Date.now()
      });
      if (ocupado) return { ok: false, sinSenal: false, espera: true, texto: "El RCE no pudo recibirlo ahora: el ingreso queda guardado en este celular y se manda solo, con la hora del ingreso." };
      return { ok: false, sinSenal: true, texto: "Sin señal: el ingreso queda guardado en este celular y se manda solo al RCE cuando vuelva la señal, con la hora del ingreso." };
    }
    if (!r) return { ok: false, sinSenal: true, texto: "Sin señal: el RCE no recibió la identificación. Vuelve a intentarlo con señal (botón «Completar en el RCE» de la tarjeta)." };
  }
  // Respuesta definitiva: lo que esperaba en el celular para este paciente ya no hace falta.
  if (ep && !ocupado) await borrarIngresoPendiente(s.db, ep.id);
  if (!r.ok) {
    const e = r.error ?? "";
    if (/OTRO_PACIENTE_EN_CAMA/.test(e)) return { ok: false, sinSenal: false, texto: "El RCE tiene en esa cama a otro paciente (ingresado antes). Si ya se fue, dale el alta en el RCE y vuelve a intentarlo." };
    return { ok: false, sinSenal: false, texto: /FALTA_IDENTIFICACION/.test(e) ? "El RCE pide el RUT (en NN, el código de paciente o número de ficha). Complétalo con «Completar en el RCE» de la tarjeta." : /RUT_INVALIDO/.test(e) ? "El RUT no es válido: revisa el dígito verificador." : /ENLACE_APAGADO/.test(e) ? "El enlace con el RCE está apagado: el ingreso queda solo en Kaptus." : /SOLO_LECTURA/.test(e) ? "Tu perfil es de solo lectura." : `El RCE no lo aceptó (${e}).` };
  }
  usePacientesRce.getState().ponerUno(r.paciente);
  // Queda vinculado con el episodio del RCE: el alta, el cambio de cama y la vía aérea se reflejan.
  if (ep && r.pid && ep.pidRce !== r.pid) {
    const actual = await s.db.episodios.get(ep.id);
    if (actual) await s.repo.guardarEpisodio({ ...actual, pidRce: r.pid });
  }
  const base = r.estado === "ingresado" ? "Ingresado también en el RCE. En el PC, toca 🔄 (o recarga la página) para verlo." : r.estado === "completado" ? "Identificación completada en el RCE." : "El RCE ya tenía esos datos.";
  return { ok: true, sinSenal: false, texto: [base, ...r.avisos].join(" ") };
}

export function useEnviarIngresoRce(): (datos: DatosIngresoRce, ep?: Episodio) => Promise<ResultadoEnvio> {
  const servicios = useServicios();
  const sesion = useApp((s) => s.sesion)!;
  return (datos, ep) => enviarIngresoRce(servicios, sesion.rut, datos, ep);
}

/** El ingreso guardado sin señal, armado otra vez del episodio (hora del celular) con la identificación guardada. */
export function datosDePendiente(ep: Episodio, p: IngresoPendiente): DatosIngresoRce {
  return { ...datosIngresoDe(ep, p.edad), rut: p.rut, codHospital: p.codHospital, residente: p.residente };
}

/** Reintenta solo, con señal, los ingresos que no llegaron al RCE: al abrir, al volver la señal y cada minuto. */
export function useReintentarIngresosRce(online: boolean): void {
  const servicios = useServicios();
  const avisar = useApp((s) => s.avisar);
  const corriendo = useRef(false);
  useEffect(() => {
    if (!online) return;
    const intentar = async (): Promise<void> => {
      if (corriendo.current) return;
      corriendo.current = true;
      try {
        const avisos = await reintentarIngresosPendientes(servicios.db, async (p) => {
          const ep = await servicios.db.episodios.get(p.episodioId);
          return ep ? enviarIngresoRce(servicios, p.autor, datosDePendiente(ep, p), ep) : { ok: false, sinSenal: false, texto: "" };
        });
        for (const a of avisos) {
          const ep = await servicios.db.episodios.get(a.episodioId);
          if (a.texto) avisar(`${ep ? nombreCama(ep.cama) : "Ingreso"}: ${a.texto}`);
        }
      } finally { corriendo.current = false; }
    };
    void intentar();
    const t = setInterval(() => void intentar(), 60_000);
    return () => clearInterval(t);
  }, [online, servicios, avisar]);
}

/** Campos de identificación: van al RCE; sin señal, el RUT o el código esperan en el celular solo hasta que llega. */
export function CamposIdentidad({ idBase, nombre, rut, diagnostico, onNombre, onRut, onDiagnostico, codigo = "", onCodigo, residente = "", onResidente, obligatoria = false }: {
  idBase: string; nombre: string; rut: string; diagnostico: string; onNombre: (v: string) => void; onRut: (v: string) => void; onDiagnostico: (v: string) => void;
  codigo?: string; onCodigo?: (v: string) => void; residente?: string; onResidente?: (v: string) => void;
  /** Ingreso desde el celular (13-dic-2026): RUT obligatorio; en NN, el código de paciente o el número de ficha. */
  obligatoria?: boolean;
}) {
  return (
    <fieldset className="ident-rce">
      <legend>Identificación <span className="muted">· {obligatoria ? "RUT obligatorio; en NN, código de paciente o número de ficha" : "opcional"}; va al RCE{obligatoria ? "; sin señal espera en el celular hasta llegar" : " y no queda en el celular"}</span></legend>
      <div className="f"><label htmlFor={`${idBase}-nom`}>Nombre</label><input id={`${idBase}-nom`} autoComplete="off" autoCapitalize="words" maxLength={80} value={nombre} onChange={(e) => onNombre(e.target.value)} /></div>
      <div className="f"><label htmlFor={`${idBase}-rut`}>RUT</label><input id={`${idBase}-rut`} autoComplete="off" inputMode="text" maxLength={12} placeholder="12.345.678-5" value={rut} onChange={(e) => onRut(e.target.value)} /></div>
      {rut.trim() && !validarRut(rut) && <p className="aviso-etiqueta" role="alert">Revisa el RUT: el dígito verificador no cuadra.</p>}
      {onCodigo && <div className="f"><label htmlFor={`${idBase}-cod`}>Código paciente o N° de ficha</label><input id={`${idBase}-cod`} autoComplete="off" maxLength={20} placeholder="CP o N° de ficha (para NN)" value={codigo} onChange={(e) => onCodigo(e.target.value)} /></div>}
      {onResidente && <div className="f"><label htmlFor={`${idBase}-res`}>Residente a cargo</label><select id={`${idBase}-res`} value={residente} onChange={(e) => onResidente(e.target.value)}><option value="">—</option>{["R1", "R2", "R3", "R4"].map((r) => <option key={r} value={r}>{r}</option>)}</select></div>}
      <div className="f"><label htmlFor={`${idBase}-dx`}>Diagnóstico</label><input id={`${idBase}-dx`} autoComplete="off" maxLength={200} value={diagnostico} onChange={(e) => onDiagnostico(e.target.value)} /></div>
    </fieldset>
  );
}

/**
 * «Completar en el RCE» desde la tarjeta de la cama (28-nov-2026): nombre, RUT y diagnóstico cuando faltan.
 * Si el RCE aún no tiene al paciente, lo ingresa con los datos del celular.
 */
export function CompletarRce({ ep, onCerrar }: { ep: Episodio; onCerrar: () => void }) {
  const enviar = useEnviarIngresoRce();
  const avisar = useApp((s) => s.avisar);
  const pac = usePacientesRce((s) => s.porCama.get(Number(camaRce(ep.cama))));
  const [nombre, setNombre] = useState(esNombreProvisorio(pac?.nombre) ? "" : pac?.nombre ?? "");
  const [rut, setRut] = useState(pac?.rut ?? "");
  const [dx, setDx] = useState("");
  const [cod, setCod] = useState("");
  const [res, setRes] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const guardar = async (): Promise<void> => {
    // 13-dic-2026 (Diego: «obligatorio el RUT en ambos lados»): si el RCE aún no tiene RUT de este paciente, este
    // envío puede ser el ingreso que no llegó sin señal, así que pide RUT o, en NN, código o número de ficha.
    const falta = pac?.rut ? (rut.trim() && !validarRut(rut) ? "Revisa el RUT: el dígito verificador no cuadra." : null) : faltaIdentificacionIngreso(rut, cod);
    if (falta) return setError(falta);
    setOcupado(true); setError(null);
    try {
      const r = await enviar({ ...datosIngresoDe(ep, pac?.edad ?? null), nombre: nombre.trim(), rut: rut.trim(), diagnostico: dx.trim(), codHospital: cod.trim(), residente: res }, ep);
      if (!r.ok) return setError(r.texto);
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
          <CamposIdentidad idBase="cr" nombre={nombre} rut={rut} diagnostico={dx} onNombre={setNombre} onRut={setRut} onDiagnostico={setDx} codigo={cod} onCodigo={setCod} residente={res} onResidente={setRes} obligatoria={!pac?.rut} />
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

/**
 * «¿Es el mismo paciente?» (28-nov-2026): el RCE tiene en esta cama a un paciente que ingresó a una hora
 * que no calza con la del celular. Puede ser el mismo (se anotó tarde en uno de los dos) u otro que nadie
 * egresó en el RCE. No se adivina: lo decide quien está en la cama.
 */
export function PreguntaMismo({ ep, ingresoRce }: { ep: Episodio; ingresoRce: { readonly pid?: string; readonly ingreso?: string } }) {
  const { repo, db } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const [no, setNo] = useState(false);
  // 2-dic-2026 (Diego: «vinculemos a través del RUT»): el RUT se escribe solo para comparar; va al RCE y no queda en el celular.
  const enviar = useEnviarIngresoRce();
  const [rut, setRut] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const porRut = async (): Promise<void> => {
    if (!validarRut(rut)) return setMsg("Revisa el RUT: el dígito verificador no cuadra.");
    setOcupado(true); setMsg(null);
    try {
      const r = await enviar({ ...datosIngresoDe(ep), rut: rut.trim() }, ep);
      if (r.ok) avisar(`${nombreCama(ep.cama)}: vinculada con el RCE por RUT.`);
      else { setMsg(r.texto); if (/otro paciente/.test(r.texto)) setNo(true); }
    } finally { setOcupado(false); }
  };
  const f = ingresoRce.ingreso ? `${ingresoRce.ingreso.slice(8, 10)}-${ingresoRce.ingreso.slice(5, 7)} ${ingresoRce.ingreso.slice(11, 16)}` : "otra fecha";
  if (no) return <p className="small notice warn" style={{ margin: 0 }}>Si el paciente del RCE ya se fue, dale el alta en el RCE: así esta cama queda vinculada sola.</p>;
  return (
    <div className="notice warn small pregunta-mismo" role="group" aria-label={`¿Es el mismo paciente? · ${nombreCama(ep.cama)}`}>
      El RCE tiene en esta cama un paciente que ingresó el {f}. ¿Es el mismo?
      <span className="row" style={{ gap: 6, marginTop: 4 }}>
        <button type="button" className="btn sm primary" onClick={() => void (async () => {
          const actual = await db.episodios.get(ep.id);
          if (actual && ingresoRce.pid) await repo.guardarEpisodio({ ...actual, pidRce: ingresoRce.pid });
          avisar(`${nombreCama(ep.cama)}: vinculada con el RCE.`);
        })()}>Sí, es el mismo</button>
        <button type="button" className="btn sm" onClick={() => setNo(true)}>No</button>
      </span>
      <span className="row" style={{ gap: 6, marginTop: 6, flexWrap: "nowrap" }}>
        <input aria-label="RUT del paciente para confirmar" autoComplete="off" inputMode="text" maxLength={12} placeholder="o confirma con su RUT" value={rut} onChange={(e) => { setRut(e.target.value); setMsg(null); }} style={{ flex: 1, minWidth: 0 }} />
        <button type="button" className="btn sm" disabled={ocupado || !rut.trim()} onClick={() => void porRut()}>Confirmar</button>
      </span>
      {msg && <span role="alert" style={{ display: "block", marginTop: 4 }}>{msg}</span>}
    </div>
  );
}
