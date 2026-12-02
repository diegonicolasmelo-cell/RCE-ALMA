import type { EventoClinico } from "@core/index";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronLeft } from "lucide-react";
import {
  CATALOGO_EQUIPOS,
  ETIQUETA_MOTIVO_CAMBIO_EQUIPO,
  MOTIVOS_CAMBIO_EQUIPO,
  SECCIONES_SALA,
  cambioDeVentilador,
  conSoporte,
  equipoParaDibujar,
  esSoporteRespiratorio,
  etiquetaEquipo,
  modelosOfrecidos,
  nombreCama,
  numeroValido,
  problemaEquipos,
  rangoNumeroEquipo,
  rondaDelTurno,
  contextoFiltros,
  esViaAereaArtificial,
  hallazgosSugeridos,
  salaAlElegir
} from "@core/index";
import { MAX_EQUIPOS_SALA, SIN_NUMERO, camaRce, dejarEnSala, usoPorModo, equipoDeInventario, nombreRce, segmentosSala, usarEnSala } from "@core/index";
import type { EquipoEnSala, EquipoRce, Modalidad, MotivoCambioEquipo, ViaAerea } from "@core/index";
import { useCargarInventarioRce, useInventarioRce } from "./inventarioRce";
import { buscarProfesional } from "@core/index";

/** Fuera de las camas (25-nov-2026): Bodega, Equipos médicos y Préstamos, con la ubicación del RCE. */
const DEPOSITOS: readonly { tipo: string; nombre: string }[] = [{ tipo: "BODEGA", nombre: "Bodega" }, { tipo: "EQUIPOS", nombre: "Equipos médicos" }, { tipo: "PRESTAMO", nombre: "Préstamos" }];
/** Todo el stock en una lista (28-nov-2026, Diego: «con el stock definido… solo mover y confirmar dónde están»). */
const STOCK = "STOCK";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { baseEvento } from "./eventos-ui";
import type { ResumenCama } from "./Inicio";
import { useAtras } from "./Inicio";

/*
 * Dibujos en 8 bits (16×16), provisorios hasta que lleguen los de Diego. Todos comparten la silueta
 * de un ventilador con pantalla y pedestal; cada modelo cambia el color de la pantalla y de la base.
 * Una letra es un color; S = pantalla, A = base.
 */
const PAL: Readonly<Record<string, string>> = { k: "#1d2a33", w: "#f4f7f9", g: "#9fb3bf", c: "#5fd3c4", y: "#f2c14e", r: "#e0574f" };
const SILUETA = [
  "................", "..kkkkkkkkkkkk..", "..kwwwwwwwwwwk..", "..kwSSSSSSSSwk..", "..kwSccScSccwk..", "..kwSSSSSSSSwk..",
  "..kwSyySSrSSwk..", "..kwwwwwwwwwwk..", "..kwggwwggwwwk..", "..kkkkkkkkkkkk..", ".......kk.......", ".......kk.......",
  "....kkkkkkkk....", "....kAAAAAAk....", "...kk......kk...", "...kk......kk..."
];
const COLORES: Readonly<Record<string, readonly [string, string]>> = {
  "Servo U": ["#1c3d34", "#5fd3c4"], Savina: ["#24425c", "#f2c14e"], Vela: ["#2d3b2b", "#f08a3c"], Avea: ["#4a2b2b", "#e0574f"],
  Meckis: ["#22364a", "#9fb3bf"], "PB 840": ["#3b2c4f", "#8b6fd6"], "PB 980": ["#2a2f55", "#2f7fd0"], V60: ["#33333d", "#5b6b77"],
  "Airvo 2": ["#173c46", "#5fd3c4"], "Humidificador MR850": ["#3a3a3a", "#f4f7f9"], "NBZ Aerogen": ["#26323a", "#c9d6de"]
};

const ALIAS: readonly [RegExp, string][] = [
  [/^servo/i, "Servo U"], [/^savina/i, "Savina"], [/^vela/i, "Vela"], [/^avea/i, "Avea"], [/^me(c?k|ck)/i, "Meckis"],
  [/^pb\s*9/i, "PB 980"], [/^pb|puritan/i, "PB 840"], [/^v\s?60/i, "V60"], [/ht\s?70|newport/i, "HT70"], [/^airvo/i, "Airvo 2"], [/^mr|humid/i, "Humidificador MR850"], [/aerogen|nbz/i, "NBZ Aerogen"]
];
/** Dibujos propios (25-nov-2026, desde las fotos de Diego): cada modelo con su forma. */
const PAL2: Readonly<Record<string, string>> = {"k": "#1d2a33", "w": "#f4f7f9", "g": "#9fb3bf", "G": "#7d8b96", "d": "#5b6b77", "n": "#0f1d33", "c": "#5fd3c4", "b": "#5aa0d8", "N": "#2f3f7a", "L": "#a9c4e6", "B": "#5f86c4", "p": "#e9eef2", "y": "#f2c14e", "l": "#bfe0f3", "m": "#e98aa6", "Y": "#f3e04a", "s": "#c9d2d9", "t": "#cfe9f7", "h": "#dfe6ee"};
const PROPIOS: Readonly<Record<string, readonly string[]>> = {
  "PB 840": ["..kkkkkkkkkkkk..", "..kwnnnnnnwwwk..", "..kwnnnnnnwddk..", "..kwnnnnnnwdck..", "..kwnnnnnnwwwk..", "..kwnnnnnnkkkk..", "..kwnnnnnnwk....", "..kwbwbwwgwk....", "..kkkkkkkkkk....", ".kggggggggggk...", "..kwwwwwwwwk....", "..kwddwwgwwk....", "..kwddwwwwwk....", "..kwwwwwwwwk....", "..kkkkkkkkkk....", "...k......k....."],
  "PB 980": ["................", ".kkkkkkkkkkkkkk.", ".kNNNNNNNNNNNNk.", ".kNnnnnnnnnnnNk.", ".kNnccncnnccnNk.", ".kNnnnnnnnnnnNk.", ".kNNNNNwwNNNNNk.", ".kkkkkkkkkkkkkk.", "......kggk......", "NNNNNNNNNNNNNNNN", ".kwwwwwwwwwwwwk.", ".kNNNwwwwwwNNNk.", ".kNNNwwNNwwNNNk.", ".kNNNwwwwwwNNNk.", ".kkkkkkkkkkkkkk.", "................"],
  "Avea": ["..kkkkkkkkkkkk..", "..kLLLLLLLLLLk..", "..kLnnnnnnnnLk..", "..kLnnccccnnLk..", "..kLnnnnnnnnLk..", "..kLLLLLLLggLk..", "..kkkkkkkkkkkk..", "......kLLk......", ".kkkkkkkkkkkkkk.", ".kBBBBBBBBBBBBk.", ".kBBBBBBdddBBBk.", ".kBBBBBBdgdBBBk.", ".kBBBBBBdddBBBk.", ".kBBBBBBBBBBBBk.", ".kkkkkkkkkkkkkk.", "................"],
  "Servo U": ["...kkkkkkkkkk...", "...knnnnnnnnk...", "...knnnnnnnnk...", "...knnnnnnnnk...", "...kkkkkkkkkk...", "...wwwwwwwwww...", ".......kk.......", ".....kwwwwk.....", ".....kwwkdk.....", ".....kwwkdk.....", ".....kwwwwk.....", "......kggk......", "......kggk......", "..kkkkkkkkkkkk..", ".kk..........kk.", ".kk..........kk."],
  "Savina": ["................", ".kkkkkkkkkkkkkk.", ".kwwwwwwwwwwwwk.", ".kwppppppppywwk.", ".kwpddpppppgwwk.", ".kwppppppppwGwk.", ".kwwwwwwwwwwwwk.", "Gkkkkkkkkkkkkkk.", "GklllllllllllkG.", ".klwwlllllwwlk.G", ".klwcwlllwcwlk..", ".kllwllllllwlk..", ".kkkkkkkkkkkkkk.", ".GGGGGGGGGGGGGG.", "..G..........G..", "................"],
  "Vela": ["................", ".kkkkkkkkkkkkkk.", ".kLLLLLLLLLLLLk.", ".kLnnnnnnnnLmLk.", ".kLnnnnnnnnLmLk.", ".kLnnnnnnnnLhLk.", ".kLnnnnnnnnLhLk.", ".kLnnnnnnnnLLGk.", ".kLLLLLLLLLLGGk.", ".kBBBBBBBBBBBBk.", ".kBdBBBsssBBdBk.", ".kBBBBBsdsBBBBk.", ".kBBBBBsssBBBBk.", ".kkkkkkkkkkkkkk.", "...kk......kk...", "................"],
  "HT70": ["....kkkkkkkk....", "...kwwwwwwwwk...", "...kwk....kwk...", ".kkkkkkkkkkkkkk.", ".kwhhhhhhhhhhwk.", ".kwhtttttttthwk.", ".kwhtYttcttthwk.", ".kwhtttttttthwk.", ".kwhtccttttthwk.", ".kwhhhhhhhhhhwk.", ".kwwwwwwwwwwwwk.", ".kwsswwwwwhhhwk.", ".kwsswwwwwhhhwk.", ".kNNNNNNNNNNNNk.", ".kkkkkkkkkkkkkk.", "................"],
  "Humidificador MR850": ["................", "...kkkkkkkkkk...", "..ksssssssssssk.", "..kLLLLLLLLLLLk.", "..kwwwwwwwwwwwk.", "..khhhhhhhhhhhk.", "..khgkkkkkkhghk.", "..khhkYYYYkhhhk.", "..khgkkkkkkhghk.", "..khhhhhhhhhhhk.", "..kwwwwwwwwwwwk.", "..kwwwwwwwwwwwk.", "..kkkkkkkkkkkkk.", "................", "................", "................"],
  "Airvo 2": ["........kk......", "........ll......", "........kk......", "...kkkkkkkkkk...", "..kggggggggggk..", "..kgdnngggggggk.", "..kgggggggggggk.", ".kggggktttttkgk.", ".kggggktllltkgk.", ".kggggktlbltkgk.", ".kggggktttttkgk.", ".kggggkkkkkkkgk.", ".kNNNNNNNNNNNNk.", ".kkkkkkkkkkkkkk.", "................", "................"]
};
function aliasDe(modelo: string): string {
  if (COLORES[modelo]) return modelo;
  return ALIAS.find(([re]) => re.test(modelo.trim()))?.[1] ?? "";
}
function colorDe(modelo: string): readonly [string, string] {
  return COLORES[aliasDe(modelo)] ?? ["#33404a", "#9fb3bf"];
}

