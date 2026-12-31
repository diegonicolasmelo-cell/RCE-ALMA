/**
 * Cliente HTTP del servicio de TENS (Apps Script). Protocolo: docs/prd/PLAN_KAPTUS_TENS.md,
 * «Contrato compartido».
 *
 * Apps Script no responde al preflight CORS: los POST van con `Content-Type: text/plain`
 * (solicitud simple), igual que src/datos/api.ts. Cada pedido lleva la llave de la unidad.
 *
 * Lo que llega se limpia contra el contrato: un campo que no es de `RegistroTens` o de
 * `PacienteTens` (nombre, RUT, edad exacta…) nunca pasa al telefono (PRD NO4).
 */

import { CLASES_PERDIDA, CONFIG_POR_DEFECTO, pacienteDesdeCenso } from "../core";
import { idEquipo } from "./sesion";
import type { ClasePerdida, ConfigTens, ItemEntrega, PacienteTens, PertenenciaTens, RegistroTens, Totales } from "../core";

/** Errores del servidor (contrato) mas los del propio telefono: `RED` y `RESPUESTA_INVALIDA`. */
export type ErrorTens =
  | "LLAVE"
  | "PIN"
  | "BLOQUEADA"
  | "SIN_ACTIVAR"
  | "CODIGO"
  | "SESION"
  | "SOLO_LECTURA"
  | "OCUPADO_REINTENTAR"
  | "DESACTIVADA"
  | "ACCION"
  | "INTERNO"
  | "FORMATO"
  | "RED"
  | "RESPUESTA_INVALIDA";

/** `error` es un `ErrorTens`, o el texto que mande el servidor si es otro. */
export type ResultadoTens<T> = ({ ok: true } & T) | { ok: false; error: ErrorTens | (string & {}) };

/** Motivos con que el servidor rechaza un registro puntual (no se reintenta). */
export type MotivoRechazoTens = "PACIENTE" | "ANULADO" | "FORMATO" | "CORRIGE";

export interface PersonaTens {
  nombre: string;
  rol: string;
}

export interface RespuestaEntrar {
  sesion: string;
  vence: string;
  persona: PersonaTens;
  config: ConfigTens;
  servidorEn: string;
}

export interface RespuestaSincronizar {
  aceptados: string[];
  rechazados: { id: string; motivo: string }[];
  novedades: RegistroTens[];
  /** Hora de recepcion del servidor del ultimo registro devuelto; el proximo `desde`. */
  hasta: string | null;
  pacientes: PacienteTens[];
  censoEn: string | null;
  totales: Record<string, Totales>;
  config: ConfigTens;
  servidorEn: string;
  /** Solo si se mandaron pertenencias (aunque sea []) y el servidor ya las conoce; null en otro caso. */
  pertenencias: RespuestaPertenencias | null;
}

export interface RespuestaPertenencias {
  aceptados: string[];
  rechazados: { id: string; motivo: string }[];
  /** Todas las filas de los pacientes visibles. */
  filas: PertenenciaTens[];
}

export interface ApiTens {
  entrar(correo: string, pin: string): Promise<ResultadoTens<RespuestaEntrar>>;
  activar(correo: string, codigo: string, pin: string): Promise<ResultadoTens<RespuestaEntrar>>;
  sincronizar(
    sesion: string,
    registros: readonly RegistroTens[],
    desde: string | null,
    pertenencias?: readonly PertenenciaTens[]
  ): Promise<ResultadoTens<RespuestaSincronizar>>;
  salir(sesion: string): Promise<ResultadoTens<object>>;
}

type Obj = Record<string, unknown>;

const esObj = (x: unknown): x is Obj => typeof x === "object" && x !== null && !Array.isArray(x);
const esTexto = (x: unknown): x is string => typeof x === "string";
const textoONull = (x: unknown): string | null | undefined => (x === null || x === undefined ? null : esTexto(x) ? x : undefined);
const numeroONull = (x: unknown): number | null | undefined =>
  x === null || x === undefined ? null : typeof x === "number" && Number.isFinite(x) ? x : undefined;

