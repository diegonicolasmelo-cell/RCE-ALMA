import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { leerMeta } from "../datos/db";
import { useConexionServidor } from "../datos/conexionServidor";
import { useLlaveEstacion, useServicios } from "../app/contexto";
import { useConsulta } from "../app/hooks";
import { CLAVE_CARPETA_APK, archivoLocalSoportado, elegirCarpeta, leerCarpeta, pedirPermiso, permisoConcedido } from "./archivoLocal";
import type { CarpetaHandle } from "./archivoLocal";
import { leerClaveUnidad } from "./claveUnidad";
import type { DatosUnidad } from "./datos";
import { HojasApk, SIN_NOVEDAD } from "./hojasApk";
import type { HojasRespaldadas, OpcionesBarrido, ResultadoBarrido, ResultadoCompletar, ResultadoVaciado } from "./hojasApk";
import { aLaVista } from "./reguardar";

/** Cada cuánto se reintenta aunque no llegue nada nuevo. No pregunta por RUN cada vez: eso tiene su propia espera. */
const CADA_MS = 60_000;

export interface EstadoHojas extends Omit<ResultadoBarrido, "sinRehacer"> {
  /** El nombre de la carpeta elegida, o null. */
  readonly carpeta: string | null;
  /** null: todavía no se sabe. */
  readonly permiso: boolean | null;
  /** ¿Este PC guarda (o guardó) las hojas? Los demás no se llenan de avisos. */
  readonly deRespaldo: boolean;
  /** Pacientes con firmas cuya hoja completa no está anotada en este PC. */
  readonly faltan: number;
  /** Cómo terminó la última revisión de la carpeta. */
  readonly revision: "pendiente" | "bien" | "fallo";
  readonly ocupado: boolean;
  /** El nombre de la carpeta elegida, o null si se canceló. */
  elegir(): Promise<string | null>;
  confirmarPermiso(): Promise<void>;
  revisar(): Promise<void>;
  /** Las camas cuya hoja no está en la carpeta y no se pudo rehacer; null si no se pudo leer la carpeta. */
  rehacer(): Promise<readonly string[] | null>;
  /** `run` null: documento extranjero. */
  completar(episodioId: string, run: string | null): Promise<ResultadoCompletar>;
  /** `queda`: la hoja equivocada que hay que borrar a mano. */
  corregir(episodioId: string): Promise<{ readonly ok: boolean; readonly queda: string | null }>;
  /** null: sin carpeta o sin permiso. */
  respaldar(): Promise<HojasRespaldadas | null>;
  vaciar(resumen: HojasRespaldadas["resumen"]): Promise<ResultadoVaciado | null>;
}

type Foto = Pick<EstadoHojas, "carpeta" | "permiso" | "deRespaldo" | "faltan" | "revision"> & ResultadoBarrido;
const INICIAL: Foto = { carpeta: null, permiso: null, deRespaldo: false, faltan: 0, revision: "pendiente", ...SIN_NOVEDAD };

/**
 * Copia de las hojas APK en la carpeta de ESTE PC (el PC de respaldo). Es el unico archivo: ya no hay copia en la nube.
 * Se pone al dia al abrir, cuando cambian las firmas y cada minuto. Las reglas estan en `hojasApk.ts`; aqui solo se decide
 * cuando correr y que se muestra.
 */
