import { X } from "lucide-react";
import { useState } from "react";
import { camaRce, horaLocal, nombreCama, validarRut } from "@core/index";
import type { CamaCensoRce, Episodio } from "@core/index";
import type { DatosIngresoRce } from "../datos/api";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { esElDeLaCama, vistaDeIngreso } from "./pacienteALaVista";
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

/** Qué decir si el RCE no aceptó el ingreso o la identificación. */
export function textoIngresoRechazado(e: string): string {
  if (/OTRO_PACIENTE_EN_CAMA/.test(e)) return "En esa cama ahora hay otro paciente en el RCE: no se guardó nada. Si el anterior ya se fue, dale el alta en el RCE; cuando aquí la cama se actualice (unos 3 minutos), toca «Completar en el RCE» en la tarjeta para ingresar al tuyo.";
  return /RUT_INVALIDO/.test(e) ? "El RUT no es válido: revisa el dígito verificador." : /ENLACE_APAGADO/.test(e) ? "El enlace con el RCE está apagado: el ingreso queda solo en Kaptus." : /SOLO_LECTURA/.test(e) ? "Tu perfil es de solo lectura." : `El RCE no lo aceptó (${e}).`;
}

/** Manda el ingreso (o la identificación) al RCE. Devuelve el texto para avisar. Nada se guarda en el celular. */
export function useEnviarIngresoRce(): (datos: DatosIngresoRce, ep?: Episodio) => Promise<{ ok: boolean; texto: string }> {
  const { api, repo, db } = useServicios();
  const sesion = useApp((s) => s.sesion)!;
  return async (datos, ep) => {
    const r = await api.ingresoRce(sesion.rut, { ...datos, ...(ep?.pidRce ? { pid: ep.pidRce } : {}) }).catch(() => null);
    if (!r) return { ok: false, texto: "Sin señal: el RCE no recibió la identificación. Vuelve a intentarlo con señal (botón «Completar en el RCE» de la tarjeta)." };
    if (!r.ok) return { ok: false, texto: textoIngresoRechazado(r.error ?? "") };
    usePacientesRce.getState().ponerUno(r.paciente);
    // Queda vinculado con el episodio del RCE: el alta, el cambio de cama y la vía aérea se reflejan.
    if (ep && r.pid && ep.pidRce !== r.pid) {
      const actual = await db.episodios.get(ep.id);
      if (actual) await repo.guardarEpisodio({ ...actual, pidRce: r.pid });
    }
    const base = r.estado === "ingresado" ? "Ingresado también en el RCE. En el PC, toca 🔄 (o recarga la página) para verlo." : r.estado === "completado" ? "Identificación completada en el RCE." : "El RCE ya tenía esos datos.";
    return { ok: true, texto: [base, ...r.avisos].join(" ") };
  };
}

