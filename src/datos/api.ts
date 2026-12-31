import type { PautaAplicada, RegistroPauta } from "../supervision/tipos";
import type { DatosAuditoria } from "../auditoria/tipos";
import { VERSION_PCIAAS, cumplePauta, pautaDe } from "../supervision/catalogo";
import type { CamaCensoRce, EnlacesRce, EquipoRce, HistoriaEntrega, ItemParaRce, PacienteRce, TomaExamen } from "@core/index";

/** Un movimiento de equipo hacia el RCE. tipo: CAMA (con `detalle` = n° de cama), BODEGA, EQUIPOS, PRESTAMO, PASILLO. */
export interface DatosIngresoRce {
  readonly cama: number; readonly ts?: string; readonly via?: string; readonly soporte?: string; readonly modo?: string;
  readonly sexo?: string; readonly talla?: number | null; readonly edad?: number | null; readonly calibre?: string; readonly fijacionCm?: string;
  readonly nombre?: string; readonly rut?: string; readonly diagnostico?: string;
  /** 2-dic-2026: código del paciente del hospital (también para los NN) y residente a cargo (R1, R2, R3…). */
  readonly codHospital?: string; readonly residente?: string;
  /** El episodio del RCE, si ya está vinculado: en una cama ocupada solo se completa ESE paciente. */
  readonly pid?: string;
  /**
   * 12-dic-2026: el paciente que tenía a la vista quien abrió el formulario, o «libre» (pacienteALaVista.ts). Va aparte
   * de `pid` porque el servidor de Apps Script cambia de regla si le llega un `pid`; este campo lo descarta.
   */
  readonly pidVisto?: string;
}
export interface MovimientoEquipo { readonly equipo: string; readonly tipo: string; readonly detalle?: string | number; readonly enUso?: boolean }
/**
 * Cliente de la API (Google Apps Script sobre Sheets).
 *
 * Dos canales con dos llaves: el clinico (APP_TOKEN, celulares y PC) y el de
 * identidad (STATION_TOKEN, solo PC). Ver backend/apps-script y docs/PLAN-MAESTRO.md.
 *
 * Apps Script no responde al preflight CORS (OPTIONS). Por eso los POST van con
 * `Content-Type: text/plain`, que el navegador trata como "solicitud simple".
 */

import { DOTACION_DEMO, buscarProfesional } from "@core/index";
import type { ReferenciaNube } from "@core/index";
import { anotarMudanza, ERROR_MUDADO, olvidarMudanza, useMudanza } from "./mudanza";

export interface LoteSync {
  episodios: Record<string, unknown>[];
  controles: Record<string, unknown>[];
  eventos: Record<string, unknown>[];
  apk: Record<string, unknown>[];
  /** RCE by Kaptus: los mismos controles y eventos ya traducidos al idioma del RCE; el servidor los reenvia al tiro. */
  paraRce?: readonly ItemParaRce[];
}

export type RespuestaSync =
  | { readonly ok: true; readonly servidorEn: string; readonly rce?: { readonly estado: string } }
  | { readonly ok: false; readonly error: string; readonly llaves?: readonly string[] };

export interface DatosNube {
  readonly episodios: readonly unknown[];
  readonly controles: readonly unknown[];
  readonly eventos: readonly unknown[];
  readonly apk: readonly unknown[];
  readonly servidorEn: string;
  /** Cambia cuando se limpio todo en el servidor: hay que vaciar la copia local. */
  readonly epoca?: string;
  /** Episodios borrados uno a uno en el servidor: se quitan de la copia local. */
  readonly borrados?: readonly string[];
  /** 7-dic-2026: estadías unidas desde 🔐 COORDINACIÓN del RCE: los registros de `de` pasan a `a`. */
  readonly reasignados?: readonly { readonly de: string; readonly a: string }[];
}

export type ResultadoLogin =
  | { readonly ok: true; readonly correo: string; readonly sesion?: SesionServidor; readonly pase?: string; readonly paseVence?: string;
      /** Solo Django con MOVIL_HUELLA encendida. Sin esto, no se ofrece la huella del servidor. */ readonly huella?: HuellasDelServidor }
  | { readonly ok: false; readonly error: string };

/** Un telefono donde esta persona activo la huella o Face ID que verifica el servidor (`movil/huella.py`). */
export interface LlaveHuella {
  readonly id: number;
  /** Identificador de la llave (base64url). No es la huella. */
  readonly credencial: string;
  readonly equipo: string;
  /** El telefono la copia a otros de la misma cuenta (iCloud). */
  readonly copiable: boolean;
  readonly creada: string;
  readonly ultimoUso: string;
}
export interface HuellasDelServidor {
  /** El dominio donde sirven: en cualquier otra direccion el telefono no las entrega. */
  readonly rpId: string;
  readonly llaves: readonly LlaveHuella[];
}
/**
 * Entrar a Coordinación en el PC confirmando en el teléfono (Django; `servidor/movil/coord_telefono.py`). El PC muestra un
 * número; aquí se elige entre tres y se confirma SOLO con la huella o Face ID (Manuel, 18-dic-2026). `llaves`: las llaves
 * vivas de la persona según el servidor; si la de este teléfono no está, aquí no se puede aprobar.
 */
export interface SolicitudCoordinacion {
  readonly id: number;
  readonly numeros: readonly string[];
  readonly segundos: number;
  readonly llaves: readonly string[];
}
export interface AprobarCoordinacion {
  readonly numero: string;
  readonly flujo?: string;
  readonly respuesta?: object;
}

/** Lo que el servidor pide firmar: opciones de WebAuthn en JSON, con los bytes en base64url. */
export interface PedidoHuella {
  readonly flujo: string;
  readonly opciones: Readonly<Record<string, unknown>>;
}

/**
 * Sesion de turno que entrega `login` de Django (`/movil/exec`, bloque 1 de la mudanza). El Apps Script de hoy no la
 * entrega. La app la guarda y la manda en cada pedido con la llave de la app (salvo login y definirPin); el servidor
 * la exige solo con MOVIL_EXIGIR_SESION encendido.
 */
export interface SesionServidor {
  readonly correo: string;
  /** 64 hex; en el servidor queda solo su huella. */
  readonly token: string;
  /** ISO: el proximo cambio de turno (09:00 o 21:00). */
  readonly vence: string;
  /** La direccion que la entrego: solo se le manda a esa. */
  readonly url?: string;
}

/** Lo que se guarda en el equipo: si este servidor emite sesiones y la ultima que entrego. */
export interface EstadoSesionServidor {
  readonly emite: boolean;
  readonly sesion: SesionServidor | null;
  /** Hora del servidor menos la de este equipo (ms), si difieren: un reloj mal puesto no decide si la sesion vencio. */
  readonly desfase?: number;
}

export const sesionValida = (s: unknown): s is SesionServidor =>
  typeof s === "object" && s !== null &&
  typeof (s as SesionServidor).correo === "string" && (s as SesionServidor).correo !== "" &&
  typeof (s as SesionServidor).token === "string" && /^[0-9a-f]{64}$/.test((s as SesionServidor).token) &&
  typeof (s as SesionServidor).vence === "string" && Number.isFinite(Date.parse((s as SesionServidor).vence));

export type Resultado<T> = ({ readonly ok: true } & T) | { readonly ok: false; readonly error: string };

export interface PcDeRespaldo {
  readonly id: number;
  readonly nombre: string;
  readonly dadoPor: string;
  readonly creado: string;
  readonly ultimoUso: string;
}

