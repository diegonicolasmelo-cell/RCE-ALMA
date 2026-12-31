import { Supervision } from "../supervision/Supervision";
import { Suspense, lazy, useEffect, useState } from "react";
import { useFavicon } from "./Logo";
import { AvisoMudanza } from "./AvisoMudanza";
import { AvisoCambioDireccion } from "./AvisoCambioDireccion";
import { buscarProfesional, tituloProfesional, vistaSegunRol } from "@core/index";
import { Login, CLAVE_SESION, sesionVigente } from "../celular/Login";
import type { SesionGuardada } from "../celular/Login";
import { Celular } from "../celular/Celular";
import { ProveedorFranja } from "../celular/franja";
import { leerMeta } from "../datos/db";
import { ingresosPendientes } from "../celular/ingresoPendiente";
import { parsearHash } from "../datos/config";
import { iniciarServicios } from "../datos/servicios";
import { MENSAJE_SIN_CONFIGURAR, MENSAJE_SIN_CONFIGURAR_PWA, esAppsScript } from "../datos/gas";
import type { Servicios } from "../datos/servicios";
import { ServiciosContext } from "./contexto";
import { CLAVE_BORRADORES, borradoresDeOtros, persistirBorradores, restaurarBorradores } from "./persistencia";
import { Resguardo } from "./Resguardo";
import { useApp } from "./store";
import { useConexionServidor } from "../datos/conexionServidor";
import { seguirCierres } from "./cerrarSesion";
import { Toast } from "./Toast";
import { ConectarCelular } from "./ConectarCelular";
import { repetirMientrasVisible } from "./hooks";

// Pantallas que el celular no abre al iniciar: se cargan bajo demanda (chunk aparte, precacheado por el
// service worker, asi que tambien abren sin señal). El celular parte mas liviano.
const PuertaEstacion = lazy(() => import("../estacion/PuertaEstacion").then((m) => ({ default: m.PuertaEstacion })));
const SinConfigurar = lazy(() => import("../estacion/PrimerPc").then((m) => ({ default: m.SinConfigurar })));
const VistaTens = lazy(() => import("../tens/VistaTens").then((m) => ({ default: m.VistaTens })));
const cargando = <div className="login"><p className="muted">Cargando…</p></div>;

type Ruta = "celular" | "estacion";

function rutaActual(): Ruta {
  return parsearHash(window.location.hash).ruta === "estacion" ? "estacion" : "celular";
}

