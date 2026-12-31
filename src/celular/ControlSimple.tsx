/**
 * El control como el registro simple: una hoja vertical con dos tarjetas, CSV y Terapia
 * ventilatoria, una fila por dato (etiqueta a la izquierda, casilla a la derecha) y el
 * teclado numerico propio (TecladoPropio). Nada mas que lo que se anota en la cama.
 */

import { VentiladorMonitorizacion } from "./SalaOchoBits";
import { Mic, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChangeEvent, MouseEvent, PointerEvent, ReactNode } from "react";
import {
  ASPECTOS_SECRECIONES,
  CAMPOS_POR_MODALIDAD,
  titularFio2,
  ESCALA_SAS,
  ESTADOS_VIGILIA,
  ETIQUETA_GRUPO_MODALIDAD,
  ETIQUETA_MODALIDAD,
  GRUPO_MODALIDAD,
  INFUSIONES,
  MODALIDADES_POR_VIA,
  ETIQUETA_MOTIVO_SIN_PVE,
  OPCIONES_DEGLUCION,
  bandaProteccion,
  calcularDerivados,
  calcularPam,
  calcularPpc,
  cambiarModalidad,
  editarVent,
  camposSugeribles,
  ieDelAnterior,
  conSoporte,
  esModalidadControlada,
  esViaAereaArtificial,
  hayAspectoDeSecreciones,
  iniciarInfusion,
  materializarControl,
  medicionDe,
  momentoDeEvaluacion,
  pideMusculaturaAccesoria,
  sedoanalgesiaActivaEnBorrador,
  sugerirAnterior,
  suspenderInfusion,
  textoEscalon,
  titularDosis,
  titularPorEscalon,
  transicionSoporte,
  estadoFlujoPve,
  volumenObjetivoMl,
  estadoProno,
  NIVELES_KTM,
  fueraDeMeta,
  metasVigentes,
  MOTIVOS_KTM_NO_REALIZADA,
} from "@core/index";
import type { EventoClinico } from "@core/index";
import type { BorradorControl, CampoVent, GrupoInfusion, IdInfusion, Modalidad, MotivoExtubacionSinPve, NivelKtm, ValorSas, ClaveMeta } from "@core/index";
import { useApp } from "../app/store";
import { useServicios } from "../app/contexto";
import { horaDe, textoNum } from "../app/util";
import { baseEvento } from "./eventos-ui";
import type { ContextoCama } from "./contextoCama";
import { PesoIdeal } from "./TabControl";
import { TECLADO_PROPIO, tecladoRango } from "./TecladoPropio";
import { DictadoVoz } from "./DictadoVoz";
import { vozDisponible } from "./voz";

const GRUPOS_INF: readonly (readonly [GrupoInfusion, string])[] = [
  ["SEDANTE", "Sedoanalgesia y agitación"],
  ["DVA", "Drogas vasoactivas"],
  ["INOTROPO", "Inotrópicos"],
  ["ANTIARRITMICO", "Antiarrítmicos"],
  ["VASODILATADOR", "Vasodilatadores"],
  ["BNM", "Bloqueo neuromuscular"]
];
const BANDA: Record<string, string> = { ULTRAPROTECTOR: "Ultraprotector", PROTECTOR: "Protector", SOBRE_META: "Sobre la meta" };

/** "hoy 09:55 (10-11)": la fecha completa que la app deduce de la hora escrita. */
function cuando(hora: string): string {
  const m = momentoDeEvaluacion(hora, new Date());
  if (!m) return "Esa hora queda a más de 12 h: revisa si está bien escrita.";
  const dia = m.toDateString() === new Date().toDateString() ? "hoy" : "ayer";
  return `Se guarda: ${dia} ${horaDe(m)} (${String(m.getDate()).padStart(2, "0")}-${String(m.getMonth() + 1).padStart(2, "0")})`;
}

/** Casilla numerica de la hoja: en el celular abre el teclado propio, no el del sistema. */
export function Num(props: { id: string; campo?: string; valor: string; etiqueta: string; onCambio: (v: string) => void; deshabilitado?: boolean; placeholder?: string; teclado?: string }) {
  return (
    <input
      id={props.id}
      className="num"
      data-teclado={props.teclado}
      data-campo={props.campo}
      inputMode={TECLADO_PROPIO ? "none" : "decimal"}
      readOnly={TECLADO_PROPIO}
      enterKeyHint="next"
      autoComplete="off"
      aria-label={props.etiqueta}
      value={props.valor}
      disabled={props.deshabilitado}
      placeholder={props.placeholder}
      onChange={(e: ChangeEvent<HTMLInputElement>) => props.onCambio(e.target.value)}
    />
  );
}

export function Fila({ etiqueta, unidad, ayuda, children, clase = "", dv, fantasma, marcada, previo }: { etiqueta: ReactNode; unidad?: string; ayuda?: ReactNode; /** Lo del control anterior («Último: x», Diego 7-dic-2026). */ previo?: string | undefined; children: ReactNode; clase?: string; /** Clave de la casilla para el dictado por voz. */ dv?: string; /** Lo oído por voz, aún sin escribir. */ fantasma?: string | undefined; /** Escrita por dictado y aún sin guardar. */ marcada?: boolean }) {
  return (
    <div className={`fila ${clase}${fantasma !== undefined ? " voz-oida" : ""}${marcada ? " voz-marcada" : ""}`} data-voz={dv}>
      <span className="et">
        {etiqueta}
        {unidad && <span className="u"> {unidad}</span>}
        {fantasma !== undefined && <em className="voz-fantasma">{fantasma}</em>}
        {ayuda && <span className="ayuda">{ayuda}</span>}
        {previo !== undefined && <span className="previo">Último: {previo}</span>}
      </span>
      {children}
    </div>
  );
}

