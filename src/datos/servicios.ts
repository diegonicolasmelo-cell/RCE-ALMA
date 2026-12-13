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
import { CADA_SERVIDOR_MS, direccionEfectiva, direccionPermitida, leerEleccionGuardada, leerServidorJson } from "./servidorJson";
import { useConexionServidor } from "./conexionServidor";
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
  /** La llave de estacion del servidor Django. Es otra: ninguna de las dos se manda al otro servidor. */
  readonly tokenEstacionDjango: string | null;
}

export const CLAVE_TOKEN_ESTACION = "tokenEstacion";
export const CLAVE_TOKEN_ESTACION_DJANGO = "tokenEstacionDjango";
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
  // La llave de estacion es de un servidor, el que dice la direccion del enlace: la de Django va siempre con
  // `#estacion?u=<direccion>&t=<llave>`. Sin `u` es la de Google (el enlace del panel con Apps Script, `a` y `t`, o un
  // marcador antiguo con solo `t`). Una que no se sabe de quien es no se guarda: iria al servidor equivocado.
  const guardarLlaveEstacion = async (clave: string): Promise<void> => {
    if (h.token) await guardarMeta(db, clave, h.token);
  };
  const llaveSola = !gas && h.token !== null && !h.apiUrl && !h.appToken;
  if (direccionPermitida(h.apiUrl, { permitirLocal })) await guardarLlaveEstacion(CLAVE_TOKEN_ESTACION_DJANGO);
  else if (h.appToken || (gas && !h.apiUrl)) await guardarLlaveEstacion(CLAVE_TOKEN_ESTACION);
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
  // La direccion del enlace es la que este PC ya tenia guardada.
  if (h.apiUrl && !h.appToken && h.apiUrl === guardada?.apiUrl && !direccionPermitida(h.apiUrl, { permitirLocal })) await guardarLlaveEstacion(CLAVE_TOKEN_ESTACION);
  const config = gs
    ? { apiUrl: URL_APPS_SCRIPT, appToken: guardada?.appToken ?? null, sinapseUrl: guardada?.sinapseUrl ?? leerConfigEntorno().sinapseUrl }
    : combinarConfig(leerConfigEntorno(), guardada);
  // La PWA publicada sin enlace de configuracion: no cae sola en la demostracion. Si `servidor.json` elige Django entra
  // sin enlace, solo con correo y contraseña; si no, hay que conectarla (el Apps Script siempre exige su llave).
  const sinEnlace = !gas && modoLocal(config) && import.meta.env.VITE_EXIGIR_CONFIG === "1" && !demoPedida();
  const local = gas ? gas.demo : !sinEnlace && modoLocal(config);
  if (gs && !local && !config.appToken) throw new Error(MENSAJE_SIN_CONFIGURAR);
  let tokenEstacion: string | null = null;
  let tokenEstacionDjango: string | null = null;
  const leerLlavesEstacion = async (): Promise<void> => {
    tokenEstacion = (await leerMeta<string>(db, CLAVE_TOKEN_ESTACION)) ?? null;
    tokenEstacionDjango = (await leerMeta<string>(db, CLAVE_TOKEN_ESTACION_DJANGO)) ?? null;
  };
  const sesion = {
    sesionInicial: (await leerMeta<EstadoSesionServidor>(db, CLAVE_SESION_SERVIDOR)) ?? { emite: false, sesion: null },
    alCambiarSesion: (e: EstadoSesionServidor, anterior: EstadoSesionServidor): void => {
      useConexionServidor.setState({ correoSesion: e.sesion?.correo ?? null });
      // Otra pestaña pudo guardar la sesion de otra persona: solo se cambia la que esta misma tenia, salvo al entrar.
      const entro = e.sesion !== null && e.sesion.token !== anterior.sesion?.token;
      void db.transaction("rw", db.meta, async () => {
        const guardada = (await db.meta.get(CLAVE_SESION_SERVIDOR))?.valor as EstadoSesionServidor | undefined;
        if (entro || (guardada?.sesion?.token ?? null) === (anterior.sesion?.token ?? null)) await db.meta.put({ clave: CLAVE_SESION_SERVIDOR, valor: e });
      });
    },
    alRechazarSesion: (): void => useConexionServidor.setState({ sesionRechazada: true })
  };

  const conHttp = !local && !gs && (sinEnlace || (config.apiUrl !== null && config.appToken !== null));
  if (llaveSola && !conHttp) await guardarLlaveEstacion(CLAVE_TOKEN_ESTACION);
  await leerLlavesEstacion();

  let api: ClienteApi;
  if (local) api = crearApiLocal();
  else if (gs && config.appToken) api = crearApiRemota(transporteAppsScript(gs), { appToken: config.appToken, stationToken: tokenEstacion, ...sesion });
  else if (sinEnlace || (config.apiUrl && config.appToken)) {
    // servidor.json (diseno 6.10) puede cambiar la direccion sin recargar; la llave sigue siendo la del enlace.
    const enlace = sinEnlace ? null : config.apiUrl;
    const http = crearApiHttp({
      url: () => direccionEfectiva(eleccionServidor, enlace),
      admiteSinLlave: (url) => direccionPermitida(url, { permitirLocal }),
      appToken: sinEnlace ? null : config.appToken, ...sesion,
      stationToken: (url) => (direccionPermitida(url, { permitirLocal }) ? tokenEstacionDjango : tokenEstacion)
    });
    api = http;
    await vigilarServidorJson(enlace, http, llaveSola);
    // Solo con «enlace» leido ahora del archivo se sabe que una llave sola es para el servidor de este PC.
    if (llaveSola && ultimaLectura?.fuente === "archivo" && !useConexionServidor.getState().django) {
      await guardarLlaveEstacion(CLAVE_TOKEN_ESTACION);
      await leerLlavesEstacion();
    }
    useConexionServidor.setState({ correoSesion: sesionAlArrancar(http) });
    if (useConexionServidor.getState().faltaEnlace) {
      // Pantalla de conectar, igual que siempre. Si mientras tanto servidor.json pasa a Django, la app parte de nuevo.
      const dejar = useConexionServidor.subscribe((c) => {
        if (c.faltaEnlace) return;
        dejar();
        window.location.reload();
      });
      throw new Error(MENSAJE_SIN_CONFIGURAR_PWA);
    }
  } else api = crearApiLocal();

  const sync = new Sincronizador(db, api);
  const repo = new Repositorio(db, sync);

  if (local) fijarDotacion(DOTACION_DEMO);
  // Sin enlace ni sesion el servidor no entrega la dotacion: se pide al entrar (celular/Login.tsx).
  else await cargarDotacion(db, api, !sinEnlace || sesionAlArrancar(api) !== null);

  if (local) await sembrarSiVacia(db, repo);
  // En produccion ningun nombre se guarda en el disco: se borran restos de versiones anteriores.
  else await db.identidades.clear();
  return { db, api, sync, repo, config, local, tokenEstacion, tokenEstacionDjango };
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
 * a la app. Si el archivo no sirve, sigue la ultima direccion buena; si nunca hubo una, la del enlace. Un telefono sin
 * enlace ni una direccion guardada espera la lectura completa: de ella depende si entra o si hay que conectarlo.
 * `esperar`: tambien, al abrir el enlace con solo la llave de estacion: la lectura dice de que servidor es.
 */