/** Campos de identificación (opcionales): van directo al RCE y no quedan en el celular. */
export function CamposIdentidad({ idBase, nombre, rut, diagnostico, onNombre, onRut, onDiagnostico, codigo = "", onCodigo, residente = "", onResidente }: {
  idBase: string; nombre: string; rut: string; diagnostico: string; onNombre: (v: string) => void; onRut: (v: string) => void; onDiagnostico: (v: string) => void;
  codigo?: string; onCodigo?: (v: string) => void; residente?: string; onResidente?: (v: string) => void;
}) {
  return (
    <fieldset className="ident-rce">
      <legend>Identificación <span className="muted">· opcional, va al RCE y no queda en el celular</span></legend>
      <div className="f"><label htmlFor={`${idBase}-nom`}>Nombre</label><input id={`${idBase}-nom`} autoComplete="off" autoCapitalize="words" maxLength={80} value={nombre} onChange={(e) => onNombre(e.target.value)} /></div>
      <div className="f"><label htmlFor={`${idBase}-rut`}>RUT</label><input id={`${idBase}-rut`} autoComplete="off" inputMode="text" maxLength={12} placeholder="12.345.678-5" value={rut} onChange={(e) => onRut(e.target.value)} /></div>
      {rut.trim() && !validarRut(rut) && <p className="aviso-etiqueta" role="alert">Revisa el RUT: el dígito verificador no cuadra.</p>}
      {onCodigo && <div className="f"><label htmlFor={`${idBase}-cod`}>Código paciente</label><input id={`${idBase}-cod`} autoComplete="off" maxLength={20} placeholder="CP (también para NN)" value={codigo} onChange={(e) => onCodigo(e.target.value)} /></div>}
      {onResidente && <div className="f"><label htmlFor={`${idBase}-res`}>Residente a cargo</label><select id={`${idBase}-res`} value={residente} onChange={(e) => onResidente(e.target.value)}><option value="">—</option>{["R1", "R2", "R3", "R4"].map((r) => <option key={r} value={r}>{r}</option>)}</select></div>}
      <div className="f"><label htmlFor={`${idBase}-dx`}>Diagnóstico</label><input id={`${idBase}-dx`} autoComplete="off" maxLength={200} value={diagnostico} onChange={(e) => onDiagnostico(e.target.value)} /></div>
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
  const guardar = async (): Promise<void> => {
    if (rut.trim() && !validarRut(rut)) return setError("Revisa el RUT: el dígito verificador no cuadra.");
    setOcupado(true); setError(null);
    try {
      const r = await enviar({ ...datosIngresoDe(ep, pac?.edad ?? null), nombre: nombre.trim(), rut: rut.trim(), diagnostico: dx.trim(), codHospital: cod.trim(), residente: res, pidVisto }, ep);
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
          <CamposIdentidad idBase="cr" nombre={nombre} rut={rut} diagnostico={dx} onNombre={setNombre} onRut={setRut} onDiagnostico={setDx} codigo={cod} onCodigo={setCod} residente={res} onResidente={setRes} />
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
  if (no) return <p className="small notice warn" style={{ margin: 0 }}>Si el paciente del RCE ya se fue, dale el alta en el RCE. Cuando aquí la cama se actualice (unos 3 minutos), toca «Completar en el RCE» en la tarjeta de Pacientes para ingresar al de aquí.</p>;
  return (
    <div className="notice warn small pregunta-mismo" role="group" aria-label={`¿Es el mismo paciente? · ${nombreCama(ep.cama)}`}>
      El RCE tiene en esta cama a {nombre ? <b>{nombre}</b> : "un paciente"}, que ingresó el {f}{ingresoRce.edad ? ` (${ingresoRce.edad} años)` : ""}. ¿Es el mismo?
      <span className="row" style={{ gap: 6, marginTop: 4 }}>
        <button type="button" className="btn sm primary" onClick={() => void (async () => {
          const actual = await db.episodios.get(ep.id);
          if (actual && ingresoRce.pid) await repo.guardarEpisodio({ ...actual, pidRce: ingresoRce.pid });
          avisar(`${nombreCama(ep.cama)}: vinculada con el RCE.`);
          if (ingresoRce.pid) onVinculada?.(ingresoRce.pid);
        })()}>Sí, es el mismo</button>
        <button type="button" className="btn sm" onClick={() => setNo(true)}>No</button>
      </span>
      {conRut && <span className="row" style={{ gap: 6, marginTop: 6, flexWrap: "nowrap" }}>
        <input aria-label="RUT del paciente para confirmar" autoComplete="off" inputMode="text" maxLength={12} placeholder="o confirma con su RUT" value={rut} onChange={(e) => { setRut(e.target.value); setMsg(null); }} style={{ flex: 1, minWidth: 0 }} />
        <button type="button" className="btn sm" disabled={ocupado || !rut.trim()} onClick={() => void porRut()}>Confirmar</button>
      </span>}
      {msg && <span role="alert" style={{ display: "block", marginTop: 4 }}>{msg}</span>}
    </div>
  );
}
