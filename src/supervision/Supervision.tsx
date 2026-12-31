/**
 * 📋 Perfil Supervisión · Enfermería (PRD_PAUTAS_IAAS.md, 7-dic-2026).
 * Jefatura y Subrogancia (un mismo perfil, una clave cada una) aplican las 21 pautas PCIAAS v0.6 desde el
 * celular o el computador, ven el tablero del mes, el archivo y las hojas IDÉNTICAS al papel para imprimir.
 * Coordinación entra aquí desde su cuenta. Nada de esto toca los registros clínicos.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, BedDouble, ChevronLeft, ClipboardList, FileText, House, Printer } from "lucide-react";
import { nombreCama, sinAnulados, turnoDe } from "@core/index";
import type { EventoClinico } from "@core/index";
import { useServicios } from "../app/contexto";
import { useAhora, useConsulta, useOnline } from "../app/hooks";
import { cerrarSesionServidor } from "../app/cerrarSesion";
import { temaEfectivo, useApp } from "../app/store";
import { FONDO_DIA, FONDO_NOCHE, useColorBarras } from "../app/Marca";
import { CabeceraInicio, PanelCuenta } from "../celular/Inicio";
import type { EstadoSync } from "../celular/Inicio";
import { nuevoId } from "../app/util";
import { guardarMeta, leerMeta } from "../datos/db";
import { CLAVE_SESION } from "../celular/Login";
import { ESTAMENTOS, PAUTAS, armarHojas, cumplePauta, nombreCorto, pautaDe, pide, porGrupo, resumen } from "./catalogo";
import type { Pauta } from "./catalogo";
import { borrarPase, guardarPase, leerPase } from "./pase";
import type { PautaAplicada, Respuesta } from "./tipos";
import { HojaPapel } from "./HojaPapel";
import { HojaPacientes } from "./HojaPacientes";

type Pantalla = "inicio" | "elegir" | "aplicar" | "tablero" | "hojas" | "pacientes";
const CLAVE_ENTERADO = "supervisionEnterado";
const HORAS_AVISO = 24;

const hoyIso = (): string => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"];
const nombreMes = (m: string): string => { const [a, n] = m.split("-"); return `${MESES[Number(n) - 1] ?? n} ${a}`; };
const SUJETO: Record<string, string> = { supervisado: "persona", paciente: "cama", producto: "producto" };
const sujetoDe = (p: Pauta): string => {
  const s = (["supervisado", "paciente", "producto"] as const).filter((c) => pide(p, c)).map((c) => SUJETO[c]);
  return s.join(" + ");
};
const errorTexto = (e: string): string =>
  e === "SESION_PAUTAS" ? "Tu sesión de pautas venció: vuelve a escribir tu clave."
  : e === "SIN_CONEXION" || e === "RED" ? "Sin conexión: no se guardó. Revisa la señal y vuelve a intentar."
  : e === "NO_PUEDE_ANULAR" ? "Solo puede anularla quien la aplicó (dentro de 24 h) o Coordinación."
  : e === "FALTA_CAMA" ? "Falta la cama del paciente."
  : e === "FALTA_SUPERVISADO" ? "Faltan las iniciales del supervisado."
  : e === "FALTA_PRODUCTO" ? "Falta el antiséptico o desinfectante."
  : `No se pudo completar (${e}).`;

/** Autoextubaciones de las últimas 24 h (lo que registra kinesiología), sin nombre del paciente. */
interface AvisoEA { readonly id: string; readonly cama: string; readonly hora: string }