export interface ClienteApi {
  /** Si no hay servidor (modo demostracion), los datos viven solo en el dispositivo. */
  readonly local: boolean;
  /**
   * ¿Hace falta entrar con la contrasena (no basta la huella ni la sesion local guardada)? Si: cuando este servidor
   * emite sesiones y no hay una vigente de esa persona. Con el Apps Script de hoy (no emite) siempre es no.
   */
  necesitaPin(correo: string, ahora?: number): boolean;
  /** Deja de mandar la sesion guardada (otra persona entro en el equipo, o cambio la direccion del servidor). */
  olvidarSesion(opciones?: { readonly tambienEmite?: boolean }): void;
  /**
   * Cierra en el servidor la sesion de este equipo (u `otra` guardada en el) y deja de mandarla enseguida, haya red o no.
   * Solo a la direccion que la entrego, y nunca al Apps Script.
   */
  cerrarSesion(otra?: SesionServidor): Promise<void>;
  /** El correo de la sesion de este equipo en el servidor, o null. Si vencio, lo dice el servidor al rechazarla. */
  correoSesion(): string | null;
  /** La direccion a la que se habla ahora (`servidor.json` puede cambiarla), o null. */
  destino(): string | null;
  /**
   * El profesional se identifica por su correo; la contrasena se compara en el servidor. Con `para`, solo se manda si
   * todavia se le habla a esa direccion (SERVIDOR_CAMBIO): una contrasena de Django no va al Apps Script.
   */
  login(correo: string, pin: string, para?: string | null): Promise<ResultadoLogin>;
  /** 9-dic-2026: entrar con huella o Face ID queda anotado en la auditoría del servidor (la huella no sale del teléfono). */
  entradaHuella(correo: string): Promise<Resultado<object>>;
  /** 9-dic-2026: un error del celular (p. ej. al guardar) queda en la auditoría. Solo un código corto, nunca datos clínicos. */
  reportarError(correo: string, detalle: string): Promise<Resultado<object>>;
  definirPin(correo: string, pinActual: string, pinNuevo: string): Promise<{ ok: boolean; error?: string }>;
  /**
   * Código de un solo uso por correo (MOVIL_CODIGO_CORREO de Django). Apagado, o si no se le habla a Django, responde
   * ACCION_DESCONOCIDA; al Apps Script no le sale ninguna petición. Nunca dice si el correo es de la unidad.
   */
  pedirCodigo(correo: string): Promise<{ ok: boolean; error?: string }>;
  definirConCodigo(correo: string, codigo: string, pinNuevo: string): Promise<{ ok: boolean; error?: string }>;
  /**
   * Huella o Face ID verificada por el servidor (MOVIL_HUELLA de Django). Apagada, o si no se le habla a Django, responden
   * ACCION_DESCONOCIDA; al Apps Script no le sale ninguna peticion. Activar pide ademas la contrasena.
   */
  huellaOpciones(pin: string): Promise<Resultado<PedidoHuella>>;
  huellaRegistrar(flujo: string, respuesta: object, equipo: string): Promise<Resultado<{ llave: LlaveHuella }>>;
  huellaOpcionesIngreso(): Promise<Resultado<PedidoHuella>>;
  /** Abre la sesion como `login`. `para`: la direccion que entrego el pedido. */
  huellaIngresar(flujo: string, respuesta: object, para: string | null): Promise<ResultadoLogin>;
  huellasListar(): Promise<Resultado<HuellasDelServidor>>;
  /** Cierra ademas las otras sesiones de la persona y cambia su pase. */
  huellaQuitar(id: number): Promise<Resultado<{ llaves: readonly LlaveHuella[]; pase?: string; paseVence?: string }>>;
  /**
   * Entrar a Coordinación en el PC confirmando aquí (Django, 17-dic-2026). Solo Django: al Apps Script no le sale nada
   * (ACCION_DESCONOCIDA). Exigen la sesión de esta persona; la solicitud de otra no existe para este teléfono.
   */
  /** `aviso` SIN_HUELLA: hay una solicitud, pero esta persona no tiene huella activa: se entra en el PC con clave + código. */
  coordPendiente(): Promise<Resultado<{ solicitud: SolicitudCoordinacion | null; aviso?: string }>>;
  coordOpcionesHuella(id: number): Promise<Resultado<PedidoHuella>>;
  coordAprobar(id: number, datos: AprobarCoordinacion): Promise<Resultado<object>>;
  coordRechazar(id: number): Promise<Resultado<object>>;
  /**
   * El permiso propio del PC de las hojas APK (MOVIL_PC_RESPALDO de Django; ver `permisoPc.ts`). Darlo, verlo y quitarlo: la
   * sesión de Coordinación. Las dos lecturas van sin sesión. Apagado, o sin Django: ACCION_DESCONOCIDA.
   */
  respaldoAutorizar(pin: string, nombre: string): Promise<Resultado<{ permiso: string; id: number; nombre: string }>>;
  respaldoListar(): Promise<Resultado<{ equipos: readonly PcDeRespaldo[] }>>;
  respaldoQuitar(id: number): Promise<Resultado<{ equipos: readonly PcDeRespaldo[] }>>;
  /** `para`: la dirección que dio el permiso; si ya se habla con otra, no se le manda. */
  respaldoLeer(permiso: string, desde: string | null, para: string): Promise<Resultado<{ datos: Pick<DatosNube, "episodios" | "apk" | "servidorEn" | "epoca"> }>>;
  /** El RUT de los pacientes con hoja, en cama o egresados hace poco. Cada entrega queda anotada en el servidor. */
  respaldoRun(permiso: string, episodios: readonly string[], para: string): Promise<Resultado<{ runs: ReadonlyMap<string, { readonly pid: string; readonly rut: string }> }>>;
  /** La dotacion de la hoja «usuarios» (correo, nombre, turno, rol), sin claves. */
  leerDotacion(): Promise<Resultado<{ dotacion: readonly unknown[]; parcial?: boolean }>>;
  sincronizar(lote: LoteSync): Promise<RespuestaSync>;
  leer(desde: string | null): Promise<Resultado<{ datos: DatosNube }>>;
  /**
   * Referencias de episodio (identidad CIFRADA): solo con token de estacion. La nube
   * guarda un bloque ilegible por episodio; el descifrado ocurre en el navegador.
   */
  leerReferencias(): Promise<Resultado<{ referencias: readonly ReferenciaNube[] }>>;
  guardarReferencias(referencias: readonly ReferenciaNube[]): Promise<{ ok: boolean; error?: string }>;
  purgarReferencias(episodioIds: readonly string[]): Promise<{ ok: boolean; error?: string }>;
  /** Registra las huellas de las llaves que creo este PC (con el registro abierto en el editor). */
  registrarLlaves(huellas: HuellasLlaves): Promise<{ ok: boolean; error?: string }>;
  /**
   * Una llamada del servicio de TENS (solo Django) con la sesion de `correo`. Si la de este equipo ya no es suya, no sale
   * nada: SESION_INVALIDA. Devuelve la respuesta cruda; la limpia `src/tens/datos/apiMovil.ts`.
   */
  tens(correo: string, cuerpo: Readonly<Record<string, unknown>>): Promise<Record<string, unknown>>;
  /**
   * Historias de la entrega de estas camas: el servidor de Kaptus se las pide al RCE en el momento
   * y no las guarda. El celular tampoco: viven solo en la pantalla abierta (Diego, 22-nov-2026).
   */
  leerHistorias(camas: readonly number[]): Promise<Resultado<{ historias: readonly HistoriaEntrega[]; estado?: string; pacientes?: readonly PacienteRce[]; enlaces?: EnlacesRce; censo?: readonly CamaCensoRce[] }>>;
  /** Mueve equipos en el RCE sin paciente de por medio: cama libre, bodega, equipos médicos, préstamo. */
  ubicarEquipos(correo: string, movimientos: readonly MovimientoEquipo[]): Promise<Resultado<{ movidos: number; avisos: readonly string[] }>>;
  /** Ingreso o identificación hacia el RCE (28-nov-2026): no se guarda en Kaptus. Libre → ingresa; ocupada → completa. */
  ingresoRce(correo: string, datos: DatosIngresoRce): Promise<Resultado<{ estado: string; pid?: string; paciente: PacienteRce; avisos: readonly string[] }>>;
  /** El alta del celular también en el RCE (28-nov-2026), solo si es el mismo episodio (pid). */
  egresoRce(correo: string, cama: number, pid: string, destino: string): Promise<Resultado<{ estado: string }>>;
  /** Carga un equipo nuevo a la bodega del RCE (28-nov-2026). Si ya existe con ese nombre, no lo duplica. */
  altaEquipo(correo: string, nombre: string, categoria: string, modelo: string): Promise<Resultado<{ estado: string; ubicacion: string }>>;
  /** Ficha de un equipo (28-nov-2026): n.º de serie y «está donde dice». No crea equipos. */
  fichaEquipo(correo: string, equipo: string, cambios: { readonly serie?: string; readonly confirmar?: boolean }): Promise<Resultado<{ serie: string; confirmado: boolean }>>;
  /** Inventario de equipos del RCE (25-nov-2026): la sala en 8 bits elige de aquí. */
  leerInventario(): Promise<Resultado<{ equipos: readonly EquipoRce[]; estado?: string }>>;
  /** «Mis camas» del turno (25-nov-2026, Diego): las mismas quedan pintadas a su firma en el reparto del RCE. */
  informarMisCamas(correo: string, camas: readonly number[]): Promise<Resultado<{ firma: string; turno: string }>>;
  /**
   * Historia clínica escrita o dictada en el celular (26-nov-2026): va al RCE y no se guarda aquí. `pid`: el paciente
   * que tenía a la vista al abrir el editor («» si no se sabe); Django rechaza si la cama ya es de otro o si falta.
   */
  guardarHistoria(correo: string, cama: number, texto: string, pid: string): Promise<Resultado<{ historia: HistoriaEntrega }>>;
  /** 6-dic-2026: exámenes de UN episodio del RCE (por su pid, nunca por cama). No se guardan en el teléfono. */
  leerExamenes(pid: string): Promise<Resultado<{ tomas: readonly TomaExamen[]; estado?: string }>>;
  /** 📋 Pautas IAAS (7-dic-2026): exigen el PASE del login de Supervisión o Coordinación (el candado está en el servidor). */
  pautaGuardar(pase: string, registro: RegistroPauta): Promise<Resultado<{ id: string; cumple?: string; repetida?: boolean }>>;
  pautaListar(pase: string, mes: string): Promise<Resultado<{ mes: string; items: readonly PautaAplicada[]; servicio?: string }>>;
  pautaAnular(pase: string, id: string): Promise<Resultado<{ id: string }>>;
  /** 🛡️ Auditoría (9-dic-2026): solo administradores, con el pase del login. */
  auditoriaLeer(pase: string): Promise<Resultado<DatosAuditoria>>;
}