/** Un registro tal como lo define el contrato, o null si la forma no calza. */
export function registroDesdeServidor(x: unknown): RegistroTens | null {
  if (!esObj(x)) return null;
  const { id, pid, cama, tipo, horaControl, autor } = x;
  if (!esTexto(id) || id === "" || !esTexto(pid) || pid === "") return null;
  if (typeof cama !== "number" || !Number.isFinite(cama)) return null;
  if (tipo !== "TEMPERATURA" && tipo !== "PERDIDA") return null;
  if (!esTexto(horaControl) || !esTexto(autor)) return null;
  const tempC = numeroONull(x["tempC"]);
  const ml = numeroONull(x["ml"]);
  const noMedida = textoONull(x["noMedida"]);
  const detalle = textoONull(x["detalle"]);
  const obs = textoONull(x["obs"]);
  const corrige = textoONull(x["corrige"]);
  const motivo = textoONull(x["motivo"]);
  const recibidoEn = textoONull(x["recibidoEn"]);
  const claseCruda = x["clase"];
  const clase =
    claseCruda === null || claseCruda === undefined
      ? null
      : (CLASES_PERDIDA as readonly unknown[]).includes(claseCruda)
        ? (claseCruda as ClasePerdida)
        : undefined;
  if ([tempC, ml, noMedida, detalle, obs, corrige, motivo, recibidoEn, clase].some((v) => v === undefined)) return null;
  return {
    id,
    pid,
    cama,
    tipo,
    horaControl,
    tempC: tempC ?? null,
    clase: clase ?? null,
    ml: ml ?? null,
    noMedida: noMedida ?? null,
    detalle: detalle ?? null,
    obs: obs ?? null,
    autor,
    corrige: corrige ?? null,
    anulado: x["anulado"] === true,
    motivo: motivo ?? null,
    recibidoEn: recibidoEn ?? null,
    revisar: x["revisar"] === true
  };
}

/** Una fila de pertenencias del contrato, o null si la forma no calza. Solo pasan los campos conocidos. */
export function pertenenciaDesdeServidor(x: unknown): PertenenciaTens | null {
  if (!esObj(x)) return null;
  const { id, pid, cama, version, tipo, texto, autor, escritoEn } = x;
  if (!esTexto(id) || id === "" || !esTexto(pid) || pid === "") return null;
  if (typeof cama !== "number" || !Number.isFinite(cama) || typeof version !== "number" || !Number.isFinite(version)) return null;
  if (tipo !== "VERSION" && tipo !== "ENTREGA") return null;
  if (!esTexto(texto) || !esTexto(autor) || !esTexto(escritoEn)) return null;
  const recibe = textoONull(x["recibe"]);
  const previo = textoONull(x["previo"]);
  const en = textoONull(x["en"]);
  if (recibe === undefined || previo === undefined || en === undefined) return null;
  const entregaCruda = Array.isArray(x["entrega"]) ? x["entrega"] : [];
  const entrega: ItemEntrega[] = [];
  for (const it of entregaCruda) {
    if (!esObj(it) || !esTexto(it["item"]) || typeof it["entregado"] !== "boolean") return null;
    entrega.push({ item: it["item"], entregado: it["entregado"], a: esTexto(it["a"]) ? it["a"] : "" });
  }
  return {
    id, pid, cama, version, tipo, texto, entrega, recibe, previo, autor, escritoEn, en,
    anticipada: x["anticipada"] === true,
    cerrada: x["cerrada"] === true
  };
}

function pertenenciasDesde(x: unknown): RespuestaPertenencias | null {
  if (!esObj(x) || !Array.isArray(x["aceptados"]) || !Array.isArray(x["rechazados"]) || !Array.isArray(x["filas"])) return null;
  return {
    aceptados: x["aceptados"].filter(esTexto),
    rechazados: x["rechazados"]
      .filter(esObj)
      .filter((y) => esTexto(y["id"]))
      .map((y) => ({ id: String(y["id"]), motivo: esTexto(y["motivo"]) ? y["motivo"] : "RECHAZADO" })),
    filas: x["filas"].map(pertenenciaDesdeServidor).filter((y): y is PertenenciaTens => y !== null)
  };
}

/** La configuracion del servidor; lo que falte o no sea numero queda con el valor por defecto. */
export function configDesdeServidor(x: unknown): ConfigTens {
  const c: ConfigTens = { ...CONFIG_POR_DEFECTO };
  if (!esObj(x)) return c;
  for (const k of Object.keys(c) as (keyof ConfigTens)[]) {
    const v = x[k];
    if (typeof v === "number" && Number.isFinite(v)) c[k] = v;
  }
  return c;
}

function entrarDesde(r: Obj): ResultadoTens<RespuestaEntrar> {
  const { sesion, vence, persona, servidorEn } = r;
  if (!esTexto(sesion) || !esTexto(vence) || !esTexto(servidorEn) || !esObj(persona)) return invalida();
  return {
    ok: true,
    sesion,
    vence,
    persona: { nombre: esTexto(persona["nombre"]) ? persona["nombre"] : "", rol: esTexto(persona["rol"]) ? persona["rol"] : "" },
    config: configDesdeServidor(r["config"]),
    servidorEn
  };
}

