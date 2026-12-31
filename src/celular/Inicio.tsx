/**
 * El marco del inicio del celular: saludo con la campana y la cuenta, barra inferior con el «+»,
 * la hoja «¿Qué quieres registrar?», el panel lateral de la cuenta, los avisos, «Controles»
 * (lo que uno registró) y la ayuda.
 */

import { HuellasDeMiCuenta } from "./ActivarHuella";
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
  Activity,
  ArrowLeftRight,
  BedDouble,
  Bell,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  ClipboardCheck,
  ClipboardList,
  Flag,
  Droplet,
  HeartPulse,
  Mic,
  History,
  Moon,
  Plus,
  RefreshCw,
  Sun,
  SunMoon,
  Timer,
  UserPlus,
  Wifi,
  Wrench,
  WifiOff,
  ShieldCheck, X } from "lucide-react";
import { CAMAS_UNIDAD, buscarProfesional, contextoFiltros, ETIQUETA_MODALIDAD, describirEvento, esViaAereaArtificial, fechaEstandar, fechaEtiquetaAhora, hallazgosPendientes, hallazgosSugeridos, sinAnulados, etiquetaTurno, etiquetaRol, eventosSinMonitorizar, nombreCama, turnoDe, turnosVisiblesMisControles, HORAS_GRACIA_MIS_CONTROLES, distingueIngreso } from "@core/index";
import type { Control, ElementoCircuito, Episodio, EventoClinico, TurnoGuardia } from "@core/index";
import { baseEvento } from "./eventos-ui";
import { ACENTOS, useApp } from "../app/store";
import { FichaAlma } from "./FichaAlma";
import { useServicios } from "../app/contexto";
import { iniciarCodigoPcr } from "./CodigoPcr";
import { avisoVozLeido, marcarAvisoVozLeido, motivoSinVoz, vozDisponible } from "./voz";
import bannerDia from "../app/iconos/kaptus-dia.png?inline";
import bannerNoche from "../app/iconos/kaptus-noche.png?inline";
import type { Sesion, Tema, VistaCelular } from "../app/store";

/**
 * El boton «atras» del telefono: antes de salir de la pantalla, cada ventana abierta (sabana, ingreso,
 * cambio de cama) tiene la oportunidad de cerrarse. Quien la cierra llama a preventDefault().
 */
export const EVENTO_ATRAS = "kapta:atras";

/** Cierra lo que este componente tenga abierto cuando se toca «atras». */
export function useAtras(abierto: boolean, cerrar: () => void): void {
  const fn = useRef(cerrar);
  fn.current = cerrar;
  useEffect(() => {
    if (!abierto) return;
    const alAtras = (e: Event): void => {
      if (e.defaultPrevented) return;
      e.preventDefault();
      fn.current();
    };
    window.addEventListener(EVENTO_ATRAS, alAtras);
    return () => window.removeEventListener(EVENTO_ATRAS, alAtras);
  }, [abierto]);
}

export interface ResumenCama {
  readonly ep: Episodio;
  readonly controles: readonly Control[];
  readonly eventos: readonly EventoClinico[];
}

export interface EstadoSync {
  readonly online: boolean;
  readonly pendientes: number;
  readonly noSube: boolean;
  readonly sincronizar: () => void;
}

/** «Klgo. Diego Melo» -> «Diego Melo» (y «Int.» del interno). */
export const nombreSinTitulo = (nombre: string): string => nombre.replace(/^(Klg[oa]|Int)\.?\s+/i, "");
const inicial = (nombre: string): string => (nombreSinTitulo(nombre)[0] ?? "?").toUpperCase();

export interface Aviso {
  readonly id: string;
  readonly tipo: "crit" | "warn";
  readonly titulo: string;
  readonly detalle: string;
  readonly episodioId?: string;
  /** Aviso de filtro (29-nov-2026): el botón dice «Cambiar» y registra el cambio ahí mismo. */
  readonly filtro?: ElementoCircuito;
}

/**
 * Las alertas del médico (Diego, 7-dic-2026): «los eventos que anoten los kinesiólogos», sacando los cambios de
 * filtros y TrachCare y la KTM. Tampoco entran los registros de trámite (correcciones, anulaciones, ronda de
 * equipos, notas de entrega, controles de la PVE) ni lo que anotó un médico. Las de las últimas 12 horas, lo más
 * nuevo arriba; las graves en rojo.
 */