// ---------------------------------------------------------------------------
// HTTP
// ---------------------------------------------------------------------------

export interface ConfigHttp extends ConfigRemota {
  /**
   * La direccion, o una funcion que la da en cada pedido (`servidor.json` puede cambiarla sin recargar). `null`: no hay
   * a quien hablarle (sin enlace y `servidor.json` dice «enlace»): se responde FALTA_ENLACE y no sale ninguna peticion.
   */
  readonly url: string | (() => string | null);
  readonly timeoutMs?: number;
}

type Obj = Record<string, unknown>;

/** Este equipo no tiene enlace y `servidor.json` no eligio Django: hay que conectarlo. */
export const FALTA_ENLACE = "FALTA_ENLACE";
/** `servidor.json` cambio de servidor mientras se respondia: ese ingreso era del anterior y no vale aqui. */
export const SERVIDOR_CAMBIO = "SERVIDOR_CAMBIO";
/** Van sin la sesion: son para entrar. */
const SIN_SESION: readonly unknown[] = ["login", "definirPin", "pedirCodigo", "definirConCodigo", "opcionesIngresoHuella", "ingresarHuella", "respaldoLeer", "respaldoRun"];
const rechazaLlave = (r: Obj): boolean => r["error"] === "PUERTA_CERRADA" || r["error"] === "TOKEN_INVALIDO";

/**
 * Como llegan las peticiones al servidor. Por HTTP (la app servida desde otro sitio) o por
 * `google.script.run` (la app servida por el mismo Apps Script). Las reglas son las mismas.
 */
export interface Transporte {
  post(cuerpo: Obj): Promise<Obj>;
  get(params: Record<string, string>): Promise<Obj>;
  /** A que direccion iria una peticion ahora. Sin esto, es siempre la misma. */
  destino?(): string | null;
}

export function crearApiHttp(cfg: ConfigHttp, fetchImpl: typeof fetch = fetch): ClienteApi {
  const timeoutMs = cfg.timeoutMs ?? 20_000;
  const direccion = (): string | null => (typeof cfg.url === "function" ? cfg.url() : cfg.url);
  /** Direcciones de Django que no atienden sin llave (MOVIL_SIN_LLAVE apagado) y si con la de este enlace. */
  const pideLlave = new Set<string>();
  /** Direcciones de Django que no leen por POST (sin la sesion exigida). */
  const soloGet = new Set<string>();

  /**
   * Una peticion a la direccion vigente, que se lee UNA vez: asi un cambio de `servidor.json` a mitad de camino no manda
   * al Apps Script algo armado para Django. A Django se le prueba primero SIN la llave del enlace (es la de Google y no
   * tiene por que conocerla); si todavia la exige, se repite con ella. Rechaza antes de escribir nada.
   */
  async function enviar<T extends Obj>(datos: T, hacer: (url: string, datos: T) => Promise<Obj>): Promise<Obj> {
    const url = direccion();
    // Sin llave solo se le habla a Django: nunca una peticion con la llave vacia al Apps Script.
    if (url === null || (!cfg.appToken && !cfg.admiteSinLlave?.(url))) return { ok: false, error: FALTA_ENLACE };
    if (!cfg.appToken || datos["token"] !== cfg.appToken || !cfg.admiteSinLlave?.(url)) return hacer(url, datos);
    const { token: _llave, ...resto } = datos;
    void _llave;
    const pelado = resto as unknown as T;
    const [primero, segundo] = pideLlave.has(url) ? [datos, pelado] : [pelado, datos];
    const r = await hacer(url, primero);
    if (!rechazaLlave(r)) return r;
    const r2 = await hacer(url, segundo);
    if (rechazaLlave(r2) || r2["error"] === "SIN_CONEXION") return r2;
    if (segundo === datos) pideLlave.add(url);
    else pideLlave.delete(url);
    return r2;
  }

  async function pedir(init: (signal: AbortSignal) => Promise<Response>): Promise<Obj> {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await init(ctrl.signal);
      const texto = await res.text();
      try {
        return JSON.parse(texto) as Obj;
      } catch {
        // Llego una pagina (inicio de sesion de Google, «pagina no encontrada»…) en vez de datos:
        // hay red, pero la direccion no es la de la app o la implementacion no es publica.
        return { ok: false, error: "RESPUESTA_NO_ES_LA_APP" };
      }
    } catch {
      return { ok: false, error: "SIN_CONEXION" };
    } finally {
      clearTimeout(t);
    }
  }

  const post = (cuerpo: Obj): Promise<Obj> =>
    enviar(cuerpo, (url, datos) => pedir((signal) =>
      fetchImpl(url, {
        signal,
        method: "POST",
        headers: { "Content-Type": "text/plain;charset=utf-8" },
        body: JSON.stringify(datos),
        redirect: "follow"
      })
    ));

  const porUrl = (params: Record<string, string>): Promise<Obj> =>
    enviar(params, (url, datos) => pedir((signal) => fetchImpl(`${url}?${new URLSearchParams(datos).toString()}`, { redirect: "follow", signal })));

  /**
   * Una lectura de la app va a Django por POST, para que la sesion no quede en la URL (ni en el registro de accesos del
   * hosting). Si no la atiende asi (sin la sesion exigida), y siempre contra el Apps Script, por GET. Lo de
   * estacion va a Django solo por POST: su llave no puede quedar en la URL.
   */
  async function get(params: Record<string, string>): Promise<Obj> {
    const url = direccion();
    const { recurso, ...resto } = params;
    if (url === null || !cfg.admiteSinLlave?.(url) || (soloGet.has(url) && recurso !== "referencia")) return porUrl(params);
    if (recurso === "referencia") return post({ ...resto, accion: "leerReferencia" });
    const r = await post({ ...resto, accion: recurso === "dotacion" ? "dotacion" : "leer" });
    if (r["error"] !== "ACCION_DESCONOCIDA") return r;
    soloGet.add(url);
    // Si la direccion cambio mientras tanto, estos datos (la sesion) son de la anterior.
    return direccion() === url ? porUrl(params) : { ok: false, error: SERVIDOR_CAMBIO };
  }

  return crearApiRemota({ post, get, destino: direccion }, cfg);
}

export interface HuellasLlaves {
  readonly huellaApp?: string;
  readonly huellaEstacion?: string;
}

/**
 * Registro de llaves: no lleva token, porque el primer PC aun no tiene ninguna. El servidor lo
 * acepta solo mientras el registro esta abierto desde el editor (15 minutos).
 */
