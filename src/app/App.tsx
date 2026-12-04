import { useEffect, useState } from "react";
import { useFavicon } from "./Logo";
import { buscarProfesional, tituloProfesional } from "@core/index";
import { Login, CLAVE_SESION, sesionVigente } from "../celular/Login";
import type { SesionGuardada } from "../celular/Login";
import { Celular } from "../celular/Celular";
import { ProveedorFranja } from "../celular/franja";
import { leerMeta } from "../datos/db";
import { parsearHash } from "../datos/config";
import { iniciarServicios } from "../datos/servicios";
import { MENSAJE_SIN_CONFIGURAR, MENSAJE_SIN_CONFIGURAR_PWA, esAppsScript } from "../datos/gas";
import { SinConfigurar } from "../estacion/PrimerPc";
import type { Servicios } from "../datos/servicios";
import { Estacion } from "../estacion/Estacion";
import { ServiciosContext } from "./contexto";
import { CLAVE_BORRADORES, persistirBorradores, restaurarBorradores } from "./persistencia";
import { Resguardo } from "./Resguardo";
import { useApp } from "./store";
import { Toast } from "./Toast";
import { ConectarCelular } from "./ConectarCelular";

type Ruta = "celular" | "estacion";

// La publicación de GitHub Pages pasa a ser solo la PWA móvil. La estación
// integrada vive en RCE-KINE; las pruebas del antiguo paquete GAS conservan
// el acceso a la estación mientras se comprueba la migración.
const soloMovil = import.meta.env.VITE_KAPTUS_SOLO_MOVIL === "true";

function rutaActual(): Ruta {
  if (soloMovil) return "celular";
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

/** Sube lo pendiente y baja lo de los demas cada 30 s y al recuperar la conexion. */
function useCicloDeSincronia(s: Servicios | null): void {
  useEffect(() => {
    if (!s) return;
    const ciclo = (): void => {
      if (navigator.onLine) void s.sync.ciclo();
    };
    ciclo();
    const t = setInterval(ciclo, 30_000);
    window.addEventListener("online", ciclo);
    return () => {
      clearInterval(t);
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
  const ruta = useRuta();
  const ancho = useAncho();
  // Médico UCI en un PC (28-nov-2026): el mismo enlace y la misma cuenta abren Kaptus de escritorio.
  // 30-nov-2026 (Diego): el médico en el PC ve la MISMA vista simple que en el celular (no la estación).
  const medicoPc = ruta === "celular" && sesion?.rol === "MEDICO" && ancho;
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
      if (prof) setSesion({ rut: prof.correo, nombre: tituloProfesional(prof), rol: prof.rol });
      await restaurarBorradores(servicios.db);
      setLista(true);
    })();
    return persistirBorradores(servicios.db);
  }, [servicios, setSesion]);

  useCicloDeSincronia(servicios);

  if (error === MENSAJE_SIN_CONFIGURAR && esAppsScript()) return <SinConfigurar mensaje={error} />;
  if (error === MENSAJE_SIN_CONFIGURAR_PWA) return <ConectarCelular mensaje={error} />;
  if (error) return <div className="login"><div className="notice crit">No se pudo iniciar la aplicación: {error}</div></div>;
  if (!servicios || !lista) return <div className="login"><p className="muted">Cargando…</p></div>;

  return (
    <ServiciosContext.Provider value={servicios}>
      {ruta === "estacion" ? (
        <Estacion />
      ) : sesion ? (
        <ProveedorFranja>
          <Resguardo
            onDescartar={async () => {
              useApp.setState({ borradores: {}, vista: "camas" });
              if (servicios) await servicios.db.meta.delete(CLAVE_BORRADORES);
            }}
          >
            <Celular />
          </Resguardo>
        </ProveedorFranja>
      ) : (
        <Login />
      )}
      <Toast />
    </ServiciosContext.Provider>
  );
}