export function useArchivoApkLocal(datos: DatosUnidad, identidadesLeidas: boolean): EstadoHojas {
  const { db, repo, api, local } = useServicios();
  const tokenEstacion = useLlaveEstacion();
  const django = useConexionServidor((c) => c.django);
  const conSesion = useConexionServidor((c) => c.correoSesion !== null);
  const puedePedir = !django || conSesion;
  const hojas = useMemo(() => new HojasApk(db, repo, api), [db, repo, api]);
  const carpeta = useConsulta(() => leerMeta<CarpetaHandle>(db, CLAVE_CARPETA_APK), [db], undefined);
  const [foto, setFoto] = useState<Foto>(INICIAL);
  const [ocupado, setOcupado] = useState(false);

  const ahora = useRef({ identidades: datos.identidades, puedePedir, local, visible: aLaVista, esperarIdentidades: false });
  ahora.current = { identidades: datos.identidades, puedePedir, local, visible: aLaVista, esperarIdentidades: !local && tokenEstacion !== null && !identidadesLeidas };

  /** Con `accion` corre eso en vez del barrido. */
  const pasada = useCallback(async (accion?: (c: CarpetaHandle, op: OpcionesBarrido) => Promise<ResultadoBarrido>): Promise<ResultadoBarrido> => {
    const { esperarIdentidades, ...op } = ahora.current;
    const c = await leerCarpeta(db);
    const permiso = c ? await permisoConcedido(c) : null;
    let r: ResultadoBarrido = SIN_NOVEDAD;
    if (c && permiso) {
      // Las identidades que ya estaban guardadas llegan primero: si no, se escribirían hojas sin RUN que sí lo tienen.
      if (esperarIdentidades && (await leerClaveUnidad(db))) {
        setFoto((f) => ({ ...f, carpeta: c.name, permiso, deRespaldo: true }));
        return r;
      }
      r = await (accion ?? ((x, o) => hojas.barrer(x, o)))(c, op);
    }
    const { faltan, guardoAntes } = await hojas.porHacer(op);
    setFoto({ carpeta: c?.name ?? null, permiso, deRespaldo: c !== undefined || guardoAntes, faltan, revision: "bien", ...r });
    return r;
  }, [db, hojas]);

  /** Una a la vez: lo que se pida mientras corre, se junta en una sola pasada más. */
  const estado = useRef({ corriendo: false, otra: false });
  const revisar = useCallback(async (): Promise<void> => {
    if (estado.current.corriendo) { estado.current.otra = true; return; }
    estado.current.corriendo = true;
    try {
      do {
        estado.current.otra = false;
        // La base o la carpeta no respondieron: se reintenta en un minuto, y mientras tanto no se dice que guarda.
        await pasada().catch(() => setFoto((f) => ({ ...f, revision: "fallo" })));
      } while (estado.current.otra);
    } finally {
      estado.current.corriendo = false;
    }
  }, [pasada]);

  // Volvió a entrar alguien: se pregunta de nuevo sin esperar.
  useEffect(() => { if (puedePedir) hojas.olvidarEsperas(); }, [hojas, puedePedir]);
  useEffect(() => { void revisar(); }, [revisar, carpeta, datos.todosEpisodios, datos.apks, datos.identidades, identidadesLeidas, puedePedir]);
  useEffect(() => {
    const t = setInterval(() => void revisar(), CADA_MS);
    const alVolver = (): void => { if (aLaVista()) void revisar(); };
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [revisar]);

  const conCarpeta = async <T,>(fn: (c: CarpetaHandle) => Promise<T>, si_no: T): Promise<T> => {
    const c = await leerCarpeta(db);
    if (!c || !(await permisoConcedido(c))) return si_no;
    const r = await fn(c);
    await revisar();
    return r;
  };

  return {
    ...foto,
    ocupado,
    async elegir() {
      if (!archivoLocalSoportado()) return null;
      const h = await elegirCarpeta(db);
      await revisar();
      return h?.name ?? null;
    },
    async confirmarPermiso() {
      const c = await leerCarpeta(db);
      if (c) await pedirPermiso(c);
      await revisar();
    },
    revisar,
    async rehacer() {
      setOcupado(true);
      try {
        return (await pasada((c, op) => hojas.rehacer(c, op))).sinRehacer;
      } catch {
        await revisar();
        return null;
      } finally {
        setOcupado(false);
      }
    },
    completar: (id, run) => conCarpeta((c) => hojas.completar(c, id, run, ahora.current.identidades), { ok: false, error: "NO_SE_PUDO" }),
    corregir: (id) => conCarpeta((c) => hojas.corregir(c, id), { ok: false, queda: null }),
    respaldar: () => conCarpeta<HojasRespaldadas | null>((c) => hojas.respaldar(c), null),
    vaciar: (resumen) => conCarpeta<ResultadoVaciado | null>((c) => hojas.vaciar(c, resumen), null)
  };
}
