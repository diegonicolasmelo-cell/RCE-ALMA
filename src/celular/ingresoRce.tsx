import { X } from "lucide-react";
import { useState } from "react";
import { camaRce, horaLocal, nombreCama, validarRut } from "@core/index";
import type { Episodio } from "@core/index";
import type { DatosIngresoRce } from "../datos/api";
import { useServicios } from "../app/contexto";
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

/** Manda el ingreso (o la identificación) al RCE. Devuelve el texto para avisar. Nada se guarda en el celular. */
export function useEnviarIngresoRce(): (datos: DatosIngresoRce) => Promise<{ ok: boolean; texto: string }> {
  const { api } = useServicios();
  const sesion = useApp((s) => s.sesion)!;
  return async (datos) => {
    const r = await api.ingresoRce(sesion.rut, datos).catch(() => null);
    if (!r) return { ok: false, texto: "Sin señal: el RCE no recibió la identificación. Vuelve a intentarlo con señal (botón «Completar en el RCE» de la tarjeta)." };
    if (!r.ok) {
      const e = r.error ?? "";
      return { ok: false, texto: /RUT_INVALIDO/.test(e) ? "El RUT no es válido: revisa el dígito verificador." : /ENLACE_APAGADO/.test(e) ? "El enlace con el RCE está apagado: el ingreso queda solo en Kaptus." : /SOLO_LECTURA/.test(e) ? "Tu perfil es de solo lectura." : `El RCE no lo aceptó (${e}).` };
    }
    usePacientesRce.getState().ponerUno(r.paciente);
    const base = r.estado === "ingresado" ? "Ingresado también en el RCE." : r.estado === "completado" ? "Identificación completada en el RCE." : "El RCE ya tenía esos datos.";
    return { ok: true, texto: [base, ...r.avisos].join(" ") };
  };
}

/** Campos de identificación (opcionales): van directo al RCE y no quedan en el celular. */
export function CamposIdentidad({ idBase, nombre, rut, diagnostico, onNombre, onRut, onDiagnostico }: {
  idBase: string; nombre: string; rut: string; diagnostico: string; onNombre: (v: string) => void; onRut: (v: string) => void; onDiagnostico: (v: string) => void;
}) {
  return (
    <fieldset className="ident-rce">
      <legend>Identificación <span className="muted">· opcional, va al RCE y no queda en el celular</span></legend>
      <div className="f"><label htmlFor={`${idBase}-nom`}>Nombre</label><input id={`${idBase}-nom`} autoComplete="off" autoCapitalize="words" maxLength={80} value={nombre} onChange={(e) => onNombre(e.target.value)} /></div>
      <div className="f"><label htmlFor={`${idBase}-rut`}>RUT</label><input id={`${idBase}-rut`} autoComplete="off" inputMode="text" maxLength={12} placeholder="12.345.678-5" value={rut} onChange={(e) => onRut(e.target.value)} /></div>
      {rut.trim() && !validarRut(rut) && <p className="aviso-etiqueta" role="alert">Revisa el RUT: el dígito verificador no cuadra.</p>}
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
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const guardar = async (): Promise<void> => {
    if (rut.trim() && !validarRut(rut)) return setError("Revisa el RUT: el dígito verificador no cuadra.");
    setOcupado(true); setError(null);
    try {
      const r = await enviar({ ...datosIngresoDe(ep, pac?.edad ?? null), nombre: nombre.trim(), rut: rut.trim(), diagnostico: dx.trim() });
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
          <CamposIdentidad idBase="cr" nombre={nombre} rut={rut} diagnostico={dx} onNombre={setNombre} onRut={setRut} onDiagnostico={setDx} />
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