export function Sprite8({ modelo, px = 64 }: { modelo: string; px?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const ctx = ref.current?.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, 16, 16);
    const propio = PROPIOS[aliasDe(modelo)];
    if (propio) {
      propio.forEach((fila, y) => [...fila].forEach((ch, x) => { const col = PAL2[ch]; if (col) { ctx.fillStyle = col; ctx.fillRect(x, y, 1, 1); } }));
      return;
    }
    const [pant, base] = colorDe(modelo);
    SILUETA.forEach((fila, y) => [...fila].forEach((ch, x) => {
      const col = ch === "S" ? pant : ch === "A" ? base : PAL[ch];
      if (col) { ctx.fillStyle = col; ctx.fillRect(x, y, 1, 1); }
    }));
  }, [modelo]);
  return <canvas ref={ref} width={16} height={16} className="sprite8" style={{ width: px, height: px }} aria-hidden />;
}

/**
 * La ronda vista como la sala (idea de Diego, 24-nov-2026; programada el 25-nov). Secciones de 6
 * camas en grilla 2×3; cada cama muestra su equipo dibujado. Tocar una cama → tipo → número.
 */
export function SalaOchoBits({ resumen, ahora, rutAutor, onRevisar, onRegistrado }: {
  resumen: readonly ResumenCama[]; ahora: Date; rutAutor: string; onRevisar: (episodioId: string) => void;
  /** La ronda recién guardada, para mostrarla al tiro aunque la consulta en vivo tarde (o se salte) en refrescar. */
  onRegistrado?: (e: EventoClinico) => void;
}) {
  useCargarInventarioRce();
  const inv = useInventarioRce((x) => x.equipos);
  const { repo } = useServicios();
  const avisar = useApp((x) => x.avisar);
  const [confirmando, setConfirmando] = useState(false);
  /** Casilla de la tarjeta y botón del sector (28-nov-2026): «sigue igual» sin entrar a la cama. */
  const confirmarDesdeAfuera = async (lista: readonly ResumenCama[]): Promise<void> => {
    if (confirmando || !lista.length) return;
    setConfirmando(true);
    try {
      let filtros = 0;
      for (const r of lista) filtros += await confirmarCama(r, inv, repo, rutAutor, ahora, onRegistrado);
      avisar(`${lista.length === 1 ? nombreCama(lista[0]!.ep.cama) + ": sigue igual, confirmado" : lista.length + " camas confirmadas: siguen igual"}${filtros ? ` · ${filtros} filtro(s) por cambiar` : ""}.`);
    } finally { setConfirmando(false); }
  };
  // 25-nov-2026 (Diego): cada colega ve SUS camas; quien tiene camas de atrás (13–18) o coordina, ve la unidad
  // entera más Bodega, Equipos médicos y Préstamos («por si hay alguno que quedó afuera»).
  const mis = useApp((x) => x.misCamas) ?? [];
  const coord = buscarProfesional(rutAutor)?.rol === "COORDINACION";
  const todo = coord || mis.length === 0 || mis.some((c) => SECCIONES_SALA[2]!.camas.includes(c));
  const secciones: readonly { id: string; nombre: string; camas: readonly string[]; deposito?: string }[] = todo
    ? [...SECCIONES_SALA, ...DEPOSITOS.map((d) => ({ id: d.tipo, nombre: d.nombre, camas: [] as string[], deposito: d.tipo })), { id: STOCK, nombre: "Stock", camas: [] as string[] }]
    : [{ id: "MIAS", nombre: "Mis camas", camas: [...mis].sort((a, b) => a.localeCompare(b, "es", { numeric: true })) }];
  const [seccion, setSeccion] = useState(secciones[0]!.id);
  const [eligiendo, setEligiendo] = useState<string | null>(null);
  const [libre, setLibre] = useState<string | null>(null);
  const [deUnidad, setDeUnidad] = useState<EquipoRce | null>(null);
  /** Cargar a mano un depósito (28-nov-2026): traer equipos del stock a Bodega, Equipos médicos o Préstamos. */
  const [cargarEn, setCargarEn] = useState<string | null>(null);
  const sec = secciones.find((s) => s.id === seccion) ?? secciones[0]!;
  const porCama = new Map(resumen.map((r) => [r.ep.cama, r]));
  const actual = eligiendo ? resumen.find((r) => r.ep.id === eligiendo) ?? null : null;

  // Deslizar a la derecha o a la izquierda cambia de sector (28-nov-2026, Diego).
  const inicioToque = useRef<{ x: number; y: number } | null>(null);
  const irSector = (d: number): void => {
    const i = secciones.findIndex((x) => x.id === sec.id);
    const otro = secciones[i + d];
    if (otro) setSeccion(otro.id);
  };
  // 28-nov-2026 (Diego: «solo se queda hasta Bodega y de Bodega no puedo devolverme»): el gesto se lee con el
  // ÚLTIMO punto del movimiento, también si el navegador cancela el toque, y la sala no le cede al navegador
  // el gesto lateral (touch-action: pan-y en el CSS).
  const ultimoToque = useRef<{ x: number; y: number } | null>(null);
  const terminarGesto = (): void => {
    const a = inicioToque.current, t = ultimoToque.current;
    inicioToque.current = null; ultimoToque.current = null;
    if (!a || !t) return;
    const dx = t.x - a.x, dy = t.y - a.y;
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) irSector(dx < 0 ? 1 : -1);
  };
  // La pestaña del sector elegido siempre a la vista (las de la derecha quedaban fuera de la pantalla).
  const tiras = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const b = tiras.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    const caja = tiras.current;
    if (b && caja) caja.scrollTo({ left: Math.max(0, b.offsetLeft - caja.clientWidth / 2 + b.offsetWidth / 2), behavior: "smooth" });
  }, [sec.id]);
  return (
    <div
      className="sala8"
      onTouchStart={(e) => { const t = e.touches[0]; inicioToque.current = t ? { x: t.clientX, y: t.clientY } : null; ultimoToque.current = inicioToque.current; }}
      onTouchMove={(e) => { const t = e.touches[0]; if (t) ultimoToque.current = { x: t.clientX, y: t.clientY }; }}
      onTouchEnd={(e) => { const t = e.changedTouches[0]; if (t) ultimoToque.current = { x: t.clientX, y: t.clientY }; terminarGesto(); }}
      onTouchCancel={terminarGesto}
    >
      <div className="sala8-secs" role="tablist" aria-label="Secciones de la sala" ref={tiras}>
        {secciones.map((s) => (
          <button key={s.id} type="button" role="tab" aria-selected={s.id === sec.id} onClick={() => setSeccion(s.id)}>{s.nombre}</button>
        ))}
      </div>
      <div className="sala8-area">
      {sec.deposito && (
        <div className="sala8-grilla">
          {inv.filter((e) => e.ubicacion === sec.deposito || (sec.deposito === "BODEGA" && e.ubicacion === "PASILLO")).map((e) => (
            <button key={e.nombre} type="button" className="sala8-cama" aria-label={`${sec.nombre} · ${e.nombre}`} onClick={() => setDeUnidad(e)}>
              <span className="sala8-n">{e.ubicacion === "PASILLO" ? "Pasillo" : sec.nombre}</span>
              <Sprite8 modelo={e.nombre} px={56} />
              <span className="sala8-eq">{e.nombre}</span>
            </button>
          ))}
          {!inv.some((e) => e.ubicacion === sec.deposito) && <p className="small muted" style={{ margin: 0 }}>Nada en {sec.nombre.toLowerCase()}.</p>}
          {inv.length > 0 && (
            <button type="button" className="sala8-cama libre" aria-label={`Agregar a ${sec.nombre.toLowerCase()}`} onClick={() => setCargarEn(sec.deposito!)}>
              <span className="sala8-mas" aria-hidden>+</span><span className="sala8-eq">Agregar a {sec.nombre.toLowerCase()}</span>
            </button>
          )}
        </div>
      )}
      {sec.id === STOCK && (
        <div className="stock-lista">
          {CATS.map((c) => {
            const deCat = inv.filter((e) => e.categoria.toUpperCase() === c.id);
            if (!deCat.length) return null;
            return (
              <section key={c.id} className="ronda-sec">
                <h3>{c.t} <span className="small muted">· {deCat.length}</span></h3>
                {deCat.map((e) => (
                  <button key={e.nombre} type="button" className="stock-fila" aria-label={`Ficha · ${e.nombre}`} onClick={() => setDeUnidad(e)}>
                    <Sprite8 modelo={e.nombre} px={32} />
                    <span className="stock-txt"><b>{e.nombre}</b><small>{e.serie ? `N.º de serie ${e.serie}` : "Sin n.º de serie"}</small></span>
                    <span className="stock-donde">{dondeEsta(e)}</span>
                  </button>
                ))}
              </section>
            );
          })}
          {!inv.length && <p className="small muted" style={{ margin: 0 }}>Sin el inventario del RCE (sin señal o sin enlace).</p>}
          <p className="small muted" style={{ margin: 0 }}>El stock se define en el RCE: aquí solo se mueve y se confirma dónde está cada equipo. Toca uno para ver su ficha.</p>
        </div>
      )}
      <div className="sala8-grilla">
        {sec.camas.map((cama) => {
          const r = porCama.get(cama);
          if (!r) {
            // Cama libre (25-nov-2026): los ventiladores habitan la cama aunque no haya paciente.
            const aqui = inv.filter((e) => e.cama === camaRce(cama)).slice(0, MAX_EQUIPOS_SALA).map((e) => equipoDeInventario(e, false));
            const sg = segmentosSala(aqui.length);
            return (
              <button key={cama} type="button" className="sala8-cama libre" aria-label={`Sala · ${nombreCama(cama)} libre`} onClick={() => setLibre(cama)}>
                <span className="sala8-n">{nombreCama(cama)} · libre</span>
                {aqui.length ? <span className={`sala8-segs s${sg}`}>{aqui.map((e) => <span key={e.modelo} className="sala8-seg"><Sprite8 modelo={e.modelo} px={sg === 1 ? 56 : sg === 2 ? 40 : 30} /><span className="sala8-eq">{e.modelo}</span></span>)}</span>
                  : <><span className="sala8-mas" aria-hidden>+</span><span className="sala8-eq">Sin equipo</span></>}
              </button>
            );
          }
          // Si el celular aún no anotó equipos en esta cama, se muestran los que el RCE tiene ahí. Y aunque los
          // haya anotado, el ventilador que el RCE tiene en la cama y el paciente no usa se ve SIN USO (28-nov-2026,
          // Diego: «el ventilador queda ahí»): no es una cama «sin ventilador».
          const delRce = r.ep.equipos.length ? [] : inv.filter((e) => e.cama === camaRce(cama)).map((e) => equipoDeInventario(e, e.enUso));
          const modo = r.controles[r.controles.length - 1]?.ventilacion.modalidad ?? null;
          const base = r.ep.equipos.length ? salaConVmDelRce(r.ep.equipos, inv, camaRce(cama), r.ep.viaAereaActual, modo) : usoPorModo(delRce, r.ep.viaAereaActual, modo);
          const eq = equipoParaDibujar(base);
          // La cama se parte en 1, 2 o 4 (Diego, 25-nov): hasta 4 equipos a la vista, el que está en uso resaltado.
          const lista = base.slice(0, MAX_EQUIPOS_SALA);
          const seg = segmentosSala(lista.length);
          const ronda = rondaDelTurno(r.eventos, ahora);
          const porCambiar = !ronda && esViaAereaArtificial(r.ep.viaAereaActual) ? hallazgosSugeridos(r.eventos, ahora, contextoFiltros(r.ep, r.controles)).length : 0;
          return (
            <div key={cama} className={`sala8-celda${ronda ? " hecha" : ""}`}>
            {/* Casilla (28-nov-2026): un toque confirma «sigue igual» sin entrar. Tocar el resto de la tarjeta entra a cambiar. */}
            <button type="button" className="sala8-casilla" aria-pressed={ronda ? "true" : "false"} disabled={confirmando}
              aria-label={ronda ? `${nombreCama(cama)} confirmada a las ${ronda.hora}` : `Confirmar que sigue igual · ${nombreCama(cama)}`}
              onClick={() => (ronda ? avisar(`${nombreCama(cama)} ya está confirmada en este turno (${ronda.hora}). Si algo cambió, toca la tarjeta.`) : void confirmarDesdeAfuera([r]))}>
              <span className="sala8-casilla-caja">{ronda ? "✓" : ""}</span>
              {ronda && <span className="sala8-casilla-hora">{ronda.hora}</span>}
            </button>
            <button type="button" className={`sala8-cama${eq ? "" : " vacia"}`} aria-label={`Sala · ${nombreCama(cama)}`} onClick={() => setEligiendo(r.ep.id)}>
              <span className="sala8-n">{nombreCama(cama)}</span>
              {lista.length ? (
                <span className={`sala8-segs s${seg}`}>
                  {lista.map((e) => {
                    const uso = esSoporteRespiratorio(e.tipo) && e.enUso;
                    return (
                      <span key={etiquetaEquipo(e)} className={`sala8-seg${uso ? " uso" : ""}`}>
                        <Sprite8 modelo={e.modelo} px={seg === 1 ? 64 : seg === 2 ? 44 : 32} />
                        <span className="sala8-eq">{etiquetaEquipo(e)}</span>
                        {seg === 1 && esSoporteRespiratorio(e.tipo) && <span className={`sala8-uso ${e.enUso ? "si" : "no"}`}>{e.enUso ? "en uso" : "sin uso"}</span>}
                      </span>
                    );
                  })}
                </span>
              ) : (<><span className="sala8-mas" aria-hidden>+</span><span className="sala8-eq">Sin equipo</span></>)}
              {delRce.length > 0 && <span className="sala8-rce">según RCE · confirmar</span>}
              {!lista.some((e) => e.tipo === "VENTILADOR") && <span className="sala8-rce">sin ventilador</span>}
              {porCambiar > 0 && <span className="sala8-venc">{porCambiar} por cambiar</span>}
            </button>
            </div>
          );
        })}
      </div>
      {(() => {
        const faltan = sec.camas.map((c) => porCama.get(c)).filter((x): x is ResumenCama => !!x && !rondaDelTurno(x.eventos, ahora));
        const ocupadas = sec.camas.filter((c) => porCama.has(c)).length;
        if (!ocupadas) return null;
        return (
          <button type="button" className={`btn ${faltan.length ? "primary" : ""} sala8-sector`} disabled={confirmando || !faltan.length} onClick={() => void confirmarDesdeAfuera(faltan)}>
            {faltan.length ? `✓ Confirmar las ${faltan.length} que siguen igual (${sec.nombre})` : `${sec.nombre}: revisado completo`}
          </button>
        );
      })()}
      </div>
      <p className="small muted sala8-pie" style={{ margin: 0 }}>{inv.length ? `Equipos del RCE: ${inv.length}. ` : "Sin el inventario del RCE (sin señal o sin enlace): se usa el catálogo. "}Desliza a los lados para cambiar de sector.</p>
      {(libre || deUnidad) && <UbicarSheet key={deUnidad?.nombre ?? libre ?? ""} cama={libre} unidad={deUnidad} resumen={resumen} inv={inv} rutAutor={rutAutor} onCerrar={() => { setLibre(null); setDeUnidad(null); }} />}
      {cargarEn && <CargarDeposito tipo={cargarEn} resumen={resumen} inv={inv} rutAutor={rutAutor} onCerrar={() => setCargarEn(null)} />}
      {actual && inv.length > 0 && <SalaCama key={actual.ep.id} r={actual} resumen={resumen} inv={inv} ahora={ahora} rutAutor={rutAutor} onCerrar={() => setEligiendo(null)} onRevisar={() => { setEligiendo(null); onRevisar(actual.ep.id); }} />}
      {actual && inv.length === 0 && <ElegirEquipo key={actual.ep.id} r={actual} ahora={ahora} rutAutor={rutAutor} onCerrar={() => setEligiendo(null)} onRevisar={() => { setEligiendo(null); onRevisar(actual.ep.id); }} />}
    </div>
  );
}

