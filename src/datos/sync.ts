/**
 * Sincronizacion: empujar la cola local y traer lo de los demas.
 *
 * IDEMPOTENTE. El servidor ignora los ids que ya tiene, asi que reintentar una
 * subida cortada a medias es siempre seguro y nunca duplica.
 *
 * El cursor de lectura NO confia en el reloj de los celulares: un telefono con
 * la hora atrasada escribe filas "antiguas" que un cursor estricto se perderia.
 * Por eso se relee una ventana de 24 h y se deduplica por id (la hoja es chica).
 */

import { borrarMeta, leerMeta, guardarMeta } from "./db";
import type { BaseLocal, EntradaCola } from "./db";
import type { ClienteApi, LoteSync } from "./api";
import { CLAVE_PERMISO_PC, CLAVE_PERMISO_PC_CAIDO, leerPermisoPc } from "./permisoPc";
import { apkParaRce, controlParaRce, conViaDe, egresoParaRce, eventoParaRce, normalizarControl, viaMasReciente } from "@core/index";
import { buscarProfesional, soloLectura } from "@core/index";
import type { Episodio, ItemParaRce } from "@core/index";
import {
  apkDeNube,
  controlDeNube,
  eventoDeNube,
  ultimasVersiones,
  versionDeEpisodioNube
} from "./nube";
import type { FilaNube, VersionEpisodio } from "./nube";

/** 2 s, 4 s, 8 s ... hasta un maximo de 5 minutos. */
export function esperaReintentoMs(intentos: number): number {
  return Math.min(2000 * 2 ** Math.max(0, intentos - 1), 300_000);
}

export const VENTANA_LECTURA_MS = 24 * 3600 * 1000;

/** Ultimo error de sincronizacion (se borra al sincronizar bien): para mostrar el motivo. */
export const CLAVE_ERROR_SYNC = "ultimoErrorSync";
export interface ErrorSync {
  readonly error: string;
  readonly en: number;
}

/** El motivo de un error de sincronizacion, dicho para quien usa la app. */
export function textoErrorSync(codigo: string): string {
  switch (codigo) {
    case "TOKEN_INVALIDO":
      return "La llave de este equipo ya no vale: se crearon llaves nuevas. Abre o pega el enlace nuevo que entrega coordinación.";
    case "SIN_CONEXION":
      return "No se pudo llegar al servidor: sin señal, o cambió la dirección de Apps Script.";
    case "RESPUESTA_NO_ES_LA_APP":
    case "RESPUESTA_INVALIDA":
      return "El servidor no respondió como la app: revisa que la implementación de Apps Script tenga acceso «Cualquier persona».";
    case "SERVIDOR_MUDADO":
      return "Este celular sigue en el servidor antiguo de Kaptus: toca «Cambiar ahora» en el aviso. Lo que no se ha subido no se pierde.";
    case "OCUPADO_REINTENTAR":
      return "El servidor estaba ocupado: se reintenta solo.";
    case "SESION_INVALIDA":
      // Django con MOVIL_EXIGIR_SESION: la sesion del turno vencio o es de otra persona. Nada se pierde: queda en la cola.
      return "Tu sesión del turno terminó: sal y vuelve a entrar con tu contraseña. Lo anotado queda guardado y se reintenta solo.";
    case "SERVIDOR_CAMBIO":
      return "La app cambió de servidor: se reintenta solo.";
    case "FALTA_ENLACE":
      return "Este celular no está conectado a la unidad: pega el enlace que entrega coordinación. Lo anotado queda guardado.";
    case "PUERTA_CERRADA":
      return "El servidor todavía no deja entrar a este celular. Avísale a coordinación. Lo anotado queda guardado.";
    case "SOLO_LECTURA":
      return "Este perfil no registra eso: el médico solo guarda su historia clínica y APACHE II, SOFA y Charlson.";
    case "SOLO_MEDICO":
      return "La historia clínica médica, APACHE II, SOFA y Charlson los registra solo el perfil médico.";
    case "REGISTRO_CERRADO":
      return "El registro de llaves está cerrado.";
    default:
      if (codigo.startsWith("FALLA_SERVIDOR: ")) return `El servidor de Kaptus falló al responder: «${codigo.slice(16)}». Revisa «Ejecuciones» en el editor de Kaptus.`;
      return codigo.startsWith("El servidor rechazó") ? codigo : `Error del servidor (${codigo}).`;
  }
}

export interface ResultadoEmpuje {
  readonly enviados: number;
  readonly pendientes: number;
  readonly bloqueadas: number;
  readonly error: string | null;
}

export interface ResultadoTraer {
  readonly controles: number;
  readonly eventos: number;
  readonly apk: number;
  readonly episodios: number;
  readonly error: string | null;
}

