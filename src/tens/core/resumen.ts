/**
 * Resumen para pasar a ALMA (R9), en el orden de ALMA: temperatura, diuresis, otras perdidas y
 * pertenencias, del turno en curso y del anterior.
 *
 * - Cuenta lo mismo que `totales()` de sumas.ts: vigentes, sin `revisar`, del paciente pedido, desde
 *   su ingreso y en [inicio, fin) del turno. resumen.test.ts comprueba que cuadran.
 * - Lo «sin medir» va aparte, nunca en el total.
 * - Lo que no cuenta por `revisar` o por el ingreso no se calla: cada turno dice cuántos controles son.
 * - Es texto para copiar fuera de la app: lo que parezca un RUT en un texto libre se omite.
 */

import { estadoPertenencias, itemsDeTexto, pareceRut } from "./pertenencias";
import type { PertenenciaTens } from "./pertenencias";
import { NOMBRE_CLASE, dos, hhmm, ml, temp } from "./texto";
import { turnoTens } from "./tiempo";
import { CLASES_PERDIDA } from "./tipos";
import type { ConfigTens, PacienteTens, RegistroTens } from "./tipos";
import { vigentes } from "./vigentes";

export interface PerdidaAlma {
  /** Suma de `mediciones`. En 0 si solo hay registros sin medir. */
  total: number;
  mediciones: { t: Date; ml: number }[];
  sinMedir: { t: Date; texto: string }[];
}

export interface BloqueAlma {
  inicio: Date;
  /** Excluido. */
  fin: Date;
  temperaturas: { t: Date; tempC: number }[];
  tMax: number | null;
  tMin: number | null;
  diuresis: PerdidaAlma;
  otras: ({ nombre: string } & PerdidaAlma)[];
  pertenencias: {
    /** La lista al terminar el turno (o ahora). Después de la entrega, solo lo que no se entregó. */
    vigente: string[];
    /** Lo agregado, tal como sale en `vigente`, y lo que salió: «… (se quitó)» o «… (entregado)». */
    cambiaronEnTurno: string[];
    entregadas: boolean;
  };
  /** Controles vigentes de este turno que no están arriba: el servidor no confirmó que sean de este paciente. */
  porRevisar: number;
  /** Controles vigentes de este turno que no están arriba: su hora es anterior al ingreso registrado. */
  anterioresAlIngreso: number;
}

export interface ResumenAlma { actual: BloqueAlma; anterior: BloqueAlma }

const OMITIDO = "(texto omitido: parece un RUT)";
const enUnaLinea = (s: string): string => s.trim().replace(/\s+/g, " ");
const limpio = (s: string): string => (pareceRut(s) ? OMITIDO : enUnaLinea(s));

/** Para comparar nombres: sin mayusculas, tildes ni espacios repetidos. La ñ se conserva. */
function claveNombre(s: string): string {
  return enUnaLinea(s).toLowerCase().normalize("NFD").replace(/[\u0300\u0301\u0308]/g, "").normalize("NFC");
}

function nombrePerdida(r: RegistroTens): string {
  const detalle = r.clase === "OTRA" ? enUnaLinea(r.detalle ?? "") : "";
  if (detalle !== "" && !pareceRut(detalle)) return detalle;
  return NOMBRE_CLASE[r.clase ?? "OTRA"];
}

const perdidaVacia = (): PerdidaAlma => ({ total: 0, mediciones: [], sinMedir: [] });

/** Agrega el registro si esta medido o descrito; con las mismas reglas que `acumular` de sumas.ts. */
function agregar(p: PerdidaAlma, r: RegistroTens): void {
  const t = new Date(r.horaControl);
  const sinMedir = (r.noMedida ?? "").trim();
  if (sinMedir !== "") p.sinMedir.push({ t, texto: limpio(sinMedir) });
  else if (typeof r.ml === "number" && Number.isInteger(r.ml) && r.ml > 0) {
    p.total += r.ml;
    p.mediciones.push({ t, ml: r.ml });
  }
}

const conDatos = (p: PerdidaAlma): boolean => p.mediciones.length > 0 || p.sinMedir.length > 0;