function ElegirEquipo({ r, ahora, rutAutor, onCerrar, onRevisar }: { r: ResumenCama; ahora: Date; rutAutor: string; onCerrar: () => void; onRevisar: () => void }) {
  const { repo } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const { ep, controles } = r;
  const [modelo, setModelo] = useState<string | null>(null);
  const [numero, setNumero] = useState("");
  const [motivo, setMotivo] = useState<MotivoCambioEquipo | "">("");
  const [error, setError] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  useAtras(true, () => (modelo ? setModelo(null) : onCerrar()));
  const ultimo = controles[controles.length - 1] ?? null;
  const conectado = ep.viaAereaActual !== "NATURAL" && (ultimo ? conSoporte(ultimo.ventilacion.modalidad) : ep.viaAereaActual === "TET");
  const rango = modelo ? rangoNumeroEquipo(modelo) : null;
  const n = rango ? (numero === "S/N" ? SIN_NUMERO : numero ? Number(numero) : null) : null;
  const listo = modelo !== null && numeroValido(modelo, n);
  const nueva = listo ? salaAlElegir(ep.equipos, modelo!, n, ep.viaAereaActual) : ep.equipos;
  const cambiaVentilador = listo && ep.equipos.some((e) => e.tipo === "VENTILADOR") && cambioDeVentilador(ep.equipos, nueva);

  const tecla = (t: string): void => {
    setError(null);
    if (t === "⌫") return setNumero((x) => (x === "S/N" ? "" : x.slice(0, -1)));
    if (t === "S/N") return setNumero("S/N");
    setNumero((x) => (x === "S/N" ? t : x + t).replace(/^0+/, "").slice(0, 2));
  };
  const guardar = async (): Promise<void> => {
    if (!listo || guardando) return;
    const problema = problemaEquipos(nueva, ep.viaAereaActual, conectado);
    if (problema) return setError(problema);
    if (cambiaVentilador && motivo === "") return setError("Indica por qué se cambia el ventilador.");
    setGuardando(true);
    try {
      await repo.registrarEvento({ ...baseEvento(ep, rutAutor, ahora), tipo: "CAMBIO_EQUIPOS", equipos: nueva, ...(cambiaVentilador && motivo ? { motivo } : {}) });
      avisar(`${nombreCama(ep.cama)}: ${etiquetaEquipo(nueva[nueva.length - 1]!)} anotado.`);
      onCerrar();
    } finally {
      setGuardando(false);
    }
  };

  return createPortal(
    <div className="ev-capa">
      <div className="ev-pantalla" role="dialog" aria-modal="true" aria-label={`Equipo · ${nombreCama(ep.cama)}`}>
        <header className="ev-cabeza">
          <button type="button" className="ev-volver" aria-label={modelo ? "Volver a los tipos" : "Volver a la sala"} onClick={() => (modelo ? (setModelo(null), setNumero(""), setError(null)) : onCerrar())}>
            <ChevronLeft size={22} aria-hidden />{modelo ? "Tipos" : "Sala"}
          </button>
          <b>{nombreCama(ep.cama)}</b>
        </header>
        <div className="pf-cuerpo">
          {!modelo ? (
            <>
              <p className="small muted" style={{ margin: 0 }}>En la sala: {ep.equipos.length ? ep.equipos.map((e) => `${etiquetaEquipo(e)}${esSoporteRespiratorio(e.tipo) ? (e.enUso ? " (en uso)" : " (sin uso)") : ""}`).join(" · ") : "nada anotado"}. Toca el tipo de equipo que ves.</p>
              <div className="sala8-tipos">
                {modelosOfrecidos(ep.viaAereaActual).map((d) => (
                  <button key={d.modelo} type="button" className="sala8-tipo" onClick={() => { setModelo(d.modelo); setNumero(""); setError(null); }}>
                    <Sprite8 modelo={d.modelo} px={48} />
                    <span>{d.modelo}</span>
                  </button>
                ))}
              </div>
              <button type="button" className="btn" onClick={onRevisar}>Revisar filtros y hallazgos de esta cama ›</button>
            </>
          ) : (
            <div className="sala8-num">
              <div className="sala8-elegido"><Sprite8 modelo={modelo} px={72} /><b>{rango ? `${modelo} ${numero || "_"}` : modelo}</b></div>
              {rango ? (
                <>
                  <p className="small muted" style={{ margin: 0 }}>¿Cuál {modelo}? Número del {rango.min} al {rango.max}, o «S/N» si no tiene número.</p>
                  <div className="sala8-teclado" role="group" aria-label="Número del equipo">
                    {["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "S/N"].map((t) => (
                      <button key={t} type="button" aria-label={t === "⌫" ? "Borrar" : t === "S/N" ? "Sin número (S/N)" : t} onClick={() => tecla(t)}>{t}</button>
                    ))}
                  </div>
                  {numero && !listo && <p className="aviso-etiqueta" role="alert">{modelo} va del {rango.min} al {rango.max}.</p>}
                </>
              ) : <p className="small muted" style={{ margin: 0 }}>Hay uno solo en la unidad: no lleva número.</p>}
              {cambiaVentilador && (
                <div className="sala8-motivo" role="group" aria-label="Motivo del cambio">
                  <span className="small">¿Por qué se cambia el ventilador?</span>
                  {MOTIVOS_CAMBIO_EQUIPO.map((m) => (
                    <button key={m} type="button" className={motivo === m ? "on" : ""} aria-pressed={motivo === m} onClick={() => { setMotivo(m); setError(null); }}>{ETIQUETA_MOTIVO_CAMBIO_EQUIPO[m]}</button>
                  ))}
                </div>
              )}
              {error && <p className="aviso-etiqueta" role="alert">{error}</p>}
            </div>
          )}
        </div>
        {modelo && (
          <div className="pie-inf">
            <button type="button" className="btn primary" disabled={!listo || guardando} onClick={() => void guardar()}>
              {listo ? `Anotar ${etiquetaEquipo({ tipo: CATALOGO_EQUIPOS.find((d) => d.modelo === modelo)!.tipo, modelo, numero: n, enUso: true })} en ${nombreCama(ep.cama)}` : "Elige el número"}
            </button>
          </div>
        )}
      </div>
    </div>,
    document.querySelector(".app-cel") ?? document.body
  );
}