const CLAVE_ULTIMA_LECTURA = "ultimaLectura";
const CLAVE_LECTURA_HOJAS = "ultimaLecturaHojas";
const prefijoVersion = (episodioId: string): string => `verEpisodio:${episodioId}`;
const CLAVE_EPOCA = "epocaDatos";
const CLAVE_BORRADOS = "borradosAplicados";
const CLAVE_REASIGNADOS = "reasignadosAplicados";
/** Una vez por equipo: el relleno de lo anterior al enlace ya se mandó al RCE. */
// v2 (6-dic-2026, un solo backend): cada celular vuelve a mandar UNA vez a la sábana del RCE lo que tiene guardado. Durante
// el cambio de servidor quedaron registros sin pasar al RCE (la cama 10 llegaba hasta las 1:31); el RCE descarta los repetidos.
export const CLAVE_RELLENO_RCE = "rellenoRce:v2";
const CLAVE_RELLENO_INTENTO = "rellenoRce:intento:v2";
const RELLENO_POR_ENVIO = 150;

/**
 * El episodio del RCE al que pertenece lo que se manda (9-dic-2026). El RCE MANDA por episodio: con él, lo del
 * paciente entra en su cama aunque la hora sea anterior al ingreso escrito en el PC, y lo de un paciente que ya
 * se fue se rechaza como «ya no está» (nunca se le anota a quien ocupa hoy esa cama). Hasta hoy el relleno salía
 * SIN el episodio y el RCE lo juzgaba solo por cama y hora: registros de noviembre rebotaban una y otra vez como
 * ANTES_DEL_INGRESO. El vínculo de un `rce-<pid>` se lee de su propio id aunque la copia no traiga `pidRce`.
 */
export function pidRceDe(ep: { readonly id: string; readonly pidRce?: string | null | undefined } | undefined | null): string {
  if (!ep) return "";
  return ep.pidRce || (ep.id.startsWith("rce-") ? ep.id.slice(4) : "");
}

/**
 * 13-dic-2026: lo de un episodio SIN vínculo no va al RCE. Salía solo con el número de cama y el RCE se lo anotaba a quien
 * ocupara esa cama allá (el paciente anterior que nadie egresó), o movía a ese al cambiar la tarjeta de cama. Se sube a
 * Kaptus como siempre, el episodio queda marcado aquí y, cuando el RCE lo reconoce (por RUT o código, o porque alguien
 * responde que es el mismo), lo retenido se manda de una vez. La marca es de quien lo subió: solo él puede firmarlo.
 */
const CLAVE_RETENIDO_RCE = "rceRetenido:";
/** Con el enlace apagado no se insiste en cada sincronia. El valor de la marca es la hora del proximo intento. */
const REINTENTO_RETENIDO_MS = 10 * 60_000;
const claveRetenido = (correo: string | null, episodioId: string): string => `${CLAVE_RETENIDO_RCE}${correo ?? ""}:${episodioId}`;
/** Viejos, los traslados, equipos, filtros y rondas no van: ya ocurrieron y en el RCE se ven de otra forma. */
const SIN_RELLENO: ReadonlySet<string> = new Set(["TRASLADO", "EQUIPOS", "FILTRO", "RONDA"]);

const txt = (x: unknown): string => (typeof x === "string" ? x.trim().toLowerCase() : "");

/**
 * De quien es un registro de la cola, o "" si lo puede subir cualquiera que escriba: controles, eventos y APK son de quien
 * los firma. Las versiones de un episodio y lo que la app copia sola del RCE no llevan firma (el servidor anota quien las
 * subio) y no esperan a nadie: de ellas dependen los registros de los demas.
 */
const duenoDe = (e: EntradaCola): string => (e.tipo === "episodio" ? "" : txt(e.payload["rutAutor"]));

/** ¿Puede subirlo quien tiene la sesion? El medico y Supervision, solo lo suyo. */
export function loSube(e: EntradaCola, correo: string): boolean {
  const dueno = duenoDe(e);
  if (dueno !== "") return dueno === correo;
  const rol = buscarProfesional(correo)?.rol;
  return rol !== undefined && !soloLectura(rol);
}

/** El alta dada aqui que NO se mando porque el paciente siguio con cambios: lo dice su tarjeta. Valor: hora del alta. */
export const CLAVE_ALTA_NO_ENVIADA = "altaNoEnviada:";

const episodioDe = (e: EntradaCola): string => String(e.payload["episodioId"] ?? "");

/** Cuanto espera la cola a que la via directa del alta (la que le avisa a quien la dio) responda. */
const ESPERA_DIRECTA_MS = 120_000;
/** Pasado un turno, un alta que no salio ya no se manda sola: puede haber cambiado todo. La cama lo avisa. */
export const ALTA_VENCE_MS = 12 * 3600 * 1000;

export class Sincronizador {
  constructor(
    private readonly db: BaseLocal,
    private readonly api: ClienteApi,
    private readonly ahora: () => number = Date.now,
    private readonly tamLote = 50
  ) {}

  /** Cuantos registros por subir son de otra persona: esperan a que entre ella. Sin sesion en el servidor, ninguno. */
  async deOtraPersona(): Promise<number> {
    const correo = this.api.correoSesion();
    if (correo === null) return 0;
    return (await this.db.cola.where("estado").equals("pendiente").toArray()).filter((e) => !loSube(e, correo)).length;
  }