const FUERA_ALERTA_MEDICO: ReadonlySet<string> = new Set(["CAMBIO_HMEF", "CAMBIO_FILTRO", "TERAPIA_FISICA", "ANULACION_EVENTO", "CORRECCION_EVENTO", "RONDA_EQUIPOS", "CAMBIO_EQUIPOS", "NOTA_ENTREGA", "CONTROL_PVE", "REEVAL_POST_EXTUB", "HISTORIA_MEDICA"]);
const GRAVES_MEDICO: ReadonlySet<string> = new Set(["AUTOEXTUBACION", "REINTUBACION", "FALLA_POST_EXTUB", "PCR", "EVENTO_CENTINELA", "DECANULACION"]);
export const HORAS_ALERTA_MEDICO = 12;
export function avisosMedico(resumen: readonly ResumenCama[], esDeMedico: (rut: string) => boolean, ahora: Date = new Date()): Aviso[] {
  const desde = ahora.getTime() - HORAS_ALERTA_MEDICO * 3600_000;
  return resumen
    .flatMap((r) => sinAnulados(r.eventos)
      .filter((e) => !FUERA_ALERTA_MEDICO.has(e.tipo) && !esDeMedico(e.rutAutor) && Date.parse(e.registradoEn) >= desde && Date.parse(e.registradoEn) <= ahora.getTime() + 60_000)
      .map((e) => ({ e, r })))
    .sort((a, b) => (a.e.registradoEn < b.e.registradoEn ? 1 : -1))
    .map(({ e, r }) => ({ id: e.id, tipo: GRAVES_MEDICO.has(e.tipo) ? "crit" : "warn", titulo: `${nombreCama(r.ep.cama)} · ${e.hora}`, detalle: describirEvento(e, r.eventos) }));
}

/** Lo pendiente: eventos sin su control de monitorización y lo que no sube. Nada que decida el clínico. */
export function avisosDe(resumen: readonly ResumenCama[], sync: EstadoSync, esMia?: (e: Episodio) => boolean, ahora: Date = new Date()): Aviso[] {
  const lista: Aviso[] = [];
  for (const r of resumen) {
    const ultimo = r.controles.at(-1);
    for (const e of eventosSinMonitorizar(r.eventos, ultimo ? [ultimo] : [])) {
      lista.push({ id: e.id, tipo: "crit", titulo: `${nombreCama(r.ep.cama)} · Evento sin monitorización`, detalle: `${describirEvento(e, r.eventos)} · ${e.hora}`, episodioId: r.ep.id });
    }
    // Ronda y filtros (23-nov-2026): solo a quien tiene la cama. Lo que encontró la ronda queda hasta
    // que se resuelve; y lo vencido aparece solo, aunque nadie haya pasado la ronda.
    if (esMia && esMia(r.ep)) {
      const p = hallazgosPendientes(r.eventos, ahora);
      const vistos = new Set<string>();
      if (p) for (const h of p.hallazgos) {
        if (h.elemento) vistos.add(h.elemento);
        lista.push({ id: `ronda-${p.ronda.id}-${h.texto}`, tipo: "warn", titulo: `${nombreCama(r.ep.cama)} · Ronda ${p.ronda.hora}`, detalle: h.texto, episodioId: r.ep.id, ...(h.elemento ? { filtro: h.elemento } : {}) });
      }
      if (esViaAereaArtificial(r.ep.viaAereaActual)) for (const h of hallazgosSugeridos(r.eventos, ahora, contextoFiltros(r.ep, r.controles))) {
        if (h.elemento && vistos.has(h.elemento)) continue;
        lista.push({ id: `filtro-${r.ep.id}-${h.elemento}`, tipo: "warn", titulo: `${nombreCama(r.ep.cama)} · Cambiar invasivo VAA`, detalle: h.texto, episodioId: r.ep.id, ...(h.elemento ? { filtro: h.elemento } : {}) });
      }
    }
  }
  if (sync.noSube) lista.push({ id: "sync", tipo: "crit", titulo: "Lo registrado no está subiendo", detalle: `${sync.pendientes} por subir. Sigue guardado en este celular.` });
  else if (!sync.online && sync.pendientes > 0) lista.push({ id: "sync", tipo: "warn", titulo: "Sin señal", detalle: `${sync.pendientes} por subir: se envían solos cuando vuelva la conexión.` });
  return lista;
}

/** Franja de arriba: «Hola, Diego Melo», el estado de la conexión, la campana y la cuenta. */
export function CabeceraInicio({ nombre, sync, nAvisos, onAvisos, onCuenta, onMuseo }: { nombre: string; sync: EstadoSync; nAvisos: number; /** Sin esto no hay campana (TENS: sus avisos van en la lista). */ onAvisos?: () => void; onCuenta: () => void; onMuseo?: () => void }) {
  const textoSync = `${sync.online ? "" : "Sin señal"}${sync.pendientes > 0 ? `${sync.online ? "" : " · "}${sync.pendientes} por subir` : ""}${sync.noSube ? " · no sube" : ""}`;
  return (
    <div className="cel-top inicio-top">
      {/* Tocar el nombre abre el Museo (solo para quien lo tiene habilitado en la hoja «usuarios»). */}
      {onMuseo
        ? <button type="button" className="hola hola-museo" aria-label="Museo" onClick={onMuseo}>Hola, <b>{nombreSinTitulo(nombre)}</b></button>
        : <span className="hola">Hola, <b>{nombreSinTitulo(nombre)}</b></span>}
      <button type="button" className={`chip-sync${sync.noSube ? " mal" : ""}`} onClick={sync.sincronizar} aria-label="Sincronizar ahora">
        {sync.online ? <Wifi size={15} aria-hidden /> : <WifiOff size={15} aria-hidden />}
        {textoSync && <span>{textoSync}</span>}
      </button>
      {onAvisos && <button type="button" className="bt-cab" aria-label={nAvisos > 0 ? `Avisos (${nAvisos})` : "Avisos"} onClick={onAvisos}>
        <Bell size={21} aria-hidden />
        {nAvisos > 0 && <span className="punto" aria-hidden />}
      </button>}
      <button type="button" className="avatar" aria-label="Mi cuenta" onClick={onCuenta}>{inicial(nombre)}</button>
    </div>
  );
}