const CATS: readonly { id: string; t: string }[] = [{ id: "VM", t: "VM" }, { id: "VNI", t: "VNI" }, { id: "CNAF", t: "Alto flujo" }, { id: "APOYO", t: "Apoyo" }];
const dondeEsta = (e: EquipoRce): string => (e.cama !== null ? `Cama ${e.cama}${e.enUso ? " · en uso" : ""}` : e.ubicacion === "BODEGA" ? "Bodega" : e.ubicacion === "EQUIPOS" ? "Equipos médicos" : e.ubicacion === "PRESTAMO" ? `Préstamo${e.detalle ? ` · ${e.detalle}` : ""}` : "Pasillo");

/**
 * «Sigue igual» de una cama (28-nov-2026): lo mismo que el botón de adentro, para la casilla de la tarjeta y el
 * botón del sector. Si la sala venía del RCE (el celular no la había anotado), se anota primero; los filtros por
 * cambiar quedan como hallazgos (siguen avisando).
 */
async function confirmarCama(r: ResumenCama, inv: readonly EquipoRce[], repo: ReturnType<typeof useServicios>["repo"], rutAutor: string, ahora: Date, onRegistrado?: (e: EventoClinico) => void): Promise<number> {
  const { ep, controles, eventos } = r;
  const n = camaRce(ep.cama);
  if (!ep.equipos.length) {
    const delRce = inv.filter((e) => e.cama === n).map((e) => equipoDeInventario(e, e.enUso));
    if (delRce.length) await repo.registrarEvento({ ...baseEvento(ep, rutAutor, new Date()), tipo: "CAMBIO_EQUIPOS", equipos: delRce });
  }
  const hall = esViaAereaArtificial(ep.viaAereaActual) ? hallazgosSugeridos(eventos, ahora, contextoFiltros(ep, controles)) : [];
  const ronda: EventoClinico = { ...baseEvento(ep, rutAutor, new Date()), tipo: "RONDA_EQUIPOS", hallazgos: hall };
  await repo.registrarEvento(ronda);
  onRegistrado?.(ronda);
  return hall.length;
}

/** La sala del paciente más el VM que el RCE tiene en esa cama y no está en la lista (queda sin uso). */
function salaConVmDelRce(lista: readonly EquipoEnSala[], inv: readonly EquipoRce[], cama: number | null, via: ViaAerea = "NATURAL", modalidad: Modalidad | null = null): readonly EquipoEnSala[] {
  // El uso sigue al modo (2-dic-2026): con VM el ventilador de la cama figura EN USO aunque el paciente no lo tuviera anotado.
  if (cama === null || lista.some((e) => e.tipo === "VENTILADOR")) return usoPorModo(lista, via, modalidad);
  const vm = inv.find((e) => e.cama === cama && e.categoria.toUpperCase() === "VM");
  return usoPorModo(vm && lista.length < MAX_EQUIPOS_SALA ? [...lista, equipoDeInventario(vm, false)] : lista, via, modalidad);
}

/**
 * Lleva un equipo a un depósito (Bodega, Equipos médicos o Préstamo). Si está en la sala de un paciente,
 * primero lo saca de ahí (salvo que esté dando el soporte: eso se cambia en la cama). Necesita señal.
 * Devuelve un texto de error, o null si quedó.
 */
function useADeposito(resumen: readonly ResumenCama[], rutAutor: string): (e: EquipoRce, tipo: string, detalle?: string) => Promise<string | null> {
  const { api, repo } = useServicios();
  const ubicarEn = useInventarioRce((x) => x.ubicarEn);
  return async (e, tipo, detalle) => {
    if (tipo === "PRESTAMO" && !detalle?.trim()) return "Escribe a qué unidad se presta.";
    const pac = resumen.find((r) => r.ep.equipos.some((x) => nombreRce(x).toLowerCase() === e.nombre.toLowerCase()));
    if (pac) {
      const suyo = pac.ep.equipos.find((x) => nombreRce(x).toLowerCase() === e.nombre.toLowerCase())!;
      if (suyo.enUso && esSoporteRespiratorio(suyo.tipo)) return `${e.nombre} está en uso en ${nombreCama(pac.ep.cama)}: cámbialo allá primero.`;
    }
    const r = await api.ubicarEquipos(rutAutor, [{ equipo: e.nombre, tipo, ...(detalle ? { detalle: detalle.trim().slice(0, 40) } : {}) }]).catch(() => null);
    if (!r || !r.ok) return r && !r.ok ? `El RCE no lo aceptó (${r.error}).` : "Sin señal: mover equipos sin paciente necesita conexión.";
    if (r.avisos.length) return r.avisos.join(" · ");
    if (pac) await repo.registrarEvento({ ...baseEvento(pac.ep, rutAutor, new Date()), tipo: "CAMBIO_EQUIPOS", equipos: pac.ep.equipos.filter((x) => nombreRce(x).toLowerCase() !== e.nombre.toLowerCase()) });
    ubicarEn(e.nombre, tipo, null, detalle?.trim());
    return null;
  };
}