  async encolar(filas: readonly FilaNube[]): Promise<void> {
    const t = this.ahora();
    await this.db.cola.bulkAdd(
      filas.map((f): EntradaCola => ({
        tipo: f.tipo,
        registroId: f.registroId,
        payload: f.payload,
        ...(f.alta ? { alta: f.alta } : {}),
        intentos: 0,
        creadoEn: t,
        proximoIntento: f.alta ? t + ESPERA_DIRECTA_MS : 0,
        ultimoError: null,
        estado: "pendiente"
      }))
    );
  }

  /** La via directa ya resolvio el alta (hecha, o rechazada): la cola sube la ficha, pero no pide el egreso. */
  async altaResuelta(episodioId: string): Promise<void> {
    await this.db.cola.filter((e) => !!e.alta && episodioDe(e) === episodioId).modify((e) => { delete e.alta; e.proximoIntento = 0; });
  }

  /** La via directa no llego: el egreso queda a cargo de la cola. */
  async altaPorLaCola(episodioId: string): Promise<void> {
    await this.db.cola.filter((e) => !!e.alta && episodioDe(e) === episodioId).modify({ proximoIntento: 0 });
  }

  /**
   * Antes de dar el alta en el RCE se sube lo que quede de ese paciente: despues del egreso el RCE lo rechazaria.
   * null: no queda nada. Si no, por que no se puede dar todavia (p. ej. registros de otra persona en este telefono).
   */
  async subirAntesDelAlta(episodioId: string): Promise<string | null> {
    for (let i = 0; i < 20; i++) {
      const r = await this.empujar({ forzar: true });
      if (r.error) return r.error;
      if (r.enviados === 0) break;
    }
    const quedan = await this.db.cola.where("estado").equals("pendiente").filter((e) => !e.alta && episodioDe(e) === episodioId).count();
    if (quedan > 0) return "FALTAN_REGISTROS";
    return this.faltaRetenido(episodioId);
  }

  /** Lo retenido de ese paciente sale antes que su egreso. null: no queda nada; si no, por que no se puede dar todavia. */
  private async faltaRetenido(episodioId: string): Promise<string | null> {
    if (!pidRceDe(await this.db.episodios.get(episodioId))) return null;   // sin vinculo el alta tampoco va al RCE
    if (!(await this.mandarRetenido(episodioId))) return "SIN_CONEXION";
    return (await this.retenidos(episodioId)).length > 0 ? "FALTAN_REGISTROS" : null;   // de otra persona en este telefono
  }

  /**
   * Que hacer con las altas listas para salir. Se lee primero lo ultimo del servidor; el egreso va solo si el alta sigue
   * en pie, es de este turno y nadie registro despues a ese paciente. Va con el paciente que se tenia a la vista: si en
   * el RCE ya no esta, el RCE la rechaza y no toca a quien ocupe hoy la cama. `retener`: aun no puede salir.
   */
  private async revisarAltas(altas: readonly EntradaCola[], correo: string | null): Promise<{ egresos: Map<number, ItemParaRce & { pid: string }>; retener: Set<number>; error: string | null }> {
    const egresos = new Map<number, ItemParaRce & { pid: string }>();
    const retener = new Set<number>();
    if (altas.length === 0) return { egresos, retener, error: null };
    const { error } = await this.traer();
    if (error) return { egresos, retener: new Set(altas.map((e) => e.id!)), error };
    const pendientes = await this.db.cola.where("estado").equals("pendiente").toArray();
    const servidorEn = (await leerMeta<number>(this.db, CLAVE_ULTIMA_LECTURA)) ?? Infinity;
    for (const e of altas) {
      const id = episodioDe(e);
      const ep = await this.db.episodios.get(id);
      const en = ep?.egreso?.en;
      const dada = (e.payload["egreso"] as Episodio["egreso"] | undefined)?.en ?? "";
      // Otro equipo guardo la ficha despues: el paciente volvio a estar activo aqui.
      if (ep?.activo) await guardarMeta(this.db, CLAVE_ALTA_NO_ENVIADA + id, dada);
      if (!ep || !en || en !== dada) continue;
      if (this.ahora() - Date.parse(en) > ALTA_VENCE_MS) continue;
      const [controles, eventos] = await Promise.all([this.db.controles.where("episodioId").equals(id).toArray(), this.db.eventos.where("episodioId").equals(id).toArray()]);
      if (controles.some((c) => c.registradoEn > en) || eventos.some((x) => x.registradoEn > en && !("origen" in x && x.origen === "RCE"))) {
        // Sigue habiendo registros: tampoco se cierra en los demas telefonos. Vuelve a estar activo y la tarjeta lo dice.
        const { egreso: _egreso, ...sinEgreso } = ep;
        await this.db.transaction("rw", [this.db.episodios, this.db.cola, this.db.meta], async () => {
          await this.db.episodios.put({ ...sinEgreso, activo: true });
          await this.db.cola.delete(e.id!);
          await guardarMeta(this.db, CLAVE_ALTA_NO_ENVIADA + id, dada);
        });
        continue;
      }
      if (pendientes.some((p) => p.id! < e.id! && episodioDe(p) === id && correo !== null && !loSube(p, correo))) {
        retener.add(e.id!);
        continue;
      }
      if ((await this.faltaRetenido(id)) !== null) {
        retener.add(e.id!);
        continue;
      }
      // Un telefono con la hora adelantada: el RCE rechaza una hora futura. Vale la del servidor.
      const it = egresoParaRce({ ...ep, egreso: { ...ep.egreso!, en: new Date(Math.min(Date.parse(en), servidorEn)).toISOString() } });
      // Con sesion, el servidor exige que todo lo del RCE venga firmado por ella; sin sesion, firma quien dio el alta.
      if (it) egresos.set(e.id!, { ...it, autor: correo ?? e.alta!.autor, pid: e.alta!.pid });
    }
    return { egresos, retener, error: null };
  }