async function vigilarServidorJson(enlace: string | null, api: ClienteApi, esperar: boolean): Promise<void> {
  const publicar = (): void => {
    const url = direccionEfectiva(eleccionServidor, enlace);
    useConexionServidor.setState({ django: url !== null && direccionPermitida(url, { permitirLocal }), faltaEnlace: url === null });
  };
  eleccionServidor = leerEleccionGuardada(undefined, { permitirLocal });
  publicar();
  const refrescar = async (): Promise<void> => {
    const antes = direccionEfectiva(eleccionServidor, enlace);
    ultimaLectura = await leerServidorJson({ url: `${import.meta.env.BASE_URL}servidor.json`, permitirLocal });
    if (ultimaLectura.eleccion) eleccionServidor = ultimaLectura.eleccion;
    // Otro servidor: la sesion del anterior no vale ahi (y no se le manda). Se vuelve a entrar con la contrasena.
    if (direccionEfectiva(eleccionServidor, enlace) !== antes) {
      api.olvidarSesion({ tambienEmite: true });
      useConexionServidor.setState({ sesionRechazada: false });
    }
    publicar();
  };
  const lectura = refrescar();
  await (esperar || direccionEfectiva(eleccionServidor, enlace) === null ? lectura : Promise.race([lectura, new Promise((r) => setTimeout(r, 3000))]));
  if (typeof window === "undefined") return;
  window.setInterval(() => void refrescar(), CADA_SERVIDOR_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") void refrescar();
  });
  // Sin enlace, la app abierta sin señal no sabe a donde ir: al volver la red lee el archivo enseguida.
  if (enlace === null) window.addEventListener("online", () => void refrescar());
}

/** Al abrir la app, la sesion guardada cuenta solo si no vencio (con la hora corregida): si no, se pide entrar. */
const sesionAlArrancar = (api: ClienteApi): string | null => {
  const correo = api.correoSesion();
  return correo !== null && !api.necesitaPin(correo) ? correo : null;
};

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
async function cargarDotacion(db: BaseLocal, api: ClienteApi, pedir: boolean): Promise<void> {
  const guardada = await leerMeta<unknown[]>(db, CLAVE_DOTACION);
  fijarDotacion(guardada ?? []);
  if (!pedir) return;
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