export async function registrarLlavesPor(t: Transporte, huellas: HuellasLlaves): Promise<{ ok: boolean; error?: string }> {
  const r = await t.post({ accion: "registrarLlaves", ...huellas });
  return r["ok"] === true ? { ok: true } : { ok: false, error: typeof r["error"] === "string" ? (r["error"] as string) : "ERROR_DESCONOCIDO" };
}

export interface ConfigRemota {
  /** La llave del enlace, o null en un telefono que entro sin enlace (solo Django): no se manda ninguna. */
  readonly appToken: string | null;
  /** La llave de estacion, o cual corresponde a esa direccion: la de Google no va a Django ni al reves. */
  readonly stationToken: string | null | ((destino: string | null) => string | null);
  /** ¿Esa direccion puede atender a la app sin llave (Django con MOVIL_SIN_LLAVE)? Nunca el Apps Script. */
  readonly admiteSinLlave?: (url: string) => boolean;
  /** La sesion guardada en el equipo al arrancar. */
  readonly sesionInicial?: EstadoSesionServidor;
  /** Se llama cada vez que cambia la sesion, para guardarla en el equipo. */
  readonly alCambiarSesion?: (estado: EstadoSesionServidor, anterior: EstadoSesionServidor) => void;
  /** El servidor dijo que la sesion de este equipo no vale (vencio, la cerraron o falta): hay que volver a entrar. */
  readonly alRechazarSesion?: () => void;
  readonly ahora?: () => number;
}

const paseDe = (r: Obj): { pase?: string; paseVence?: string } =>
  typeof r["pase"] === "string" ? { pase: r["pase"], paseVence: String(r["paseVence"] ?? "") } : {};
const llavesDe = (x: unknown): readonly LlaveHuella[] =>
  (Array.isArray(x) ? (x as Partial<LlaveHuella>[]) : [])
    .filter((l) => typeof l === "object" && l !== null && typeof l.id === "number" && typeof l.credencial === "string")
    .map((l) => ({ id: l.id!, credencial: l.credencial!, equipo: String(l.equipo ?? ""), copiable: l.copiable === true, creada: String(l.creada ?? ""), ultimoUso: String(l.ultimoUso ?? "") }));
/** Lo que manda el servidor en `coordPendiente`, revisado: tres números de dos cifras distintos y un id entero. */
export const solicitudDe = (x: unknown): SolicitudCoordinacion | null => {
  if (typeof x !== "object" || x === null) return null;
  const o = x as Record<string, unknown>;
  const numeros = Array.isArray(o["numeros"]) ? (o["numeros"] as unknown[]).filter((n): n is string => typeof n === "string" && /^[1-9][0-9]$/.test(n)) : [];
  if (!Number.isInteger(o["id"]) || (o["id"] as number) <= 0 || numeros.length !== 3 || new Set(numeros).size !== 3) return null;
  const llaves = Array.isArray(o["llaves"]) ? (o["llaves"] as unknown[]).filter((x): x is string => typeof x === "string" && /^[A-Za-z0-9_-]{1,1400}$/.test(x)) : [];
  return { id: o["id"] as number, numeros, segundos: Number.isFinite(o["segundos"]) ? Math.max(0, o["segundos"] as number) : 0, llaves };
};
const huellasDe = (x: unknown): HuellasDelServidor | null => {
  const h = x as Obj | null | undefined;
  return h && typeof h === "object" && typeof h["rpId"] === "string" ? { rpId: h["rpId"], llaves: llavesDe(h["llaves"]) } : null;
};

