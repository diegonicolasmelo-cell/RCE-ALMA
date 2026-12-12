/**
 * 🛡️ Auditoría en Kaptus (PRD_AUDITORIA_EN_KAPTUS.md del RCE, 9-dic-2026). Solo para administradores (columna
 * «admin» de la hoja «usuarios»); el servidor lo vuelve a exigir en cada lectura. Solo MIRA: no corrige ni reenvía.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { leerPase, borrarPase } from "../supervision/pase";
import { PedirClave } from "../supervision/Supervision";
import type { DatosAuditoria, RegistroCelular } from "./tipos";
import { accionEnPalabras, agruparClaves, fechaCorta, motivoEnPalabras, nombreEventoCodigo, queEra } from "./textos";

type Pestana = "problemas" | "cambios" | "registro";

export function Auditoria() {
  const { api, db } = useServicios();
  const sesion = useApp((s) => s.sesion)!;
  const [pase, setPase] = useState<string | null | "cargando">("cargando");
  const [datos, setDatos] = useState<DatosAuditoria | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const [pestana, setPestana] = useState<Pestana>("problemas");

  useEffect(() => { void leerPase(db, sesion.rut).then(setPase); }, [db, sesion.rut]);
  const cargar = useCallback(async (p: string): Promise<void> => {
    setCargando(true);
    const r = await api.auditoriaLeer(p);
    setCargando(false);
    if (r.ok) { setDatos(r); setError(null); return; }
    if (r.error === "NO_AUTORIZADO") { await borrarPase(db); setPase(null); setError("Tu acceso a la auditoría venció o ya no está habilitado: confirma tu clave."); return; }
    setError(r.error === "SIN_CONEXION" || r.error === "RED" ? "Sin conexión: revisa la señal y vuelve a intentar." : `No se pudo leer la auditoría (${r.error}).`);
  }, [api, db]);
  useEffect(() => { if (typeof pase === "string" && pase !== "cargando") void cargar(pase); }, [pase, cargar]);

  if (pase === "cargando") return <div className="cel-cuerpo"><p className="muted">Cargando…</p></div>;
  if (pase === null) return (
    <div className="cel-cuerpo aud">
      {error && <div className="notice warn">{error}</div>}
      <PedirClave correo={sesion.rut} onPase={setPase} sinAcceso="Tu cuenta no tiene la marca «admin» en la hoja «usuarios»." />
    </div>
  );

  return (
    <div className="cel-cuerpo aud">
      <div className="aud-cab">
        <div className="fa-pestanas aud-pestanas" role="tablist" aria-label="Qué ver">
          {([["problemas", "Problemas"], ["cambios", "Cambios"], ["registro", "Registro"]] as const).map(([k, t]) => (
            <button key={k} type="button" role="tab" aria-selected={pestana === k} onClick={() => setPestana(k)}>{t}</button>
          ))}
        </div>
        <button type="button" className="btn sm" aria-label="Actualizar" disabled={cargando} onClick={() => void cargar(pase)}><RefreshCw size={16} aria-hidden /></button>
      </div>
      {error && <div className="notice crit" role="alert">{error}</div>}
      {!datos ? <p className="muted">{cargando ? "Leyendo la auditoría…" : ""}</p> : (
        <>
          <p className="small muted aud-nota">Últimos {datos.dias} días · actualizado {fechaCorta(datos.generado)}. Solo se mira: nada se corrige desde aquí.</p>
          {pestana === "problemas" && <Problemas d={datos} />}
          {pestana === "cambios" && <Cambios d={datos} />}
          {pestana === "registro" && <Registro d={datos} />}
        </>
      )}
    </div>
  );
}

function Seccion({ titulo, n, tono, ayuda, children }: { titulo: string; n: number; tono: "crit" | "warn" | "ok" | "info"; ayuda: string; children: React.ReactNode }) {
  return (
    <section className={`aud-sec ${tono}`} aria-label={titulo}>
      <h2><span>{titulo}</span><span className={`aud-n ${n ? tono : "cero"}`}>{n}</span></h2>
      <p className="small muted">{ayuda}</p>
      {n === 0 ? <p className="aud-vacio">Nada en estos días.</p> : <div className="aud-lista">{children}</div>}
    </section>
  );
}

function FilaRegistroCel({ r, cuando }: { r: RegistroCelular; cuando: "ts" | "creado" }) {
  return (
    <div className="aud-fila">
      <b>{r.cama ? `Cama ${r.cama}` : "Cama ?"} · {queEra(r)}{r.hora ? ` · ${fechaCorta(r.hora)}` : ""}</b>
      {r.motivo && <span>{motivoEnPalabras(r.motivo)}</span>}
      <small>{r.firma ? `Registró ${r.firma} · ` : ""}{cuando === "creado" ? `esperando desde ${fechaCorta(r.creado ?? "")}` : `anotado ${fechaCorta(r.ts ?? "")}`}{r.incompleto ? " · detalle incompleto" : ""}</small>
    </div>
  );
}

function Problemas({ d }: { d: DatosAuditoria }) {
  const claves = agruparClaves(d.claves);
  return (
    <>
      <Seccion titulo="No llegó al RCE" n={d.noLlego.length} tono="crit" ayuda="Registros del celular que el RCE no aceptó o que vencieron esperando.">
        {d.noLlego.map((r, i) => <FilaRegistroCel key={`${r.id}-${i}`} r={r} cuando="ts" />)}
      </Seccion>
      <Seccion titulo="Vínculo cama ↔ paciente" n={d.vinculo.length} tono="crit" ayuda="El registro no coincidía con el paciente de la cama (otro paciente, egreso, traslado o antes del ingreso).">
        {d.vinculo.map((r, i) => <FilaRegistroCel key={`${r.id}-${i}`} r={r} cuando="ts" />)}
      </Seccion>
      <Seccion titulo="Desvinculaciones y reconexiones de VM" n={d.vm.length} tono="info" ayuda="Las que SÍ llegaron al RCE desde el celular: comprueba que se vean en la cama.">
        {d.vm.map((v, i) => (
          <div key={i} className={`aud-fila${/ANUL/i.test(v.estado) ? " anulada" : ""}`}>
            <b>Cama {v.cama} · {nombreEventoCodigo(v.codigo)} · {v.fecha.split("-").reverse().slice(0, 2).join("-")} {v.hora}</b>
            <small>Registró {v.firma || "?"} · episodio {v.episodio || "?"}{/ANUL/i.test(v.estado) ? " · anulado" : ""}</small>
          </div>
        ))}
      </Seccion>
      <Seccion titulo="En espera de entrega" n={d.enEspera.length} tono="warn" ayuda="Llegó al servidor del celular pero todavía no entra al RCE. Se reintenta solo en cada sincronía.">
        {d.enEspera.map((r, i) => <FilaRegistroCel key={`${r.id}-${i}`} r={r} cuando="creado" />)}
      </Seccion>
      <Seccion titulo="Claves mal escritas" n={claves.length} tono={claves.some((c) => c.n >= 3) ? "warn" : "info"} ayuda="Por cuenta. Tres o más puede ser una clave olvidada… o alguien probando.">
        {claves.map((c) => (
          <div key={c.quien} className={`aud-fila${c.n >= 3 ? " alerta" : ""}`}><b>{c.quien || "?"}</b><small>{c.n} {c.n === 1 ? "vez" : "veces"} · la última {fechaCorta(c.ultima)}</small></div>
        ))}
      </Seccion>
      {d.identidad.length > 0 && (
        <Seccion titulo="Envíos con identidad rechazados" n={d.identidad.length} tono="warn" ayuda="Un celular intentó mandar datos que no deben salir (nombre, RUT…): el servidor lo rechazó entero.">
          {d.identidad.map((x, i) => <div key={i} className="aud-fila"><b>{x.quien || "?"}</b><small>{fechaCorta(x.ts)} · {x.campos}</small></div>)}
        </Seccion>
      )}
    </>
  );
}

function Cambios({ d }: { d: DatosAuditoria }) {
  return (
    <Seccion titulo="Cambios" n={d.cambios.length} tono="info" ayuda="Correcciones y anulaciones de Coordinación, limpiezas y cambios de llaves.">
      {d.cambios.map((c, i) => (
        <div key={i} className="aud-fila"><b>{accionEnPalabras(c.accion)}</b>{c.detalle && <span>{c.detalle}</span>}<small>{c.quien || "?"} · {fechaCorta(c.ts)} · {c.fuente === "rce" ? "RCE" : "celular"}</small></div>
      ))}
    </Seccion>
  );
}

function Registro({ d }: { d: DatosAuditoria }) {
  const [texto, setTexto] = useState("");
  const [fuente, setFuente] = useState<"" | "celular" | "rce">("");
  const [cuantos, setCuantos] = useState(100);
  const filas = useMemo(() => {
    const t = texto.trim().toLowerCase();
    return d.registro.filter((f) => (!fuente || f.fuente === fuente) && (!t || `${f.quien} ${f.accion} ${accionEnPalabras(f.accion)} ${f.detalle}`.toLowerCase().includes(t)));
  }, [d.registro, texto, fuente]);
  return (
    <section className="aud-sec" aria-label="Registro">
      <div className="aud-filtros">
        <input type="search" placeholder="Buscar persona, acción o texto" value={texto} onChange={(e) => setTexto(e.target.value)} aria-label="Buscar" />
        <select value={fuente} onChange={(e) => setFuente(e.target.value as "" | "celular" | "rce")} aria-label="De dónde">
          <option value="">Todo</option><option value="celular">Celular</option><option value="rce">RCE</option>
        </select>
      </div>
      <p className="small muted">{filas.length} fila{filas.length === 1 ? "" : "s"}</p>
      <div className="aud-lista">
        {filas.slice(0, cuantos).map((f, i) => (
          <div key={i} className="aud-fila"><b>{accionEnPalabras(f.accion)}</b>{f.detalle && <span>{f.detalle}</span>}<small>{f.quien || "—"} · {fechaCorta(f.ts)} · {f.fuente === "rce" ? "RCE" : "celular"}</small></div>
        ))}
      </div>
      {filas.length > cuantos && <button type="button" className="btn" onClick={() => setCuantos(cuantos + 200)}>Ver más</button>}
    </section>
  );
}