function useRuta(): Ruta {
  const [ruta, setRuta] = useState<Ruta>(rutaActual);
  useEffect(() => {
    const f = (): void => setRuta(rutaActual());
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return ruta;
}

/**
 * Sube lo pendiente y baja lo de los demas cada 30 s y al recuperar la conexion. Con la app en segundo
 * plano se pausa; al irse intenta subir lo que quede en la cola y al volver hace un ciclo enseguida.
 */
function useCicloDeSincronia(s: Servicios | null): void {
  useEffect(() => {
    if (!s) return;
    // Un ciclo a la vez: el tic, el «online» y la vuelta a primer plano no se apilan.
    let enCurso = false;
    const correr = (tarea: () => Promise<unknown>): void => {
      // El TENS no sube ni baja nada de kinesiología (el servidor responde SOLO_TENS); lo suyo lo lleva VistaTens. Lo que
      // otra persona dejó en la cola de este teléfono espera a que ella entre.
      const quien = s.api.correoSesion();
      if (quien !== null && buscarProfesional(quien)?.rol === "TENS") return;
      if (enCurso || !navigator.onLine) return;
      enCurso = true;
      void tarea().catch(() => {}).finally(() => { enCurso = false; });
    };
    const ciclo = (): void => correr(() => s.sync.ciclo());
    // Al ocultarse: solo subir (respeta los reintentos programados); la cola sigue en IndexedDB igual.
    const alOcultar = (): void => correr(() => s.sync.empujar());
    const detener = repetirMientrasVisible(ciclo, 30_000, alOcultar);
    window.addEventListener("online", ciclo);
    return () => {
      detener();
      window.removeEventListener("online", ciclo);
    };
  }, [s]);
}

/** Pantalla ancha (un PC o una tablet apaisada): el médico ve Kaptus de escritorio. */
function useAncho(min = 900): boolean {
  const consulta = `(min-width: ${min}px)`;
  const [ancho, setAncho] = useState(() => typeof window !== "undefined" && window.matchMedia?.(consulta).matches === true);
  useEffect(() => {
    const m = window.matchMedia?.(consulta);
    if (!m) return;
    const f = (): void => setAncho(m.matches);
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, [consulta]);
  return ancho;
}

export function App() {
  const [servicios, setServicios] = useState<Servicios | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lista, setLista] = useState(false);
  const sesion = useApp((s) => s.sesion);
  const setSesion = useApp((s) => s.setSesion);
  const verRegistro = useApp((s) => s.verRegistro);
  const enPcr = useApp((s) => s.vista === "pcr");
  const faltaEnlace = useConexionServidor((c) => c.faltaEnlace);
  const sesionRechazada = useConexionServidor((c) => c.sesionRechazada);
  // El servidor rechazó la sesión (terminó el turno, cambió la contraseña…): se pide de nuevo ENCIMA de lo abierto, para
  // no perder lo que se está escribiendo. Solo si el servidor lo dice: sin señal se sigue anotando. Un código PCR no se
  // interrumpe.
  const volverAEntrar = sesion !== null && sesionRechazada && !enPcr;
  const ruta = useRuta();
  const ancho = useAncho();
  // Médico UCI en un PC (28-nov-2026): el mismo enlace y la misma cuenta abren Kaptus de escritorio.
  // 30-nov-2026 (Diego): el médico en el PC ve la MISMA vista simple que en el celular (no la estación).
  const medicoPc = ruta === "celular" && (sesion?.rol === "MEDICO" || sesion?.rol === "SUPERVISION") && ancho;
  useFavicon(ruta === "estacion" ? "estacion" : "csv");
  // El celular es una app de pantalla fija (igual en iPhone y Android); la estacion es una pagina normal.
  useEffect(() => {
    document.documentElement.classList.toggle("celular", ruta === "celular" && !medicoPc);
  }, [ruta, medicoPc]);

  useEffect(() => {
    iniciarServicios().then(setServicios).catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  useEffect(() => {
    if (!servicios) return;
    void (async () => {
      const guardada = sesionVigente(await leerMeta<SesionGuardada>(servicios.db, CLAVE_SESION));
      const prof = guardada ? buscarProfesional(guardada.rut) : undefined;
      // Con Django, la sesión local no sobrevive al cambio de turno: hay que volver a entrar con la contraseña.
      if (prof && !servicios.api.necesitaPin(prof.correo)) setSesion({ rut: prof.correo, nombre: tituloProfesional(prof), rol: prof.rol });
      await restaurarBorradores(servicios.db);
      // Un RUT que esperaba señal y ya venció no queda en el teléfono, aunque nadie vuelva a entrar.
      void ingresosPendientes(servicios.db, Date.now()).catch(() => {});
      setLista(true);
    })();
    return persistirBorradores(servicios.db);
  }, [servicios, setSesion]);

  useEffect(() => (servicios ? seguirCierres(servicios) : undefined), [servicios]);

  useCicloDeSincronia(servicios);

  if (error === MENSAJE_SIN_CONFIGURAR && esAppsScript()) return <Suspense fallback={cargando}><SinConfigurar mensaje={error} /></Suspense>;
  if (error === MENSAJE_SIN_CONFIGURAR_PWA) return <ConectarCelular mensaje={error} />;
  if (error) return <div className="login"><div className="notice crit">No se pudo iniciar la aplicación: {error}</div></div>;
  if (!servicios || !lista) return cargando;
  // servidor.json volvió a «enlace» y este celular nunca tuvo uno. Lo anotado queda en el equipo.
  // Durante un código PCR no se cambia la pantalla: espera a que termine.
  if (faltaEnlace && !(sesion && enPcr)) return <ConectarCelular mensaje={MENSAJE_SIN_CONFIGURAR_PWA} />;

  return (
    <ServiciosContext.Provider value={servicios}>
      {ruta === "estacion" ? (
        <Suspense fallback={cargando}><PuertaEstacion /></Suspense>
      ) : sesion && vistaSegunRol(sesion.rol) === "tens" ? (
        // El TENS ve solo sus pantallas. «Vuelve a entrar» se dibuja encima sin desmontarlas: lo a medio escribir sigue ahí.
        <Resguardo key={sesion.rut} onDescartar={async () => {}}>
          <Suspense fallback={cargando}><VistaTens /></Suspense>
        </Resguardo>
      ) : sesion?.rol === "SUPERVISION" && !verRegistro ? (
        // 9-dic-2026 (Manuel): Supervisión conserva sus pautas y además abre el registro de los pacientes, en solo
        // lectura: la misma vista del médico, sin historia ni escalas (no registra nada clínico).
        <Supervision onRegistro={() => useApp.setState({ verRegistro: true, vista: "camas" })} />
      ) : sesion ? (
        <ProveedorFranja key={sesion.rut}>
          <Resguardo
            onDescartar={async () => {
              // Solo los de quien tiene la app abierta: en un teléfono compartido, los de otra persona siguen siendo suyos.
              const ajenos = borradoresDeOtros(useApp.getState().borradores, sesion.rut);
              useApp.setState({ borradores: ajenos, vista: "camas" });
              if (servicios && Object.keys(ajenos).length === 0) await servicios.db.meta.delete(CLAVE_BORRADORES);
            }}
          >
            <Celular />
          </Resguardo>
        </ProveedorFranja>
      ) : (
        <Login />
      )}
      {volverAEntrar && ruta !== "estacion" && <div className="acceso-encima" role="dialog" aria-modal="true" aria-label="Vuelve a entrar"><Login renovar={sesion.rut} /></div>}
      <Toast />
      {ruta !== "estacion" && !volverAEntrar && <AvisoCambioDireccion />}
      <AvisoMudanza />
    </ServiciosContext.Provider>
  );
}