/** El cliente de la API sobre cualquier transporte. Los tokens viajan en cada peticion. */
export function crearApiRemota(t: Transporte, cfg: ConfigRemota): ClienteApi {
  // 8-dic-2026: el servidor antiguo, dado de baja, responde SERVIDOR_MUDADO con el enlace del nuevo (datos/mudanza.ts).
  const vigilar = (r: Obj): Obj => {
    if (r["error"] === ERROR_MUDADO && typeof r["enlace"] === "string") anotarMudanza(r["enlace"] as string);
    else if (r["ok"] === true && useMudanza.getState().enlace) olvidarMudanza();   // ya está en el servidor bueno
    return r;
  };
  const errorDe = (r: Obj): string => (typeof r["error"] === "string" ? (r["error"] as string) : "ERROR_DESCONOCIDO");
  const reloj = cfg.ahora ?? Date.now;
  const llave: { token?: string } = cfg.appToken ? { token: cfg.appToken } : {};
  let estado: EstadoSesionServidor = {
    emite: cfg.sesionInicial?.emite === true,
    sesion: sesionValida(cfg.sesionInicial?.sesion) ? cfg.sesionInicial.sesion : null,
    ...(typeof cfg.sesionInicial?.desfase === "number" ? { desfase: cfg.sesionInicial.desfase } : {})
  };
  const cambiar = (cambios: Partial<EstadoSesionServidor>): void => {
    const anterior = estado;
    estado = { ...estado, ...cambios };
    cfg.alCambiarSesion?.(estado, anterior);
  };
  /** Con cada respuesta que trae la hora del servidor se corrige el desfase (solo importa si este servidor emite sesiones). */
  const ajustarReloj = (r: Obj): void => {
    const hora = typeof r["servidorEn"] === "string" ? Date.parse(r["servidorEn"]) : NaN;
    if (!estado.sesion || !Number.isFinite(hora)) return;
    const desfase = hora - reloj();
    if (Math.abs(desfase - (estado.desfase ?? 0)) > 60_000) cambiar({ desfase });
  };
  // La sesion va con la llave de la app, nunca con la de estacion. Si ya vencio lo dice el servidor, no el reloj de este
  // equipo: uno adelantado dejaba a todos afuera.
  const destino = (): string | null => (t.destino ? t.destino() : "");
  const sesionAqui = (): SesionServidor | null => {
    const s = estado.sesion;
    return s && (s.url === undefined || s.url === destino()) ? s : null;
  };
  const llaveEstacion = (): string | null => (typeof cfg.stationToken === "function" ? cfg.stationToken(destino()) : cfg.stationToken);
  const tokenVigente = (): string | undefined => sesionAqui()?.token;
  const conSesion = <T extends Obj>(x: T): T => {
    const sesion = tokenVigente();
    return sesion && x["token"] === llave.token ? { ...x, sesion } : x;
  };
  const post = async (cuerpo: Obj): Promise<Obj> =>
    vigilar(await t.post(SIN_SESION.includes(cuerpo["accion"]) ? cuerpo : conSesion(cuerpo)));
  const sesionRechazada = (): void => {
    cambiar({ emite: true, sesion: null });
    cfg.alRechazarSesion?.();
  };
  const get = async (params: Record<string, string>): Promise<Obj> => {
    const aqui = destino();
    const enviados = conSesion(params);
    const r = vigilar(await t.get(enviados));
    if (enviados["sesion"] !== undefined && enviados["sesion"] === tokenVigente() && aqui === destino()) ajustarReloj(r);
    // Una lectura no firma nada: si responde SESION_INVALIDA, la sesion no vale (en un POST podria ser otro autor). Si
    // mientras tanto alguien entro, la respuesta es de la sesion anterior y no cuenta.
    if (r["error"] === "SESION_INVALIDA" && enviados["sesion"] === tokenVigente() && aqui === destino()) sesionRechazada();
    return r;
  };

  /** Una acción que solo existe en Django. */
  const aDjango = async (cuerpo: Obj, para?: string): Promise<Obj> => {
    const aqui = destino();
    if (para !== undefined && para !== aqui) return { ok: false, error: SERVIDOR_CAMBIO };
    if (!aqui || !cfg.admiteSinLlave?.(aqui)) return { ok: false, error: "ACCION_DESCONOCIDA" };
    return post({ ...llave, ...cuerpo });
  };
  const soloDjango = async (cuerpo: Obj): Promise<{ ok: boolean; error?: string }> => {
    const r = await aDjango(cuerpo);
    return r["ok"] === true ? { ok: true } : { ok: false, error: errorDe(r) };
  };

  /** Lo que respondio un ingreso (con contrasena o con huella) pedido a `aqui`: si trae sesion, pasa a ser la de este equipo. */
  const adoptarIngreso = (r: Obj, aqui: string | null, pedido: string): ResultadoLogin => {
    if (aqui !== destino()) return { ok: false, error: SERVIDOR_CAMBIO };
    if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
    const quien = String(r["correo"] ?? pedido);
    const huella = huellasDe(r["huella"]);
    // Pase de Supervisión/Coordinación (Apps Script de Diego); Django puede no entregarlo.
    const extra = { ...paseDe(r), ...(huella ? { huella } : {}) };
    const sesion = { correo: quien.trim().toLowerCase(), token: r["sesion"], vence: r["vence"], ...(aqui ? { url: aqui } : {}) };
    if (sesionValida(sesion)) {
      cambiar({ emite: true, sesion });
      return { ok: true, correo: quien, sesion, ...extra };
    }
    // Un servidor sin sesiones (el Apps Script de hoy): no se manda la de otra persona.
    if (estado.sesion) cambiar({ emite: estado.emite, sesion: null });
    return { ok: true, correo: quien, ...extra };
  };
  const equiposDe = (r: Obj): readonly PcDeRespaldo[] =>
    (Array.isArray(r["equipos"]) ? (r["equipos"] as Obj[]) : []).filter((e) => typeof e["id"] === "number")
      .map((e) => ({ id: e["id"] as number, nombre: String(e["nombre"] ?? ""), dadoPor: String(e["dadoPor"] ?? ""), creado: String(e["creado"] ?? ""), ultimoUso: String(e["ultimoUso"] ?? "") }));
  const pedidoHuella = (r: Obj): Resultado<PedidoHuella> =>
    r["ok"] !== true ? { ok: false, error: errorDe(r) }
    : typeof r["flujo"] === "string" && typeof r["opciones"] === "object" && r["opciones"] !== null
      ? { ok: true, flujo: r["flujo"], opciones: r["opciones"] as Obj }
      : { ok: false, error: "ERROR_DESCONOCIDO" };

  return {
    local: false,

    necesitaPin(correo, ahora = reloj()) {
      const s = estado.sesion;
      return estado.emite && !(s && s.correo === correo.trim().toLowerCase() && Date.parse(s.vence) > ahora + (estado.desfase ?? 0));
    },

    olvidarSesion(opciones = {}) {
      cambiar({ emite: opciones.tambienEmite ? false : estado.emite, sesion: null, ...(opciones.tambienEmite ? { desfase: 0 } : {}) });
    },

    async cerrarSesion(otra) {
      const s = otra ?? estado.sesion;
      if (!otra && s) cambiar({ sesion: null });
      const aqui = destino();
      if (!s || !aqui || s.url !== aqui || !cfg.admiteSinLlave?.(aqui)) return;
      await t.post({ ...llave, accion: "cerrarSesion", sesion: s.token });
    },

    correoSesion: () => sesionAqui()?.correo ?? null,
    destino,

    async login(correo, pin, para) {
      const aqui = destino();
      if (para !== undefined && para !== aqui) return { ok: false, error: SERVIDOR_CAMBIO };
      const r = await post({ ...llave, accion: "login", correo, pin });
      return adoptarIngreso(r, aqui, correo);
    },

    async entradaHuella(correo) {
      const r = await post({ ...llave, accion: "entradaHuella", correo });
      return r["ok"] === true ? { ok: true } : { ok: false, error: errorDe(r) };
    },

    async reportarError(correo, detalle) {
      const r = await post({ ...llave, accion: "errorCelular", correo, detalle: String(detalle).slice(0, 200) });
      return r["ok"] === true ? { ok: true } : { ok: false, error: errorDe(r) };
    },

    async definirPin(correo, pinActual, pinNuevo) {
      const r = await post({ ...llave, accion: "definirPin", correo, pinActual, pinNuevo });
      return r["ok"] === true ? { ok: true } : { ok: false, error: errorDe(r) };
    },

    pedirCodigo: (correo) => soloDjango({ accion: "pedirCodigo", correo }),
    definirConCodigo: (correo, codigo, pinNuevo) => soloDjango({ accion: "definirConCodigo", correo, codigo, pinNuevo }),

    huellaOpciones: async (pin) => pedidoHuella(await aDjango({ accion: "opcionesRegistroHuella", pin })),
    huellaOpcionesIngreso: async () => pedidoHuella(await aDjango({ accion: "opcionesIngresoHuella" })),

    async huellaRegistrar(flujo, respuesta, equipo) {
      const r = await aDjango({ accion: "registrarHuella", flujo, respuesta, equipo });
      const llaveNueva = llavesDe([r["llave"]])[0];
      return r["ok"] === true && llaveNueva ? { ok: true, llave: llaveNueva } : { ok: false, error: errorDe(r) };
    },

    async huellaIngresar(flujo, respuesta, para) {
      const aqui = destino();
      if (para !== aqui) return { ok: false, error: SERVIDOR_CAMBIO };
      const r = await aDjango({ accion: "ingresarHuella", flujo, respuesta });
      // Esta accion siempre trae sesion: sin ella no hay a quien creerle.
      if (r["ok"] === true && typeof r["sesion"] !== "string") return { ok: false, error: "ERROR_DESCONOCIDO" };
      return adoptarIngreso(r, aqui, "");
    },

    async huellasListar() {
      const r = await aDjango({ accion: "listarHuellas" });
      const huellas = huellasDe(r);
      return r["ok"] === true && huellas ? { ok: true, ...huellas } : { ok: false, error: errorDe(r) };
    },

    async huellaQuitar(id) {
      const r = await aDjango({ accion: "quitarHuella", id });
      return r["ok"] === true ? { ok: true, llaves: llavesDe(r["llaves"]), ...paseDe(r) } : { ok: false, error: errorDe(r) };
    },

    async coordPendiente() {
      const r = await aDjango({ accion: "coordPendiente" });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      return { ok: true, solicitud: solicitudDe(r["solicitud"]), ...(r["aviso"] === "SIN_HUELLA" ? { aviso: "SIN_HUELLA" } : {}) };
    },
    coordOpcionesHuella: async (id) => pedidoHuella(await aDjango({ accion: "coordOpcionesHuella", id })),
    async coordAprobar(id, datos) {
      const r = await aDjango({ accion: "coordAprobar", id, ...datos });
      return r["ok"] === true ? { ok: true } : { ok: false, error: errorDe(r) };
    },
    async coordRechazar(id) {
      const r = await aDjango({ accion: "coordRechazar", id });
      return r["ok"] === true ? { ok: true } : { ok: false, error: errorDe(r) };
    },
    async respaldoAutorizar(pin, nombre) {
      const r = await aDjango({ accion: "respaldoAutorizar", pin, nombre });
      return r["ok"] === true && typeof r["permiso"] === "string" ? { ok: true, permiso: r["permiso"], id: Number(r["id"]), nombre: String(r["nombre"] ?? nombre) } : { ok: false, error: errorDe(r) };
    },
    async respaldoListar() {
      const r = await aDjango({ accion: "respaldoListar" });
      return r["ok"] === true ? { ok: true, equipos: equiposDe(r) } : { ok: false, error: errorDe(r) };
    },
    async respaldoQuitar(id) {
      const r = await aDjango({ accion: "respaldoQuitar", id });
      return r["ok"] === true ? { ok: true, equipos: equiposDe(r) } : { ok: false, error: errorDe(r) };
    },
    async respaldoLeer(permiso, desde, para) {
      const r = await aDjango({ accion: "respaldoLeer", permiso, ...(desde ? { desde } : {}) }, para);
      if (r["ok"] !== true || !Array.isArray(r["episodios"]) || !Array.isArray(r["apk"])) return { ok: false, error: errorDe(r) };
      return { ok: true, datos: { episodios: r["episodios"], apk: r["apk"], servidorEn: String(r["servidorEn"] ?? ""), epoca: typeof r["epoca"] === "string" ? r["epoca"] : "" } };
    },
    async respaldoRun(permiso, episodios, para) {
      const r = await aDjango({ accion: "respaldoRun", permiso, episodios }, para);
      if (r["ok"] !== true || !Array.isArray(r["runs"])) return { ok: false, error: errorDe(r) };
      return { ok: true, runs: new Map((r["runs"] as Obj[]).filter((x) => typeof x["episodioId"] === "string" && typeof x["pid"] === "string" && typeof x["rut"] === "string").map((x) => [x["episodioId"] as string, { pid: x["pid"] as string, rut: x["rut"] as string }])) };
    },

    async leerDotacion() {
      const r = await get({ ...llave, recurso: "dotacion" });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      // Un Codigo.gs anterior no conoce este recurso y responde otra cosa: no es una lista vacia.
      if (!Array.isArray(r["dotacion"])) return { ok: false, error: "SERVIDOR_SIN_DOTACION" };
      return { ok: true, dotacion: r["dotacion"] as unknown[], ...(r["parcial"] === true ? { parcial: true } : {}) };
    },

    async registrarLlaves(huellas) {
      return registrarLlavesPor(t, huellas);
    },

    async sincronizar(lote) {
      const r = await post({ ...llave, accion: "sincronizar", ...lote });
      if (r["ok"] === true) {
        const rce = r["rce"] as { estado?: unknown } | undefined;
        return { ok: true, servidorEn: String(r["servidorEn"] ?? ""), ...(rce && typeof rce.estado === "string" ? { rce: { estado: rce.estado } } : {}) };
      }
      const llaves = Array.isArray(r["llaves"]) ? (r["llaves"] as string[]) : undefined;
      return llaves ? { ok: false, error: errorDe(r), llaves } : { ok: false, error: errorDe(r) };
    },

    async leer(desde) {
      const r = await get({ ...llave, ...(desde ? { desde } : {}) });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      const arr = (k: string): readonly unknown[] => (Array.isArray(r[k]) ? (r[k] as unknown[]) : []);
      return {
        ok: true,
        datos: {
          episodios: arr("episodios"),
          controles: arr("controles"),
          eventos: arr("eventos"),
          apk: arr("apk"),
          servidorEn: String(r["servidorEn"] ?? ""),
          epoca: typeof r["epoca"] === "string" ? r["epoca"] : "",
          borrados: arr("borrados").map(String),
          reasignados: arr("reasignados")
            .filter((x): x is Record<string, unknown> => typeof x === "object" && x !== null && typeof (x as Record<string, unknown>)["de"] === "string" && typeof (x as Record<string, unknown>)["a"] === "string")
            .map((x) => ({ de: String(x["de"]), a: String(x["a"]) }))
        }
      };
    },

    async leerExamenes(pid) {
      const r = await post({ ...llave, accion: "examenes", pid });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      const or = (x: unknown): TomaExamen["origen"] => (x === "pegado" || x === "evolucion" ? x : "lab");
      const tomas: TomaExamen[] = Array.isArray(r["tomas"])
        ? (r["tomas"] as Obj[]).filter((t) => typeof t["fecha"] === "string" && /^\d{4}-\d{2}-\d{2}$/.test(t["fecha"] as string)).map((t) => {
            const v: Record<string, number> = {};
            const vv = (t["v"] ?? {}) as Obj;
            for (const [k, x] of Object.entries(vv)) if (typeof x === "number" && Number.isFinite(x)) v[k] = x;
            return { fecha: String(t["fecha"]), hora: typeof t["hora"] === "string" ? t["hora"].slice(0, 5) : "", origen: or(t["origen"]), v };
          })
        : [];
      return { ok: true, tomas, ...(typeof r["estado"] === "string" ? { estado: r["estado"] } : {}) };
    },

    async pautaGuardar(pase, registro) {
      const r = await post({ ...llave, accion: "pautaGuardar", pase, registro });
      return r["ok"] === true ? { ok: true, id: String(r["id"] ?? registro.id), ...(typeof r["cumple"] === "string" ? { cumple: r["cumple"] as string } : {}), ...(r["repetida"] === true ? { repetida: true } : {}) } : { ok: false, error: errorDe(r) };
    },

    async pautaListar(pase, mes) {
      const r = await post({ ...llave, accion: "pautaListar", pase, mes });
      return r["ok"] === true ? { ok: true, mes: String(r["mes"] ?? mes), items: Array.isArray(r["items"]) ? (r["items"] as PautaAplicada[]) : [], ...(typeof r["servicio"] === "string" ? { servicio: r["servicio"] as string } : {}) } : { ok: false, error: errorDe(r) };
    },

    async pautaAnular(pase, id) {
      const r = await post({ ...llave, accion: "pautaAnular", pase, id });
      return r["ok"] === true ? { ok: true, id } : { ok: false, error: errorDe(r) };
    },

    async auditoriaLeer(pase) {
      const r = await post({ ...llave, accion: "auditoriaLeer", pase });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      const l = <T,>(k: string): readonly T[] => (Array.isArray(r[k]) ? (r[k] as T[]) : []);
      return { ok: true, dias: Number(r["dias"] ?? 7), generado: String(r["generado"] ?? ""), noLlego: l("noLlego"), vinculo: l("vinculo"), enEspera: l("enEspera"),
        identidad: l("identidad"), claves: l("claves"), cambios: l("cambios"), vm: l("vm"), registro: l("registro") };
    },

    async tens(correo, cuerpo) {
      const s = sesionAqui();
      // Sin sesion de esta persona no se manda nada; si no hay ninguna, se le pide entrar de nuevo.
      if (s === null) cfg.alRechazarSesion?.();
      if (s === null || s.correo !== correo.trim().toLowerCase()) return { ok: false, error: "SESION_INVALIDA" };
      const r = await aDjango({ ...cuerpo });
      // Sin autor en el cuerpo, SESION_INVALIDA solo puede ser la sesion (como en una lectura).
      if (r["error"] === "SESION_INVALIDA" && s.token === tokenVigente()) sesionRechazada();
      return r;
    },

    async leerHistorias(camas) {
      const r = await post({ ...llave, accion: "historias", camas });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      const lista = Array.isArray(r["historias"]) ? (r["historias"] as Record<string, unknown>[]) : [];
      const pacientes = Array.isArray(r["pacientes"])
        ? (r["pacientes"] as Record<string, unknown>[])
            .filter((p) => Number.isFinite(Number(p["cama"])) && ((typeof p["nombre"] === "string" && p["nombre"]) || typeof p["rut"] === "string"))
            .map((p): PacienteRce => {
              const rut = typeof p["rut"] === "string" && /^\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]$/.test(p["rut"].trim()) ? p["rut"].trim() : "";
              return { cama: Number(p["cama"]), nombre: String(p["nombre"] ?? "").slice(0, 80), edad: Number.isFinite(Number(p["edad"])) && p["edad"] !== "" && p["edad"] !== null ? Number(p["edad"]) : null, ...(rut ? { rut } : {}),
                ...(typeof p["diagnostico"] === "string" && p["diagnostico"] ? { diagnostico: p["diagnostico"].slice(0, 160) } : {}) };
            })
        : [];
      const en = r["enlaces"] as Record<string, unknown> | undefined;
      const url = (u: unknown): string => (typeof u === "string" && /^https?:\/\/\S{3,300}$/.test(u.trim()) ? u.trim() : "");
      const enlaces: EnlacesRce | null = en && (url(en["synapse"]) || url(en["lis"])) ? { synapse: url(en["synapse"]), lis: url(en["lis"]) } : null;
      const txt = (x: unknown, n: number): string => (typeof x === "string" ? x.slice(0, n) : "");
      const censo: CamaCensoRce[] = Array.isArray(r["censo"])
        ? (r["censo"] as Obj[]).filter((c) => Number.isFinite(Number(c["cama"]))).map((c) => (c["ocupada"] === true && typeof c["pid"] === "string"
          ? { cama: Number(c["cama"]), ocupada: true, pid: txt(c["pid"], 64), ingreso: txt(c["ingreso"], 16), va: txt(c["va"], 12), calibre: txt(c["calibre"], 6), cm: txt(c["cm"], 6),
              vaDesde: txt(c["vaDesde"], 16), sexo: txt(c["sexo"], 1), talla: Number(c["talla"]) || null, edad: Number.isFinite(Number(c["edad"])) && c["edad"] !== null ? Number(c["edad"]) : null,
              residente: /^R\d{1,2}$/.test(txt(c["residente"], 3)) ? txt(c["residente"], 3) : "",
              ...(typeof c["faltaRut"] === "boolean" ? { faltaRut: c["faltaRut"] } : {}),
              filtros: (() => { const f = (c["filtros"] ?? {}) as Obj; const d = (x: unknown): string => (typeof x === "string" && /^\d{4}-\d{2}-\d{2}$/.test(x) ? x : ""); return { hme: d(f["hme"]), tc: d(f["tc"]), hepa: d(f["hepa"]) }; })() }
          : { cama: Number(c["cama"]), ocupada: false }))
        : [];
      return {
        ok: true,
        ...(typeof r["estado"] === "string" ? { estado: r["estado"] } : {}),
        ...(pacientes.length ? { pacientes } : {}),
        ...(enlaces ? { enlaces } : {}),
        ...(censo.length ? { censo } : {}),
        historias: lista
          .filter((h) => typeof h["texto"] === "string" && Number.isFinite(Number(h["cama"])))
          .map((h) => ({
            cama: Number(h["cama"]), texto: String(h["texto"]).slice(0, 6000), firma: String(h["firma"] ?? ""), fecha: String(h["fecha"] ?? ""),
            pendientes: Array.isArray(h["pendientes"]) ? (h["pendientes"] as unknown[]).map(String).slice(0, 8) : [],
            plan: typeof h["plan"] === "string" ? h["plan"].slice(0, 400) : ""
          }))
      };
    },

    async ubicarEquipos(correo, movimientos) {
      const r = await post({ ...llave, accion: "ubicarEquipos", correo, movimientos });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      return { ok: true, movidos: Number(r["movidos"]) || 0, avisos: Array.isArray(r["avisos"]) ? (r["avisos"] as unknown[]).map(String) : [] };
    },
    async ingresoRce(correo, datos) {
      const r = await post({ ...llave, accion: "ingresoRce", correo, datos });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      const p = (r["paciente"] ?? {}) as Obj;
      return { ok: true, estado: String(r["estado"] ?? ""), pid: String(r["pid"] ?? ""), paciente: { cama: Number(p["cama"]) || datos.cama, nombre: String(p["nombre"] ?? ""), edad: Number(p["edad"]) || null, ...(p["rut"] ? { rut: String(p["rut"]) } : {}) }, avisos: Array.isArray(r["avisos"]) ? (r["avisos"] as unknown[]).map(String) : [] };
    },
    async altaEquipo(correo, nombre, categoria, modelo) {
      const r = await post({ ...llave, accion: "altaEquipo", correo, nombre, categoria, modelo });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      return { ok: true, estado: String(r["estado"] ?? ""), ubicacion: String(r["ubicacion"] ?? "") };
    },
    async egresoRce(correo, cama, pid, destino) {
      const r = await post({ ...llave, accion: "egresoRce", correo, cama, pid, destino });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      return { ok: true, estado: String(r["estado"] ?? "") };
    },
    async fichaEquipo(correo, equipo, cambios) {
      const r = await post({ ...llave, accion: "fichaEquipo", correo, equipo, ...(cambios.serie !== undefined ? { serie: cambios.serie } : {}), confirmar: cambios.confirmar === true });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      return { ok: true, serie: String(r["serie"] ?? ""), confirmado: r["confirmado"] === true };
    },
    async guardarHistoria(correo, cama, texto, pid) {
      const r = await post({ ...llave, accion: "guardarHistoria", correo, cama, texto, ...(pid ? { pid } : {}) });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      return { ok: true, historia: { cama: Number(r["cama"]) || cama, texto: String(r["texto"] ?? ""), firma: String(r["firma"] ?? ""), fecha: String(r["fecha"] ?? "") } };
    },
    async informarMisCamas(correo, camas) {
      const r = await post({ ...llave, accion: "misCamas", correo, camas: [...camas] });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      return { ok: true, firma: String(r["firma"] ?? ""), turno: String(r["turno"] ?? "") };
    },
    async leerInventario() {
      const r = await post({ ...llave, accion: "inventario" });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      const lista = Array.isArray(r["equipos"]) ? (r["equipos"] as Obj[]) : [];
      return {
        ok: true,
        ...(typeof r["estado"] === "string" ? { estado: r["estado"] } : {}),
        equipos: lista.filter((e) => typeof e["nombre"] === "string" && e["nombre"]).map((e): EquipoRce => ({
          nombre: String(e["nombre"]).slice(0, 40), categoria: String(e["categoria"] ?? "VM"), ubicacion: String(e["ubicacion"] ?? "BODEGA"),
          cama: Number.isFinite(Number(e["cama"])) && e["cama"] !== null ? Number(e["cama"]) : null, enUso: e["enUso"] === true, estado: String(e["estado"] ?? ""),
          detalle: String(e["detalle"] ?? "").slice(0, 40), serie: String(e["serie"] ?? "").slice(0, 40), marca: String(e["marca"] ?? "").slice(0, 40), modelo: String(e["modelo"] ?? "").slice(0, 40)
        }))
      };
    },

    async leerReferencias() {
      const estacion = llaveEstacion();
      if (!estacion) return { ok: false, error: "SIN_TOKEN_ESTACION" };
      const r = await get({ recurso: "referencia", token: estacion });
      if (r["ok"] !== true) return { ok: false, error: errorDe(r) };
      const filas = Array.isArray(r["referencias"]) ? (r["referencias"] as Obj[]) : [];
      const referencias = filas
        .filter((f) => typeof f["episodioId"] === "string" && typeof f["dato"] === "string")
        .map((f): ReferenciaNube => ({
          episodioId: String(f["episodioId"]),
          registradoEn: typeof f["registradoEn"] === "string" ? f["registradoEn"] : "",
          dato: String(f["dato"])
        }));
      return { ok: true, referencias };
    },

    async guardarReferencias(referencias) {
      const estacion = llaveEstacion();
      if (!estacion) return { ok: false, error: "SIN_TOKEN_ESTACION" };
      const r = await post({ token: estacion, accion: "guardarReferencia", referencias });
      return r["ok"] === true ? { ok: true } : { ok: false, error: errorDe(r) };
    },

    async purgarReferencias(episodioIds) {
      const estacion = llaveEstacion();
      if (!estacion) return { ok: false, error: "SIN_TOKEN_ESTACION" };
      const r = await post({ token: estacion, accion: "purgarReferencia", episodioIds });
      return r["ok"] === true ? { ok: true } : { ok: false, error: errorDe(r) };
    }
  };
}