  async pendientes(): Promise<number> {
    return this.db.cola.where("estado").equals("pendiente").count();
  }

  async bloqueadas(): Promise<readonly EntradaCola[]> {
    return this.db.cola.where("estado").equals("bloqueada").toArray();
  }

  /** Sube hasta un lote de la cola. Llamar de nuevo para seguir con el resto. */
  async empujar(opciones: { forzar?: boolean } = {}): Promise<ResultadoEmpuje> {
    const t = this.ahora();
    // Con sesion, el servidor solo acepta lo de esa persona: lo de otra queda en la cola hasta que entre ella.
    const correo = this.api.correoSesion();
    const leerMias = async (): Promise<EntradaCola[]> => (await this.db.cola.where("estado").equals("pendiente").sortBy("id")).filter((e) => correo === null || loSube(e, correo));
    // Mientras la via directa del alta esta en curso, la cola no la manda ni con «Sincronizar ahora».
    const leToca = (e: EntradaCola): boolean => e.proximoIntento <= t || (opciones.forzar === true && !(e.alta && e.intentos === 0));
    const altas = await this.revisarAltas((await leerMias()).filter((e) => e.alta && leToca(e)), correo);
    const mias = (await leerMias()).filter((e) => !altas.retener.has(e.id!));   // se relee: la lectura pudo cambiar la cola
    // Un alta lista para salir se lleva por delante lo anterior de ese paciente aunque espere su reintento: despues del
    // egreso el RCE lo rechazaria.
    const conAlta = new Map(mias.filter((e) => altas.egresos.has(e.id!)).map((e) => [episodioDe(e), e.id!] as const));
    const lista = mias
      // «Sincronizar ahora» no espera el reintento programado.
      .filter((e) => leToca(e) || e.id! < (conAlta.get(episodioDe(e)) ?? 0))
      .slice(0, this.tamLote);

    if (lista.length === 0) return this.resumen(0, altas.error);

    const lote: LoteSync = { episodios: [], controles: [], eventos: [], apk: [] };
    for (const e of lista) {
      const destino = e.tipo === "episodio" ? lote.episodios : e.tipo === "control" ? lote.controles : e.tipo === "evento" ? lote.eventos : lote.apk;
      destino.push(e.payload);
    }

    // RCE by Kaptus (22-nov-2026): con el lote va la traduccion al idioma del RCE. Si algo falla al
    // traducir, el lote sube igual: el RCE es un destino mas, nunca un freno para guardar.
    try {
      const paraRce: ItemParaRce[] = [];
      const agregar = async (it: ItemParaRce | null, ep: Episodio | undefined): Promise<void> => {
        if (!it || !ep) return;
        const pid = pidRceDe(ep);
        if (pid) paraRce.push({ ...it, pid } as ItemParaRce);
        else await guardarMeta(this.db, claveRetenido(correo, ep.id), 0);
      };
      for (const e of lista) {
        if (e.tipo === "apk") {
          // La pauta APK también va al RCE (28-nov-2026): la imprime con las marcas puestas.
          const a = await this.db.apk.get(e.registroId);
          const ep = a ? await this.db.episodios.get(a.episodioId) : undefined;
          await agregar(a && ep ? apkParaRce(a, ep) : null, ep);
          continue;
        }
        if (e.tipo === "episodio") {
          // 2-dic-2026: el alta dada en el celular va al RCE, que da el alta oficial y archiva el episodio.
          // 13-dic-2026: se buscaba por `registroId`, que aqui es «id#version»: no aparecia nunca y el alta no salia.
          const it = altas.egresos.get(e.id!);
          if (it) paraRce.push(it);
          continue;
        }
        if (e.tipo !== "control" && e.tipo !== "evento") continue;
        if (e.tipo === "control") {
          const c = await this.db.controles.get(e.registroId);
          const ep = c ? await this.db.episodios.get(c.episodioId) : undefined;
          const evs = ep ? await this.db.eventos.where("episodioId").equals(ep.id).toArray() : [];
          await agregar(c && ep ? controlParaRce(normalizarControl(c), ep, evs) : null, ep);
        } else {
          const ev = await this.db.eventos.get(e.registroId);
          const ep = ev ? await this.db.episodios.get(ev.episodioId) : undefined;
          const evsEp = ep ? await this.db.eventos.where("episodioId").equals(ep.id).toArray() : [];
          await agregar(ev && ep ? eventoParaRce(ev, ep, evsEp) : null, ep);
        }
      }
      if (paraRce.length) lote.paraRce = paraRce;
    } catch {
      /* sin traduccion: el RCE lo recibira en el siguiente envio */
    }

    const r = await this.api.sincronizar(lote);
    const ids = lista.map((e) => e.id!).filter((id): id is number => id !== undefined);

    if (r.ok) {
      await this.db.cola.bulkDelete(ids);
      await guardarMeta(this.db, "ultimaSubida", t);
      return this.resumen(ids.length, null);
    }

    if (r.error === "SOLO_LECTURA" || r.error === "SOLO_MEDICO") {
      // 6-dic-2026: un registro fuera de lo que su perfil puede registrar. Reintentar no lo cambia.
      const detalle = textoErrorSync(r.error);
      await Promise.all(ids.map((id) => this.db.cola.update(id, { estado: "bloqueada", ultimoError: detalle })));
      return this.resumen(0, detalle);
    }
    if (r.error === "PAYLOAD_CON_IDENTIDAD") {
      // Es un defecto, no un fallo de red: reintentar no lo arregla.
      const detalle = `El servidor rechazó datos identificables: ${(r.llaves ?? []).join(", ")}`;
      await Promise.all(ids.map((id) => this.db.cola.update(id, { estado: "bloqueada", ultimoError: detalle })));
      return this.resumen(0, detalle);
    }

    await Promise.all(
      lista.map((e) =>
        this.db.cola.update(e.id!, {
          intentos: e.intentos + 1,
          proximoIntento: t + esperaReintentoMs(e.intentos + 1),
          ultimoError: r.error
        })
      )
    );
    return this.resumen(0, r.error);
  }