export function ControlSimple({ ctx }: { ctx: ContextoCama }) {
  const { ep, ultimo, b, editar, pbw } = ctx;
  // «Último: x» junto a cada casilla (Diego, 7-dic-2026): el valor del control anterior, como referencia.
  const previo = (v: number | string | null | undefined): { previo?: string } => (v === null || v === undefined || v === "" ? {} : { previo: String(v) });
  const gAnt = ultimo?.glasgow;
  const previoGcs = gAnt && (gAnt.ocular !== null || gAnt.motora !== null) ? `${gAnt.ocular ?? "–"}-${gAnt.verbal ?? "T"}-${gAnt.motora ?? "–"}` : null;
  const ventAnt = (ultimo?.ventilacion ?? {}) as unknown as Record<string, number | string | null | undefined>;
  const eventoMonitorizar = useApp((s) => s.eventoMonitorizar);
  const evento = eventoMonitorizar?.episodioId === ep.id ? eventoMonitorizar : null;
  const { local } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const artificial = esViaAereaArtificial(ep.viaAereaActual);
  const sedada = sedoanalgesiaActivaEnBorrador(b);
  const set = (k: "fc" | "pas" | "pad" | "spo2") => (v: string) => editar((x) => ({ ...x, [k]: v }));
  const setVent = (c: CampoVent, v: string): void => editar((x) => editarVent(x, c, v));
  /** Acepta solo un digito dentro del rango; el resto se ignora al teclear. */
  const digito = (v: string, min: number, max: number): number | null | undefined => {
    if (v.trim() === "") return null;
    const n = Number(v.trim().slice(-1));
    return Number.isInteger(n) && n >= min && n <= max ? n : undefined;
  };
  const setGlasgow = (k: "ocular" | "verbal" | "motora", max: number) => (v: string) => {
    const n = digito(v, 1, max);
    if (n === undefined) return;
    editar((x) => {
      const g = { ...x.glasgow, [k]: n };
      // Con via artificial el verbal no se evalua: queda en T.
      return { ...x, glasgow: artificial ? { ...g, verbal: 1 } : g } as typeof x;
    });
  };

  // --- Dictado por voz (en prueba: cada persona lo activa) ---
  const dictado = useApp((s) => s.dictado) && vozDisponible();
  const [oidos, setOidos] = useState<ReadonlyMap<string, string>>(new Map());
  const [dictadas, setDictadas] = useState<ReadonlySet<string>>(new Set());
  const [anterior, setAnterior] = useState<BorradorControl | null>(null);
  useEffect(() => { setOidos(new Map()); setDictadas(new Set()); setAnterior(null); }, [ep.id]);
  const vz = (clave: string) => ({ dv: clave, fantasma: oidos.get(clave), marcada: dictadas.has(clave) });

  const horaControl = b.horaControl || horaDe(new Date());
  const pam = calcularPam(medicionDe(b.pas), medicionDe(b.pad));

  // --- Terapia ventilatoria ---
  const permitidos = MODALIDADES_POR_VIA[ep.viaAereaActual];
  const grupos = [...new Set(permitidos.map((m) => GRUPO_MODALIDAD[m]))];
  // 7-dic-2026 (Diego): extubar no es desvincular. Con la extubación elegida no se ofrece «desvinculación».
  const transicion = b.extubar || b.intubar ? null : transicionSoporte(ultimo?.ventilacion.modalidad ?? null, b.modalidad, ep.viaAereaActual);
  // PVE superada y por extubar: la extubación desde aquí es POR PROTOCOLO, sin motivo.
  const flujoPve = estadoFlujoPve(ctx.eventos, ctx.ahora);
  const pveSuperada = ep.viaAereaActual === "TET" && flujoPve.fase === "TERMINADA";
  // Un control que cae en un momento post extubación queda como esa reevaluación (30, 60, 120 min).
  // Si ya se retiró la vía en este episodio, intubar de nuevo es REintubación (misma regla que Eventos).
  const yaRetiradaVia = ctx.eventos.some((e) => e.tipo === "EXTUBACION_PROGRAMADA" || e.tipo === "AUTOEXTUBACION" || e.tipo === "DECANULACION");
  const momentoPost = !b.extubar ? flujoPve.bloque?.momentos.find((m) => m.estado === "TOCA") ?? null : null;
  const horaEvento = b.horaEvento || horaDe(new Date());
  const controlada = esModalidadControlada(b.modalidad);
  const bloqueado = b.asincronico && controlada;
  const campos = CAMPOS_POR_MODALIDAD[b.modalidad];
  const sugeribles = camposSugeribles(b, ultimo);
  // I:E prellenado si la ventilación programada es la misma del control anterior (26-nov-2026). Si después
  // cambia el TI, el flujo, el Vt o la FR, el I:E que puso la app se borra; el que escribió el colega no.
  const ieSug = ieDelAnterior(b, ultimo);
  const ieAuto = useRef<string | null>(null);
  useEffect(() => {
    const actual = b.vent.ie.trim();
    if (ieSug !== null && actual === "") { ieAuto.current = ieSug; setVent("ie", ieSug); }
    else if (ieSug === null && ieAuto.current !== null && actual === ieAuto.current) { ieAuto.current = null; setVent("ie", ""); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ieSug]);
  const d = calcularDerivados(materializarControl(b, { id: "tmp", numero: 0, ahora: new Date(0), viaAerea: ep.viaAereaActual, monitoreo: ep.monitoreo }), pbw);
  // 30-nov-2026 (Diego): fuera de meta la casilla solo cambia de COLOR (sin texto, para no ocupar espacio).
  const metas = metasVigentes(ep, ctx.eventos);
  useEffect(() => {
    const pinta = (id: string, clave: ClaveMeta, v: unknown): void => { document.getElementById(id)?.classList.toggle("fuera-meta", fueraDeMeta(metas, clave, v)); };
    pinta("calc-pam", "pam", d.pam); pinta("in-spo2", "spo2", b.spo2); pinta("in-sas", "sas", b.sas); pinta("in-neuro-pic", "pic", b.neuro.pic);
    pinta("in-vent-pPlateau", "pplat", b.vent.pPlateau);
    pinta("in-vent-vtEspirado", "vt", d.vtEspiradoPorKg); pinta("in-vent-vtProgramado", "vt", d.vtProgramadoPorKg);
  });
  const mlKg = (v: string): string => {
    const n = medicionDe(v);
    return n === null ? `6 ml/kg ${volumenObjetivoMl(pbw, 6)} · 8 ml/kg ${volumenObjetivoMl(pbw, 8)} (PI ${String(pbw).replace(".", ",")} kg)` : `${String(Math.round((n / pbw) * 10) / 10).replace(".", ",")} ml/kg de peso ideal`;
  };

  // --- Infusiones ---
  const activas = INFUSIONES.filter((x) => b.infusiones[x.id].activa);
  const setDosis = (id: IdInfusion, dosis: string): void => editar((y) => ({ ...y, infusiones: { ...y.infusiones, [id]: { ...y.infusiones[id], dosis } } }));
  const suspender = (id: IdInfusion, nombre: string): void => {
    const antes = b.infusiones[id];
    sostenerHoja(id);
    editar((y) => suspenderInfusion(y, id));
    avisar(`${nombre} suspendida.`, () => editar((y) => ({ ...y, infusiones: { ...y.infusiones, [id]: antes } })));
  };
  /**
   * Las flechas de la dosis no le quitan el foco a la casilla: si lo hicieran, el teclado se
   * cerraria, volveria la cabecera y la hoja daria un tiron (y perderia la fila centrada).
   */
  const sinRobarFoco = {
    onPointerDown: (e: PointerEvent) => e.preventDefault(),
    onMouseDown: (e: MouseEvent) => e.preventDefault()
  };
  /**
   * Al suspender, la fila desaparece. Si el cursor estaba en su dosis, no se cierra el teclado
   * (eso hacia volver la cabecera y saltar la hoja): el cursor pasa a la dosis de la fila
   * vecina o, si era la ultima droga, a la casilla siguiente de la hoja, como «Sig.».
   */
  const sostenerHoja = (id: IdInfusion): void => {
    const casilla = document.getElementById(`in-inf-${id}-dosis`);
    if (!casilla || document.activeElement !== casilla) return;
    const fila = casilla.closest(".fila");
    const dosis = [...document.querySelectorAll<HTMLInputElement>('.fila.inf input[id^="in-inf-"]')];
    const i = dosis.indexOf(casilla as HTMLInputElement);
    const otras = [...document.querySelectorAll<HTMLInputElement>("#cuerpo .fila input.num:not([disabled])")].filter((x) => !fila?.contains(x));
    const despues = otras.find((x) => casilla.compareDocumentPosition(x) & Node.DOCUMENT_POSITION_FOLLOWING);
    const destino = dosis[i + 1] ?? dosis[i - 1] ?? despues ?? otras.at(-1);
    destino?.focus({ preventScroll: true });
  };
  // Agregar varias de una vez: se marcan en un panel y se agregan juntas. No se abre el
  // teclado (abrirlo movia la hoja): las nuevas quedan resaltadas un momento y la dosis se toca
  // cuando se quiera.
  const [eligiendo, setEligiendo] = useState(false);
  const [marcadas, setMarcadas] = useState<readonly IdInfusion[]>([]);
  const [recientes, setRecientes] = useState<readonly IdInfusion[]>([]);
  const alternarMarca = (id: IdInfusion): void => setMarcadas((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));
  const cerrarPanel = (): void => {
    setMarcadas([]);
    setEligiendo(false);
  };
  // Escape tambien cierra el panel (en el PC).
  useEffect(() => {
    if (!eligiendo) return;
    const alTeclear = (e: KeyboardEvent): void => {
      if (e.key === "Escape") cerrarPanel();
    };
    window.addEventListener("keydown", alTeclear);
    return () => window.removeEventListener("keydown", alTeclear);
  }, [eligiendo]);
  const agregarMarcadas = (): void => {
    const ids = marcadas;
    editar((y) => ids.reduce((acc, id) => iniciarInfusion(acc, id), y));
    setMarcadas([]);
    setEligiendo(false);
    setRecientes(ids);
    setTimeout(() => setRecientes([]), 1600);
  };

  const m = ep.monitoreo;
  const setNeuro = (parcial: Partial<typeof b.neuro>): void => editar((x) => ({ ...x, neuro: { ...x.neuro, ...parcial } }));

  return (
    <div className="hoja-simple">
      {evento && <div className="franja-evento" role="status">⚑ Monitorización del evento: {evento.texto} · {evento.hora}</div>}
      {dictadas.size > 0 && (
        <div className="voz-aviso" role="status">
          <Mic size={16} aria-hidden /> {dictadas.size} {dictadas.size === 1 ? "dato dictado" : "datos dictados"}. Revisa y guarda.
          {anterior && <button type="button" className="linkbtn" onClick={() => { const a = anterior; editar(() => a); setDictadas(new Set()); setAnterior(null); }}>Deshacer</button>}
        </div>
      )}
      {dictado && <DictadoVoz key={ep.id} ctx={ctx} alOir={setOidos} alAplicar={(c, a) => { setDictadas(c); setAnterior(a); }} />}
      <section aria-label="CSV">
        <h2>CSV</h2>
        <Fila etiqueta="Hora del control" ayuda={cuando(horaControl)}>
          <input id="in-hora-control" data-campo="horaControl" type="time" value={horaControl} onChange={(e) => editar((x) => ({ ...x, horaControl: e.target.value }))} />
        </Fila>
        <Fila etiqueta="Frec. cardiaca" unidad="lpm" {...vz("fc")} {...previo(ultimo?.fc)}>
          <Num id="in-fc" campo="fc" etiqueta="Frecuencia cardiaca" valor={b.fc} onCambio={set("fc")} />
        </Fila>
        <Fila etiqueta="P. arterial" unidad="mmHg" {...vz("pa")} {...previo(ultimo && ultimo.pas !== null && ultimo.pad !== null ? `${ultimo.pas}/${ultimo.pad}` : null)}>
          <div className="par">
            <Num id="in-pas" campo="pas" etiqueta="Presión sistólica" valor={b.pas} onCambio={set("pas")} />
            <span>/</span>
            <Num id="in-pad" campo="pad" etiqueta="Presión diastólica" valor={b.pad} onCambio={set("pad")} />
          </div>
        </Fila>
        <Fila etiqueta="PAM" unidad="mmHg">
          <div id="calc-pam" className="calc" aria-live="polite">{textoNum(pam)}</div>
        </Fila>
        <Fila etiqueta="SpO₂" unidad="%" {...vz("spo2")} {...previo(ultimo?.spo2)}>
          <Num id="in-spo2" campo="spo2" etiqueta="Saturación" valor={b.spo2} onCambio={set("spo2")} />
        </Fila>
        <Fila etiqueta="Glasgow" unidad="O · V · M" clase="gcs" {...vz("gcs")} {...previo(previoGcs)}>
          <div className="tres">
            <label><span>O</span><Num id="in-gcs-o" campo="glasgow" etiqueta="Glasgow ocular, 1 a 4" teclado={tecladoRango(1, 4)} valor={b.glasgow.ocular === null ? "" : String(b.glasgow.ocular)} onCambio={setGlasgow("ocular", 4)} /></label>
            {artificial ? (
              <label><span>V</span><b className="calc t" aria-label="Verbal T" title="Con vía aérea artificial el verbal no se evalúa">T</b></label>
            ) : (
              <label><span>V</span><Num id="in-gcs-v" campo="glasgow" etiqueta="Glasgow verbal, 1 a 5" teclado={tecladoRango(1, 5)} valor={b.glasgow.verbal === null ? "" : String(b.glasgow.verbal)} onCambio={setGlasgow("verbal", 5)} /></label>
            )}
            <label><span>M</span><Num id="in-gcs-m" campo="glasgow" etiqueta="Glasgow motor, 1 a 6" teclado={tecladoRango(1, 6)} valor={b.glasgow.motora === null ? "" : String(b.glasgow.motora)} onCambio={setGlasgow("motora", 6)} /></label>
          </div>
        </Fila>
        {m.capnografia && <Fila etiqueta="EtCO₂" unidad="mmHg" {...previo(ultimo?.neuro?.etco2)}><Num id="in-neuro-etco2" etiqueta="EtCO2" valor={b.neuro.etco2} onCambio={(v) => setNeuro({ etco2: v })} /></Fila>}
        {m.pic && <Fila etiqueta="PIC" unidad="mmHg" {...previo(ultimo?.neuro?.pic)} ayuda={`PPC ${textoNum(calcularPpc(pam, medicionDe(b.neuro.pic)))}`}><Num id="in-neuro-pic" etiqueta="PIC" valor={b.neuro.pic} onCambio={(v) => setNeuro({ pic: v })} /></Fila>}
        {m.dve && <Fila etiqueta="Altura DVE" unidad="cmH₂O" {...previo(ultimo?.neuro?.dveAlturaCmH2O)}><Num id="in-neuro-dve" etiqueta="Altura DVE" valor={b.neuro.dveAltura} onCambio={(v) => setNeuro({ dveAltura: v })} /></Fila>}

        <div className="sub-grupo">Infusiones en curso</div>
        {activas.map((def) => {
          const x = b.infusiones[def.id];
          const previa = ultimo?.infusiones[def.id];
          const dosis = medicionDe(x.dosis);
          const esc = def.escalones ? textoEscalon(def.id, dosis) : "";
          const titular = (s: 1 | -1): string => (def.escalones ? titularPorEscalon(def.id, x.dosis, s) : titularDosis(x.dosis, def.paso ?? 0.01, s));
          return (
            <div className={`fila inf${recientes.includes(def.id) ? " reciente" : ""}${oidos.has(`inf:${def.id}`) ? " voz-oida" : ""}${dictadas.has(`inf:${def.id}`) ? " voz-marcada" : ""}`} key={def.id} aria-label={def.nombre} data-voz={`inf:${def.id}`}>
              <span className="et">
                {def.nombre} <span className="u">{def.unidad}</span>
                {oidos.has(`inf:${def.id}`) && <em className="voz-fantasma">{oidos.get(`inf:${def.id}`)}</em>}
                <button type="button" className="quitar" aria-label={`Suspender ${def.nombre}`} {...sinRobarFoco} onClick={() => suspender(def.id, def.nombre)}><X size={15} aria-hidden /></button>
                <span className="ayuda">{previa ? `antes ${previa.dosis}` : "nueva"}</span>
                {esc && <span className="ayuda esc">{esc}</span>}
                {/* 9-dic-2026 (Diego): sin «DVA baja/media/alta»; solo la dosis numérica. */}
              </span>
              <div className="titular">
                <button type="button" aria-label={`Bajar ${def.nombre}`} {...sinRobarFoco} onClick={() => setDosis(def.id, titular(-1))}>▼</button>
                <Num id={`in-inf-${def.id}-dosis`} campo={`infusion:${def.id}`} etiqueta={`${def.nombre} dosis`} valor={x.dosis} onCambio={(v) => setDosis(def.id, v)} />
                <button type="button" aria-label={`Subir ${def.nombre}`} {...sinRobarFoco} onClick={() => setDosis(def.id, titular(1))}>▲</button>
              </div>
            </div>
          );
        })}
        <div className="acciones">
          <button type="button" className="agregar-inf" aria-haspopup="dialog" onClick={() => setEligiendo(true)}>+ Agregar drogas o infusiones</button>
        </div>
        {/* Despues de las infusiones: con sedoanalgesia en curso se mide SAS; sin ella, la vigilia. */}
        <div className="sub-grupo">{sedada ? "Sedación" : "Conciencia"}</div>
        {sedada ? (
          <Fila etiqueta="SAS" unidad="1-7" ayuda={b.sas === null ? undefined : ESCALA_SAS.find((e) => e.val === b.sas)?.label} {...vz("sas")} {...previo(ultimo?.sas)}>
            <Num id="in-sas" campo="sas" etiqueta="SAS, 1 a 7" teclado={tecladoRango(1, 7)} valor={b.sas === null ? "" : String(b.sas)} onCambio={(v) => { const n = digito(v, 1, 7); if (n !== undefined) editar((x) => ({ ...x, sas: n as ValorSas | null })); }} />
          </Fila>
        ) : (
          <Fila etiqueta="Vigilia" ayuda="sin sedoanalgesia en curso">
            <select id="in-vigilia" data-campo="vigilia" aria-label="Estado de vigilia" value={b.vigilia ?? ""} onChange={(e) => editar((x) => ({ ...x, vigilia: (e.target.value || null) as typeof x.vigilia }))}>
              <option value="">—</option>
              {ESTADOS_VIGILIA.map((v) => <option key={v.val} value={v.val}>{v.label}</option>)}
            </select>
          </Fila>
        )}
        {eligiendo && (
          // Panel flotante: sube desde abajo sobre la hoja, que no cambia de tamano ni se mueve.
          <div className="fondo-flotante" onClick={cerrarPanel}>
            <div className="panel-flotante elegir-inf" role="dialog" aria-modal="true" aria-label="Agregar drogas o infusiones" onClick={(e) => e.stopPropagation()}>
              <header className="pf-cabeza">
                <b>Agregar drogas o infusiones</b>
                <button type="button" className="pf-cerrar" aria-label="Cerrar sin agregar" onClick={cerrarPanel}><X size={20} aria-hidden /></button>
              </header>
              <div className="pf-cuerpo">
                {GRUPOS_INF.map(([g, t]) => {
                  const libres = INFUSIONES.filter((x) => x.grupo === g && !b.infusiones[x.id].activa);
                  return libres.length ? (
                    <div key={g} className="grupo-inf">
                      <div className="sub-titulo">{t}</div>
                      <div className="marcas">
                        {libres.map((x) => (
                          <button key={x.id} type="button" data-id={x.id} aria-pressed={marcadas.includes(x.id)} onClick={() => alternarMarca(x.id)}>
                            {x.nombre}
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : null;
                })}
              </div>
              <div className="pie-inf">
                <button type="button" className="btn" onClick={cerrarPanel}>Cancelar</button>
                <button type="button" className="btn primary" disabled={marcadas.length === 0} onClick={agregarMarcadas}>
                  {marcadas.length === 0 ? "Marca una o más" : `Agregar (${marcadas.length})`}
                </button>
              </div>
            </div>
          </div>
        )}
      </section>

      <section aria-label="Terapia ventilatoria">
        <h2>
          Terapia ventilatoria
          {sugeribles.length > 0 && <button type="button" className="peq" onClick={() => editar((x) => sugerirAnterior(x, ultimo))}>Usar lo anterior</button>}
        </h2>
        <Fila etiqueta="Modo" {...vz("modalidad")}>
          <select id="in-modo" data-campo="modalidad" aria-label="Modo ventilatorio" value={b.extubar ? `EXT:${b.modalidad}` : b.intubar ? `INT:${b.modalidad}` : b.modalidad}
            onChange={(e) => {
              const val = e.target.value;
              // Extubación desde el modo (28-nov-2026): con TOT, un modo de vía aérea natural abre la extubación.
              if (val.startsWith("EXT:")) editar((x) => ({ ...cambiarModalidad(x, val.slice(4) as Modalidad), extubar: { motivo: x.extubar?.motivo ?? "", hora: x.extubar?.hora ?? "", conPve: pveSuperada }, intubar: null }));
              // Intubación desde el modo (10-dic-2026): con vía natural, un modo de TOT abre la intubación.
              else if (val.startsWith("INT:")) editar((x) => ({ ...cambiarModalidad(x, val.slice(4) as Modalidad), intubar: { calibre: x.intubar?.calibre ?? "", cm: x.intubar?.cm ?? "", hora: x.intubar?.hora ?? "" }, extubar: null }));
              else editar((x) => ({ ...cambiarModalidad(x, val as Modalidad), extubar: null, intubar: null }));
            }}>
            {!b.extubar && !b.intubar && !permitidos.includes(b.modalidad) && <option value={b.modalidad}>{ETIQUETA_MODALIDAD[b.modalidad]} (no corresponde)</option>}
            {grupos.map((g) => (
              <optgroup key={g} label={ETIQUETA_GRUPO_MODALIDAD[g]}>
                {permitidos.filter((x) => GRUPO_MODALIDAD[x] === g).map((x) => <option key={x} value={x}>{ETIQUETA_MODALIDAD[x]}</option>)}
              </optgroup>
            ))}
            {ep.viaAereaActual === "TET" && (
              <optgroup label="Extubar · queda con vía aérea natural">
                {MODALIDADES_POR_VIA.NATURAL.map((x) => <option key={x} value={`EXT:${x}`}>Extubar → {ETIQUETA_MODALIDAD[x]}</option>)}
              </optgroup>
            )}
            {ep.viaAereaActual === "NATURAL" && (
              <optgroup label="Intubar · queda con TOT">
                {MODALIDADES_POR_VIA.TET.filter((x) => conSoporte(x)).map((x) => <option key={x} value={`INT:${x}`}>Intubar → {ETIQUETA_MODALIDAD[x]}</option>)}
              </optgroup>
            )}
          </select>
        </Fila>
        {momentoPost && (
          <div className="evento-soporte post-extub" role="status">
            <b>Control post extubación · {momentoPost.etiqueta}</b>
            <span className="small">Es un control normal: al guardarlo queda como la reevaluación de ese momento.</span>
          </div>
        )}
        {b.extubar?.conPve && (
          <div className="extubar-modo" role="group" aria-label="Extubación">
            <b>Extubación tras PVE superada · por protocolo</b>
            <p className="small" style={{ margin: 0 }}>Queda con {ETIQUETA_MODALIDAD[b.modalidad]}. Este control es el inmediato post extubación; los de 30, 60 y 120 min son controles normales.</p>
            <label className="small" htmlFor="in-ext-hora">Hora real de la extubación</label>
            <input id="in-ext-hora" type="time" value={b.extubar.hora} onChange={(e) => editar((x) => ({ ...x, extubar: { motivo: "", conPve: true, hora: e.target.value } }))} />
          </div>
        )}
        {b.extubar && !b.extubar.conPve && (
          <div className="extubar-modo" role="group" aria-label="Extubación">
            <b>Extubación · queda con {ETIQUETA_MODALIDAD[b.modalidad]}</b>
            <p className="small" style={{ margin: 0 }}>¿Con protocolo (PVE) o sin protocolo? Este control queda como la monitorización inmediata post extubación.</p>
            <div className="extubar-ops">
              <button type="button" className="btn" onClick={() => { editar((x) => ({ ...x, extubar: null, modalidad: ultimo?.ventilacion.modalidad && MODALIDADES_POR_VIA.TET.includes(ultimo.ventilacion.modalidad) ? ultimo.ventilacion.modalidad : "CPAP_PS" })); useApp.getState().irA("pve", ep.id); }}>
                Con protocolo · abrir la PVE
              </button>
            </div>
            <label className="small" htmlFor="in-ext-motivo"><b>Sin protocolo</b> · programada fuera de protocolo, ¿por qué?</label>
            <select id="in-ext-motivo" value={b.extubar.motivo} onChange={(e) => editar((x) => ({ ...x, extubar: { hora: x.extubar?.hora ?? "", motivo: e.target.value as MotivoExtubacionSinPve | "" } }))}>
              <option value="">— elegir —</option>
              {(Object.keys(ETIQUETA_MOTIVO_SIN_PVE) as MotivoExtubacionSinPve[]).map((k) => <option key={k} value={k}>{ETIQUETA_MOTIVO_SIN_PVE[k].charAt(0).toUpperCase() + ETIQUETA_MOTIVO_SIN_PVE[k].slice(1)}</option>)}
            </select>
            <label className="small" htmlFor="in-ext-hora">Hora real de la extubación</label>
            <input id="in-ext-hora" type="time" value={b.extubar.hora} onChange={(e) => editar((x) => ({ ...x, extubar: { motivo: x.extubar?.motivo ?? "", hora: e.target.value } }))} />
            <p className="small muted" style={{ margin: 0 }}>Autoextubación o extubación accidental: se anotan en Eventos de la cama.</p>
          </div>
        )}
        {b.intubar && (
          <div className="extubar-modo" role="group" aria-label="Intubación">
            <b>¿Hubo {yaRetiradaVia ? "reintubación" : "intubación"}? · queda con TOT en {ETIQUETA_MODALIDAD[b.modalidad]}</b>
            <p className="small" style={{ margin: 0 }}>Al guardar se registra la {yaRetiradaVia ? "reintubación" : "intubación"} con su tubo, y este control queda como su monitorización. Si no hubo, vuelve el modo a uno de vía natural.</p>
            <label className="small" htmlFor="in-int-cal">N° del tubo</label>
            <input id="in-int-cal" data-campo="intubar" inputMode="decimal" value={b.intubar.calibre} onChange={(e) => editar((x) => ({ ...x, intubar: { calibre: e.target.value, cm: x.intubar?.cm ?? "", hora: x.intubar?.hora ?? "" } }))} />
            <label className="small" htmlFor="in-int-cm">Fijación (cm en la arcada dental)</label>
            <input id="in-int-cm" inputMode="decimal" value={b.intubar.cm} onChange={(e) => editar((x) => ({ ...x, intubar: { calibre: x.intubar?.calibre ?? "", cm: e.target.value, hora: x.intubar?.hora ?? "" } }))} />
            <label className="small" htmlFor="in-int-hora">Hora real de la {yaRetiradaVia ? "reintubación" : "intubación"}</label>
            <input id="in-int-hora" type="time" value={b.intubar.hora} onChange={(e) => editar((x) => ({ ...x, intubar: { calibre: x.intubar?.calibre ?? "", cm: x.intubar?.cm ?? "", hora: e.target.value } }))} />
          </div>
        )}
        {transicion && (
          <div className={`evento-soporte ${transicion.tipo.toLowerCase()}`} role="status">
            <b>{transicion.texto}</b> · de {ETIQUETA_MODALIDAD[transicion.desde]} a {ETIQUETA_MODALIDAD[transicion.hasta]}
            <label htmlFor="in-hora-evento">
              Hora real de la {transicion.tipo === "DESVINCULACION" ? "desvinculación" : "reconexión"}
              <input id="in-hora-evento" data-campo="horaEvento" type="time" value={horaEvento} onChange={(e) => editar((x) => ({ ...x, horaEvento: e.target.value }))} />
            </label>
            <span className="small">{cuando(horaEvento)}</span>
            <span className="small muted">Si ocurrió antes, cámbiala: es distinta de la hora del control. La desvinculación no es una PVE.</span>
          </div>
        )}
        {conSoporte(b.modalidad) && (
          <Fila etiqueta="Asincronía">
            <div className="sw" role="group" aria-label="Asincronía">
              <button type="button" aria-pressed={!b.asincronico} onClick={() => editar((x) => ({ ...x, asincronico: false }))}>No</button>
              <button type="button" aria-pressed={b.asincronico} onClick={() => editar((x) => ({ ...x, asincronico: true }))}>Sí</button>
            </div>
          </Fila>
        )}
        {bloqueado && <div className="notice crit small" style={{ margin: "0 12px 8px" }}><b>Plateau, ΔP y compliance quedan invalidados:</b> hay asincronía en modalidad controlada.</div>}
        {(["PROGRAMADO", "OBSERVADO"] as const).map((g) => (
          <div key={g}>
            <div className="sub-grupo">{g === "PROGRAMADO" ? "Programado" : "Lo que hace el paciente"}</div>
            {campos.filter((c) => c.grupo === g).map((c) => {
              const bloq = bloqueado && (c.campo === "pPlateau" || c.campo === "compliance");
              const esVt = c.campo === "vtProgramado" || c.campo === "vtEspirado";
              return (
                <Fila key={c.campo} etiqueta={c.etiqueta} {...(c.campo === "ie" ? {} : { unidad: c.unidad })} clase={bloq ? "bloq" : ""} {...previo(ventAnt[c.campo])}
                  ayuda={esVt ? <span className="esc">{mlKg(b.vent[c.campo])}</span> : c.campo === "ie" && ieAuto.current !== null && b.vent.ie === ieAuto.current ? "Igual al control anterior" : undefined} {...vz(c.campo)}>
                  {c.campo === "ie"
                    ? <span className="ie-par"><span className="ie-uno" aria-hidden>1 :</span><Num id="in-vent-ie" campo="ie" etiqueta="I:E, lo que va después del 1:" valor={b.vent.ie} onCambio={(v) => { ieAuto.current = null; setVent("ie", v); }} /></span>
                    : c.campo === "fio2"
                    ? <div className="titular">
                        {/* 9-dic-2026 (Diego): la FiO₂ con flechas, como las dosis: 21, 24, 25, 26, 28, 30, 35… 100. */}
                        <button type="button" aria-label="Bajar FiO₂" {...sinRobarFoco} onClick={() => setVent("fio2", titularFio2(b.vent.fio2, -1))}>▼</button>
                        <Num id="in-vent-fio2" campo="fio2" etiqueta={c.etiqueta} valor={b.vent.fio2} onCambio={(v) => setVent("fio2", v)} />
                        <button type="button" aria-label="Subir FiO₂" {...sinRobarFoco} onClick={() => setVent("fio2", titularFio2(b.vent.fio2, 1))}>▲</button>
                      </div>
                    : <Num id={`in-vent-${c.campo}`} campo={c.campo} etiqueta={c.etiqueta} valor={bloq ? "" : b.vent[c.campo]} deshabilitado={bloq} placeholder={bloq ? "bloqueado" : ""} onCambio={(v) => setVent(c.campo, v)} />}
                </Fila>
              );
            })}
          </div>
        ))}
        {pideMusculaturaAccesoria(b.modalidad) && (
          <Fila etiqueta="Musculatura accesoria">
            <div className="sw" role="group" aria-label="Uso de musculatura accesoria">
              <button type="button" aria-pressed={b.musculaturaAccesoria === false} onClick={() => editar((x) => ({ ...x, musculaturaAccesoria: false }))}>No</button>
              <button type="button" aria-pressed={b.musculaturaAccesoria === true} onClick={() => editar((x) => ({ ...x, musculaturaAccesoria: true }))}>Sí</button>
            </div>
          </Fila>
        )}
        {(controlada || b.modalidad === "CPAP_PS" || d.rox !== null || d.vtEspiradoPorKg !== null) && <div className="sub-grupo">Calculado</div>}
        {controlada && (medicionDe(b.vent.autoPeep) ?? 0) > 0 && <Fila etiqueta="PEEP total" unidad="cmH₂O" ayuda="PEEP + auto-PEEP"><div className="calc">{textoNum(d.peepTotal)}</div></Fila>}
        {controlada && <Fila etiqueta="P. distensión" unidad="cmH₂O"><div className="calc">{textoNum(d.drivingPressure)}</div></Fila>}
        {/* I:E (pedido de Álvaro, 22-nov-2026): calculada con TI y FR total; si se anotó la del ventilador, ya se ve en su casilla. */}
        {controlada && medicionDe(b.vent.ie) === null && <Fila etiqueta="Relación I:E" ayuda="Con TI y FR, o con Vt y flujo (≈)"><div className="calc">{d.relacionIE ?? "—"}</div></Fila>}
        {b.modalidad === "CPAP_PS" && <Fila etiqueta="Índice de Tobin"><div className="calc">{textoNum(d.tobin)}</div></Fila>}
        {d.rox !== null && <Fila etiqueta="Índice ROX"><div className="calc">{textoNum(d.rox)}</div></Fila>}
        {d.vtEspiradoPorKg !== null && (
          <Fila etiqueta="Vt espirado por kilo" ayuda={bandaProteccion(d.vtEspiradoPorKg) ? BANDA[bandaProteccion(d.vtEspiradoPorKg)!] : undefined}>
            <div className="calc">{String(d.vtEspiradoPorKg).replace(".", ",")}</div>
          </Fila>
        )}
        <div className="guia-pi"><PesoIdeal ctx={ctx} /></div>
      </section>
      {/* 25-nov-2026 (Diego): siempre al final del control, también con vía aérea artificial (Don Arturo, VM). */}
      {(
        <section aria-label="Secreciones, tos y deglución">
          <h2>Secreciones, tos y deglución</h2>
          <Fila etiqueta="Secreciones">
            <select id="in-secreciones" aria-label="Aspecto de las secreciones" value={b.aspecto ?? ""}
              onChange={(e) => editar((x) => {
                const aspecto = (e.target.value || null) as typeof x.aspecto;
                return { ...x, aspecto, ...(hayAspectoDeSecreciones(aspecto) ? {} : { reologia: null, cantidad: null }) };
              })}>
              <option value="">—</option>
              {ASPECTOS_SECRECIONES.filter((a) => ep.viaAereaActual === "TQT" || !/TINTE_AZUL/.test(a.val)).map((a) => <option key={a.val} value={a.val}>{a.label}</option>)}
            </select>
          </Fila>
          {hayAspectoDeSecreciones(b.aspecto) && (
            <>
              <Fila etiqueta="Reología">
                <select id="in-reologia" aria-label="Reología de las secreciones" value={b.reologia ?? ""} onChange={(e) => editar((x) => ({ ...x, reologia: (e.target.value || null) as typeof x.reologia }))}>
                  <option value="">—</option>
                  <option value="FLUIDA">Fluida</option>
                  <option value="ESPESA">Espesa</option>
                  <option value="ADHERENTE">Adherente</option>
                </select>
              </Fila>
              <Fila etiqueta="Cantidad">
                <select id="in-cantidad" aria-label="Cantidad de secreciones" value={b.cantidad ?? ""} onChange={(e) => editar((x) => {
                  const cantidad = (e.target.value || null) as typeof x.cantidad;
                  // 30-nov-2026 (Diego): «tose, moviliza y deglute» = tos eficiente y deglución presente.
                  return cantidad === "TOSE_DEGLUTE" ? { ...x, cantidad, tos: x.tos ?? "EFICIENTE", deglucion: x.deglucion ?? "PRESENTE" } : { ...x, cantidad };
                })}>
                  <option value="">—</option>
                  <option value="ESCASA">Escasa</option>
                  <option value="MODERADA">Moderada</option>
                  <option value="ABUNDANTE">Abundante</option>
                  {(!artificial || b.modalidad === "VALVULA_FONACION") && <option value="TOSE_DEGLUTE">Tose, moviliza y deglute</option>}
                </select>
              </Fila>
            </>
          )}
          <Fila etiqueta="Tos">
            <select id="in-tos" aria-label="Tos" value={b.tos ?? ""} onChange={(e) => editar((x) => ({ ...x, tos: (e.target.value || null) as typeof x.tos }))}>
              <option value="">—</option>
              <option value="EFICIENTE">Eficiente</option>
              <option value="DEFICIENTE">Deficiente</option>
            </select>
          </Fila>
          {ep.viaAereaActual === "TQT" && (
            <Fila etiqueta="Test de azul">
              <select id="in-test-azul" aria-label="Test de azul de metileno" value={b.testAzul ?? ""} onChange={(e) => editar((x) => ({ ...x, testAzul: (e.target.value || null) as typeof x.testAzul }))}>
                <option value="">—</option>
                <option value="NEGATIVO">Negativo (no se aspira azul)</option>
                <option value="POSITIVO">Positivo (se aspira azul)</option>
              </select>
            </Fila>
          )}
          <Fila etiqueta="Deglución">
            <select id="in-deglucion" aria-label="Deglución" value={b.deglucion ?? ""} onChange={(e) => editar((x) => ({ ...x, deglucion: (e.target.value || null) as typeof x.deglucion }))}>
              <option value="">—</option>
              {OPCIONES_DEGLUCION.map((o) => <option key={o.val} value={o.val}>{o.label}</option>)}
            </select>
          </Fila>
        </section>
      )}
      {/* 30-nov-2026 (Diego): acceso rápido a la KTM, debajo de las secreciones. Queda como evento. */}
      <KtmMonitorizacion ctx={ctx} />
      {/* 29-nov-2026 (Diego): el ventilador también se anota desde aquí; va a la ronda, no a la sábana. */}
      <PosicionMonitorizacion ctx={ctx} />
      {<VentiladorMonitorizacion ep={ep} ultimo={ultimo} />}
      {local && (
        <div className="row" style={{ justifyContent: "space-between" }}>
          <span className="small muted">Modo demostración:</span>
          <button type="button" className="btn sm" onClick={() => editar((x) => ({ ...x, fc: "86", spo2: "97", pas: "122", pad: "68", vent: { ...x.vent, frTotal: "20", vtEspirado: "430" } }))}>Rellenar signos de ejemplo</button>
        </div>
      )}
    </div>
  );
}

/**
 * Posición en la monitorización (29-nov-2026, Diego: «cuando uno inicia el evento de prono… me aparecería prono
 * de forma predeterminada y lo podría supinar desde el monitoreo, y eso se debería registrar como evento»).
 * Solo aparece mientras el paciente está en prono. «Supinar» registra el evento SUPINACION con la hora real.
 */
/**
 * 🦵 KTM rápida desde la monitorización (30-nov-2026, Diego): «realizada con su nivel; si quiero la describo (Borg, IMS,
 * tiempo, asistencia); si no, suspendida o contraindicada con su motivo». Se registra como el evento de siempre
 * (TERAPIA_FISICA), con la hora actual: va a la estadística, al REM y a la evolución del RCE.
 */
function KtmMonitorizacion({ ctx }: { ctx: ContextoCama }) {
  const { ep, rutAutor } = ctx;
  const { repo } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const [estado, setEstado] = useState<"" | "REALIZADA" | "SUSPENDIDA" | "CONTRAINDICADA">("");
  const [nivel, setNivel] = useState("");
  const [describir, setDescribir] = useState(false);
  const [d, setD] = useState({ borg: "", ims: "", min: "", asis: "" });
  const [motivo, setMotivo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const num = (t: string): number | null => (t.trim() === "" || Number.isNaN(Number(t.replace(",", "."))) ? null : Number(t.replace(",", ".")));
  const listo = estado === "REALIZADA" ? nivel !== "" : estado !== "" && motivo !== "";
  const registrar = async (): Promise<void> => {
    if (!listo || ocupado) return;
    setOcupado(true);
    try {
      const real = estado === "REALIZADA";
      await repo.registrarEvento({
        ...baseEvento(ep, rutAutor, new Date()), tipo: "TERAPIA_FISICA", realizada: real, estado,
        nivel: real ? (Number(nivel) as NivelKtm) : null, ems: false, ims: real && describir ? num(d.ims) : null, motivo: real ? null : motivo,
        borg: real && describir ? num(d.borg) : null, minutos: real && describir ? num(d.min) : null, asistencia: real && describir && d.asis ? d.asis : null
      } as EventoClinico);
      avisar(real ? `KTM nivel ${nivel} registrada a las ${horaDe(new Date())}.` : `KTM ${estado.toLowerCase()} registrada.`);
      setEstado(""); setNivel(""); setMotivo(""); setDescribir(false); setD({ borg: "", ims: "", min: "", asis: "" });
    } finally { setOcupado(false); }
  };
  return (
    <section aria-label="KTM">
      <h2>KTM</h2>
      <Fila etiqueta="KTM">
        <select id="in-ktm" aria-label="KTM" value={estado} onChange={(e) => setEstado(e.target.value as typeof estado)}>
          <option value="">—</option>
          <option value="REALIZADA">Realizada</option>
          <option value="SUSPENDIDA">Suspendida</option>
          <option value="CONTRAINDICADA">Contraindicada</option>
        </select>
      </Fila>
      {estado === "REALIZADA" && (
        <>
          <Fila etiqueta="Nivel">
            <select id="in-ktm-nivel" aria-label="Nivel KTM" value={nivel} onChange={(e) => setNivel(e.target.value)}>
              <option value="">—</option>
              {NIVELES_KTM.map((n) => <option key={n.nivel} value={String(n.nivel)}>{n.titulo}</option>)}
            </select>
          </Fila>
          <label className="small" style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={describir} onChange={(e) => setDescribir(e.target.checked)} /> Describir (Borg, IMS, tiempo, asistencia)
          </label>
          {describir && (
            <>
              <Fila etiqueta="Borg (0-10)"><input inputMode="decimal" aria-label="Borg" value={d.borg} onChange={(e) => setD({ ...d, borg: e.target.value })} /></Fila>
              <Fila etiqueta="IMS (0-10)"><input inputMode="numeric" aria-label="IMS" value={d.ims} onChange={(e) => setD({ ...d, ims: e.target.value })} /></Fila>
              <Fila etiqueta="Tiempo (min)"><input inputMode="numeric" aria-label="Tiempo en minutos" value={d.min} onChange={(e) => setD({ ...d, min: e.target.value })} /></Fila>
              <Fila etiqueta="Asistencia">
                <select aria-label="Nivel de asistencia" value={d.asis} onChange={(e) => setD({ ...d, asis: e.target.value })}>
                  <option value="">—</option>
                  {["Independiente", "Supervisado", "Mínima", "Moderada", "Máxima", "Total"].map((x) => <option key={x}>{x}</option>)}
                </select>
              </Fila>
            </>
          )}
        </>
      )}
      {(estado === "SUSPENDIDA" || estado === "CONTRAINDICADA") && (
        <Fila etiqueta="Motivo">
          <select id="in-ktm-motivo" aria-label="Motivo" value={motivo} onChange={(e) => setMotivo(e.target.value)}>
            <option value="">—</option>
            {MOTIVOS_KTM_NO_REALIZADA.map((m) => <option key={m}>{m}</option>)}
          </select>
        </Fila>
      )}
      {estado && <button type="button" className="btn primary" disabled={!listo || ocupado} onClick={() => void registrar()}>Registrar KTM</button>}
    </section>
  );
}

function PosicionMonitorizacion({ ctx }: { ctx: ContextoCama }) {
  const { ep, eventos, ahora, rutAutor } = ctx;
  const { repo } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const [confirmar, setConfirmar] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const p = estadoProno(eventos, ahora);
  if (!p.enProno) return null;
  const desde = p.inicioCicloActual ? horaDe(new Date(p.inicioCicloActual)) : "";
  const supinar = async (): Promise<void> => {
    if (ocupado) return;
    setOcupado(true);
    try {
      await repo.registrarEvento({ ...baseEvento(ep, rutAutor, new Date()), tipo: "SUPINACION" } as EventoClinico);
      avisar(`Supinado a las ${horaDe(new Date())}. Quedó registrado como evento.`);
      setConfirmar(false);
    } finally { setOcupado(false); }
  };
  return (
    <section aria-label="Posición">
      <h2>Posición</h2>
      <Fila etiqueta="Posición">
        <div className="posicion-mon">
          <span className="chip-prono"><b>Prono</b>{desde ? ` desde ${desde}` : ""} · {textoNum(Math.round(p.horasAcumuladas * 10) / 10)} h</span>
          {!confirmar && <button type="button" className="btn sm" onClick={() => setConfirmar(true)}>Supinar</button>}
        </div>
      </Fila>
      {confirmar && (
        <div className="mover-aviso" role="alertdialog" aria-label="Supinar">
          <p style={{ margin: "0 0 8px" }}>¿Supinar ahora? Se registra el evento con la hora actual.</p>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn primary" disabled={ocupado} onClick={() => void supinar()}>Supinar</button>
            <button type="button" className="btn" onClick={() => setConfirmar(false)}>Cancelar</button>
          </div>
        </div>
      )}
    </section>
  );
}