/** «Agregar a bodega / equipos médicos / préstamos» (28-nov-2026): se elige del stock y queda ahí. */
function CargarDeposito({ tipo, resumen, inv, rutAutor, onCerrar }: { tipo: string; resumen: readonly ResumenCama[]; inv: readonly EquipoRce[]; rutAutor: string; onCerrar: () => void }) {
  const avisar = useApp((s) => s.avisar);
  const aDeposito = useADeposito(resumen, rutAutor);
  const dep = DEPOSITOS.find((d) => d.tipo === tipo)!;
  const [cat, setCat] = useState("VM");
  const [unidad, setUnidad] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useAtras(true, onCerrar);
  const lista = inv.filter((e) => e.ubicacion !== tipo && e.categoria.toUpperCase() === cat);
  // Equipo NUEVO a la bodega (28-nov-2026, Diego: «un más en bodega… aprieto uno de los ventiladores en 8 bits y
  // pongo agregar a bodega; ese es el stock con el que voy a contar»). Se crea en el RCE; si ya existe, no se duplica.
  const { api } = useServicios();
  const sumar = useInventarioRce((x) => x.sumar);
  const [nuevo, setNuevo] = useState<{ modelo: string | null; numero: string } | null>(null);
  const rangoN = nuevo?.modelo ? rangoNumeroEquipo(nuevo.modelo) : null;
  const numN = rangoN ? (nuevo?.numero === "S/N" ? SIN_NUMERO : nuevo?.numero ? Number(nuevo.numero) : null) : null;
  const defN = nuevo?.modelo ? CATALOGO_EQUIPOS.find((d) => d.modelo === nuevo.modelo) ?? null : null;
  const nombreNuevo = defN && numeroValido(defN.modelo, numN) ? nombreRce({ tipo: defN.tipo, modelo: defN.modelo, numero: numN, enUso: false }) : "";
  const catDe = (t: string): string => (t === "VENTILADOR" ? "VM" : t === "VMNI" ? "VNI" : t === "ALTO_FLUJO" ? "CNAF" : "APOYO");
  const teclaN = (t: string): void => setNuevo((x) => (x ? { ...x, numero: t === "⌫" ? (x.numero === "S/N" ? "" : x.numero.slice(0, -1)) : t === "S/N" ? "S/N" : (x.numero === "S/N" ? t : x.numero + t).replace(/^0+/, "").slice(0, 2) } : x));
  const crearNuevo = async (): Promise<void> => {
    if (!defN || !nombreNuevo || ocupado) return;
    setOcupado(true); setError(null);
    try {
      const r = await api.altaEquipo(useApp.getState().sesion?.rut ?? "", nombreNuevo, catDe(defN.tipo), defN.modelo).catch(() => null);
      if (!r || !r.ok) return setError(r && !r.ok ? `El RCE no lo aceptó (${r.error}).` : "Sin señal: cargar un equipo nuevo necesita conexión.");
      if (r.estado === "ya_existe") return setError(`${nombreNuevo} ya está en el stock (${r.ubicacion === "BODEGA" ? "en bodega" : "en otro lugar"}): búscalo en la lista de arriba.`);
      sumar({ nombre: nombreNuevo, categoria: catDe(defN.tipo), ubicacion: "BODEGA", cama: null, enUso: false, estado: "Operativo" });
      avisar(`${nombreNuevo} agregado a la bodega.`);
      setNuevo(null);
    } finally { setOcupado(false); }
  };
  const llevar = async (e: EquipoRce): Promise<void> => {
    if (ocupado) return;
    setOcupado(true); setError(null);
    try {
      const err = await aDeposito(e, tipo, tipo === "PRESTAMO" ? unidad : undefined);
      if (err) return setError(err);
      avisar(`${e.nombre} queda en ${dep.nombre.toLowerCase()}${tipo === "PRESTAMO" ? ` · ${unidad.trim()}` : ""}.`);
    } finally { setOcupado(false); }
  };
  return createPortal(
    <div className="ev-capa">
      <div className="ev-pantalla" role="dialog" aria-modal="true" aria-label={`Agregar a ${dep.nombre.toLowerCase()}`}>
        <header className="ev-cabeza">
          <button type="button" className="ev-volver" aria-label="Volver a la sala" onClick={onCerrar}><ChevronLeft size={22} aria-hidden />Sala</button>
          <b>Agregar a {dep.nombre.toLowerCase()}</b>
        </header>
        <div className="pf-cuerpo">
          {tipo === "PRESTAMO" && (
            <label className="f">
              <span>¿A qué unidad se presta?</span>
              <input type="text" value={unidad} maxLength={40} placeholder="Ej.: Intermedio, Urgencia, otro hospital" onChange={(e) => setUnidad(e.target.value)} />
            </label>
          )}
          <div className="sala8-secs" role="tablist" aria-label="Tipo de equipo">
            {CATS.map((c) => <button key={c.id} type="button" role="tab" aria-selected={cat === c.id} onClick={() => setCat(c.id)}>{c.t}</button>)}
          </div>
          <div className="sala8-tipos">
            {lista.map((e) => (
              <button key={e.nombre} type="button" className="sala8-tipo" disabled={ocupado || (tipo === "PRESTAMO" && !unidad.trim())} aria-label={`Llevar a ${dep.nombre.toLowerCase()} · ${e.nombre}`} onClick={() => void llevar(e)}>
                <Sprite8 modelo={e.nombre} px={40} /><span>{e.nombre}</span><small className="muted">{dondeEsta(e)}</small>
              </button>
            ))}
            {!lista.length && <p className="small muted" style={{ margin: 0 }}>No hay más equipos de este tipo fuera de {dep.nombre.toLowerCase()}.</p>}
          </div>
          {tipo === "BODEGA" && !nuevo && (
            <button type="button" className="btn equipo-nuevo" onClick={() => { setNuevo({ modelo: null, numero: "" }); setError(null); }}>＋ Equipo nuevo (no está en el stock)</button>
          )}
          {tipo === "BODEGA" && nuevo && (
            <section className="ronda-sec" aria-label="Equipo nuevo a la bodega">
              <h3>Equipo nuevo a la bodega</h3>
              {!nuevo.modelo ? (
                <div className="sala8-tipos">
                  {CATALOGO_EQUIPOS.map((d) => (
                    <button key={d.modelo} type="button" className="sala8-tipo" aria-label={`Modelo · ${d.modelo}`} onClick={() => setNuevo({ modelo: d.modelo, numero: "" })}>
                      <Sprite8 modelo={d.modelo} px={44} /><span>{d.modelo}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="sala8-num">
                  <div className="sala8-elegido"><Sprite8 modelo={nuevo.modelo} px={56} /><b>{rangoN ? `${nuevo.modelo} ${nuevo.numero || "_"}` : nuevo.modelo}</b></div>
                  {rangoN && (
                    <div className="sala8-teclado" role="group" aria-label="Número del equipo nuevo">
                      {["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "S/N"].map((t) => (
                        <button key={t} type="button" aria-label={t === "⌫" ? "Borrar" : t === "S/N" ? "Sin número (S/N)" : t} onClick={() => teclaN(t)}>{t}</button>
                      ))}
                    </div>
                  )}
                  <span className="row" style={{ gap: 6 }}>
                    <button type="button" className="btn primary" disabled={!nombreNuevo || ocupado} onClick={() => void crearNuevo()}>{nombreNuevo ? `Agregar a bodega: ${nombreNuevo}` : "Elige el número"}</button>
                    <button type="button" className="btn" onClick={() => setNuevo({ modelo: null, numero: "" })}>Otro modelo</button>
                  </span>
                </div>
              )}
              <button type="button" className="linkbtn" onClick={() => setNuevo(null)}>Cancelar</button>
            </section>
          )}
          {error && <p className="aviso-etiqueta" role="alert">{error}</p>}
          <p className="small muted" style={{ margin: 0 }}>Arriba, el stock que ya existe (se mueve a {dep.nombre.toLowerCase()}). Uno en uso con un paciente se cambia primero en su cama.</p>
        </div>
      </div>
    </div>,
    document.querySelector(".app-cel") ?? document.body
  );
}

/**
 * La sala de una cama con el inventario real (25-nov-2026, Diego): «hacer click, seleccionar y dejarlo
 * en la sala; hacer click y ponerlo en uso»; mover fácil; varios movimientos se suman a la cola; y en
 * la ronda, si sigue el mismo, se confirma. Cada toque se guarda al tiro (CAMBIO_EQUIPOS en la cola).
 */
function SalaCama({ r, resumen, inv, ahora, rutAutor, onCerrar, onRevisar }: {
  r: ResumenCama; resumen: readonly ResumenCama[]; inv: readonly EquipoRce[]; ahora: Date; rutAutor: string; onCerrar: () => void; onRevisar: () => void;
}) {
  const { repo, api } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const ubicar = useInventarioRce((x) => x.ubicar);
  const ubicarDep = useInventarioRce((x) => x.ubicarEn);
  const { ep, controles, eventos } = r;
  const n = camaRce(ep.cama);
  const delRce = inv.filter((e) => e.cama === n).map((e) => equipoDeInventario(e, e.enUso));
  const [sala, setSala] = useState<readonly EquipoEnSala[]>(ep.equipos.length ? salaConVmDelRce(ep.equipos, inv, n, ep.viaAereaActual, controles[controles.length - 1]?.ventilacion.modalidad ?? null) : usoPorModo(delRce, ep.viaAereaActual, controles[controles.length - 1]?.ventilacion.modalidad ?? null));
  const [sel, setSel] = useState<string | null>(null);
  const [moviendo, setMoviendo] = useState(false);
  const [cat, setCat] = useState("VM");
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  useAtras(true, onCerrar);
  const ultimo = controles[controles.length - 1] ?? null;
  const conectado = (via: string, u: typeof ultimo): boolean => via !== "NATURAL" && (u ? conSoporte(u.ventilacion.modalidad) : via === "TET");
  const ronda = rondaDelTurno(eventos, ahora);

  /** Guarda la sala de una cama (este paciente u otro) y refleja el inventario al tiro. */
  const guardarSala = async (quien: ResumenCama, lista: readonly EquipoEnSala[], antes: readonly EquipoEnSala[]): Promise<boolean> => {
    const u = quien.controles[quien.controles.length - 1] ?? null;
    const p = problemaEquipos(lista, quien.ep.viaAereaActual, conectado(quien.ep.viaAereaActual, u));
    if (p) { setError(`${nombreCama(quien.ep.cama)}: ${p}`); return false; }
    await repo.registrarEvento({ ...baseEvento(quien.ep, rutAutor, new Date()), tipo: "CAMBIO_EQUIPOS", equipos: lista });
    const c = camaRce(quien.ep.cama);
    lista.forEach((e) => ubicar(nombreRce(e), c, e.enUso));
    antes.filter((a) => !lista.some((b) => nombreRce(b) === nombreRce(a))).forEach((a) => ubicar(nombreRce(a), null, false));
    return true;
  };
  const hacer = async (f: () => Promise<boolean>): Promise<void> => {
    if (ocupado) return;
    setOcupado(true); setError(null);
    try { if (await f()) { setSel(null); setMoviendo(false); } } finally { setOcupado(false); }
  };
  const aqui = async (lista: readonly EquipoEnSala[], msg: string): Promise<boolean> => {
    if (!(await guardarSala(r, lista, sala))) return false;
    setSala(lista); avisar(msg); return true;
  };
  const otraCama = (nombre: string): ResumenCama | null => resumen.find((x) => x.ep.id !== ep.id && x.ep.equipos.some((e) => nombreRce(e).toLowerCase() === nombre.toLowerCase())) ?? null;

  // 28-nov-2026 (Diego: «puede ser que me equivoqué y me traje un ventilador de otro sector»): si el equipo está
  // en OTRA cama o prestado, se pregunta antes de moverlo. Desde bodega, pasillo o equipos médicos, no.
  const [porMover, setPorMover] = useState<EquipoRce | null>(null);
  const agregar = async (e: EquipoRce): Promise<void> => {
    const deOtraCama = e.cama !== null && e.cama !== n;
    if ((deOtraCama || e.ubicacion === "PRESTAMO") && porMover?.nombre !== e.nombre) { setPorMover(e); setError(null); return; }
    setPorMover(null);
    await agregarYa(e);
  };
  const agregarYa = (e: EquipoRce): Promise<void> => hacer(async () => {
    if (sala.length >= MAX_EQUIPOS_SALA) { setError(`Caben hasta ${MAX_EQUIPOS_SALA} equipos por cama: saca uno primero.`); return false; }
    const de = otraCama(e.nombre);
    if (de) {
      const suyo = de.ep.equipos.find((x) => nombreRce(x).toLowerCase() === e.nombre.toLowerCase())!;
      if (suyo.enUso && esSoporteRespiratorio(suyo.tipo)) { setError(`${e.nombre} está en uso en ${nombreCama(de.ep.cama)}: cámbialo allá primero.`); return false; }
      if (!(await guardarSala(de, de.ep.equipos.filter((x) => x !== suyo), de.ep.equipos))) return false;
    }
    return aqui(dejarEnSala(sala, e, ep.viaAereaActual, conectado(ep.viaAereaActual, ultimo)), `${e.nombre} queda en la sala de ${nombreCama(ep.cama)}.`);
  });
  const usar = (eq: EquipoEnSala): Promise<void> => hacer(() => aqui(usarEnSala(sala, eq), `${nombreRce(eq)} en uso.`));
  const sinUso = (eq: EquipoEnSala): Promise<void> => hacer(() => aqui(sala.map((x) => (x === eq ? { ...x, enUso: false } : x)), `${nombreRce(eq)} sin uso.`));
  const aDeposito = (eq: EquipoEnSala, tipo: string, nombre: string): Promise<void> => hacer(async () => {
    if (!(await aqui(sala.filter((x) => x !== eq), `${nombreRce(eq)} a ${nombre.toLowerCase()}.`))) return false;
    // El RCE lo dejaría en el pasillo: se le dice a dónde fue (si no hay señal, queda en el pasillo).
    const r = await api.ubicarEquipos(rutAutor, [{ equipo: nombreRce(eq), tipo }]).catch(() => null);
    if (r && r.ok) ubicarDep(nombreRce(eq), tipo, null);
    return true;
  });
  const mover = (eq: EquipoEnSala, destino: ResumenCama): Promise<void> => hacer(async () => {
    const enDestino = destino.ep.equipos;
    const u = destino.controles[destino.controles.length - 1] ?? null;
    const comoRce: EquipoRce = { nombre: nombreRce(eq), categoria: eq.tipo === "VMNI" ? "VNI" : eq.tipo === "ALTO_FLUJO" ? "CNAF" : eq.tipo === "VENTILADOR" ? "VM" : "APOYO", ubicacion: "CAMA", cama: null, enUso: false, estado: "" };
    const nuevaDestino = dejarEnSala(enDestino, comoRce, destino.ep.viaAereaActual, conectado(destino.ep.viaAereaActual, u));
    const sinEl = sala.filter((x) => x !== eq);
    if (problemaEquipos(sinEl, ep.viaAereaActual, conectado(ep.viaAereaActual, ultimo))) { setError(`Si sale ${nombreRce(eq)}, ${nombreCama(ep.cama)} queda sin soporte: pon otro en uso primero.`); return false; }
    // Primero sale de esta cama y después entra a la otra (28-nov-2026): al revés, el celular lo dejaba anotado
    // «en el pasillo» en vez de en la cama nueva (el RCE quedaba bien; la lista del celular, no).
    if (!(await aqui(sinEl, `${nombreRce(eq)} pasa a ${nombreCama(destino.ep.cama)}.`))) return false;
    return guardarSala(destino, nuevaDestino, enDestino);
  });
  const confirmar = (): Promise<void> => hacer(async () => {
    // Si la sala venía del RCE (el celular no la había anotado), se anota primero.
    if (!ep.equipos.length && sala.length && !(await guardarSala(r, sala, []))) return false;
    const nHall = await confirmarCama({ ...r, ep: { ...ep, equipos: ep.equipos.length ? ep.equipos : sala } }, inv, repo, rutAutor, ahora);
    avisar(`${nombreCama(ep.cama)}: confirmado, sigue igual${nHall ? ` · ${nHall} filtro(s) por cambiar` : ""}.`);
    onCerrar();
    return true;
  });

  const nombres = new Set(sala.map((x) => nombreRce(x).toLowerCase()));
  const disponibles = inv.filter((e) => !nombres.has(e.nombre.toLowerCase()) && e.categoria.toUpperCase() === cat);
  const otras = resumen.filter((x) => x.ep.id !== ep.id).sort((a, b) => a.ep.cama.localeCompare(b.ep.cama, "es", { numeric: true }));

  return createPortal(
    <div className="ev-capa">
      <div className="ev-pantalla" role="dialog" aria-modal="true" aria-label={`Equipo · ${nombreCama(ep.cama)}`}>
        <header className="ev-cabeza">
          <button type="button" className="ev-volver" aria-label="Volver a la sala" onClick={onCerrar}><ChevronLeft size={22} aria-hidden />Sala</button>
          <b>{nombreCama(ep.cama)}</b>
        </header>
        <div className="pf-cuerpo">
          <section className="ronda-sec">
            <h3>En la sala {ronda ? <span className="small muted">· confirmada este turno</span> : null}</h3>
            {!ep.equipos.length && sala.length > 0 && <p className="small muted" style={{ margin: 0 }}>Según el RCE. Si sigue igual, confírmalo abajo.</p>}
            {sala.length === 0 && <p className="small muted" style={{ margin: 0 }}>Nada anotado. Toca un equipo de abajo para dejarlo en la sala.</p>}
            <div className="sala8-tipos">
              {sala.map((eq) => {
                const nom = nombreRce(eq), abierto = sel === nom;
                return (
                  <button key={nom} type="button" className={`sala8-tipo${abierto ? " sel" : ""}${eq.enUso && esSoporteRespiratorio(eq.tipo) ? " uso" : ""}`} aria-label={`En la sala · ${nom}`} onClick={() => { setSel(abierto ? null : nom); setMoviendo(false); }}>
                    <Sprite8 modelo={eq.modelo} px={48} />
                    <span>{nom}</span>
                    {esSoporteRespiratorio(eq.tipo) && <span className={`sala8-uso ${eq.enUso ? "si" : "no"}`}>{eq.enUso ? "en uso" : "sin uso"}</span>}
                  </button>
                );
              })}
            </div>
            {sel && (() => {
              const eq = sala.find((x) => nombreRce(x) === sel); if (!eq) return null;
              return (
                <div className="sala8-acciones" role="group" aria-label={`Qué hacer con ${sel}`}>
                  {esSoporteRespiratorio(eq.tipo) && !eq.enUso && <button type="button" className="btn primary" disabled={ocupado} onClick={() => void usar(eq)}>Poner en uso</button>}
                  {esSoporteRespiratorio(eq.tipo) && eq.enUso && <button type="button" className="btn" disabled={ocupado} onClick={() => void sinUso(eq)}>Dejar sin uso</button>}
                  <button type="button" className="btn" disabled={ocupado} onClick={() => setMoviendo((m) => !m)}>Mover a otra cama</button>
                  {DEPOSITOS.map((d) => <button key={d.tipo} type="button" className="btn" disabled={ocupado} onClick={() => void aDeposito(eq, d.tipo, d.nombre)}>A {d.nombre.toLowerCase()}</button>)}
                  {moviendo && (
                    <div className="sala8-destinos">
                      {otras.map((x) => <button key={x.ep.id} type="button" className="ch-cama" disabled={ocupado} onClick={() => void mover(eq, x)}>{nombreCama(x.ep.cama)}</button>)}
                    </div>
                  )}
                </div>
              );
            })()}
            {error && <p className="aviso-etiqueta" role="alert">{error}</p>}
          </section>
          <section className="ronda-sec">
            <h3>Agregar a la sala <span className="small muted">· {sala.length} de {MAX_EQUIPOS_SALA}</span></h3>
            {porMover && (
              <div className="notice warn mover-aviso" role="alertdialog" aria-label={`Mover ${porMover.nombre}`}>
                <b>{porMover.nombre} está en {dondeEsta(porMover)}.</b> ¿Moverlo a {nombreCama(ep.cama)}? {porMover.cama !== null ? `${nombreCama(`UCI-${String(porMover.cama).padStart(2, "0")}`)} queda sin ese equipo.` : ""}
                <span className="row" style={{ gap: 6, marginTop: 6 }}>
                  <button type="button" className="btn primary sm" disabled={ocupado} onClick={() => void agregar(porMover)}>Mover a {nombreCama(ep.cama)}</button>
                  <button type="button" className="btn sm" onClick={() => setPorMover(null)}>Cancelar</button>
                </span>
              </div>
            )}
            <div className="sala8-secs" role="tablist" aria-label="Tipo de equipo">
              {CATS.map((c) => <button key={c.id} type="button" role="tab" aria-selected={cat === c.id} onClick={() => setCat(c.id)}>{c.t}</button>)}
            </div>
            <div className="sala8-tipos">
              {disponibles.map((e) => (
                <button key={e.nombre} type="button" className="sala8-tipo" disabled={ocupado} aria-label={`Agregar · ${e.nombre}`} onClick={() => void agregar(e)}>
                  <Sprite8 modelo={e.nombre} px={44} />
                  <span>{e.nombre}</span>
                  <small className="muted">{dondeEsta(e)}</small>
                </button>
              ))}
              {disponibles.length === 0 && <p className="small muted" style={{ margin: 0 }}>No hay más equipos de este tipo en el inventario.</p>}
            </div>
          </section>
        </div>
        <div className="pie-inf" style={{ flexDirection: "column" }}>
          <button type="button" className="btn primary" disabled={ocupado} onClick={() => void confirmar()}>✓ Sigue igual · confirmar {nombreCama(ep.cama)}</button>
          <button type="button" className="btn" onClick={onRevisar}>Filtros y hallazgos ›</button>
        </div>
      </div>
    </div>,
    document.querySelector(".app-cel") ?? document.body
  );
}

/**
 * Mover equipos SIN paciente de por medio (25-nov-2026): los de una cama libre o los de un depósito.
 * Se le pide al RCE directo (necesita señal). Si el destino es una cama con paciente, se anota como
 * cambio de equipos de ese paciente (queda en la cola).
 */
function UbicarSheet({ cama, unidad, resumen, inv, rutAutor, onCerrar }: {
  cama: string | null; unidad: EquipoRce | null; resumen: readonly ResumenCama[]; inv: readonly EquipoRce[]; rutAutor: string; onCerrar: () => void;
}) {
  const { api, repo } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const ubicarEn = useInventarioRce((x) => x.ubicarEn);
  const [sel, setSel] = useState<EquipoRce | null>(unidad);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useAtras(true, onCerrar);
  const n = cama ? camaRce(cama) : null;
  const enCama = n !== null ? inv.filter((e) => e.cama === n) : [];
  const disponibles = inv.filter((e) => e.cama === null);
  const ocupadas = new Map(resumen.map((r) => [camaRce(r.ep.cama), r] as const));
  const todasCamas = SECCIONES_SALA.flatMap((s) => s.camas);

  const remoto = async (e: EquipoRce, tipo: string, detalle?: number): Promise<boolean> => {
    const r = await api.ubicarEquipos(rutAutor, [{ equipo: e.nombre, tipo, ...(detalle !== undefined ? { detalle } : {}) }]).catch(() => null);
    if (!r || !r.ok) { setError(r && !r.ok ? `El RCE no lo aceptó (${r.error}).` : "Sin señal: mover equipos sin paciente necesita conexión."); return false; }
    if (r.avisos.length) { setError(r.avisos.join(" · ")); return false; }
    ubicarEn(e.nombre, tipo, detalle ?? null);
    return true;
  };
  const aCama = async (e: EquipoRce, destino: string): Promise<void> => {
    if (ocupado) return;
    setOcupado(true); setError(null);
    try {
      const c = camaRce(destino)!;
      const pac = ocupadas.get(c);
      if (pac) {
        const lista = dejarEnSala(pac.ep.equipos, e, pac.ep.viaAereaActual, false);
        if (lista === pac.ep.equipos) { setError(`${nombreCama(destino)} ya tiene ${MAX_EQUIPOS_SALA} equipos o ya tiene este.`); return; }
        await repo.registrarEvento({ ...baseEvento(pac.ep, rutAutor, new Date()), tipo: "CAMBIO_EQUIPOS", equipos: lista });
        ubicarEn(e.nombre, "CAMA", c);
      } else if (!(await remoto(e, "CAMA", c))) return;
      avisar(`${e.nombre} queda en ${nombreCama(destino)}.`);
      onCerrar();
    } finally { setOcupado(false); }
  };
  const aDeposito = useADeposito(resumen, rutAutor);
  const [unidadPrestamo, setUnidadPrestamo] = useState(unidad?.ubicacion === "PRESTAMO" ? unidad.detalle ?? "" : "");
  const aDep = async (e: EquipoRce, tipo: string, nombre: string): Promise<void> => {
    if (ocupado) return;
    setOcupado(true); setError(null);
    try {
      const err = await aDeposito(e, tipo, tipo === "PRESTAMO" ? unidadPrestamo : undefined);
      if (err) return setError(err);
      avisar(`${e.nombre} a ${nombre.toLowerCase()}${tipo === "PRESTAMO" ? ` · ${unidadPrestamo.trim()}` : ""}.`);
      onCerrar();
    } finally { setOcupado(false); }
  };
  // Ficha del equipo (28-nov-2026, Diego: «un detalle de cada ventilador con número de serie para agregarlo manual»).
  const ponerSerie = useInventarioRce((x) => x.ponerSerie);
  const [serie, setSerie] = useState(unidad?.serie ?? "");
  const guardarFicha = async (cambios: { serie?: string; confirmar?: boolean }): Promise<void> => {
    if (!unidad || ocupado) return;
    setOcupado(true); setError(null);
    try {
      const r = await api.fichaEquipo(rutAutor, unidad.nombre, cambios).catch(() => null);
      if (!r || !r.ok) return setError(r && !r.ok ? `El RCE no lo aceptó (${r.error}).` : "Sin señal: la ficha necesita conexión.");
      if (cambios.serie !== undefined) { ponerSerie(unidad.nombre, r.serie); avisar(`${unidad.nombre}: n.º de serie guardado.`); }
      if (cambios.confirmar) { avisar(`${unidad.nombre}: confirmado en ${dondeEsta(unidad).toLowerCase()}.`); onCerrar(); }
    } finally { setOcupado(false); }
  };

  return createPortal(
    <div className="ev-capa">
      <div className="ev-pantalla" role="dialog" aria-modal="true" aria-label={cama ? `Equipo · ${nombreCama(cama)} libre` : `Equipo · ${unidad?.nombre ?? ""}`}>
        <header className="ev-cabeza">
          <button type="button" className="ev-volver" aria-label="Volver a la sala" onClick={onCerrar}><ChevronLeft size={22} aria-hidden />Sala</button>
          <b>{cama ? `${nombreCama(cama)} · libre` : unidad?.nombre}</b>
        </header>
        <div className="pf-cuerpo">
          {cama && (
            <section className="ronda-sec">
              <h3>En la cama <span className="small muted">· sin paciente, los equipos quedan sin uso</span></h3>
              <div className="sala8-tipos">
                {enCama.map((e) => (
                  <button key={e.nombre} type="button" className={`sala8-tipo${sel?.nombre === e.nombre ? " sel" : ""}`} aria-label={`En la cama · ${e.nombre}`} onClick={() => setSel(sel?.nombre === e.nombre ? null : e)}>
                    <Sprite8 modelo={e.nombre} px={44} /><span>{e.nombre}</span>
                  </button>
                ))}
                {!enCama.length && <p className="small muted" style={{ margin: 0 }}>Nada en esta cama.</p>}
              </div>
            </section>
          )}
          {unidad && (
            <section className="ronda-sec ficha-equipo" aria-label={`Ficha · ${unidad.nombre}`}>
              <div className="ficha-equipo-cab">
                <Sprite8 modelo={unidad.nombre} px={56} />
                <div>
                  <b>{unidad.nombre}</b>
                  <div className="small muted">{[unidad.categoria, unidad.marca, unidad.modelo, unidad.estado].filter(Boolean).join(" · ")}</div>
                  <div className="small">Está en: <b>{dondeEsta(unidad)}</b></div>
                </div>
              </div>
              <label className="f">
                <span>N.º de serie</span>
                <input type="text" value={serie} maxLength={40} autoCapitalize="characters" spellCheck={false} placeholder="Como sale en la placa del equipo" onChange={(e) => setSerie(e.target.value)} />
              </label>
              <div className="sala8-acciones">
                <button type="button" className="btn" disabled={ocupado || serie.trim() === (unidad.serie ?? "")} onClick={() => void guardarFicha({ serie: serie.trim() })}>Guardar n.º de serie</button>
                <button type="button" className="btn primary" disabled={ocupado} onClick={() => void guardarFicha({ confirmar: true })}>✓ Está aquí · confirmar</button>
              </div>
            </section>
          )}
          {sel && (
            <section className="ronda-sec">
              <h3>¿Dónde va {sel.nombre}?</h3>
              {sel.ubicacion !== "PRESTAMO" || sel.detalle !== unidadPrestamo ? (
                <label className="f">
                  <span>Si se presta: ¿a qué unidad?</span>
                  <input type="text" value={unidadPrestamo} maxLength={40} placeholder="Ej.: Intermedio, Urgencia" onChange={(e) => setUnidadPrestamo(e.target.value)} />
                </label>
              ) : null}
              <div className="sala8-acciones">
                {DEPOSITOS.filter((d) => d.tipo !== sel.ubicacion || (d.tipo === "PRESTAMO" && unidadPrestamo.trim() !== (sel.detalle ?? ""))).map((d) => <button key={d.tipo} type="button" className="btn" disabled={ocupado || (d.tipo === "PRESTAMO" && !unidadPrestamo.trim())} onClick={() => void aDep(sel, d.tipo, d.nombre)}>A {d.nombre.toLowerCase()}</button>)}
              </div>
              <div className="sala8-destinos">
                {todasCamas.filter((c) => camaRce(c) !== sel.cama).map((c) => <button key={c} type="button" className="ch-cama" disabled={ocupado} onClick={() => void aCama(sel, c)}>{nombreCama(c)}{ocupadas.has(camaRce(c)) ? "" : " · libre"}</button>)}
              </div>
            </section>
          )}
          {cama && !sel && (
            <section className="ronda-sec">
              <h3>Agregar a la cama <span className="small muted">· {enCama.length} de {MAX_EQUIPOS_SALA}</span></h3>
              <div className="sala8-tipos">
                {disponibles.map((e) => (
                  <button key={e.nombre} type="button" className="sala8-tipo" disabled={ocupado || enCama.length >= MAX_EQUIPOS_SALA} aria-label={`Agregar · ${e.nombre}`} onClick={() => void aCama(e, cama)}>
                    <Sprite8 modelo={e.nombre} px={40} /><span>{e.nombre}</span><small className="muted">{dondeEsta(e)}</small>
                  </button>
                ))}
              </div>
            </section>
          )}
          {error && <p className="aviso-etiqueta" role="alert">{error}</p>}
        </div>
      </div>
    </div>,
    document.querySelector(".app-cel") ?? document.body
  );
}

/**
 * El ventilador de la cama desde la monitorización (29-nov-2026, Diego: «otra vía para anotar», que se refleje en
 * la ronda y no en la sábana). Es el mismo CAMBIO_EQUIPOS de la ronda: el elegido entra a la sala en uso (si la cama
 * está conectada) y el anterior queda en la sala sin uso. Si estaba en otra cama, se pregunta antes de traerlo.
 */
export function VentiladorMonitorizacion({ ep, ultimo }: { ep: ResumenCama["ep"]; ultimo: ResumenCama["controles"][number] | null }) {
  useCargarInventarioRce();
  const inv = useInventarioRce((x) => x.equipos);
  const ubicar = useInventarioRce((x) => x.ubicar);
  const { repo } = useServicios();
  const avisar = useApp((x) => x.avisar);
  const rutAutor = useApp((x) => x.sesion?.rut ?? "");
  const [pendiente, setPendiente] = useState<EquipoRce | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const n = camaRce(ep.cama);
  const vms = inv.filter((e) => e.categoria.toUpperCase() === "VM").sort((a, b) => a.nombre.localeCompare(b.nombre, "es", { numeric: true }));
  const sala = ep.equipos.length ? salaConVmDelRce(ep.equipos, inv, n, ep.viaAereaActual, ultimo?.ventilacion.modalidad ?? null) : usoPorModo(inv.filter((e) => e.cama === n).map((e) => equipoDeInventario(e, e.enUso)), ep.viaAereaActual, ultimo?.ventilacion.modalidad ?? null);
  const actual = sala.find((e) => e.tipo === "VENTILADOR" && e.enUso) ?? sala.find((e) => e.tipo === "VENTILADOR") ?? null;
  const conectado = ep.viaAereaActual !== "NATURAL" && (ultimo ? conSoporte(ultimo.ventilacion.modalidad) : ep.viaAereaActual === "TET");
  const dondeEsta = (e: EquipoRce): string => (e.cama !== null ? `Cama ${e.cama}` : DEPOSITOS.find((d) => d.tipo === e.ubicacion)?.nombre ?? "Pasillo");

  const traer = async (e: EquipoRce): Promise<void> => {
    if (ocupado) return;
    setOcupado(true); setError(null); setPendiente(null);
    try {
      // Si está en la sala de otro paciente, sale de ahí (salvo que le esté dando soporte).
      for (const otro of await repo.episodiosActivos()) {
        if (otro.id === ep.id) continue;
        const suyo = otro.equipos.find((x) => nombreRce(x).toLowerCase() === e.nombre.toLowerCase());
        if (!suyo) continue;
        if (suyo.enUso && esSoporteRespiratorio(suyo.tipo)) { setError(`${e.nombre} está en uso en ${nombreCama(otro.cama)}: cámbialo allá primero.`); return; }
        const resto = otro.equipos.filter((x) => x !== suyo);
        await repo.registrarEvento({ ...baseEvento(otro, rutAutor, new Date()), tipo: "CAMBIO_EQUIPOS", equipos: resto });
      }
      let lista = dejarEnSala(sala, e, ep.viaAereaActual, conectado);
      if (lista === sala) { setError(`Caben hasta ${MAX_EQUIPOS_SALA} equipos por cama: saca uno en la ronda primero.`); return; }
      const nuevo = lista.find((x) => nombreRce(x).toLowerCase() === e.nombre.toLowerCase());
      if (nuevo && conectado) lista = usarEnSala(lista, nuevo);
      const p = problemaEquipos(lista, ep.viaAereaActual, conectado);
      if (p) { setError(p); return; }
      await repo.registrarEvento({ ...baseEvento(ep, rutAutor, new Date()), tipo: "CAMBIO_EQUIPOS", equipos: lista });
      lista.forEach((x) => ubicar(nombreRce(x), n, x.enUso));
      avisar(`${e.nombre} queda en ${nombreCama(ep.cama)}${conectado ? " en uso" : ""}. Se ve en la ronda.`);
    } finally { setOcupado(false); }
  };
  const elegir = (nombre: string): void => {
    const e = vms.find((x) => x.nombre === nombre);
    if (!e) return;
    if ((e.cama !== null && e.cama !== n) || e.ubicacion === "PRESTAMO") { setPendiente(e); setError(null); return; }
    void traer(e);
  };

  return (
    <section aria-label="Ventilador de la cama">
      <h2>Ventilador de la cama</h2>
      <p className="small muted" style={{ margin: "0 0 6px" }}>Elige el equipo de la cama: queda en uso según el modo ventilatorio (VM, VNI o CNAF). Se ve en la ronda, no en la sábana.</p>
      <select id="in-ventilador" aria-label="Ventilador de la cama" value={actual ? nombreRce(actual) : ""} disabled={ocupado || !vms.length} onChange={(ev) => elegir(ev.target.value)}>
        <option value="">{vms.length ? "— sin ventilador —" : "Cargando ventiladores…"}</option>
        {actual && !vms.some((v) => v.nombre.toLowerCase() === nombreRce(actual).toLowerCase()) && <option value={nombreRce(actual)}>{nombreRce(actual)}</option>}
        {vms.map((v) => <option key={v.nombre} value={v.nombre}>{v.nombre}{v.cama === n ? "" : ` · ${dondeEsta(v)}`}</option>)}
      </select>
      {actual && <p className="small muted" style={{ margin: "6px 0 0" }}>{actual.enUso ? "En uso" : "En la sala, sin uso (el modo actual no lo usa)"}</p>}
      {pendiente && (
        <div className="mover-aviso" role="alertdialog" aria-label={`Mover ${pendiente.nombre}`}>
          <p style={{ margin: "0 0 8px" }}><b>{pendiente.nombre}</b> está en {dondeEsta(pendiente)}. ¿Moverlo a {nombreCama(ep.cama)}?</p>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn primary" onClick={() => void traer(pendiente)}>Mover</button>
            <button type="button" className="btn" onClick={() => setPendiente(null)}>Cancelar</button>
          </div>
        </div>
      )}
      {error && <p className="small" role="alert" style={{ color: "var(--rojo, #b42318)", margin: "6px 0 0" }}>{error}</p>}
    </section>
  );
}