  private async resumen(enviados: number, error: string | null): Promise<ResultadoEmpuje> {
    return {
      enviados,
      pendientes: await this.pendientes(),
      bloqueadas: (await this.bloqueadas()).length,
      error
    };
  }

  /** Lee lo que subieron los demas y lo fusiona en la base local, sin pisar cambios locales mas nuevos. */
  async traer(opciones: { todo?: boolean } = {}): Promise<ResultadoTraer> {
    const vacio: ResultadoTraer = { controles: 0, eventos: 0, apk: 0, episodios: 0, error: null };
    const ultima = await leerMeta<number>(this.db, CLAVE_ULTIMA_LECTURA);
    const desde = opciones.todo || ultima === undefined ? null : new Date(ultima - VENTANA_LECTURA_MS).toISOString();

    const r = await this.api.leer(desde);
    if (!r.ok) return { ...vacio, error: r.error };
    const d = r.datos;

    // Se limpio todo en el servidor (limpiarTodoCONFIRMAR): se vacia esta copia y se baja de nuevo.
    const epoca = d.epoca ?? "";
    const mia = await leerMeta<string>(this.db, CLAVE_EPOCA);
    if (epoca !== "" && mia !== epoca) {
      const conDatos = (await this.db.episodios.count()) > 0;
      await guardarMeta(this.db, CLAVE_EPOCA, epoca);
      if (mia !== undefined || conDatos) {
        await this.vaciarCopiaLocal(Date.parse(epoca) || this.ahora());
        return this.traer({ todo: true });
      }
    }
    if (d.borrados?.length) await this.quitarBorrados(d.borrados);
    if (d.reasignados?.length) await this.aplicarReasignados(d.reasignados);

    const controles = d.controles.map(controlDeNube).filter((x): x is NonNullable<typeof x> => x !== null);
    const eventos = d.eventos.map(eventoDeNube).filter((x): x is NonNullable<typeof x> => x !== null);
    const apk = d.apk.map(apkDeNube).filter((x): x is NonNullable<typeof x> => x !== null);
    const versiones = d.episodios.map(versionDeEpisodioNube).filter((x): x is VersionEpisodio => x !== null);

    const nC = await this.agregarNuevos(this.db.controles, controles);
    const nE = await this.agregarNuevos(this.db.eventos, eventos);
    const nA = await this.agregarNuevos(this.db.apk, apk);

    const nEp = await this.aplicarVersiones(versiones);

    if (d.servidorEn) await guardarMeta(this.db, CLAVE_ULTIMA_LECTURA, Date.parse(d.servidorEn) || this.ahora());
    return { controles: nC, eventos: nE, apk: nA, episodios: nEp, error: null };
  }

  /** Un registro propio (id ya existente) no se pisa: la nube y lo local coinciden por construccion. */
  private async agregarNuevos<T extends { id: string }>(tabla: { bulkGet(k: string[]): Promise<(T | undefined)[]>; bulkPut(v: T[]): Promise<unknown> }, filas: readonly T[]): Promise<number> {
    if (filas.length === 0) return 0;
    const existentes = await tabla.bulkGet(filas.map((f) => f.id));
    const faltan = filas.filter((_, i) => existentes[i] === undefined);
    if (faltan.length > 0) await tabla.bulkPut(faltan);
    return faltan.length;
  }