export function Supervision({ onVolver, onRegistro }: { readonly onVolver?: () => void; readonly onRegistro?: () => void }) {
  const servicios = useServicios();
  const { api, db } = servicios;
  const sesion = useApp((s) => s.sesion)!;
  const setSesion = useApp((s) => s.setSesion);
  const avisar = useApp((s) => s.avisar);
  const [pantalla, setPantalla] = useState<Pantalla>("inicio");
  const [pagina, setPagina] = useState<number | null>(null);
  const [mes, setMes] = useState(hoyIso().slice(0, 7));
  const [items, setItems] = useState<readonly PautaAplicada[]>([]);
  const [pase, setPase] = useState<string | null | "cargando">("cargando");
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [verAvisos, setVerAvisos] = useState(false);
  const [verCuenta, setVerCuenta] = useState(false);
  // 8-dic-2026 (Diego): la misma apariencia que kine y médico — cabecera, panel lateral con día/noche y color.
  const online = useOnline();
  const ahora = useAhora();
  const turno = turnoDe(ahora);
  const tema = useApp((s) => s.tema);
  const acento = useApp((s) => s.acento);
  const estilo = useApp((s) => s.estilo);
  const temaVisto = temaEfectivo(tema, turno.tipo);
  useColorBarras(temaVisto === "dark" ? FONDO_NOCHE : FONDO_DIA);
  // Coordinación entra desde la vista de kine (onVolver), que ya fija la apariencia: no se pisa al volver.
  useEffect(() => {
    if (onVolver) return;
    const raiz = document.documentElement.dataset;
    raiz["theme"] = temaVisto; raiz["acento"] = acento; raiz["estilo"] = estilo;
    return () => { delete raiz["theme"]; delete raiz["acento"]; delete raiz["estilo"]; };
  }, [onVolver, temaVisto, acento, estilo]);

  useEffect(() => {
    void leerPase(db, sesion.rut).then(setPase);
  }, [db, sesion.rut]);

  const cargar = useCallback(async (m: string, p: string): Promise<void> => {
    setCargando(true);
    const r = await api.pautaListar(p, m);
    setCargando(false);
    if (r.ok) { setItems(r.items); setError(null); return; }
    if (r.error === "SESION_PAUTAS") { await borrarPase(db); setPase(null); return; }
    setError(errorTexto(r.error));
  }, [api, db]);

  useEffect(() => {
    if (typeof pase === "string" && pase !== "cargando") void cargar(mes, pase);
  }, [pase, mes, cargar]);

  // Campana: autoextubaciones de las últimas 24 h, de los datos que el teléfono ya sincroniza.
  const enterados = useConsulta(async () => (await leerMeta<string[]>(db, CLAVE_ENTERADO)) ?? [], [db], [] as string[]);
  const avisos = useConsulta<readonly AvisoEA[]>(async () => {
    const desde = new Date(Date.now() - (HORAS_AVISO + 24) * 3600_000).toISOString();
    const evs = await db.eventos.where("registradoEn").above(desde).toArray();
    const porEp = new Map<string, EventoClinico[]>();
    for (const e of evs) porEp.set(e.episodioId, [...(porEp.get(e.episodioId) ?? []), e]);
    const out: AvisoEA[] = [];
    const corte = Date.now() - HORAS_AVISO * 3600_000;
    for (const [epId, lista] of porEp) {
      const ep = await db.episodios.get(epId);
      for (const e of sinAnulados(lista)) {
        if (e.tipo !== "AUTOEXTUBACION" || Date.parse(e.registradoEn) < corte) continue;
        out.push({ id: e.id, cama: ep ? nombreCama(ep.cama) : "Cama ?", hora: e.registradoEn });
      }
    }
    return out.sort((a, b) => b.hora.localeCompare(a.hora));
  }, [db], []);
  const nuevos = avisos.filter((a) => !enterados.includes(a.id));
  const enterado = async (id: string): Promise<void> => { await guardarMeta(db, CLAVE_ENTERADO, [...new Set([...enterados, id])].slice(-200)); };

  const salir = async (): Promise<void> => {
    if (onVolver) return onVolver();
    // 8-dic-2026 (Diego): el pase NO se borra al salir, para que al volver con la huella no pida la clave.
    void cerrarSesionServidor(servicios, sesion.rut);
    await db.meta.delete(CLAVE_SESION);
    setSesion(null);
  };

  const sync: EstadoSync = { online, pendientes: 0, noSube: false, sincronizar: () => { if (typeof pase === "string" && pase !== "cargando") void cargar(mes, pase); } };
  const cabeza = (nAvisos: number): JSX.Element => (
    <>
      <div className="sup-cabeza-ini">
        <CabeceraInicio nombre={sesion.nombre} sync={sync} nAvisos={nAvisos} onAvisos={() => setVerAvisos((v) => !v)} onCuenta={() => setVerCuenta(true)} />
        {onVolver && <button type="button" className="btn sm sup-volver" onClick={onVolver}><ChevronLeft size={16} aria-hidden /> Kinesiología</button>}
      </div>
      {verCuenta && <PanelCuenta nombre={sesion.nombre} rol={sesion.rol} turno={turno} nMias={0} sync={sync} onCerrar={() => setVerCuenta(false)} onSalir={() => { setVerCuenta(false); void salir(); }} />}
    </>
  );

  const ir = (p: Pantalla, pag?: number): void => {
    setError(null);
    if (pag !== undefined) setPagina(pag);
    setPantalla(p);
    window.scrollTo?.(0, 0);
    document.getElementById("raiz")?.scrollTo?.(0, 0);
  };

  if (pase === "cargando") return <div className="sup"><p className="muted" style={{ padding: 16 }}>Cargando…</p></div>;
  if (pase === null) return <div className="sup">{cabeza(0)}<PedirClave correo={sesion.rut} onPase={setPase} /></div>;

  const p = pagina !== null ? pautaDe(pagina) : undefined;
  const actual = items.filter((x) => x.fecha.slice(0, 7) === mes);
  const res = resumen(actual);

  return (
    <div className={`sup ${pantalla === "hojas" ? "sup-modo-hojas" : ""}`}>
      {cabeza(nuevos.length)}
      {verAvisos && (
        <section className="sup-panel-avisos" aria-label="Avisos">
          <b>Eventos adversos · últimas {HORAS_AVISO} h</b>
          {avisos.length === 0 ? <p className="muted">Sin autoextubaciones registradas.</p> : avisos.map((a) => (
            <div key={a.id} className={`sup-aviso ${enterados.includes(a.id) ? "leido" : ""}`}>
              <AlertTriangle size={18} aria-hidden />
              <span><b>Autoextubación · {a.cama}</b><br /><small>{horaLegible(a.hora)} · registrada por kinesiología</small></span>
              {!enterados.includes(a.id) && <button type="button" className="btn sm" onClick={() => void enterado(a.id)}>Enterado</button>}
            </div>
          ))}
        </section>
      )}
      {error && <div className="notice crit sup-error" role="alert">{error}</div>}
      <main className="sup-cuerpo">
        {pantalla === "inicio" && (
          <>
            {nuevos.map((a) => (
              <div key={a.id} className="sup-aviso grande" role="alert">
                <AlertTriangle size={22} aria-hidden />
                <span><b>Evento adverso · Autoextubación</b><br />{a.cama} · {horaLegible(a.hora)} · lo registró kinesiología</span>
                <button type="button" className="btn sm" onClick={() => void enterado(a.id)}>Enterado</button>
              </div>
            ))}
            <section className="sup-tarjeta">
              <div className="sup-fila-tit"><b>{nombreMes(mes)}</b>{cargando && <small className="muted">actualizando…</small>}</div>
              <div className="sup-cifras">
                <div><b>{res.a}</b><small>observaciones</small></div>
                <div><b className="sup-acento">{res.pct === null ? "—" : `${Math.round(res.pct)} %`}</b><small>cumplen</small></div>
                <div><b>{new Set(actual.filter((x) => !x.anulada).map((x) => x.pagina)).size}</b><small>de {PAUTAS.length} pautas</small></div>
              </div>
            </section>
            <button type="button" className="btn primary sup-aplicar" onClick={() => ir("elegir")}><ClipboardList size={22} aria-hidden /> Aplicar pauta</button>
            {onRegistro && <button type="button" className="btn sup-aplicar sup-registro" onClick={onRegistro}><BedDouble size={22} aria-hidden /> Registro de pacientes</button>}
            {onRegistro && <button type="button" className="btn sup-aplicar" onClick={() => ir("pacientes")}><Printer size={22} aria-hidden /> Hoja de pacientes</button>}
            <section>
              <h2 className="sup-sub">Lo último aplicado</h2>
              {actual.length === 0 ? <p className="muted">Aún no hay pautas este mes.</p> : (
                <div className="sup-lista">
                  {[...actual].reverse().slice(0, 6).map((x) => <FilaPauta key={x.id} x={x} />)}
                </div>
              )}
            </section>
          </>
        )}

        {pantalla === "elegir" && (
          <>
            <TituloVolver texto="Elegir pauta" onVolver={() => ir("inicio")} />
            <p className="muted sup-nota">Todas las pautas sirven para cualquier paciente. Las del paciente piden la cama; las del personal, no.</p>
            {porGrupo().map((g) => (
              <section key={g.grupo}>
                <h2 className="sup-sub">{g.grupo}</h2>
                <div className="sup-lista">
                  {g.pautas.map((x) => (
                    <button key={x.pagina} type="button" className="sup-pauta" onClick={() => ir("aplicar", x.pagina)}>
                      <span className="pag">pág. {x.pagina}</span>
                      <span className="nom">{nombreCorto(x)}<small>{sujetoDe(x)}</small></span>
                    </button>
                  ))}
                </div>
              </section>
            ))}
          </>
        )}

        {pantalla === "aplicar" && p && (
          <Aplicar
            key={p.pagina}
            pauta={p}
            onVolver={() => ir("elegir")}
            onGuardar={async (reg, otro) => {
              const r = await api.pautaGuardar(pase, reg);
              if (!r.ok) {
                if (r.error === "SESION_PAUTAS") { await borrarPase(db); setPase(null); }
                return errorTexto(r.error);
              }
              avisar(r.cumple === "SI" ? "Pauta guardada · Cumple" : r.cumple === "NO" ? "Pauta guardada · No cumple" : "Pauta guardada");
              void cargar(mes === reg.fecha.slice(0, 7) ? mes : reg.fecha.slice(0, 7), pase);
              if (mes !== reg.fecha.slice(0, 7)) setMes(reg.fecha.slice(0, 7));
              if (!otro) ir("inicio");
              return null;
            }}
          />
        )}

        {pantalla === "tablero" && <Tablero mes={mes} setMes={setMes} items={actual} onHojas={() => ir("hojas")} onAnular={async (id) => {
          const r = await api.pautaAnular(pase, id);
          if (!r.ok) { setError(errorTexto(r.error)); return; }
          avisar("Pauta anulada");
          void cargar(mes, pase);
        }} />}

        {pantalla === "pacientes" && <HojaPacientes onVolver={() => ir("inicio")} />}

        {pantalla === "hojas" && <Hojas mes={mes} items={actual} onVolver={() => ir("tablero")} />}
      </main>
      {pantalla !== "hojas" && pantalla !== "aplicar" && (
        <nav className={`barra-inf solo-lectura sup-nav-inf${onRegistro ? " con-registro" : ""}`} aria-label="Navegación">
          <button type="button" aria-current={pantalla === "inicio" ? "page" : undefined} onClick={() => ir("inicio")}><House size={21} aria-hidden /> Inicio</button>
          <button type="button" aria-current={pantalla === "elegir" ? "page" : undefined} onClick={() => ir("elegir")}><ClipboardList size={21} aria-hidden /> Pautas</button>
          <button type="button" aria-current={pantalla === "tablero" ? "page" : undefined} onClick={() => ir("tablero")}><FileText size={21} aria-hidden /> Tablero</button>
          {onRegistro && <button type="button" onClick={onRegistro}><BedDouble size={21} aria-hidden /> Registro</button>}
        </nav>
      )}
    </div>
  );
}

