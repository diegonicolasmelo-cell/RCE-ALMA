/**
 * Entrar con huella o Face ID verificado por el servidor (Django con MOVIL_HUELLA; `servidor/movil/huella.py`). Sin pantalla,
 * para poder probarlo. Adaptado de Kaironda.
 *
 * Es otra cosa que `huella.ts`, que es un candado de este equipo y sigue igual contra el Apps Script: aquí el teléfono firma
 * un desafío y el servidor abre la sesión del turno. La huella y la cara no salen del teléfono.
 *
 * El teléfono confirma que lo desbloqueó alguien registrado en él, no quién: por eso es solo para teléfonos propios y se
 * guarda UNA persona por teléfono.
 */
import { borrarMeta, guardarMeta, leerMeta } from "../datos/db";
import type { BaseLocal } from "../datos/db";
import type { ClienteApi, HuellasDelServidor } from "../datos/api";
import { b64u, desdeB64u } from "./huella";

export const CLAVE_HUELLA_SERVIDOR = "huellaServidor";
export const CLAVE_HUELLA_SERVIDOR_NO = "huellaServidorNo";
export const DIAS_OFERTA = 30;

export interface HuellaServidor {
  readonly correo: string;
  /** Identificador de la llave (base64url). No es la huella. */
  readonly credencial: string;
  readonly rpId: string;
  /** El servidor que la conoce. */
  readonly destino: string | null;
}

// ---------------------------------------------------------------------------
// El aparato
// ---------------------------------------------------------------------------

export interface Aparato { readonly ua: string; readonly movil?: boolean | undefined; readonly toques: number }

export function aparato(): Aparato {
  if (typeof navigator === "undefined") return { ua: "", toques: 0 };
  const datos = (navigator as Navigator & { userAgentData?: { mobile?: boolean } }).userAgentData;
  return { ua: navigator.userAgent, movil: datos?.mobile, toques: navigator.maxTouchPoints || 0 };
}

/** Solo teléfonos. Las tablets y los PC de la unidad son de todos (un iPad se presenta como Mac: lo delata la pantalla táctil). */
export function esTelefono({ ua, movil, toques }: Aparato): boolean {
  if (/iPad/i.test(ua) || (/Macintosh/i.test(ua) && toques > 1)) return false;
  if (/iPhone|iPod/i.test(ua)) return true;
  return /Android/i.test(ua) && (movil ?? /Mobile/i.test(ua));
}

const esIphone = (ua: string): boolean => /iPhone|iPod/i.test(ua);
export const nombreEquipo = (ua: string): string => (esIphone(ua) ? "iPhone" : /Android/i.test(ua) ? "Teléfono Android" : "Teléfono");
/** Con qué se entra, para los textos: un iPhone puede tener Touch ID, pero el botón dice lo más común. */
export const conQue = (ua: string): { readonly entrar: string; readonly pregunta: string } =>
  esIphone(ua) ? { entrar: "Entrar con Face ID", pregunta: "¿Entrar con Face ID en cada turno?" }
  : { entrar: "Entrar con huella", pregunta: "¿Entrar con tu huella en cada turno?" };