  private async aplicarVersiones(versiones: readonly VersionEpisodio[]): Promise<number> {
    // Episodios: solo se aplica una version remota si es mas nueva que la local.
    let nEp = 0;
    const marcaDe = new Map(versiones.map((v) => [v.episodio.id, v.registradoEn] as const));
    for (const ep of ultimasVersiones(versiones)) {
      const marcaLocal = await leerMeta<string>(this.db, prefijoVersion(ep.id));
      const marcaRemota = marcaDe.get(ep.id) ?? "";
      const local = await this.db.episodios.get(ep.id);
      if (marcaLocal === undefined || marcaRemota > marcaLocal) {
        // La version remota es mas nueva, pero si ESTE telefono sabe de un cambio de via aerea mas
        // reciente, la via se queda la de aqui (25-nov-2026: la intubacion no se pierde).
        await this.db.episodios.put(local ? conViaDe(ep, viaMasReciente(ep, local)) : ep);
        await guardarMeta(this.db, prefijoVersion(ep.id), marcaRemota);
        nEp += 1;
      } else if (local && (ep.viaDesde ?? "") > (local.viaDesde ?? "")) {
        // La copia local es posterior pero vieja en la via aerea (la guardo un telefono desactualizado):
        // se corrige solo la via aerea.
        await this.db.episodios.put(conViaDe(local, ep));
        nEp += 1;
      }
    }
    return nEp;
  }

  /**
   * Lo que llevan las hojas APK, con el permiso propio de este PC y sin que nadie haya entrado. No mueve el cursor de la
   * lectura de siempre: lo demás (controles, borrados, estadías unidas) llega cuando alguien entra. Tras una limpieza total del
   * servidor espera eso mismo. Devuelve el error, o null.
   */
  async traerParaHojas(): Promise<string | null> {
    const p = await leerPermisoPc(this.db, this.api.destino());
    if (!p) return null;
    const ultima = await leerMeta<number>(this.db, CLAVE_LECTURA_HOJAS);
    const r = await this.api.respaldoLeer(p.permiso, ultima === undefined ? null : new Date(ultima - VENTANA_LECTURA_MS).toISOString(), p.url);
    if (!r.ok) {
      if (r.error === "PERMISO_INVALIDO" && (await leerPermisoPc(this.db, p.url))?.permiso === p.permiso) {
        await borrarMeta(this.db, CLAVE_PERMISO_PC);
        await guardarMeta(this.db, CLAVE_PERMISO_PC_CAIDO, true);
      }
      return r.error;
    }
    const d = r.datos;
    if ((d.epoca ?? "") !== ((await leerMeta<string>(this.db, CLAVE_EPOCA)) ?? "")) return "FALTA_ENTRAR";
    await this.agregarNuevos(this.db.apk, d.apk.map(apkDeNube).filter((x): x is NonNullable<typeof x> => x !== null));
    await this.aplicarVersiones(d.episodios.map(versionDeEpisodioNube).filter((x): x is VersionEpisodio => x !== null));
    if (d.servidorEn) await guardarMeta(this.db, CLAVE_LECTURA_HOJAS, Date.parse(d.servidorEn) || this.ahora());
    return null;
  }

  /**
   * Vacia la copia local tras una limpieza total del servidor. Lo que se registro sin senal
   * DESPUES de la limpieza sigue en la cola y se sube; lo anterior se descarta.
   */
  private async vaciarCopiaLocal(limpiezaMs: number): Promise<void> {
    await Promise.all([this.db.episodios.clear(), this.db.controles.clear(), this.db.eventos.clear(), this.db.apk.clear(), this.db.identidades.clear()]);
    const viejas = (await this.db.cola.toArray()).filter((e) => e.creadoEn <= limpiezaMs).map((e) => e.id!);
    if (viejas.length) await this.db.cola.bulkDelete(viejas);
    const marcas = (await this.db.meta.toArray()).filter((m) => m.clave.startsWith("verEpisodio:") || m.clave === CLAVE_ULTIMA_LECTURA || m.clave === CLAVE_LECTURA_HOJAS || m.clave === CLAVE_BORRADOS);
    await this.db.meta.bulkDelete(marcas.map((m) => m.clave));
  }

