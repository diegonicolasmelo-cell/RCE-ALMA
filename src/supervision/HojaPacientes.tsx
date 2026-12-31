import { useEffect, useMemo, useState } from "react";
import { ChevronLeft, Printer } from "lucide-react";
import { hojaEnfermeriaHtml, turnoDe } from "@core/index";
import { useServicios } from "../app/contexto";
import { useAhora, useConsulta } from "../app/hooks";
import { useApp } from "../app/store";
import { VisorHoja } from "../celular/VisorHoja";
import { useCargarPacientesRce, usePacientesRce } from "../celular/pacientesRce";
import { useDatosUnidad } from "../estacion/datos";
import { AISLAMIENTOS, KPC, actualizarNotas, armarPacientes, cambiarNota, filaDe, leerNotas, notaDe, podar } from "./notasHojaPacientes";
import type { CambioHoja, NotasHoja, PacienteHoja } from "./notasHojaPacientes";

const p2 = (n: number): string => String(n).padStart(2, "0");

/** Hoja de pacientes de la jefatura de enfermería (30-dic-2026): se rellena aquí y se imprime. No escribe en el servidor. */
export function HojaPacientes({ onVolver }: { readonly onVolver: () => void }) {
  const { db } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const ahora = useAhora(30_000);
  const turno = turnoDe(ahora).clave;
  useCargarPacientesRce();
  const datos = useDatosUnidad();
  const censo = usePacientesRce((s) => s.censo);
  const porCama = usePacientesRce((s) => s.porCama);
  const guardadas = useConsulta<NotasHoja | null>(() => leerNotas(db), [db], null);
  // Lo recién escrito se ve de inmediato, sin esperar a la base local (si no, el cursor salta).
  const [notas, setNotas] = useState<NotasHoja | null>(null);
  const [ver, setVer] = useState(false);
  useEffect(() => { if (guardadas) setNotas((n) => n ?? guardadas); }, [guardadas]);

  const pacientes = useMemo(() => armarPacientes(
    datos.episodios.map((ep) => ({ ep, ultimo: datos.controles.get(ep.id)?.at(-1) ?? null, eventos: datos.eventos.get(ep.id) ?? [], apks: [] })),
    censo, porCama, datos.identidades, ahora
  ), [datos, censo, porCama, ahora]);

  useEffect(() => {
    void actualizarNotas(db, (n) => podar(n, pacientes, censo)).catch(() => {});
  }, [db, pacientes, censo]);

  const cambiar = (p: PacienteHoja, c: CambioHoja): void => {
    setNotas((n) => cambiarNota(n ?? {}, p, c, turno));
    actualizarNotas(db, (n) => cambiarNota(n, p, c, turno)).catch(() => avisar("No se pudo guardar en este equipo. Imprime antes de salir."));
  };

  const filas = pacientes.map((p) => ({ p, f: filaDe(p, notaDe(notas ?? {}, p), turno) }));
  const sinDatos = filas.filter(({ f }) => !f.nombre || !f.rut).length;
  const fecha = `${p2(ahora.getDate())}-${p2(ahora.getMonth() + 1)}-${ahora.getFullYear()}`;

  return (
    <div className="hoja-enf">
      <div className="sup-titulo">
        <button type="button" className="btn sm" onClick={onVolver} aria-label="Volver"><ChevronLeft size={18} aria-hidden /></button>
        <h1>Hoja de pacientes</h1>
        <button type="button" className="btn primary" disabled={!notas || filas.length === 0} onClick={() => setVer(true)}><Printer size={16} aria-hidden /> Ver e imprimir</button>
      </div>
      <p className="muted sup-nota">Lo que rellenas queda guardado solo en este equipo. TENS y enfermero/a se borran al cambiar el turno.</p>
      {sinDatos > 0 && <p className="notice">En {sinDatos === 1 ? "1 cama falta" : `${sinDatos} camas faltan`} el nombre o el RUT: el RCE no los envió. En la hoja queda el espacio para escribirlos.</p>}
      {!notas ? <p className="muted">Cargando…</p> : filas.length === 0 ? <p className="muted">Sin pacientes en la unidad.</p> : filas.map(({ p, f }) => {
        const texto = (campo: "diagnostico" | "tens" | "enf", etiqueta: string, max: number): JSX.Element => (
          <label className={`he-campo he-${campo}`}><span>{etiqueta}</span>
            <input type="text" autoComplete="off" maxLength={max} value={f[campo]} onChange={(e) => cambiar(p, { [campo]: e.target.value })} />
          </label>
        );
        const casilla = (campo: "cvc" | "cup" | "vmi", etiqueta: string): JSX.Element => (
          <label className="he-casilla"><input type="checkbox" checked={f[campo]} onChange={(e) => cambiar(p, { [campo]: e.target.checked })} /><span>{etiqueta}</span></label>
        );
        return (
          <section key={p.claves[0]} className="sup-tarjeta he-paciente" aria-label={f.cama}>
            <div className="he-quien"><b>{f.cama}</b>{f.dia !== null && <span className="muted">Día {f.dia}</span>}<b>{f.nombre}</b><span>{f.rut}</span></div>
            <div className="he-campos">
              {p.diagnostico
                ? <div className="he-campo he-diagnostico"><span>Diagnóstico</span><p className="he-dx">{p.diagnostico}</p></div>
                : texto("diagnostico", "Diagnóstico", 160)}
              <label className="he-campo he-aislamiento"><span>Tipo de aislamiento</span>
                <select value={f.aislamiento} onChange={(e) => cambiar(p, { aislamiento: e.target.value })}>
                  <option value="">—</option>
                  {/* Lo escrito cuando era texto libre se sigue viendo hasta que se cambie. */}
                  {[...new Set([...AISLAMIENTOS, f.aislamiento])].filter(Boolean).map((a) => <option key={a}>{a}</option>)}
                </select>
              </label>
              <label className="he-campo"><span>KPC</span>
                <select value={f.kpc} onChange={(e) => cambiar(p, { kpc: e.target.value })}>
                  <option value="">—</option>
                  {KPC.map((k) => <option key={k}>{k}</option>)}
                </select>
              </label>
              <div className="he-casillas">{casilla("cvc", "CVC")}{casilla("cup", "CUP")}{casilla("vmi", "VMI")}</div>
              {texto("tens", "TENS", 40)}
              {texto("enf", "Enfermero/a", 40)}
            </div>
          </section>
        );
      })}
      {ver && <VisorHoja titulo="Hoja de pacientes" html={hojaEnfermeriaHtml(filas.map(({ f }) => f), fecha)} onCerrar={() => setVer(false)} />}
    </div>
  );
}