/** Este teléfono puede usarla aquí: tiene lector y la app está abierta en el dominio de las llaves. */
export async function telefonoSirve(rpId: string, quien: Aparato = aparato()): Promise<boolean> {
  try {
    if (!esTelefono(quien) || window.location.hostname !== rpId || !window.isSecureContext) return false;
    return (await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable()) === true;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------------------
// Lo que recuerda el teléfono
// ---------------------------------------------------------------------------

export const leerHuellaServidor = async (db: BaseLocal): Promise<HuellaServidor | null> =>
  (await leerMeta<HuellaServidor>(db, CLAVE_HUELLA_SERVIDOR)) ?? null;
export const olvidarHuellaServidor = (db: BaseLocal): Promise<void> => borrarMeta(db, CLAVE_HUELLA_SERVIDOR);

/** La que se ofrece en el ingreso. Con la app abierta y la sesión vencida, solo la de quien la tiene abierta. */
export function huellaParaEntrar(h: HuellaServidor | null, destino: string | null, dominio: string, renovar: string | null): HuellaServidor | null {
  return h && h.destino === destino && h.rpId === dominio && (renovar === null || renovar === h.correo) ? h : null;
}

/** Con la lista del servidor a la vista: si la llave que recuerda este teléfono ya no está, se olvida. */
export async function conciliar(db: BaseLocal, correo: string, destino: string | null, s: HuellasDelServidor): Promise<HuellaServidor | null> {
  const h = await leerHuellaServidor(db);
  if (!h || h.correo !== correo) return h;
  if (h.destino === destino && h.rpId === s.rpId && s.llaves.some((l) => l.credencial === h.credencial)) return h;
  await olvidarHuellaServidor(db);
  return null;
}

type Pospuestas = Readonly<Record<string, number>>;
export async function posponerOferta(db: BaseLocal, correo: string, ahora = Date.now()): Promise<void> {
  await guardarMeta(db, CLAVE_HUELLA_SERVIDOR_NO, { ...(await leerMeta<Pospuestas>(db, CLAVE_HUELLA_SERVIDOR_NO)), [correo]: ahora });
}
export async function ofertaPospuesta(db: BaseLocal, correo: string, ahora = Date.now()): Promise<boolean> {
  const desde = (await leerMeta<Pospuestas>(db, CLAVE_HUELLA_SERVIDOR_NO))?.[correo];
  return typeof desde === "number" && ahora >= desde && ahora - desde < DIAS_OFERTA * 86_400_000;
}

/**
 * Tras entrar con la contraseña: ¿se ofrece activarla en este teléfono? No si ya es de alguien (una persona por teléfono) ni al
 * renovar el turno con la app abierta; pero también ahí se olvida la llave que el servidor ya no reconoce.
 */
export async function conviene(db: BaseLocal, correo: string, destino: string | null, s: HuellasDelServidor, renovando = false): Promise<boolean> {
  const h = await conciliar(db, correo, destino, s);
  return h === null && !renovando && !(await ofertaPospuesta(db, correo)) && (await telefonoSirve(s.rpId));
}

// ---------------------------------------------------------------------------
// El diálogo del teléfono
// ---------------------------------------------------------------------------

type Opciones = Readonly<Record<string, unknown>>;
const nombreError = (e: unknown): string => (e as { name?: string } | null)?.name ?? "";
export const motivo = (e: unknown): string => (["NotAllowedError", "AbortError"].includes(nombreError(e)) ? "CANCELADO" : "TELEFONO");
const descriptores = (ids: readonly string[]): PublicKeyCredentialDescriptor[] => ids.map((id) => ({ type: "public-key", id: desdeB64u(id) as BufferSource }));
const excluidasDe = (o: Opciones): string[] => ((o["excludeCredentials"] ?? []) as { id: string }[]).map((c) => c.id);

async function crear(o: Opciones): Promise<object> {
  const usuario = o["user"] as { id: string; name: string; displayName: string };
  const c = (await navigator.credentials.create({
    publicKey: {
      ...(o as unknown as PublicKeyCredentialCreationOptions),
      challenge: desdeB64u(o["challenge"] as string) as BufferSource,
      user: { ...usuario, id: desdeB64u(usuario.id) as BufferSource },
      excludeCredentials: descriptores(excluidasDe(o))
    }
  })) as PublicKeyCredential | null;
  if (!c) throw new DOMException("", "NotAllowedError");
  const r = c.response as AuthenticatorAttestationResponse;
  const id = b64u(c.rawId);
  return { id, rawId: id, type: c.type, clientExtensionResults: {}, response: { clientDataJSON: b64u(r.clientDataJSON), attestationObject: b64u(r.attestationObject) } };
}

export async function firmar(o: Opciones, ids: readonly string[]): Promise<{ readonly id: string }> {
  const c = (await navigator.credentials.get({
    publicKey: {
      ...(o as unknown as PublicKeyCredentialRequestOptions),
      challenge: desdeB64u(o["challenge"] as string) as BufferSource,
      allowCredentials: descriptores(ids)
    }
  })) as PublicKeyCredential | null;
  if (!c) throw new DOMException("", "NotAllowedError");
  const r = c.response as AuthenticatorAssertionResponse;
  const id = b64u(c.rawId);
  return {
    id, rawId: id, type: c.type, clientExtensionResults: {},
    response: { clientDataJSON: b64u(r.clientDataJSON), authenticatorData: b64u(r.authenticatorData), signature: b64u(r.signature), ...(r.userHandle ? { userHandle: b64u(r.userHandle) } : {}) }
  } as { readonly id: string };
}

// ---------------------------------------------------------------------------
// Activar y entrar
// ---------------------------------------------------------------------------

export type ResultadoActivar = { readonly ok: true } | { readonly ok: false; readonly error: string; /** Para el segundo toque, con YA_TIENE. */ readonly reconocer?: Reconocer };
export interface Reconocer { readonly rpId: string; readonly ids: readonly string[] }

/**
 * Activa la huella de quien tiene la sesión. Si el teléfono ya tenía una llave suya (la activó en Safari y ahora en la app
 * instalada, o se la trajo iCloud), no crea otra: pide una firma para saber cuál es y la recuerda. iPhone puede exigir otro toque
 * para esa segunda pregunta: ahí responde YA_TIENE y se vuelve a llamar con `reconocer`.
 */
export async function activarHuellaServidor(api: ClienteApi, db: BaseLocal, correo: string, clave: string, reconocer?: Reconocer): Promise<ResultadoActivar> {
  const destino = api.destino();
  const recordar = async (credencial: string, rpId: string): Promise<ResultadoActivar> => {
    await guardarMeta(db, CLAVE_HUELLA_SERVIDOR, { correo, credencial, rpId, destino } satisfies HuellaServidor);
    return { ok: true };
  };
  const cual = async (r: Reconocer): Promise<ResultadoActivar> => {
    try {
      // El desafío es de este teléfono: solo dice cuál llave es. Quien la acepta o no es el servidor, al entrar.
      const azar = b64u(crypto.getRandomValues(new Uint8Array(32)));
      return await recordar((await firmar({ challenge: azar, rpId: r.rpId, userVerification: "required", timeout: 60_000 }, r.ids)).id, r.rpId);
    } catch {
      return { ok: false, error: "YA_TIENE", reconocer: r };
    }
  };
  if (reconocer) return cual(reconocer);
  const p = await api.huellaOpciones(clave);
  if (!p.ok) return p;
  const rpId = (p.opciones["rp"] as { id: string }).id;
  let respuesta: object;
  try {
    respuesta = await crear(p.opciones);
  } catch (e) {
    return nombreError(e) === "InvalidStateError" ? cual({ rpId, ids: excluidasDe(p.opciones) }) : { ok: false, error: motivo(e) };
  }
  const r = await api.huellaRegistrar(p.flujo, respuesta, nombreEquipo(aparato().ua));
  return r.ok ? recordar(r.llave.credencial, rpId) : r;
}

/** Pide la huella y abre la sesión. CANCELADO no es un error que haya que mostrar. */
export async function entrarConHuellaServidor(api: ClienteApi, h: HuellaServidor): ReturnType<ClienteApi["huellaIngresar"]> {
  const p = await api.huellaOpcionesIngreso();
  if (!p.ok) return p;
  let respuesta: object;
  try {
    respuesta = await firmar(p.opciones, [h.credencial]);
  } catch (e) {
    return { ok: false, error: motivo(e) };
  }
  return api.huellaIngresar(p.flujo, respuesta, h.destino);
}

// ---------------------------------------------------------------------------
// Textos
// ---------------------------------------------------------------------------

export function textoErrorEntrar(codigo: string): string | null {
  switch (codigo) {
    case "CANCELADO": return null;
    case "SIN_CONEXION": return "Sin señal: no se puede abrir el turno.";
    case "OCUPADO_REINTENTAR": return "El servidor está ocupado. Vuelve a intentar o entra con tu contraseña.";
    case "ACCION_DESCONOCIDA": return "Entrar con huella o Face ID no está disponible ahora. Entra con tu contraseña.";
    case "SERVIDOR_CAMBIO": return "La app cambió de servidor. Entra con tu contraseña.";
    default: return "No pudimos confirmar tu identidad. Entra con tu contraseña.";
  }
}

export function textoErrorActivar(codigo: string): string | null {
  switch (codigo) {
    case "CANCELADO": return null;
    case "YA_TIENE": return "Este teléfono ya tiene tu llave. Toca «Activar» otra vez para reconocerla.";
    case "PIN_INCORRECTO": return "Contraseña incorrecta. Después de 5 intentos fallidos hay que esperar 15 minutos.";
    case "HUELLA_TOPE": return "Ya la tienes activada en 5 teléfonos. Quita uno en «Mi cuenta».";
    case "SESION_INVALIDA": return "Tu sesión terminó. Vuelve a entrar con tu contraseña.";
    case "SIN_CONEXION": return "Sin conexión con el servidor: revisa la señal y vuelve a intentar.";
    case "OCUPADO_REINTENTAR": return "El servidor está ocupado. Espera un momento y vuelve a intentar.";
    default: return "No se pudo activar en este teléfono. Vuelve a intentarlo o sigue con tu contraseña.";
  }
}