// ---------------------------------------------------------------------------
// Local (modo demostracion): sin servidor, todo queda en el dispositivo
// ---------------------------------------------------------------------------

/** PIN de la demostracion. En produccion cada profesional define el suyo. */
export const PIN_DEMO = "Kine";

export function crearApiLocal(): ClienteApi {
  const referencias = new Map<string, ReferenciaNube>();
  const pautasDemo: PautaAplicada[] = [];
  const paseDemo = (pase: string): { nombre: string } | null => {
    const prof = pase.startsWith("demo-") ? buscarProfesional(pase.slice(5)) : undefined;
    return prof && (prof.rol === "SUPERVISION" || prof.rol === "COORDINACION") ? { nombre: prof.nombre } : null;
  };
  const adminDemo = (pase: string): boolean => (pase.startsWith("demo-") ? buscarProfesional(pase.slice(5))?.admin === true : false);
  return {
    local: true,
    necesitaPin() {
      return false;
    },
    olvidarSesion() {},
    async cerrarSesion() {},
    correoSesion: () => null,
    destino: () => "",
    async entradaHuella(correo) {
      return buscarProfesional(correo) ? { ok: true } : { ok: false, error: "USUARIO_NO_ENCONTRADO" };
    },
    async reportarError() {
      return { ok: true };
    },
    async login(correo, pin) {
      const prof = buscarProfesional(correo);
      if (!prof) return { ok: false, error: "USUARIO_NO_ENCONTRADO" };
      if (pin.trim().toLowerCase() !== PIN_DEMO.toLowerCase()) return { ok: false, error: "PIN_INCORRECTO" };
      // Demostración: Supervisión y Coordinación reciben un pase como en el servidor real.
      return prof.rol === "SUPERVISION" || prof.rol === "COORDINACION" || prof.admin ? { ok: true, correo, pase: `demo-${prof.correo}`, paseVence: new Date(Date.now() + 12 * 3600_000).toISOString() } : { ok: true, correo };
    },
    async definirPin() {
      return { ok: true };
    },
    async pedirCodigo() {
      return { ok: false, error: "ACCION_DESCONOCIDA" };
    },
    huellaOpciones: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    huellaRegistrar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    huellaOpcionesIngreso: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    huellaIngresar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    huellasListar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    respaldoAutorizar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    respaldoListar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    respaldoQuitar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    respaldoLeer: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    respaldoRun: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    huellaQuitar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    coordPendiente: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    coordOpcionesHuella: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    coordAprobar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    coordRechazar: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),
    async definirConCodigo() {
      return { ok: false, error: "ACCION_DESCONOCIDA" };
    },
    async leerDotacion() {
      return { ok: true, dotacion: DOTACION_DEMO };
    },
    async sincronizar() {
      // Sin servidor: dar por subido. Los datos ya estan en IndexedDB.
      return { ok: true, servidorEn: new Date().toISOString() };
    },
    async leer() {
      return { ok: true, datos: { episodios: [], controles: [], eventos: [], apk: [], servidorEn: new Date().toISOString() } };
    },
    tens: async () => ({ ok: false, error: "ACCION_DESCONOCIDA" }),

    async leerHistorias() {
      // Sin servidor no hay RCE al que pedirle historias.
      return { ok: true, historias: [] };
    },
    async leerExamenes() {
      // Sin servidor no hay exámenes del RCE: solo los gases anotados en el celular.
      return { ok: true, tomas: [] };
    },
    // Pautas IAAS en la demostración: viven solo en la memoria de esta pestaña (mismo candado que el servidor).
    async pautaGuardar(pase, reg) {
      const quien = paseDemo(pase);
      if (!quien) return { ok: false, error: "SESION_PAUTAS" };
      if (pautasDemo.some((x) => x.id === reg.id)) return { ok: true, id: reg.id, repetida: true };
      const p = pautaDe(reg.pagina);
      if (!p) return { ok: false, error: "PAUTA_DESCONOCIDA" };
      const v = cumplePauta(reg.respuestas, p.requisitos.length);
      const cumple = v === null ? "" : v ? "SI" : "NO";
      pautasDemo.push({ id: reg.id, fecha: reg.fecha, registrado: new Date().toISOString(), pagina: reg.pagina, version: VERSION_PCIAAS, aplico: quien.nombre,
        supervisado: reg.supervisado ?? "", estamento: reg.estamento ?? "", cama: reg.cama ? String(reg.cama) : "", paciente: reg.cama ? `CP-${reg.cama}` : "",
        producto: reg.producto ?? "", respuestas: [...reg.respuestas], cumple, observacion: reg.observacion ?? "", anulada: false, origen: "supervision" });
      return { ok: true, id: reg.id, cumple };
    },
    async pautaListar(pase, mes) {
      if (!paseDemo(pase)) return { ok: false, error: "SESION_PAUTAS" };
      return { ok: true, mes, items: pautasDemo.filter((x) => x.fecha.slice(0, 7) === mes), servicio: "UCI Adulto" };
    },
    async auditoriaLeer(pase) {
      if (!adminDemo(pase)) return { ok: false, error: "NO_AUTORIZADO" };
      return { ok: true, ...auditoriaDemo() };
    },
    async pautaAnular(pase, id) {
      if (!paseDemo(pase)) return { ok: false, error: "SESION_PAUTAS" };
      const i = pautasDemo.findIndex((x) => x.id === id);
      if (i < 0) return { ok: false, error: "NO_EXISTE" };
      pautasDemo[i] = { ...pautasDemo[i]!, anulada: true };
      return { ok: true, id };
    },
    async ubicarEquipos(_correo, movimientos) {
      // Sin servidor (demo): se da por hecho; el inventario de ejemplo se ajusta en la pantalla.
      return { ok: true, movidos: movimientos.length, avisos: [] };
    },
    async ingresoRce(_correo, datos) {
      // Sin servidor (demo): no hay RCE; se da por recibido para probar la pantalla.
      return { ok: true, estado: "ingresado", paciente: { cama: datos.cama, nombre: datos.nombre ?? "", edad: datos.edad ?? null, ...(datos.rut ? { rut: datos.rut } : {}) }, avisos: [] };
    },
    async altaEquipo() {
      // Sin servidor (demo): se da por creado.
      return { ok: true, estado: "creado", ubicacion: "BODEGA" };
    },
    async egresoRce() {
      // Sin servidor (demo): no hay RCE.
      return { ok: true, estado: "egresado" };
    },
    async fichaEquipo(_correo, _equipo, cambios) {
      // Sin servidor (demo): se da por guardado.
      return { ok: true, serie: cambios.serie ?? "", confirmado: cambios.confirmar === true };
    },
    async guardarHistoria(_correo, cama, texto) {
      // Sin servidor (demo): se muestra como guardada, sin RCE detrás.
      return { ok: true, historia: { cama, texto: texto.trim(), firma: "DEMO", fecha: new Date().toISOString().slice(0, 10) } };
    },
    async informarMisCamas() {
      // Sin servidor (demo): no hay RCE al que avisar.
      return { ok: true, firma: "", turno: "" };
    },
    async leerInventario() {
      // Sin servidor (demo): un inventario de ejemplo, todo en bodega, para usar la sala igual.
      const b = (nombre: string, categoria: string): EquipoRce => ({ nombre, categoria, ubicacion: "BODEGA", cama: null, enUso: false, estado: "Operativo" });
      return { ok: true, equipos: [
        ...[1, 2, 3, 4].map((n) => b(`Savina ${n}`, "VM")), ...[1, 2, 3, 4, 5, 6].map((n) => b(`Mek ${n}`, "VM")), ...[1, 2, 3].map((n) => b(`Vela ${n}`, "VM")),
        b("Servo U", "VM"), b("PB 1", "VM"), b("PB 2", "VM"), b("V60 Nº1", "VNI"), b("V60 Nº2", "VNI"), b("Airvo 1", "CNAF"), b("Airvo 2", "CNAF"), b("MR850 1", "APOYO")
      ] };
    },
    async leerReferencias() {
      return { ok: true, referencias: [...referencias.values()] };
    },
    async guardarReferencias(lista) {
      for (const r of lista) referencias.set(r.episodioId, r);
      return { ok: true };
    },
    async purgarReferencias(ids) {
      for (const id of ids) referencias.delete(id);
      return { ok: true };
    },
    async registrarLlaves() {
      return { ok: true };
    }
  };
}


