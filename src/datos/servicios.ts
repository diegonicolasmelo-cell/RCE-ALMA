/**
 * Contenedor de servicios: base local, API, sincronizador y repositorio.
 * Se crea una sola vez al arrancar la app.
 */

import { DOTACION_DEMO, fijarDotacion } from "@core/index";
import { BaseLocal, guardarMeta, leerMeta } from "./db";
import { crearApiHttp, crearApiLocal, crearApiRemota, registrarLlavesPor } from "./api";
import type { ClienteApi, EstadoSesionServidor } from "./api";
import { combinarConfig, leerConfigEntorno, modoLocal, parsearHash } from "./config";
import type { ConexionDispositivo, ConfigApp } from "./config";
import { crearLlave, huellaDe } from "./llaves";
import { MENSAJE_SIN_CONFIGURAR, MENSAJE_SIN_CONFIGURAR_PWA, URL_APPS_SCRIPT, contextoAppsScript, googleScript, reemplazarHashExterno, transporteAppsScript } from "./gas";
import { Repositorio } from "./repositorio";
import { sembrarSiVacia } from "./semilla";
import { Sincronizador } from "./sync";
import { CADA_SERVIDOR_MS, direccionEfectiva, leerEleccionGuardada, leerServidorJson } from "./servidorJson";
import type { EleccionServidor, LecturaServidor } from "./servidorJson";

export interface Servicios {
  readonly db: BaseLocal;
  readonly api: ClienteApi;
  readonly sync: Sincronizador;
  readonly repo: Repositorio;
  readonly config: ConfigApp;
  readonly local: boolean;
  /** Presente solo en los PC que entraron con el marcador de estacion. */
  readonly tokenEstacion: string | null;
}

export const CLAVE_TOKEN_ESTACION = "tokenEstacion";
export const CLAVE_CONEXION = "conexion";
export const CLAVE_DOTACION = "dotacion";
/** La sesion de turno que entrega el login de Django (bloque 5 de la mudanza). */
export const CLAVE_SESION_SERVIDOR = "sesionServidor";
let instancia: Promise<Servicios> | null = null;

export function iniciarServicios(): Promise<Servicios> {
  instancia ??= crear();
  return instancia;
}