function horaLegible(iso: string): string {
  const d = new Date(iso);
  const hoy = new Date();
  const dia = d.toDateString() === hoy.toDateString() ? "hoy" : `${String(d.getDate()).padStart(2, "0")}-${String(d.getMonth() + 1).padStart(2, "0")}`;
  return `${dia} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function TituloVolver({ texto, onVolver, extra }: { texto: string; onVolver: () => void; extra?: React.ReactNode }) {
  return (
    <div className="sup-titulo">
      <button type="button" className="btn sm" onClick={onVolver} aria-label="Volver"><ChevronLeft size={18} aria-hidden /></button>
      <h1>{texto}</h1>
      {extra}
    </div>
  );
}

function FilaPauta({ x }: { x: PautaAplicada }) {
  const p = pautaDe(x.pagina);
  const quien = [x.supervisado, x.estamento, x.producto, x.cama ? nombreCama(x.cama) : ""].filter(Boolean).join(" · ");
  return (
    <div className={`sup-fila ${x.anulada ? "anulada" : ""}`}>
      <span><b>{p ? nombreCorto(p) : `pág. ${x.pagina}`}</b><small>{x.fecha.split("-").reverse().join("-")} · {quien}</small></span>
      <span className={x.anulada ? "muted" : x.cumple === "SI" ? "sup-ok" : x.cumple === "NO" ? "sup-no" : "muted"}>{x.anulada ? "Anulada" : x.cumple === "SI" ? "Cumple" : x.cumple === "NO" ? "No cumple" : "N/A"}</span>
    </div>
  );
}

/** Sin pase (entró con huella, o venció): la clave otra vez. */
export function PedirClave({ correo, onPase, sinAcceso = "Este usuario no tiene acceso a las pautas." }: { correo: string; onPase: (p: string) => void; sinAcceso?: string }) {
  const { api, db } = useServicios();
  const [clave, setClave] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  return (
    <form className="sup-cuerpo sup-tarjeta" onSubmit={(e) => {
      e.preventDefault();
      void (async () => {
        setCargando(true);
        const r = await api.login(correo, clave);
        setCargando(false);
        if (!r.ok) return setError(r.error === "PIN_INCORRECTO" ? "Clave incorrecta." : "No se pudo confirmar la clave. Revisa la conexión.");
        if (!r.pase) return setError(sinAcceso);
        await guardarPase(db, { correo, pase: r.pase, vence: r.paseVence ?? "" });
        onPase(r.pase);
      })();
    }}>
      <b>Confirma tu clave</b>
      <p className="muted">Se pide una sola vez en este celular; después basta con la huella.</p>
      <div className="f"><label htmlFor="sup-clave">Clave</label><input id="sup-clave" type="password" autoComplete="current-password" value={clave} onChange={(e) => setClave(e.target.value)} /></div>
      {error && <div className="notice crit" role="alert">{error}</div>}
      <button type="submit" className="btn primary" disabled={cargando || !clave}>{cargando ? "Confirmando…" : "Continuar"}</button>
    </form>
  );
}

const ETQ: Record<Respuesta, string> = { S: "Sí", N: "No", NA: "N/A" };
const PRODUCTOS = ["Alcohol 70 %", "Alcohol gel", "Clorhexidina 2 %", "Clorhexidina jabonosa 2 %", "Clorhexidina 0,12 %", "Povidona yodada", "Cloro 0,5 %", "Amonio cuaternario"];

function Aplicar({ pauta, onVolver, onGuardar }: { pauta: Pauta; onVolver: () => void; onGuardar: (reg: Parameters<ReturnType<typeof useServicios>["api"]["pautaGuardar"]>[1], otro: boolean) => Promise<string | null> }) {
  const { repo } = useServicios();
  const camas = useConsulta(async () => (await repo.episodiosActivos()).map((e) => e.cama), [repo], [] as string[]);
  const n = pauta.requisitos.length;
  const [fecha, setFecha] = useState(hoyIso());
  const [supervisado, setSupervisado] = useState("");
  const [estamento, setEstamento] = useState("");
  const [cama, setCama] = useState("");
  const [producto, setProducto] = useState("");
  const [resp, setResp] = useState<(Respuesta | null)[]>(() => Array(n).fill(null));
  const [error, setError] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  const cumple = cumplePauta(resp, n);
  const etq = (id: string): string => pauta.campos.find((c) => c.id === id)?.etiqueta ?? id;

  const guardar = async (otro: boolean): Promise<void> => {
    setError(null);
    if (pide(pauta, "supervisado") && !supervisado.trim()) return setError(`Falta: ${etq("supervisado")}.`);
    if (pide(pauta, "estamento") && !estamento) return setError("Falta el estamento.");
    if (pide(pauta, "paciente") && !cama) return setError("Falta la cama del paciente.");
    if (pide(pauta, "producto") && !producto.trim()) return setError("Falta el antiséptico o desinfectante.");
    const falta = resp.findIndex((r) => r === null);
    if (falta >= 0) return setError(`Falta responder el requisito ${falta + 1}.`);
    setGuardando(true);
    const e = await onGuardar({
      id: nuevoId(), pagina: pauta.pagina, fecha,
      ...(pide(pauta, "supervisado") ? { supervisado: supervisado.trim() } : {}),
      ...(pide(pauta, "estamento") ? { estamento } : {}),
      ...(pide(pauta, "paciente") ? { cama: parseInt(cama.replace(/\D/g, ""), 10) } : {}),
      ...(pide(pauta, "producto") ? { producto: producto.trim() } : {}),
      respuestas: resp as Respuesta[]
    }, otro);
    setGuardando(false);
    if (e) return setError(e);
    if (otro) {
      // La misma pauta en blanco para el siguiente funcionario (fecha y cama se mantienen).
      setSupervisado(""); setEstamento(""); setProducto("");
      setResp(Array(n).fill(null));
      document.getElementById("raiz")?.scrollTo?.(0, 0);
      window.scrollTo?.(0, 0);
    }
  };

  let seccion: string | undefined;
  return (
    <div className="sup-aplicar-form">
      <TituloVolver texto={nombreCorto(pauta)} onVolver={onVolver} extra={<span className="sup-pag">pág. {pauta.pagina}</span>} />
      <p className="sup-objetivo">{pauta.instrucciones}</p>
      {pauta.nota && (
        <details className="sup-detalle"><summary>{pauta.nota.titulo}</summary><ul>{pauta.nota.items.map((t) => <li key={t}>{t}</li>)}</ul></details>
      )}
      <section className="sup-tarjeta sup-campos">
        <div className="f"><label htmlFor="sup-fecha">Fecha</label><input id="sup-fecha" type="date" value={fecha} max={hoyIso()} onChange={(e) => setFecha(e.target.value || hoyIso())} /></div>
        {pide(pauta, "supervisado") && (
          <div className="f"><label htmlFor="sup-sup">{etq("supervisado")}</label><input id="sup-sup" value={supervisado} maxLength={60} autoComplete="off" placeholder="Iniciales, como en el papel" onChange={(e) => setSupervisado(e.target.value)} /></div>
        )}
        {pide(pauta, "estamento") && (
          <div className="sup-grupo-btn" role="radiogroup" aria-label="Estamento">
            <span className="sup-etq">Estamento</span>
            <div>{ESTAMENTOS.map((e) => <button key={e} type="button" role="radio" aria-checked={estamento === e} className={estamento === e ? "on" : ""} onClick={() => setEstamento(e)}>{e}</button>)}</div>
          </div>
        )}
        {pide(pauta, "paciente") && (
          <div className="f">
            <label htmlFor="sup-cama">Cama del paciente <small className="muted">(la «{etq("paciente")}» sale sola en la hoja)</small></label>
            <select id="sup-cama" value={cama} onChange={(e) => setCama(e.target.value)}>
              <option value="">Elegir cama…</option>
              {camas.map((c) => <option key={c} value={c}>{nombreCama(c)}</option>)}
            </select>
          </div>
        )}
        {pide(pauta, "producto") && (
          <div className="f">
            <label htmlFor="sup-prod">{etq("producto")}</label>
            <input id="sup-prod" list="sup-productos" value={producto} maxLength={60} autoComplete="off" placeholder="Alcohol, clorhexidina…" onChange={(e) => setProducto(e.target.value)} />
            <datalist id="sup-productos">{PRODUCTOS.map((x) => <option key={x} value={x} />)}</datalist>
          </div>
        )}
      </section>
      <section className="sup-requisitos" aria-label="Requisitos">
        {pauta.requisitos.map((r, i) => {
          const cab = r.seccion && r.seccion !== seccion ? r.seccion : null;
          seccion = r.seccion;
          return (
            <div key={i}>
              {cab && <h3 className="sup-seccion">{cab}</h3>}
              <div className={`sup-req ${resp[i] === "N" ? "no" : ""}`}>
                <p><span className="n">{i + 1}.</span> {r.texto}</p>
                <div className="sup-sino" role="radiogroup" aria-label={`Requisito ${i + 1}`}>
                  {pauta.opciones.map((o) => (
                    <button key={o} type="button" role="radio" aria-checked={resp[i] === o} className={`${resp[i] === o ? "on" : ""} op-${o}`} onClick={() => setResp((v) => v.map((x, j) => (j === i ? o : x)))}>{ETQ[o]}</button>
                  ))}
                </div>
              </div>
            </div>
          );
        })}
      </section>
      <div className={`sup-cumple ${cumple === true ? "si" : cumple === false ? "no" : ""}`} aria-live="polite">
        Cumple: <b>{cumple === null ? "—" : cumple ? "Sí" : "No"}</b>
        <small>{pauta.opciones.includes("NA") ? "Todos los que aplican en Sí (N/A no cuenta)." : "Todos los requisitos en Sí."}</small>
      </div>
      {error && <div className="notice crit" role="alert">{error}</div>}
      <div className="sup-guardar">
        <button type="button" className="btn" disabled={guardando} onClick={() => void guardar(false)}>Guardar</button>
        <button type="button" className="btn primary" disabled={guardando} onClick={() => void guardar(true)}>{guardando ? "Guardando…" : "Guardar y otro ›"}</button>
      </div>
    </div>
  );
}

function Tablero({ mes, setMes, items, onHojas, onAnular }: { mes: string; setMes: (m: string) => void; items: readonly PautaAplicada[]; onHojas: () => void; onAnular: (id: string) => Promise<void> }) {
  const [filtro, setFiltro] = useState<number | "todas">("todas");
  const vig = items.filter((x) => !x.anulada);
  const res = resumen(vig);
  const porPauta = useMemo(() => PAUTAS.map((p) => ({ p, r: resumen(vig.filter((x) => x.pagina === p.pagina)) })).filter((x) => x.r.a > 0).sort((a, b) => b.r.a - a.r.a), [vig]);
  const porEstamento = useMemo(() => {
    const est = [...new Set(vig.map((x) => x.estamento).filter(Boolean))];
    return est.map((e) => ({ e, r: resumen(vig.filter((x) => x.estamento === e)) })).sort((a, b) => b.r.a - a.r.a);
  }, [vig]);
  const fallas = useMemo(() => {
    const out: { req: string; pauta: string; no: number; de: number }[] = [];
    for (const p of PAUTAS) {
      const de = vig.filter((x) => x.pagina === p.pagina);
      p.requisitos.forEach((r, i) => {
        const aplican = de.filter((x) => x.respuestas[i] === "S" || x.respuestas[i] === "N");
        const no = aplican.filter((x) => x.respuestas[i] === "N").length;
        if (no > 0) out.push({ req: r.texto, pauta: nombreCorto(p), no, de: aplican.length });
      });
    }
    return out.sort((a, b) => b.no / b.de - a.no / a.de || b.no - a.no).slice(0, 6);
  }, [vig]);
  const lista = [...items].filter((x) => filtro === "todas" || x.pagina === filtro).reverse();
  const barra = (v: number | null) => <span className="sup-barra"><i style={{ width: `${v ?? 0}%`, background: v === null ? "var(--line)" : v >= 85 ? "var(--accent)" : v >= 70 ? "var(--warn)" : "var(--crit)" }} /></span>;

  return (
    <div className="sup-tablero">
      <div className="sup-titulo">
        <h1>Tablero</h1>
        <input type="month" aria-label="Mes" value={mes} max={hoyIso().slice(0, 7)} onChange={(e) => e.target.value && setMes(e.target.value)} />
        <button type="button" className="btn" onClick={onHojas}><Printer size={16} aria-hidden /> Hojas del mes</button>
      </div>
      <div className="sup-cifras grandes">
        <div><small>Observaciones (a)</small><b>{res.a}</b></div>
        <div><small>Cumplen (b)</small><b>{res.b}</b></div>
        <div><small>No cumplen (c)</small><b>{res.c}</b></div>
        <div><small>% Cumplimiento (b/a)·100</small><b className="sup-acento">{res.pct === null ? "—" : `${res.pct} %`}</b></div>
      </div>
      <div className="sup-columnas">
        <section className="sup-tarjeta">
          <h2 className="sup-sub">Por pauta</h2>
          {porPauta.length === 0 ? <p className="muted">Sin pautas aplicadas en {nombreMes(mes)}.</p> : (
            <table className="sup-tabla">
              <thead><tr><th>Pauta</th><th className="num">a</th><th className="num">b</th><th>% cumplimiento</th></tr></thead>
              <tbody>{porPauta.map(({ p, r }) => <tr key={p.pagina}><td><small className="muted">pág. {p.pagina}</small> {nombreCorto(p)}</td><td className="num">{r.a}</td><td className="num">{r.b}</td><td>{barra(r.pct)} <b>{r.pct === null ? "—" : `${Math.round(r.pct)} %`}</b></td></tr>)}</tbody>
            </table>
          )}
        </section>
        <div className="sup-pila">
          <section className="sup-tarjeta">
            <h2 className="sup-sub">Requisitos que más fallan</h2>
            {fallas.length === 0 ? <p className="muted">Ninguno en No este mes.</p> : fallas.map((f) => (
              <div key={f.pauta + f.req} className="sup-falla"><b>{f.no} de {f.de}</b><span>{f.req}<small>{f.pauta}</small></span></div>
            ))}
          </section>
          <section className="sup-tarjeta">
            <h2 className="sup-sub">Por estamento</h2>
            {porEstamento.length === 0 ? <p className="muted">—</p> : porEstamento.map(({ e, r }) => (
              <div key={e} className="sup-est"><span>{e}</span>{barra(r.pct)}<b>{r.pct === null ? "—" : `${Math.round(r.pct)} %`} <small>({r.a})</small></b></div>
            ))}
          </section>
        </div>
      </div>
      <section className="sup-tarjeta">
        <div className="sup-fila-tit">
          <h2 className="sup-sub">Archivo · {nombreMes(mes)}</h2>
          <select aria-label="Filtrar por pauta" value={String(filtro)} onChange={(e) => setFiltro(e.target.value === "todas" ? "todas" : Number(e.target.value))}>
            <option value="todas">Todas las pautas</option>
            {PAUTAS.map((p) => <option key={p.pagina} value={p.pagina}>pág. {p.pagina} · {nombreCorto(p)}</option>)}
          </select>
        </div>
        {lista.length === 0 ? <p className="muted">Nada que mostrar.</p> : (
          <div className="sup-scroll">
            <table className="sup-tabla archivo">
              <thead><tr><th>Fecha</th><th>Pauta</th><th>Supervisado / cama</th><th>Aplicó</th><th>Resultado</th><th /></tr></thead>
              <tbody>{lista.map((x) => {
                const p = pautaDe(x.pagina);
                return (
                  <tr key={x.id} className={x.anulada ? "anulada" : ""}>
                    <td>{x.fecha.split("-").reverse().join("-")}</td>
                    <td>{p ? nombreCorto(p) : x.pagina}</td>
                    <td>{[x.supervisado, x.estamento, x.producto, x.cama ? nombreCama(x.cama) : ""].filter(Boolean).join(" · ")}</td>
                    <td>{x.aplico}{x.origen === "kinesiologia" && <small className="muted"> (kine)</small>}</td>
                    <td className={x.anulada ? "muted" : x.cumple === "SI" ? "sup-ok" : x.cumple === "NO" ? "sup-no" : "muted"}>{x.anulada ? "Anulada" : x.cumple === "SI" ? "Cumple" : x.cumple === "NO" ? "No cumple" : "N/A"}</td>
                    <td>{!x.anulada && x.origen === "supervision" && <button type="button" className="btn sm" onClick={() => void onAnular(x.id)}>Anular</button>}</td>
                  </tr>
                );
              })}</tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function Hojas({ mes, items, onVolver }: { mes: string; items: readonly PautaAplicada[]; onVolver: () => void }) {
  const [filtro, setFiltro] = useState<number | "todas">("todas");
  const hojas = armarHojas(items).filter((h) => filtro === "todas" || h.pauta.pagina === filtro);
  return (
    <div className="sup-hojas">
      <div className="sup-titulo no-imprimir">
        <button type="button" className="btn sm" onClick={onVolver} aria-label="Volver"><ChevronLeft size={18} aria-hidden /></button>
        <h1>Hojas · {nombreMes(mes)}</h1>
        <select aria-label="Pauta" value={String(filtro)} onChange={(e) => setFiltro(e.target.value === "todas" ? "todas" : Number(e.target.value))}>
          <option value="todas">Todas ({armarHojas(items).length} hojas)</option>
          {[...new Set(armarHojas(items).map((h) => h.pauta.pagina))].map((pg) => { const p = pautaDe(pg)!; return <option key={pg} value={pg}>pág. {pg} · {nombreCorto(p)}</option>; })}
        </select>
        <button type="button" className="btn primary" disabled={!hojas.length} onClick={() => window.print()}><Printer size={16} aria-hidden /> Imprimir</button>
      </div>
      <p className="muted no-imprimir sup-nota">Copia fiel de la PCIAAS v0.6: la hoja original con lo registrado escrito encima. Una hoja por pauta y por supervisor, en orden de fecha.</p>
      {hojas.length === 0 ? <p className="muted no-imprimir">Sin pautas en {nombreMes(mes)}.</p> : hojas.map((h, i) => <HojaPapel key={i} hoja={h} />)}
    </div>
  );
}