/** La lista como estaba justo antes de `hasta`, segun la hora en que se escribio cada fila. */
function listaAntesDe(filas: readonly PertenenciaTens[], hasta: Date): { items: string[]; entregados: string[]; entregadas: boolean } {
  const e = estadoPertenencias(filas.filter((x) => Date.parse(x.escritoEn) < hasta.getTime()));
  const items = e.vigente ? itemsDeTexto(e.vigente.texto) : [];
  if (e.entrega === null) return { items, entregados: [], entregadas: e.cerrada };
  return {
    items: e.entrega.entrega.filter((x) => !x.entregado).map((x) => x.item),
    entregados: e.entrega.entrega.filter((x) => x.entregado).map((x) => x.item),
    entregadas: true
  };
}

/** Los de `a` que no estan en `b`; un repetido cuenta tantas veces como aparece. */
export function sinLosDe(a: readonly string[], b: readonly string[]): string[] {
  const quedan = b.map(claveNombre);
  return a.filter((x) => {
    const i = quedan.indexOf(claveNombre(x));
    if (i >= 0) quedan.splice(i, 1);
    return i < 0;
  });
}

function pertenenciasDelTurno(filas: readonly PertenenciaTens[], inicio: Date, fin: Date): BloqueAlma["pertenencias"] {
  const antes = listaAntesDe(filas, inicio);
  const despues = listaAntesDe(filas, fin);
  const entregados = antes.entregadas ? [] : despues.entregados;
  return {
    vigente: despues.items.map(limpio),
    cambiaronEnTurno: [
      ...sinLosDe(despues.items, antes.items).map(limpio),
      ...sinLosDe(antes.items, [...despues.items, ...entregados]).map((x) => `${limpio(x)} (se quitó)`),
      ...entregados.map((x) => `${limpio(x)} (entregado)`)
    ],
    entregadas: despues.entregadas
  };
}

/** Lo del paciente en [inicio, fin): un turno, o toda la estadía para la hoja de registro. */
export function bloqueAlma(
  regs: readonly RegistroTens[],
  pert: readonly PertenenciaTens[],
  p: PacienteTens,
  { inicio, fin }: { inicio: Date; fin: Date }
): BloqueAlma {
  const desdeIngreso = Date.parse(p.ingreso);
  const delPaciente = vigentes(regs)
    .filter((r) => r.pid === p.pid)
    .sort((a, b) => Date.parse(a.horaControl) - Date.parse(b.horaControl));
  const filas = pert.filter((x) => x.pid === p.pid);
  const temperaturas: BloqueAlma["temperaturas"] = [];
  const diuresis = perdidaVacia();
  const otras = new Map<string, { nombre: string } & PerdidaAlma>();
  let porRevisar = 0;
  let anterioresAlIngreso = 0;
  for (const r of delPaciente) {
    const h = Date.parse(r.horaControl);
    if (!(h >= inicio.getTime() && h < fin.getTime())) continue;
    if (r.revisar === true) porRevisar += 1;
    else if (!(h >= desdeIngreso)) anterioresAlIngreso += 1;
    else if (r.tipo === "TEMPERATURA") {
      if (typeof r.tempC === "number" && Number.isFinite(r.tempC)) temperaturas.push({ t: new Date(h), tempC: r.tempC });
    } else if (r.clase === "DIURESIS") {
      agregar(diuresis, r);
    } else if (r.clase !== null && CLASES_PERDIDA.includes(r.clase)) {
      const nombre = nombrePerdida(r);
      const clave = claveNombre(nombre);
      const grupo = otras.get(clave) ?? { nombre, ...perdidaVacia() };
      agregar(grupo, r);
      if (conDatos(grupo)) otras.set(clave, grupo);
    }
  }
  const valores = temperaturas.map((x) => x.tempC);
  return {
    inicio,
    fin,
    temperaturas,
    tMax: valores.length ? Math.max(...valores) : null,
    tMin: valores.length ? Math.min(...valores) : null,
    diuresis,
    otras: [...otras.values()],
    pertenencias: pertenenciasDelTurno(filas, inicio, fin),
    porRevisar,
    anterioresAlIngreso
  };
}