async function crear(): Promise<Servicios> {
  // Servida por Apps Script: el servidor es el mismo proyecto y se le habla por google.script.run.
  const gas = contextoAppsScript();
  const gs = gas ? googleScript() : null;
  // La demostracion usa otra base local: sus pacientes inventados nunca se mezclan con los reales.
  const db = gas?.demo || (!gas && import.meta.env.VITE_EXIGIR_CONFIG === "1" && demoPedida()) ? new BaseLocal("upc-pulse-demo") : new BaseLocal();

  // Llaves y conexion llegan en un enlace (#config?u=..&a=.. / #estacion?t=..), se guardan en
  // este navegador y se borran de la barra. No van en el codigo publicado.
  const h = parsearHash(window.location.hash);
  if (h.token) await guardarMeta(db, CLAVE_TOKEN_ESTACION, h.token);
  const apiUrlEnlace = gs ? URL_APPS_SCRIPT : h.apiUrl;
  if (apiUrlEnlace && h.appToken) {
    const conexion: ConexionDispositivo = { apiUrl: apiUrlEnlace, appToken: h.appToken, ...(h.sinapseUrl ? { sinapseUrl: h.sinapseUrl } : {}) };
    await guardarMeta(db, CLAVE_CONEXION, conexion);
  }
  // En iPhone, la app instalada en la pantalla de inicio NO comparte lo guardado en Safari y
  // parte desde la direccion que tenia la pagina al «Agregar a inicio». Por eso, en Safari (aun
  // sin instalar) el enlace de configuracion se deja en la direccion: asi la app instalada nace
  // conectada. Ya instalada, o en Android (que si comparte), se borra de la barra como siempre.
  const iosSinInstalar = esIphone() && !esAppInstalada() && Boolean(h.apiUrl && h.appToken) && !h.token;
  if ((h.token || h.apiUrl || h.appToken || h.sinapseUrl) && !iosSinInstalar) {
    window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}${h.limpio}`);
    // Tambien en la barra de afuera del iframe, que es la que ve la persona.
    if (gs && gas) reemplazarHashExterno(h.limpio, gas.parametros, gs);
  }

  const guardada = await leerMeta<ConexionDispositivo>(db, CLAVE_CONEXION);
  const config = gs
    ? { apiUrl: URL_APPS_SCRIPT, appToken: guardada?.appToken ?? null, sinapseUrl: guardada?.sinapseUrl ?? leerConfigEntorno().sinapseUrl }
    : combinarConfig(leerConfigEntorno(), guardada);
  const local = gas ? gas.demo : modoLocal(config);
  if (gs && !local && !config.appToken) throw new Error(MENSAJE_SIN_CONFIGURAR);
  // La PWA publicada no cae sola en la demostracion: sin enlace de configuracion lo dice.
  if (!gs && local && import.meta.env.VITE_EXIGIR_CONFIG === "1" && !demoPedida()) throw new Error(MENSAJE_SIN_CONFIGURAR_PWA);
  const tokenEstacion = (await leerMeta<string>(db, CLAVE_TOKEN_ESTACION)) ?? null;
  const sesion = {
    sesionInicial: (await leerMeta<EstadoSesionServidor>(db, CLAVE_SESION_SERVIDOR)) ?? { emite: false, sesion: null },
    alCambiarSesion: (e: EstadoSesionServidor): void => void guardarMeta(db, CLAVE_SESION_SERVIDOR, e)
  };

  let api: ClienteApi;
  if (local) api = crearApiLocal();
  else if (gs && config.appToken) api = crearApiRemota(transporteAppsScript(gs), { appToken: config.appToken, stationToken: tokenEstacion, ...sesion });
  else if (config.apiUrl && config.appToken) {
    // servidor.json (diseno 6.10) puede cambiar la direccion sin recargar; la llave sigue siendo la del enlace.
    const enlace = config.apiUrl;
    const http = crearApiHttp({ url: () => direccionEfectiva(eleccionServidor, enlace), appToken: config.appToken, stationToken: tokenEstacion, ...sesion });
    api = http;
    await vigilarServidorJson(enlace, http);
  } else api = crearApiLocal();

  const sync = new Sincronizador(db, api);
  const repo = new Repositorio(db, sync);

  if (local) fijarDotacion(DOTACION_DEMO);
  else await cargarDotacion(db, api);

  if (local) await sembrarSiVacia(db, repo);
  // En produccion ningun nombre se guarda en el disco: se borran restos de versiones anteriores.
  else await db.identidades.clear();
  return { db, api, sync, repo, config, local, tokenEstacion };
}

// ---------------------------------------------------------------------------
// servidor.json (diseno 6.10): que servidor usa el telefono
// ---------------------------------------------------------------------------

let eleccionServidor: EleccionServidor | null = null;
let ultimaLectura: LecturaServidor | null = null;
const permitirLocal = import.meta.env.VITE_SERVIDOR_LOCAL === "1";

/** Para la pantalla de estado y las pruebas: a que direccion habla la app y de donde salio. */
export function estadoServidor(): { readonly eleccion: EleccionServidor | null; readonly lectura: LecturaServidor | null } {
  return { eleccion: eleccionServidor, lectura: ultimaLectura };
}

/**
 * Lee `servidor.json` ahora (espera a lo sumo 3 s para no frenar el arranque) y despues cada 10 minutos y al volver
 * a la app. Si el archivo no sirve, sigue la ultima direccion buena; si nunca hubo una, la del enlace.
 */
async function vigilarServidorJson(enlace: string, api: ClienteApi): Promise<void> {
  eleccionServidor = leerEleccionGuardada(undefined, { permitirLocal });
  const refrescar = async (): Promise<void> => {
    const antes = direccionEfectiva(eleccionServidor, enlace);
    ultimaLectura = await leerServidorJson({ url: `${import.meta.env.BASE_URL}servidor.json`, permitirLocal });
    if (ultimaLectura.eleccion) eleccionServidor = ultimaLectura.eleccion;
    // Otro servidor: la sesion del anterior no vale ahi (y no se le manda). Se vuelve a entrar con la contrasena.
    if (direccionEfectiva(eleccionServidor, enlace) !== antes) api.olvidarSesion({ tambienEmite: true });
  };
  await Promise.race([refrescar(), new Promise((r) => setTimeout(r, 3000))]);
  if (typeof window === "undefined") return;
  window.setInterval(() => void refrescar(), CADA_SERVIDOR_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") void refrescar();
  });
}

const demoPedida = (): boolean => new URLSearchParams(window.location.search).get("demo") === "1";

/**
 * Primer PC de la unidad, en la app servida por Apps Script: crea aqui la llave de la app y la
 * de estacion, registra en Google solo sus huellas (con el registro abierto desde el editor) y
 * las deja guardadas en este navegador. Despues hay que recargar.
 */
export async function configurarPrimerPc(): Promise<{ ok: boolean; error?: string }> {
  const gs = googleScript();
  if (!gs) return { ok: false, error: "SOLO_APPS_SCRIPT" };
  const app = crearLlave();
  const estacion = crearLlave();
  const r = await registrarLlavesPor(transporteAppsScript(gs), { huellaApp: await huellaDe(app), huellaEstacion: await huellaDe(estacion) });
  if (!r.ok) return r;
  const db = new BaseLocal();
  await guardarMeta(db, CLAVE_CONEXION, { apiUrl: URL_APPS_SCRIPT, appToken: app } satisfies ConexionDispositivo);
  await guardarMeta(db, CLAVE_TOKEN_ESTACION, estacion);
  db.close();
  return { ok: true };
}

/**
 * La dotacion vive en la hoja «usuarios». Se usa la guardada en el equipo (sirve sin senal) y
 * se refresca desde el servidor; si el equipo aun no tiene ninguna, se espera la respuesta.
 */
async function cargarDotacion(db: BaseLocal, api: ClienteApi): Promise<void> {
  const guardada = await leerMeta<unknown[]>(db, CLAVE_DOTACION);
  fijarDotacion(guardada ?? []);
  const refrescar = refrescarDotacion(db, api);
  if (!guardada) await refrescar;
}

/** Pide la dotacion al servidor y la deja vigente y guardada. Devuelve si lo logro. */
/** Resultado: true si llego la lista; si no, por que (para decirlo en palabras). */
export type EstadoDotacion = true | "servidor" | "vacia" | "llave" | "direccion" | "red" | `otro:${string}`;

export async function refrescarDotacion(db: BaseLocal, api: ClienteApi): Promise<EstadoDotacion> {
  const r = await api.leerDotacion();
  if (!r.ok) {
    if (r.error === "SERVIDOR_SIN_DOTACION") return "servidor";
    if (r.error === "TOKEN_INVALIDO") return "llave";
    if (r.error === "RESPUESTA_NO_ES_LA_APP") return "direccion";
    if (r.error === "SIN_CONEXION") return "red";
    return `otro:${r.error}`;
  }
  const lista = fijarDotacion(r.dotacion);
  await guardarMeta(db, CLAVE_DOTACION, lista);
  return lista.length > 0 ? true : "vacia";
}

/** iPhone o iPad (los iPad nuevos se presentan como Mac con pantalla tactil). */
export function esIphone(): boolean {
  if (typeof navigator === "undefined") return false;
  return /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

/** La app abierta desde la pantalla de inicio (no en una pestaña del navegador). */
export function esAppInstalada(): boolean {
  if (typeof window === "undefined") return false;
  return (navigator as Navigator & { standalone?: boolean }).standalone === true || Boolean(window.matchMedia?.("(display-mode: standalone)").matches);
}