/** Cabecera de una vista del inicio que no es la lista de pacientes (Controles, Ayuda). */
export function TituloVista({ children }: { children: ReactNode }) {
  return <div className="ctl-cabeza"><h1>{children}</h1></div>;
}

/**
 * La barra se esconde al deslizar hacia abajo y vuelve al subir, al tocar la pantalla o al
 * llegar arriba: deja toda la pantalla para leer.
 */
export function useBarraOculta(): boolean {
  const [oculta, setOculta] = useState(false);
  const ultimo = useRef(new WeakMap<EventTarget, number>());
  useEffect(() => {
    const alScroll = (e: Event): void => {
      const el = e.target as HTMLElement | null;
      if (!el || typeof el.scrollTop !== "number" || !el.classList?.contains("cel-cuerpo")) return;
      const antes = ultimo.current.get(el) ?? 0;
      const ahora = el.scrollTop;
      ultimo.current.set(el, ahora);
      if (ahora <= 8) return setOculta(false);
      if (ahora > antes + 6) setOculta(true);
      else if (ahora < antes - 6) setOculta(false);
    };
    const alTocar = (): void => setOculta(false);
    document.addEventListener("scroll", alScroll, true);
    document.addEventListener("click", alTocar, true);
    return () => {
      document.removeEventListener("scroll", alScroll, true);
      document.removeEventListener("click", alTocar, true);
    };
  }, []);
  return oculta;
}

const PESTANAS: readonly (readonly [VistaCelular, string, typeof BedDouble])[] = [
  ["camas", "Pacientes", BedDouble],
  ["controles", "Controles", History]
];
const PESTANAS_2: readonly (readonly [VistaCelular | "evaluar", string, typeof BedDouble])[] = [
  // 25-nov-2026 (Diego): la Ronda de ventiladores reemplaza a Evaluaciones en la barra; las evaluaciones
  // se abren desde la tarjeta de la cama.
  ["ronda", "Ronda", Wrench],
  // «Entrega» reemplaza a «Ayuda» en la barra (Diego, 22-nov-2026); la ayuda vive en el panel de la cuenta.
  ["entrega", "Entrega", ClipboardCheck]
];

export function BarraInferior({ vista, oculta, soloLectura = false, onIr, onMas, onEvaluar }: { vista: VistaCelular; oculta: boolean; soloLectura?: boolean; onIr: (v: VistaCelular) => void; onMas: () => void; onEvaluar: () => void }) {
  // Médico UCI: Pacientes y Entrega. Sin «+» ni Evaluaciones (no registra nada).
  if (soloLectura) {
    return (
      <nav className={`barra-inf solo-lectura${oculta ? " oculta" : ""}`} aria-label="Navegación">
        {/* 28-nov-2026 (Diego): el médico ve la sábana en sí, no «los últimos controles»: sin la pestaña Controles. */}
        {[...PESTANAS.filter(([k]) => k !== "controles"), ...PESTANAS_2.filter(([k]) => k !== "evaluar" && k !== "ronda")].map(([k, t, Icono]) => (
          <button key={k} type="button" aria-current={vista === k ? "page" : undefined} onClick={() => onIr(k as VistaCelular)}>
            <Icono size={21} aria-hidden /> {t}
          </button>
        ))}
      </nav>
    );
  }
  return (
    <nav className={`barra-inf${oculta ? " oculta" : ""}`} aria-label="Navegación">
      {PESTANAS.map(([k, t, Icono]) => (
        <button key={k} type="button" aria-current={vista === k ? "page" : undefined} onClick={() => onIr(k)}>
          <Icono size={21} aria-hidden /> {t}
        </button>
      ))}
      <button type="button" className="mas" aria-label="Registrar" onClick={onMas}><Plus size={28} aria-hidden /></button>
      {PESTANAS_2.map(([k, t, Icono]) => (
        <button key={k} type="button" aria-current={vista === k ? "page" : undefined} onClick={() => (k === "evaluar" ? onEvaluar() : onIr(k))}>
          <Icono size={21} aria-hidden /> {t}
        </button>
      ))}
    </nav>
  );
}