/** Auditoría de la demostración: un ejemplo de cada problema, con horas relativas a ahora. */
function auditoriaDemo(): DatosAuditoria {
  const hace = (h: number): string => new Date(Date.now() - h * 3600_000).toISOString();
  const local = (h: number): string => hace(h).slice(0, 16);
  return {
    dias: 7, generado: new Date().toISOString(),
    noLlego: [
      { id: "demo-1", cama: "5", tipo: "CONTROL", evento: "", hora: local(-0.5), firma: "KGB", motivo: "HORA_FUTURA", ts: hace(2) },
      { id: "demo-2", cama: "7", tipo: "EVENTO", evento: "RECONEXION", hora: local(170), firma: "FGU", motivo: "VENCIDO", ts: hace(5) }
    ],
    vinculo: [{ id: "demo-3", cama: "11", tipo: "EVENTO", evento: "DESVINCULACION", hora: local(26), firma: "CMG", motivo: "PACIENTE_YA_NO_ESTA", ts: hace(25) }],
    enEspera: [{ id: "demo-4", cama: "9", tipo: "CONTROL", evento: "", hora: local(1), firma: "DMV", creado: hace(1) }],
    identidad: [],
    claves: [{ ts: hace(3), quien: "natalia.parra@demo.upc" }, { ts: hace(3.01), quien: "natalia.parra@demo.upc" }, { ts: hace(3.02), quien: "natalia.parra@demo.upc" }],
    cambios: [{ ts: hace(20), fuente: "rce", quien: "MCC", accion: "COORD_ANULAR_CONTROL", detalle: "Anula control (duplicado)", entidad: "ctl-123" }],
    vm: [{ cama: "11", episodio: "EP-11", codigo: "DESVINCULACION", fecha: local(30).slice(0, 10), hora: local(30).slice(11, 16), firma: "CMG", estado: "", recibido: hace(30) }],
    registro: [
      { ts: hace(2), fuente: "celular", quien: "", accion: "rce_rechazo", detalle: "1 registro" },
      { ts: hace(3), fuente: "celular", quien: "natalia.parra@demo.upc", accion: "login_fallido", detalle: "" },
      { ts: hace(20), fuente: "rce", quien: "MCC", accion: "COORD_ANULAR_CONTROL", detalle: "Anula control (duplicado)" }
    ]
  };
}
