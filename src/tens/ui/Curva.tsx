/**
 * Curva de temperatura (O3, R20): SVG propio, como la cuadrícula de la hoja de papel.
 * Eje vertical 35–41 °C (líneas cada 0,5 y cada grado; marcadas 37 y 38), eje horizontal de
 * 24 horas con marca cada 2 horas y la noche sombreada. Por defecto las últimas 24 horas;
 * se desliza (o se toca «24 h antes») hacia atrás hasta el ingreso.
 */

import { useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { serieTemperatura } from "../core";
import type { ConfigTens, RegistroTens } from "../core";
import { cuando, temp } from "./formato";

const H24 = 24 * 3_600_000;
const T_MIN = 35;
const T_MAX = 41;
const ANCHO = 360;
const ALTO = 230;
const M = { izq: 30, der: 10, arr: 12, aba: 26 };

interface Props {
  regs: readonly RegistroTens[];
  ingreso: string;
  ahora: Date;
  config: ConfigTens;
}

export function Curva({ regs, ingreso, ahora, config }: Props) {
  const [pasos, setPasos] = useState(0);
  const toque = useRef<number | null>(null);

  const fin = new Date(ahora.getTime() - pasos * H24);
  const inicio = new Date(fin.getTime() - H24);
  const ingresoT = Date.parse(ingreso);
  const hayAntes = Number.isFinite(ingresoT) ? inicio.getTime() > ingresoT : false;

  const w = ANCHO - M.izq - M.der;
  const h = ALTO - M.arr - M.aba;
  const x = (t: number): number => M.izq + ((t - inicio.getTime()) / H24) * w;
  const y = (c: number): number => M.arr + ((T_MAX - Math.min(T_MAX, Math.max(T_MIN, c))) / (T_MAX - T_MIN)) * h;

  // Noches (de horaNoche a horaDia del día siguiente) que tocan la ventana.
  const noches: { x1: number; x2: number }[] = [];
  for (let d = -1; d <= 1; d++) {
    const ini = new Date(inicio.getFullYear(), inicio.getMonth(), inicio.getDate() + d, config.horaNoche);
    const fn = new Date(ini.getFullYear(), ini.getMonth(), ini.getDate() + 1, config.horaDia);
    const a = Math.max(ini.getTime(), inicio.getTime());
    const b = Math.min(fn.getTime(), fin.getTime());
    if (b > a) noches.push({ x1: x(a), x2: x(b) });
  }

  // Marcas cada 2 horas en punto.
  const marcas: { t: number; etiqueta: string }[] = [];
  const primera = new Date(inicio);
  primera.setMinutes(0, 0, 0);
  if (primera.getTime() < inicio.getTime()) primera.setHours(primera.getHours() + 1);
  if (primera.getHours() % 2 === 1) primera.setHours(primera.getHours() + 1);
  for (let t = primera.getTime(); t <= fin.getTime(); t += 2 * 3_600_000) {
    marcas.push({ t, etiqueta: String(new Date(t).getHours()).padStart(2, "0") });
  }

  const lineas: number[] = [];
  for (let c = T_MIN; c <= T_MAX + 1e-9; c += 0.5) lineas.push(Math.round(c * 10) / 10);

  const puntos = serieTemperatura(regs, inicio, fin);
  // Rótulos: siempre el último; hacia atrás, solo los que no se enciman con el rótulo siguiente.
  const conRotulo = new Set<number>();
  let xRotulado = Infinity;
  for (let i = puntos.length - 1; i >= 0 && conRotulo.size < 6; i--) {
    const px = x(puntos[i]!.t.getTime());
    if (xRotulado - px >= 36) {
      conRotulo.add(i);
      xRotulado = px;
    }
  }

  return (
    <div
      className="t-curva"
      onTouchStart={(e) => { toque.current = e.touches[0]?.clientX ?? null; }}
      onTouchEnd={(e) => {
        const x0 = toque.current;
        const x1 = e.changedTouches[0]?.clientX;
        toque.current = null;
        if (x0 === null || x1 === undefined) return;
        if (x1 - x0 > 50 && hayAntes) setPasos(pasos + 1);
        if (x0 - x1 > 50 && pasos > 0) setPasos(pasos - 1);
      }}
    >
      <svg viewBox={`0 0 ${ANCHO} ${ALTO}`} role="img"
        aria-label={`Curva de temperatura de ${cuando(inicio.toISOString(), ahora)} a ${cuando(fin.toISOString(), ahora)}: ${puntos.length} controles`}>
        {noches.map((n, i) => (
          <rect key={i} x={n.x1} y={M.arr} width={n.x2 - n.x1} height={h} style={{ fill: "var(--noche)" }} />
        ))}
        {lineas.map((c) => {
          const entero = Number.isInteger(c);
          const marcada = c === 37 || c === 38;
          return (
            <g key={c}>
              <line x1={M.izq} x2={ANCHO - M.der} y1={y(c)} y2={y(c)}
                style={{
                  stroke: c === 38 ? "var(--crit)" : marcada ? "var(--ink-2)" : entero ? "var(--muted)" : "var(--line)",
                  strokeWidth: marcada ? 1.6 : 1,
                  strokeDasharray: c === 38 ? "5 3" : undefined,
                  opacity: entero || marcada ? 0.9 : 1
                }} />
              {entero && (
                <text x={M.izq - 5} y={y(c) + 4} textAnchor="end"
                  style={{ fill: marcada ? "var(--ink)" : "var(--ink-2)", fontSize: 12, fontWeight: marcada ? 800 : 600, fontFamily: "var(--font-data)" }}>
                  {c}
                </text>
              )}
            </g>
          );
        })}
        {marcas.map((m) => (
          <g key={m.t}>
            <line x1={x(m.t)} x2={x(m.t)} y1={M.arr} y2={M.arr + h} style={{ stroke: "var(--line)", strokeWidth: 1 }} />
            <text x={x(m.t)} y={ALTO - 8} textAnchor="middle" style={{ fill: "var(--ink-2)", fontSize: 12, fontWeight: 600, fontFamily: "var(--font-data)" }}>
              {m.etiqueta}
            </text>
          </g>
        ))}
        {puntos.length > 1 && (
          <polyline fill="none" points={puntos.map((p) => `${x(p.t.getTime())},${y(p.tempC)}`).join(" ")}
            style={{ stroke: "var(--accent)", strokeWidth: 2.5, strokeLinejoin: "round" }} />
        )}
        {puntos.map((p, i) => {
          const px = x(p.t.getTime());
          const py = y(p.tempC);
          const fuera = p.tempC < T_MIN || p.tempC > T_MAX;
          const etiqueta = conRotulo.has(i);
          const arriba = py > M.arr + 20;
          return (
            <g key={`${p.t.getTime()}-${i}`}>
              <circle cx={px} cy={py} r={fuera ? 6 : 5}
                style={{ fill: fuera ? "var(--crit)" : "var(--accent)", stroke: "var(--panel)", strokeWidth: 2 }} />
              {etiqueta && (
                <text x={Math.min(Math.max(px, M.izq + 16), ANCHO - M.der - 16)} y={arriba ? py - 10 : py + 20} textAnchor="middle"
                  style={{ fill: "var(--ink)", fontSize: 13, fontWeight: 800, fontFamily: "var(--font-data)", paintOrder: "stroke", stroke: "var(--panel)", strokeWidth: 3 }}>
                  {temp(p.tempC)}
                </text>
              )}
            </g>
          );
        })}
        <rect x={M.izq} y={M.arr} width={w} height={h} fill="none" style={{ stroke: "var(--muted)", strokeWidth: 1 }} />
      </svg>
      <div className="t-curva-nav">
        <button type="button" className="t-btn chico" disabled={!hayAntes} onClick={() => setPasos(pasos + 1)} aria-label="24 horas antes">
          <ChevronLeft size={20} aria-hidden /> 24 h
        </button>
        <span>{puntos.length === 0 ? "Sin temperaturas en estas 24 h" : `${cuando(inicio.toISOString(), ahora)} – ${cuando(fin.toISOString(), ahora)}`}</span>
        <button type="button" className="t-btn chico" disabled={pasos === 0} onClick={() => setPasos(pasos - 1)} aria-label="24 horas después">
          24 h <ChevronRight size={20} aria-hidden />
        </button>
      </div>
    </div>
  );
}