export function resumenAlma(
  regs: readonly RegistroTens[],
  pert: readonly PertenenciaTens[],
  p: PacienteTens,
  ahora: Date,
  c: ConfigTens
): ResumenAlma {
  const actual = turnoTens(ahora, c);
  return {
    actual: bloqueAlma(regs, pert, p, actual),
    anterior: bloqueAlma(regs, pert, p, turnoTens(new Date(actual.inicio.getTime() - 1), c))
  };
}

/** «Turno día 08-12» (con la fecha en que empezo) y su rango. El turno noche es el que cruza la medianoche. */
export function tituloBloque(b: Pick<BloqueAlma, "inicio" | "fin">): { titulo: string; rango: string } {
  const tipo = b.inicio.getDate() === b.fin.getDate() ? "día" : "noche";
  return {
    titulo: `Turno ${tipo} ${dos(b.inicio.getDate())}-${dos(b.inicio.getMonth() + 1)}`,
    rango: `${hhmm(b.inicio)} a ${hhmm(b.fin)}`
  };
}

/** Las lineas de una perdida. Sin mediciones no se escribe «total 0», que pareceria medido. */
function lineasPerdida(p: PerdidaAlma, titulo: { conTotal: string; sinTotal: string | null }): string[] {
  const lineas: string[] = [];
  if (p.mediciones.length > 0) {
    lineas.push(`${titulo.conTotal} ${ml(p.total)} mL`, ...p.mediciones.map((m) => `${hhmm(m.t)} ${ml(m.ml)} mL`));
  } else if (titulo.sinTotal !== null) lineas.push(titulo.sinTotal);
  if (p.sinMedir.length > 0) {
    lineas.push(`Sin medir (no está en el total): ${p.sinMedir.map((m) => `${hhmm(m.t)} ${m.texto}`).join("; ")}`);
  }
  return lineas;
}

/** Los controles del turno que quedaron fuera, sin sus valores. Vacío si no quedó ninguno. */
export function noIncluidos(b: Pick<BloqueAlma, "porRevisar" | "anterioresAlIngreso">): string[] {
  const frase = (n: number, uno: string, varios: string): string[] =>
    n === 0 ? [] : [n === 1 ? `1 control ${uno}, no incluido` : `${n} controles ${varios}, no incluidos`];
  return [
    ...frase(b.porRevisar, "por revisar", "por revisar"),
    ...frase(b.anterioresAlIngreso, "anterior al ingreso", "anteriores al ingreso")
  ];
}

/** Lo que dice una sección vacía. Si al teléfono le pueden faltar datos, no se afirma que no hubo. */
export function textoVacio(que: "controles" | "registro", incompleto: boolean): string {
  return incompleto ? "En este teléfono no hay datos: puede faltar información" : `Sin ${que}`;
}

/** El texto para copiar. `incompleto`: al teléfono le pueden faltar registros. */
export function textoAlma(b: BloqueAlma, incompleto = false): string {
  const { titulo, rango } = tituloBloque(b);
  const temperatura =
    b.tMax === null || b.tMin === null
      ? [textoVacio("controles", incompleto)]
      : [...b.temperaturas.map((x) => `${hhmm(x.t)} ${temp(x.tempC)} °C`), `Máxima ${temp(b.tMax)} °C · mínima ${temp(b.tMin)} °C`];
  const diuresis = lineasPerdida(b.diuresis, { conTotal: "Total", sinTotal: null });
  const otras = b.otras.flatMap((g) => lineasPerdida(g, { conTotal: `${g.nombre}: total`, sinTotal: g.nombre }));
  const { vigente, cambiaronEnTurno, entregadas } = b.pertenencias;
  const pertenencias = [
    ...(entregadas ? ["Entregadas al egreso"] : []),
    ...vigente,
    ...(cambiaronEnTurno.length ? [`Cambió en el turno: ${cambiaronEnTurno.join("; ")}`] : [])
  ];
  const oSinRegistro = (l: string[]): string[] => (l.length ? l : [textoVacio("registro", incompleto)]);
  return [
    `${titulo} · ${rango}`,
    ...noIncluidos(b),
    "Temperatura", ...temperatura,
    "Diuresis", ...oSinRegistro(diuresis),
    "Otras pérdidas", ...oSinRegistro(otras),
    "Pertenencias", ...oSinRegistro(pertenencias)
  ].join("\n");
}