export type AccionMas = "ingresar" | "control" | "traslado" | "evento" | "pve" | "evaluacion" | "ronda" | "pcr" | "pauta22";

const ACCIONES: readonly { grupo: string; items: readonly (readonly [AccionMas, string, typeof BedDouble])[] }[] = [
  { grupo: "Urgente", items: [["pcr", "Código PCR", HeartPulse], ["pauta22", "Pauta 22 · Aspiración", ClipboardList]] },
  { grupo: "Pacientes", items: [["ingresar", "Ingresar", UserPlus], ["control", "Control", Activity], ["traslado", "Cambio de cama", ArrowLeftRight]] },
  { grupo: "Eventos y evaluaciones", items: [["evento", "Evento", Flag], ["pve", "PVE", Timer], ["evaluacion", "Evaluación", ClipboardList]] },
  // Ronda de equipos (23-nov-2026): sala por sala, ventiladores y fechas de los filtros.
  { grupo: "Unidad", items: [["ronda", "Ronda de equipos", Wrench]] }
];
const TITULO_ACCION: Record<AccionMas, string> = {
  ronda: "",
  ingresar: "¿En qué cama ingresa?",
  control: "¿De qué paciente es el control?",
  traslado: "¿A qué paciente le cambias la cama?",
  evento: "¿De qué paciente es el evento?",
  pve: "¿A qué paciente le haces la PVE?",
  evaluacion: "¿A qué paciente evalúas?",
  pcr: "",
  pauta22: "¿A qué paciente le aplicas la pauta 22?"
};