function sincronizarDesde(r: Obj): ResultadoTens<RespuestaSincronizar> {
  const { aceptados, rechazados, novedades, pacientes, servidorEn } = r;
  if (!Array.isArray(aceptados) || !Array.isArray(rechazados) || !Array.isArray(novedades) || !Array.isArray(pacientes)) return invalida();
  if (!esTexto(servidorEn)) return invalida();
  const hasta = textoONull(r["hasta"]);
  const censoEn = textoONull(r["censoEn"]);
  if (hasta === undefined || censoEn === undefined) return invalida();
  return {
    ok: true,
    aceptados: aceptados.filter(esTexto),
    rechazados: rechazados
      .filter(esObj)
      .filter((x) => esTexto(x["id"]))
      .map((x) => ({ id: String(x["id"]), motivo: esTexto(x["motivo"]) ? x["motivo"] : "RECHAZADO" })),
    novedades: novedades.map(registroDesdeServidor).filter((x): x is RegistroTens => x !== null),
    hasta,
    pacientes: pacientes
      .map((p) => pacienteDesdeCenso(p, esObj(p) && esTexto(p["vistoEn"]) ? p["vistoEn"] : servidorEn))
      .filter((x): x is PacienteTens => x !== null),
    censoEn,
    totales: esObj(r["totales"]) ? (r["totales"] as Record<string, Totales>) : {},
    config: configDesdeServidor(r["config"]),
    servidorEn,
    pertenencias: pertenenciasDesde(r["pertenencias"])
  };
}

const invalida = (): { ok: false; error: ErrorTens } => ({ ok: false, error: "RESPUESTA_INVALIDA" });
const errorDe = (r: Obj): { ok: false; error: string } => ({ ok: false, error: esTexto(r["error"]) ? r["error"] : "RESPUESTA_INVALIDA" });

/** Lo que respondió el servicio a una sincronización, limpio contra el contrato; o su error. */
export function respuestaSincronizar(r: unknown): ResultadoTens<RespuestaSincronizar> {
  if (!esObj(r)) return invalida();
  return r["ok"] === true ? sincronizarDesde(r) : errorDe(r);
}

export interface OpcionesApiTens {
  timeoutMs?: number;
  /** Identificador de este telefono que viaja en `entrar`/`activar`. Por defecto, `idEquipo()`. */
  equipo?: () => string;
}

export function crearApiTens(url: string, llave: string, fetchFn?: typeof fetch, opciones: OpcionesApiTens = {}): ApiTens {
  const f: typeof fetch = fetchFn ?? ((entrada, init) => fetch(entrada, init));
  const timeoutMs = opciones.timeoutMs ?? 20_000;
  const equipo = opciones.equipo ?? (() => idEquipo());

  async function post(cuerpo: Obj): Promise<Obj> {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await f(url, {
        method: "POST",
        headers: { "Content-Type": "text/plain;charset=utf-8" },
        body: JSON.stringify({ llave, ...cuerpo }),
        redirect: "follow",
        signal: ctrl.signal
      });
      const texto = await res.text();
      try {
        const r: unknown = JSON.parse(texto);
        return esObj(r) ? r : { ok: false, error: "RESPUESTA_INVALIDA" };
      } catch {
        // Llego una pagina (inicio de sesion de Google, «no encontrada»…) en vez de datos.
        return { ok: false, error: "RESPUESTA_INVALIDA" };
      }
    } catch {
      return { ok: false, error: "RED" };
    } finally {
      clearTimeout(t);
    }
  }

  return {
    async entrar(correo, pin) {
      const r = await post({ accion: "entrar", correo, pin, equipo: equipo() });
      return r["ok"] === true ? entrarDesde(r) : errorDe(r);
    },
    async activar(correo, codigo, pin) {
      const r = await post({ accion: "activar", correo, codigo, pin, equipo: equipo() });
      return r["ok"] === true ? entrarDesde(r) : errorDe(r);
    },
    async sincronizar(sesion, registros, desde, pertenencias) {
      const r = await post(
        pertenencias === undefined
          ? { accion: "sincronizar", sesion, registros, desde }
          : { accion: "sincronizar", sesion, registros, desde, pertenencias }
      );
      return respuestaSincronizar(r);
    },
    async salir(sesion) {
      const r = await post({ accion: "salir", sesion });
      return r["ok"] === true ? { ok: true } : errorDe(r);
    }
  };
}