  /**
   * Estadías unidas en el RCE (7-dic-2026): lo de `de` pasa a `a` —controles, eventos, APK y lo que aún esperaba
   * subir—, y el episodio `de` sale de la copia. Nada se borra. Cada unión se aplica una sola vez por equipo.
   */
  private async aplicarReasignados(pares: readonly { de: string; a: string }[]): Promise<void> {
    const hechos = new Set((await leerMeta<string[]>(this.db, CLAVE_REASIGNADOS)) ?? []);
    const nuevos = pares.filter((p) => p.de && p.a && p.de !== p.a && !hechos.has(`${p.de}>${p.a}`));
    if (nuevos.length === 0) return;
    await this.db.transaction("rw", [this.db.episodios, this.db.controles, this.db.eventos, this.db.apk, this.db.identidades, this.db.cola, this.db.meta], async () => {
      for (const { de, a } of nuevos) {
        await this.db.controles.where("episodioId").equals(de).modify({ episodioId: a });
        await this.db.eventos.where("episodioId").equals(de).modify({ episodioId: a });
        await this.db.apk.where("episodioId").equals(de).modify({ episodioId: a });
        const cola = (await this.db.cola.toArray()).filter((e) => String(e.payload["episodioId"] ?? "") === de);
        for (const e of cola) {
          if (e.tipo === "episodio") {
            if (e.alta) await guardarMeta(this.db, CLAVE_ALTA_NO_ENVIADA + a, (e.payload["egreso"] as Episodio["egreso"] | undefined)?.en ?? "");
            await this.db.cola.delete(e.id!);
          }
          else await this.db.cola.update(e.id!, { payload: { ...e.payload, episodioId: a } });
        }
        const idDe = await this.db.identidades.get(de);
        if (idDe && !(await this.db.identidades.get(a))) await this.db.identidades.put({ ...idDe, episodioId: a });
        await this.db.identidades.delete(de);
        await this.db.episodios.delete(de);
        await this.db.meta.delete(prefijoVersion(de));
        for (const m of await this.retenidos(de)) {
          await this.db.meta.put({ clave: claveRetenido(m.correo, a), valor: 0 });
          await this.db.meta.delete(m.clave);
        }
      }
      await guardarMeta(this.db, CLAVE_REASIGNADOS, [...hechos, ...nuevos.map((p) => `${p.de}>${p.a}`)]);
    });
  }

  /** Quita de la copia local los episodios borrados en el servidor (limpiarPacienteCONFIRMAR). */
  private async quitarBorrados(ids: readonly string[]): Promise<void> {
    const hechos = new Set((await leerMeta<string[]>(this.db, CLAVE_BORRADOS)) ?? []);
    const nuevos = ids.filter((id) => !hechos.has(id));
    if (nuevos.length === 0) return;
    for (const id of nuevos) {
      await this.db.episodios.delete(id);
      await this.db.controles.where("episodioId").equals(id).delete();
      await this.db.eventos.where("episodioId").equals(id).delete();
      await this.db.apk.where("episodioId").equals(id).delete();
      await this.db.identidades.delete(id);
      await this.db.meta.delete(prefijoVersion(id));
    }
    const enCola = (await this.db.cola.toArray()).filter((e) => nuevos.includes(String(e.payload["episodioId"] ?? "")));
    if (enCola.length) await this.db.cola.bulkDelete(enCola.map((e) => e.id!));
    await guardarMeta(this.db, CLAVE_BORRADOS, [...hechos, ...nuevos]);
  }

  /** Marca local de la version de un episodio (para no pisarla al leer). */
  async marcarVersionLocal(episodioId: string, registradoEn: string): Promise<void> {
    await guardarMeta(this.db, prefijoVersion(episodioId), registradoEn);
  }

  /**
   * RCE by Kaptus (23-nov-2026, Diego: «no veo datos aportados por Kaptus, solo los del RCE»). El
   * enlace reenvía solo lo que se sube DESPUÉS de encenderlo; lo registrado antes nunca llegó a la
   * sábana del RCE. Una vez por equipo se manda todo lo de los pacientes en cama, marcado como
   * relleno: el RCE lo guarda por id (repetirlo no duplica) y no lo aplica. Lo de SIN_RELLENO no va.
   * Devuelve cuántos se mandaron; si el enlace está apagado o algo falla, se reintenta otro día.
   */
  async rellenarRce(): Promise<number> {
    // Con sesion solo se puede mandar lo propio: una vez por persona en cada equipo.
    const correo = this.api.correoSesion();
    const hecho = correo ? `${CLAVE_RELLENO_RCE}:${correo}` : CLAVE_RELLENO_RCE;
    if (this.api.local || (await leerMeta<number>(this.db, CLAVE_RELLENO_RCE)) || (await leerMeta<number>(this.db, hecho))) return 0;
    // Con el enlace apagado no se insiste en cada sincronía: se vuelve a probar a las 6 horas.
    const intento = await leerMeta<number>(this.db, CLAVE_RELLENO_INTENTO);
    if (intento && this.ahora() - intento < 6 * 3600 * 1000) return 0;
    await guardarMeta(this.db, CLAVE_RELLENO_INTENTO, this.ahora());
    const items: ItemParaRce[] = [];
    for (const ep of (await this.db.episodios.toArray()).filter((e) => e.activo)) {
      const suyos = await this.rellenoDe(ep, correo);
      if (pidRceDe(ep)) items.push(...suyos);
      // Solo si registro algo: una marca de quien no anoto nada frenaria el alta esperandola.
      else if (suyos.length > 0) await guardarMeta(this.db, claveRetenido(correo, ep.id), 0);
    }
    if (!(await this.mandarRelleno(items))) return 0;
    await guardarMeta(this.db, hecho, this.ahora());
    return items.length;
  }

