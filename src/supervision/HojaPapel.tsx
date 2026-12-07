/**
 * Hoja impresa COPIA FIEL (PCIAAS v0.6): de fondo, la página ORIGINAL del documento (logos, colores, tipografía y
 * líneas tal cual, sacada del PDF por scripts/pautas/catalogo.py); encima, lo registrado en cada casilla, en las
 * coordenadas exactas del papel (puntos PDF sobre carta 612×792). Así no se «redibuja» la pauta: se rellena.
 */
import { CATALOGO, fechaHoja, resumen } from "./catalogo";
import type { HojaImpresa } from "./catalogo";
import { nombreCama } from "@core/index";
import { SITIO_PWA } from "../estacion/PanelLlave";

/**
 * Las páginas del PCIAAS viajan como imágenes en public/pautas/. La copia que sirve
 * Apps Script (un solo HTML) no las trae: ahí se piden al sitio de la app.
 */
export function baseFondos(host = typeof location === "undefined" ? "" : location.hostname, base = import.meta.env.BASE_URL): string {
  return /googleusercontent\.com$|script\.google\.com$/.test(host) ? `${SITIO_PWA}pautas/` : `${base}pautas/`;
}

const W = CATALOGO.ancho;
const H = CATALOGO.alto;
const pct = (v: number, total: number): string => `${(v / total) * 100}%`;

function Celda({ x0, x1, y0, y1, children, cls }: { x0: number; x1: number; y0: number; y1: number; children: React.ReactNode; cls?: string }) {
  return (
    <span className={`hp-celda ${cls ?? ""}`} style={{ left: pct(x0, W), width: pct(x1 - x0, W), top: pct(y0, H), height: pct(y1 - y0, H) }}>
      {children}
    </span>
  );
}

export function HojaPapel({ hoja }: { hoja: HojaImpresa }) {
  const p = hoja.pauta;
  const r = resumen(hoja.obs);
  const fondo = `${baseFondos()}p${String(p.pagina).padStart(2, "0")}.png`;
  const valor = (id: string, o: HojaImpresa["obs"][number]): string =>
    id === "supervisado" ? o.supervisado
    : id === "estamento" ? o.estamento
    : id === "fecha" ? fechaHoja(o.fecha)
    : id === "producto" ? o.producto
    : id === "paciente" ? (o.paciente || (o.cama ? nombreCama(o.cama) : ""))
    : "";
  return (
    <article className="hoja-papel" aria-label={`Hoja pág. ${p.pagina}`} data-pagina={p.pagina}>
      <img src={fondo} alt="" className="hp-fondo" />
      {p.servicio && <span className="hp-linea" style={{ left: pct(p.servicio.x + 2, W), top: pct(p.servicio.y - 13, H) }}>UCI Adulto</span>}
      {p.supervisor && <span className="hp-linea" style={{ left: pct(p.supervisor.x + 2, W), top: pct(p.supervisor.y - 13, H) }}>{hoja.supervisor}</span>}
      {hoja.obs.map((o, k) => {
        const [ox0, ox1] = p.obsX[k]!;
        const cols = p.columnas.filter((c) => c.obs === k);
        const colDe = (op: string) => cols.find((c) => c.op === op);
        return (
          <div key={o.id} className="hp-obs">
            {p.campos.map((c) => <Celda key={c.id} x0={ox0} x1={ox1} y0={c.y0} y1={c.y1}>{valor(c.id, o)}</Celda>)}
            {p.requisitos.map((rq, i) => {
              const c = colDe(o.respuestas[i] ?? "");
              return c ? <Celda key={i} x0={c.x0} x1={c.x1} y0={rq.y0} y1={rq.y1} cls="marca">X</Celda> : null;
            })}
            {(o.cumple === "SI" || o.cumple === "NO") && (() => {
              const c = colDe(o.cumple === "SI" ? "S" : "N");
              return c ? <Celda x0={c.x0} x1={c.x1} y0={p.cumple.y0} y1={p.cumple.y1} cls="marca">X</Celda> : null;
            })()}
          </div>
        );
      })}
      {[r.a, r.b, r.c, r.pct === null ? "" : `${r.pct} %`].map((v, i) => {
        const f = p.resumen.filas[i];
        return f ? <Celda key={`r${i}`} x0={p.resumen.x0} x1={p.resumen.x1} y0={f[0]} y1={f[1]}>{String(v)}</Celda> : null;
      })}
    </article>
  );
}