/** Hoja del «+»: qué registrar y, después, en qué cama. Se cierra tocando fuera. */
export function HojaMas({ accionInicial, episodios, esMia, onCerrar }: { accionInicial: AccionMas | null; episodios: readonly Episodio[]; esMia: (e: Episodio) => boolean; onCerrar: () => void }) {
  const [accion, setAccion] = useState<AccionMas | null>(accionInicial);
  const { db } = useServicios();
  const irA = useApp((s) => s.irA);
  const ocupadas = new Set(episodios.map((e) => e.cama));
  const libres = CAMAS_UNIDAD.filter((c) => !ocupadas.has(c));
  const orden = [...episodios.filter(esMia), ...episodios.filter((e) => !esMia(e))];
  const candidatos = accion === "pve" ? orden.filter((e) => esViaAereaArtificial(e.viaAereaActual)) : orden;

  const elegir = (ep: Episodio): void => {
    const st = useApp.getState();
    onCerrar();
    if (accion === "control") irA("cama", ep.id);
    else if (accion === "evento") irA("eventos", ep.id);
    else if (accion === "pauta22") { useApp.getState().pedirEvento("succion"); irA("eventos", ep.id); }
    else if (accion === "pve") irA("pve", ep.id);
    else if (accion === "evaluacion") irA("evaluacion", ep.id);
    else if (accion === "traslado") {
      irA("camas");
      st.pedirTraslado(ep.id);
    }
  };
  const ingresar = (cama: string): void => {
    onCerrar();
    irA("camas");
    useApp.getState().pedirIngreso(cama);
  };

  return (
    <div className="velo-inicio" onClick={onCerrar}>
      <section className="hoja-mas" role="dialog" aria-label={accion ? TITULO_ACCION[accion] : "¿Qué quieres registrar?"} onClick={(e) => e.stopPropagation()}>
        <div className="asa" aria-hidden />
        {accion === null ? (
          <>
            <h2>¿Qué quieres registrar?</h2>
            {ACCIONES.map((g) => (
              <div key={g.grupo} className="grupo-tiles">
                <h3>{g.grupo}</h3>
                <div className="tiles">
                  {g.items.map(([k, t, Icono]) => (
                    <button key={k} type="button" className={`tile${k === "pcr" ? " urgente" : ""}`} onClick={() => { if (k === "pcr") { onCerrar(); void iniciarCodigoPcr(db, null); } else if (k === "ronda") { onCerrar(); irA("ronda"); } else setAccion(k); }}>
                      <i><Icono size={28} strokeWidth={1.6} aria-hidden /></i>
                      {t}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </>
        ) : (
          <>
            <div className="hoja-cab">
              {accionInicial === null && <button type="button" className="bt-plano" aria-label="Volver" onClick={() => setAccion(null)}><ChevronLeft size={22} aria-hidden /></button>}
              <h2>{TITULO_ACCION[accion]}</h2>
            </div>
            <div className="elige-cama">
              {accion === "ingresar"
                ? libres.length === 0
                  ? <p className="muted">No hay camas libres.</p>
                  : libres.map((c) => <button key={c} type="button" className="fila-cama" onClick={() => ingresar(c)}><b>{nombreCama(c)}</b><span className="muted">Libre</span><ChevronRight size={18} aria-hidden /></button>)
                : candidatos.length === 0
                  ? <p className="muted">{accion === "pve" ? "No hay pacientes con tubo o traqueostomía." : "No hay pacientes ingresados."}</p>
                  : candidatos.map((e) => (
                    <button key={e.id} type="button" className="fila-cama" onClick={() => elegir(e)}>
                      <b>{nombreCama(e.cama)}{distingueIngreso(e, episodios)}</b>
                      <span className="muted">{e.viaAereaActual === "NATURAL" ? "Vía aérea natural" : `${e.viaAereaActual} ${e.calibreVia ?? ""}`}{esMia(e) ? "" : " · de otro colega"}</span>
                      <ChevronRight size={18} aria-hidden />
                    </button>
                  ))}
            </div>
          </>
        )}
      </section>
    </div>
  );
}

const TEMAS: readonly (readonly [Tema, string, typeof Sun])[] = [["auto", "Automático", SunMoon], ["dia", "Día", Sun], ["noche", "Noche", Moon]];

/** Panel lateral de la cuenta: quién soy, mis camas, la apariencia, la conexión y cerrar sesión. */
export function PanelCuenta({ nombre, rol, turno, nMias, sync, onCerrar, onSalir }: { nombre: string; rol: Sesion["rol"]; turno: TurnoGuardia; nMias: number; sync: EstadoSync; onCerrar: () => void; onSalir: () => void }) {
  const tema = useApp((s) => s.tema);
  const setTema = useApp((s) => s.setTema);
  const acento = useApp((s) => s.acento);
  const setAcento = useApp((s) => s.setAcento);
  const dictado = useApp((s) => s.dictado);
  const setDictado = useApp((s) => s.setDictado);
  /** Quien registra kinesiología: sus camas, la ayuda y el dictado no son del TENS, del médico ni de Supervisión. */
  const registra = rol !== "MEDICO" && rol !== "SUPERVISION" && rol !== "TENS";
  const vozOk = vozDisponible();
  const [avisoVoz, setAvisoVoz] = useState(false);
  const irA = useApp((s) => s.irA);
  // 🛡️ Auditoría (9-dic-2026): solo quien tiene «admin» en la hoja «usuarios» (el servidor lo vuelve a exigir).
  const admin = useApp((s) => (s.sesion ? buscarProfesional(s.sesion.rut)?.admin === true : false));
  const correo = useApp((s) => s.sesion?.rut ?? null);
  // El panel sigue al dedo hacia la derecha; al soltar se va si recorrio mas de un tercio, o vuelve.
  const inicioX = useRef<number | null>(null);
  const caja = useRef<HTMLElement>(null);
  const [dx, setDx] = useState(0);
  const [arrastrando, setArrastrando] = useState(false);
  const [saliendo, setSaliendo] = useState(false);
  const salir = (): void => {
    if (saliendo) return;
    setSaliendo(true);
    setTimeout(onCerrar, 220);
  };
  const ancho = caja.current?.offsetWidth ?? 320;
  const avance = saliendo ? 1 : Math.min(1, dx / ancho);
  return (
    <div className="velo-inicio" style={{ backgroundColor: `rgba(15,26,36,${(0.45 * (1 - avance)).toFixed(3)})` }} onClick={salir}>
      <aside
        ref={caja}
        className="panel-cuenta"
        role="dialog"
        aria-label="Mi cuenta"
        style={{ transform: saliendo ? "translateX(105%)" : dx > 0 ? `translateX(${dx}px)` : undefined, transition: arrastrando ? "none" : "transform .22s ease" }}
        onClick={(e) => e.stopPropagation()}
        onTouchStart={(e) => { inicioX.current = e.touches[0]?.clientX ?? null; setArrastrando(true); }}
        onTouchMove={(e) => { if (inicioX.current !== null) setDx(Math.max(0, (e.touches[0]?.clientX ?? 0) - inicioX.current)); }}
        onTouchEnd={() => {
          inicioX.current = null;
          setArrastrando(false);
          if (dx > ancho / 3) salir();
          else setDx(0);
        }}
      >
        <button type="button" className="bt-plano cerrar" aria-label="Cerrar" onClick={salir}><X size={20} aria-hidden /></button>
        <div className="pc-cabeza">
          <span className="avatar grande" aria-hidden>{inicial(nombre)}</span>
          <b>{nombreSinTitulo(nombre)}</b>
          <span className="rol">{etiquetaRol(rol)}</span>
          <span className="caja">{rol === "MEDICO" ? "Todas las camas · consulta, historia y escalas" : rol === "SUPERVISION" ? "Pautas IAAS · tablero, archivo y hojas" : nMias === 1 ? "1 cama a tu cargo" : `${nMias} camas a tu cargo`}</span>
        </div>
        <div className="pc-turno">{etiquetaTurno(turno)}</div>
        <div className="pc-lista">
          {registra && <button type="button" className="pc-fila" onClick={() => { onCerrar(); irA("elegir"); }}>
            <BedDouble size={22} aria-hidden /><span>Mis camas de hoy</span><ChevronRight size={18} aria-hidden />
          </button>}
          {rol === "COORDINACION" && <button type="button" className="pc-fila" onClick={() => { onCerrar(); irA("supervision"); }}>
            <ClipboardList size={22} aria-hidden /><span>Pautas IAAS · Supervisión<small>Tablero, archivo y hojas de Enfermería</small></span><ChevronRight size={18} aria-hidden />
          </button>}
          {admin && rol !== "SUPERVISION" && rol !== "MEDICO" && <button type="button" className="pc-fila" onClick={() => { onCerrar(); irA("auditoria"); }}>
            <ShieldCheck size={22} aria-hidden /><span>Auditoría<small>Lo que no llegó al RCE, vínculos y cambios · solo administradores</small></span><ChevronRight size={18} aria-hidden />
          </button>}
          {registra && <button type="button" className="pc-fila" onClick={() => { onCerrar(); irA("ayuda"); }}>
            <CircleHelp size={22} aria-hidden /><span>Ayuda y tutorial</span><ChevronRight size={18} aria-hidden />
          </button>}
          {registra && <div className="pc-fila bloque">
            <Mic size={22} aria-hidden />
            <span>Dictado por voz<small>{!vozOk ? motivoSinVoz() : dictado ? "Activado: el micrófono aparece en el control" : "Desactivado · en prueba"}</small></span>
            <button type="button" role="switch" className="sw-voz" aria-label="Dictado por voz" aria-checked={dictado && vozOk} disabled={!vozOk} onClick={() => (dictado ? setDictado(false) : avisoVozLeido() ? setDictado(true) : setAvisoVoz(true))} />
          </div>}
          {avisoVoz && (
            <div className="aviso-voz" role="dialog" aria-label="Antes de activar el dictado">
              <b>Antes de activar el dictado</b>
              <p>El audio lo procesa el servicio de voz del teléfono (Google en Android, Apple en iPhone): <b>sale del celular</b>. Kaptus no graba ni guarda el audio ni el texto dictado.</p>
              <ul>
                <li>No dictes nombres, RUT ni diagnósticos.</li>
                <li>Úsalo solo en pruebas hasta que la unidad lo autorice.</li>
                <li>Nada se guarda sin que lo revises.</li>
              </ul>
              <div className="voz-botones">
                <button type="button" className="btn" onClick={() => setAvisoVoz(false)}>Ahora no</button>
                <button type="button" className="btn primary" onClick={() => { marcarAvisoVozLeido(); setDictado(true); setAvisoVoz(false); }}>Activar en este celular</button>
              </div>
            </div>
          )}
          <div className="pc-fila bloque">
            <SunMoon size={22} aria-hidden />
            <span>Apariencia<small>Automático: de noche en el turno noche</small></span>
          </div>
          <div className="seg-tema" role="radiogroup" aria-label="Apariencia">
            {TEMAS.map(([k, t, Icono]) => (
              <button key={k} type="button" role="radio" aria-checked={tema === k} onClick={() => setTema(k)}><Icono size={15} aria-hidden /> {t}</button>
            ))}
          </div>
          <div className="pc-fila bloque">
            <Droplet size={22} aria-hidden />
            <span>Color de tu Kaptus<small>{ACENTOS.find(([k]) => k === acento)?.[1]}</small></span>
          </div>
          <div className="acentos" role="radiogroup" aria-label="Color de tu Kaptus">
            {ACENTOS.map(([k, t]) => (
              <button key={k} type="button" role="radio" aria-checked={acento === k} aria-label={t} title={t} className={`acento ${k}`} onClick={() => setAcento(k)} />
            ))}
          </div>
          {correo && rol !== "TENS" && <HuellasDeMiCuenta correo={correo} />}
          <button type="button" className="pc-fila" onClick={sync.sincronizar}>
            <RefreshCw size={22} aria-hidden />
            <span>Sincronizar ahora<small>{sync.online ? "En línea" : "Sin señal"}{sync.pendientes > 0 ? ` · ${sync.pendientes} por subir` : " · todo subido"}</small></span>
            <ChevronRight size={18} aria-hidden />
          </button>
        </div>
        <div className="pc-banner">
          <img className="de-dia" src={bannerDia} alt="Kaptus · CSV · Control de signos vitales" />
          <img className="de-noche" src={bannerNoche} alt="" aria-hidden />
        </div>
        <button type="button" className="pc-salir" onClick={onSalir}>Cerrar sesión</button>
      </aside>
    </div>
  );
}

/** La campana: lo pendiente, y con un toque a la cama. */
export function PanelAvisos({ avisos, onCerrar, medico = false }: { avisos: readonly Aviso[]; onCerrar: () => void; /** Las alertas del médico: eventos de kinesiología, solo para leer. */ medico?: boolean }) {
  const irA = useApp((s) => s.irA);
  const [cambiando, setCambiando] = useState<Aviso | null>(null);
  return (
    <div className="velo-inicio" onClick={onCerrar}>
      <section className="hoja-mas" role="dialog" aria-label="Avisos" onClick={(e) => e.stopPropagation()}>
        <div className="asa" aria-hidden />
        <h2>{medico ? "Eventos de kinesiología" : "Avisos"}</h2>
        {avisos.length === 0 && <p className="muted" style={{ textAlign: "center" }}>{medico ? `Sin eventos de kinesiología en las últimas ${HORAS_ALERTA_MEDICO} horas.` : "Nada pendiente."}</p>}
        <div className="elige-cama">
          {avisos.map((a) => (
            <div key={a.id} className="aviso-con-cambio">
              {/* 29-nov-2026 (Diego): en un filtro, el botón es «Cambiar» y el aviso se va al registrarlo. */}
              <button type="button" className={`fila-aviso ${a.tipo}`} disabled={!a.episodioId}
                onClick={() => { if (!a.episodioId) return; if (a.filtro) { setCambiando(cambiando?.id === a.id ? null : a); return; } onCerrar(); irA("cama", a.episodioId); }}>
                <span className="marca" aria-hidden />
                <span><b>{a.titulo}</b><small>{a.detalle}</small></span>
                {a.episodioId && <span className="ir">{a.filtro ? "Cambiar ›" : "Monitorizar ›"}</span>}
              </button>
              {cambiando?.id === a.id && a.filtro && a.episodioId && <CambioFiltroRapido episodioId={a.episodioId} elemento={a.filtro} onListo={() => setCambiando(null)} />}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

const NOMBRE_FILTRO: Readonly<Record<ElementoCircuito, string>> = { HME: "filtro HME", TRACHCARE: "TrachCare", HEPA: "filtro HEPA" };

/**
 * Cambio de filtro desde el aviso (29-nov-2026, Diego: «aparece el mensaje, pongo cambiar y cambio… la fecha se
 * tiene que poner de forma manual… queda extraño»). Un toque registra el cambio con la etiqueta de HOY; «Otra
 * fecha» solo si se cambió antes y no se anotó. Es el mismo evento que el de Eventos: el aviso se va solo.
 */
function CambioFiltroRapido({ episodioId, elemento, onListo }: { episodioId: string; elemento: ElementoCircuito; onListo: () => void }) {
  const { repo } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const rut = useApp((s) => s.sesion?.rut ?? "");
  // Desde las 20:00 la etiqueta lleva la fecha del día siguiente.
  const hoy = fechaEtiquetaAhora(new Date());
  const [otra, setOtra] = useState(false);
  const [fecha, setFecha] = useState(hoy);
  const [ocupado, setOcupado] = useState(false);
  const registrar = async (fe: string): Promise<void> => {
    if (ocupado || !fe) return;
    setOcupado(true);
    try {
      const ep = (await repo.episodiosActivos()).find((x) => x.id === episodioId);
      if (!ep) { avisar("No encontré la cama: vuelve a abrir los avisos."); return; }
      const base = baseEvento(ep, rut, new Date());
      const ev = (elemento === "HME" ? { ...base, tipo: "CAMBIO_HMEF", fechaEtiqueta: fe } : { ...base, tipo: "CAMBIO_FILTRO", elemento, fechaEtiqueta: fe }) as EventoClinico;
      await repo.registrarEvento(ev);
      avisar(`${nombreCama(ep.cama)}: cambio de ${NOMBRE_FILTRO[elemento]} registrado (etiqueta ${fechaEstandar(fe)}).`);
      onListo();
    } finally { setOcupado(false); }
  };
  return (
    <div className="cambio-rapido" role="group" aria-label={`Cambiar ${NOMBRE_FILTRO[elemento]}`}>
      <button type="button" className="btn primary" disabled={ocupado} onClick={() => void registrar(hoy)}>
        Cambiado hoy · etiqueta {fechaEstandar(hoy)}
      </button>
      {!otra
        ? <button type="button" className="linkbtn" onClick={() => setOtra(true)}>Se cambió otro día</button>
        : <span className="cambio-otra">
            <input type="date" value={fecha} max={hoy} onChange={(e) => setFecha(e.target.value)} aria-label="Fecha de la etiqueta" />
            <button type="button" className="btn" disabled={ocupado || !fecha} onClick={() => void registrar(fecha)}>Registrar</button>
          </span>}
    </div>
  );
}

const n = (v: number | null, unidad = ""): string => (v === null ? "--" : `${v}${unidad}`);

/** «Controles»: lo que registré en las últimas 24 horas, uno por tarjeta, del más nuevo al más antiguo. */
export function MisControles({ resumen, rut, ahora }: { resumen: readonly ResumenCama[]; rut: string; ahora: Date }) {
  /** Control tocado: abre la sabana de ese paciente con ese control destacado. */
  const [abierto, setAbierto] = useState<{ episodioId: string; controlId: string } | null>(null);
  const sab = abierto ? resumen.find((r) => r.ep.id === abierto.episodioId) : undefined;
  useAtras(abierto !== null, () => setAbierto(null));
  // El turno en curso y, durante 4 h despues de terminar, el anterior (Diego, 20-nov-2026: el colega que
  // se atrasa pasando a ALMA no se queda sin apunte). De cada cama, el ultimo.
  const turno = turnoDe(ahora);
  const visibles = turnosVisiblesMisControles(ahora).map((t) => t.clave);
  const mios = resumen
    .flatMap((r) => {
      const delTurno = r.controles.filter((c) => c.rutAutor === rut && visibles.includes(turnoDe(new Date(c.registradoEn)).clave));
      const ultimo = delTurno.reduce<typeof delTurno[number] | null>((m, c) => (m === null || c.registradoEn > m.registradoEn ? c : m), null);
      return ultimo ? [{ c: ultimo, r }] : [];
    })
    .sort((a, b) => (a.c.registradoEn < b.c.registradoEn ? 1 : -1));
  return (
    <div className="cel-cuerpo" aria-label="Mis controles">
      <p className="small muted" style={{ margin: 0 }}>Tu {etiquetaTurno(turno).toLowerCase()}: el último control que registraste en cada cama. Los del turno que terminó se siguen viendo {HORAS_GRACIA_MIS_CONTROLES} horas más (el día hasta las 24:00, la noche hasta las 12:00).</p>
      {mios.length === 0 && <p className="muted">Aún no registras controles en este turno.</p>}
      {mios.map(({ c, r }) => {
        const evento = c.eventoId ? r.eventos.find((e) => e.id === c.eventoId) : undefined;
        return (
          <article
            key={c.id}
            className="card tarjeta-control"
            role="button"
            tabIndex={0}
            aria-label={`Ver el control · ${nombreCama(r.ep.cama)} · ${c.hora}`}
            onClick={() => setAbierto({ episodioId: r.ep.id, controlId: c.id })}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setAbierto({ episodioId: r.ep.id, controlId: c.id }); } }}
          >
            <header>
              <b>{nombreCama(r.ep.cama)} · {c.hora}</b>
              <span className="small muted">{ETIQUETA_MODALIDAD[c.ventilacion.modalidad] ?? ""}</span>
            </header>
            {evento && <div className="franja-evento">⚑ {describirEvento(evento, r.eventos)} · {evento.hora}</div>}
            <div className="valores">
              <span><b>{n(c.fc)}</b>FC</span>
              <span><b>{c.pas !== null && c.pad !== null ? `${c.pas}/${c.pad}` : "--"}</b>PA</span>
              <span><b>{n(c.spo2, " %")}</b>SpO₂</span>
              <span><b>{n(c.ventilacion.fio2, " %")}</b>FiO₂</span>
            </div>
            <span className="ver-sabana">Ver control <ChevronRight size={15} aria-hidden /></span>
          </article>
        );
      })}
      {sab && abierto && (
        <FichaAlma
          pacientes={mios.map(({ c, r }) => ({ ...r, elegido: c.id })).sort((a, b) => a.ep.cama.localeCompare(b.ep.cama, "es", { numeric: true }))}
          inicial={abierto}
          ahora={ahora}
          onCerrar={() => setAbierto(null)}
        />
      )}
    </div>
  );
}

const AYUDAS: readonly (readonly [string, string])[] = [
  ["Registrar un control", "En la tarjeta del paciente toca «Monitorización», o usa el + de abajo y elige «Control». Al terminar puedes guardar y pasar al paciente siguiente o al anterior."],
  ["Registrar un evento", "Toca «Eventos» en la tarjeta, o el + y «Evento». El evento se guarda al tiro y se abre su control de monitorización, que queda unido a él."],
  ["Ingresar un paciente", "Toca «Ingresar» en una cama libre, o el + y «Ingresar». El nombre y el RUT se completan después en el PC."],
  ["Sin señal", "Puedes seguir registrando: todo queda guardado en el celular y sube solo cuando vuelve la conexión. Arriba ves cuánto falta por subir."],
  ["Día y noche", "Toca tu inicial, arriba a la derecha. En «Automático» la pantalla se oscurece sola en el turno noche."],
  ["Cambiar mis camas", "Toca tu inicial y «Mis camas de hoy», o «Cambiar mis camas» en la lista de pacientes."]
];

export function Ayuda({ sync }: { sync: EstadoSync }) {
  return (
    <div className="cel-cuerpo" aria-label="Ayuda">
      {AYUDAS.map(([t, d]) => (
        <details key={t} className="card ayuda-item">
          <summary>{t}</summary>
          <p>{d}</p>
        </details>
      ))}
      <button type="button" className="btn" onClick={sync.sincronizar}><RefreshCw size={16} aria-hidden /> Sincronizar ahora</button>
    </div>
  );
}