  /** Todo lo registrado de un episodio, como relleno para el RCE. Sin vínculo van sin `pid`: son para contar, no para mandar (CLAVE_RETENIDO_RCE). Con sesión, lo de esa persona. */
  private async rellenoDe(ep: Episodio, correo: string | null): Promise<ItemParaRce[]> {
    const pid = pidRceDe(ep);
    const evs = await this.db.eventos.where("episodioId").equals(ep.id).toArray();
    const items: ItemParaRce[] = [];
    const agregar = (it: ItemParaRce | null): void => {
      if (!it || SIN_RELLENO.has(String(it.evento ?? ""))) return;
      const { equipos: _sinEquipos, ...resto } = it;
      void _sinEquipos;
      items.push({ ...resto, pid, relleno: true } as ItemParaRce);
    };
    for (const c of await this.db.controles.where("episodioId").equals(ep.id).toArray()) agregar(controlParaRce(normalizarControl(c), ep, evs));
    for (const ev of evs) agregar(eventoParaRce(ev, ep, evs));
    for (const a of await this.db.apk.where("episodioId").equals(ep.id).toArray()) agregar(apkParaRce(a, ep));
    return correo ? items.filter((it) => txt(it.autor) === correo) : items;
  }

  private async mandarRelleno(items: readonly ItemParaRce[]): Promise<boolean> {
    for (let i = 0; i < items.length; i += RELLENO_POR_ENVIO) {
      const r = await this.api.sincronizar({ episodios: [], controles: [], eventos: [], apk: [], paraRce: items.slice(i, i + RELLENO_POR_ENVIO) });
      const rce = r.ok ? r.rce : undefined;
      // «en_espera»: el RCE no respondió, pero el servidor de Kaptus lo guardó y lo reintenta solo.
      if (!r.ok || !rce || (rce.estado !== "entregado" && rce.estado !== "en_espera")) return false;
    }
    return true;
  }

  /** Las marcas de lo retenido, de quien sea. El correo no lleva «:». */
  private async retenidos(episodioId?: string): Promise<{ clave: string; correo: string; id: string; proximo: number }[]> {
    return (await this.db.meta.where("clave").startsWith(CLAVE_RETENIDO_RCE).toArray()).map((m) => {
      const resto = m.clave.slice(CLAVE_RETENIDO_RCE.length);
      const corte = resto.indexOf(":");
      return { clave: m.clave, correo: resto.slice(0, corte), id: resto.slice(corte + 1), proximo: Number(m.valor) };
    }).filter((m) => episodioId === undefined || m.id === episodioId);
  }

  /**
   * Lo retenido de los episodios que ya tienen vínculo va al RCE. Si falla, la marca queda para otro ciclo y devuelve
   * false. Con `episodioId` (antes de su alta) es solo ese, y ahora mismo. Las marcas sin correo son de antes de que el
   * servidor tuviera sesiones: se manda lo propio y lo de cada colega queda a su nombre.
   */
  async mandarRetenido(episodioId?: string): Promise<boolean> {
    const correo = this.api.correoSesion();
    let todo = true;
    for (const m of await this.retenidos(episodioId)) {
      if (m.correo !== "" && m.correo !== (correo ?? "")) continue;
      const ep = await this.db.episodios.get(m.id);
      if (!ep) { await borrarMeta(this.db, m.clave); continue; }
      if (!pidRceDe(ep)) continue;   // sigue sin saberse quién es (o se fue sin saberse: el alta se puede deshacer)
      if (episodioId === undefined && this.ahora() < m.proximo) continue;
      const items = await this.rellenoDe(ep, null);
      const propio = (it: ItemParaRce): boolean => correo === null || txt(it.autor) === correo;
      if (!(await this.mandarRelleno(items.filter(propio)))) {
        await guardarMeta(this.db, m.clave, this.ahora() + REINTENTO_RETENIDO_MS);
        todo = false;
        continue;
      }
      if (m.correo === "") for (const otro of new Set(items.filter((it) => !propio(it)).map((it) => txt(it.autor)).filter(Boolean))) await guardarMeta(this.db, claveRetenido(otro, ep.id), 0);
      await borrarMeta(this.db, m.clave);
    }
    return todo;
  }

  /** Un ciclo completo: subir y luego traer. */
  async ciclo(opciones: { forzar?: boolean } = {}): Promise<{ empuje: ResultadoEmpuje; lectura: ResultadoTraer }> {
    const empuje = await this.empujar(opciones);
    const lectura = await this.traer();
    const error = empuje.error ?? lectura.error;
    // Con la base al día (traer), una sola vez: lo anterior al enlace también al RCE.
    if (!error) { try { await this.rellenarRce(); await this.mandarRetenido(); } catch { /* se reintenta en el próximo ciclo */ } }
    if (error) await guardarMeta(this.db, CLAVE_ERROR_SYNC, { error, en: this.ahora() } satisfies ErrorSync);
    // Mientras queden registros esperando su reintento, el motivo sigue a la vista.
    else if (empuje.enviados > 0 || empuje.pendientes === (await this.deOtraPersona())) await borrarMeta(this.db, CLAVE_ERROR_SYNC);
    return { empuje, lectura };
  }
}
