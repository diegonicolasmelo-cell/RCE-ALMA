/**
 * Las pantallas de TENS dentro de Kaptus (P04): la cuenta, la sesión y «Vuelve a entrar» son las de la app; los controles van
 * por la puerta del celular (`tensSincronizar`) y los nombres llegan de `historias` y viven solo en memoria.
 *
 * Usa una base local propia, no la de la entrada suelta `/app/tens/`: comparten origen, y aquella sube todo lo pendiente con la
 * sesión que tenga (lo de una persona quedaría firmado por otra) y puede estar mirando el censo de ensayo.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { CAMAS_UNIDAD, buscarProfesional, camaRce } from "@core/index";
import { cerrarSesionServidor } from "../app/cerrarSesion";
import { useServicios } from "../app/contexto";
import { repetirMientrasVisible, useConsulta } from "../app/hooks";
import { useApp } from "../app/store";
import { CLAVE_SESION } from "../celular/Login";
import { useConexionServidor } from "../datos/conexionServidor";
import { crearApiTensMovil } from "./datos/apiMovil";
import { BaseTens } from "./datos/db";
import { nombresPorPid, useNombresTens } from "./datos/nombres";
import { SincronizadorTens } from "./datos/sync";
import { PantallasKaptus } from "./kaptus/Pantallas";
import "./tens.css";

const db = new BaseTens("kaptus-tens-app");
const NOMBRES_CADA_MS = 3 * 60_000;
const CAMAS = CAMAS_UNIDAD.map((c) => camaRce(c)).filter((n): n is number => n !== null);

export function VistaTens() {
  const servicios = useServicios();
  const { api } = servicios;
  const yo = useApp((s) => s.sesion?.rut ?? "");
  const nombre = useApp((s) => s.sesion?.nombre ?? "");
  const setSesion = useApp((s) => s.setSesion);
  const rechazada = useConexionServidor((c) => c.sesionRechazada);
  const nombres = useNombresTens((s) => s.porPid);
  const [novedad, setNovedad] = useState(0);
  const sincro = useRef<SincronizadorTens | null>(null);

  // Con la sesión rechazada se detiene; al volver a entrar parte de nuevo y sube lo que quedó, con su hora original.
  useEffect(() => {
    if (rechazada) return;
    const s = new SincronizadorTens(db, crearApiTensMovil((cuerpo) => api.tens(yo, cuerpo)), () => setNovedad((n) => n + 1), {
      leerToken: () => yo,   // el token de verdad lo pone `api.tens`, y solo si la sesión del equipo es de esta persona
      correoActual: () => yo
    });
    sincro.current = s;
    s.iniciar();
    const alVolver = (): void => { if (document.visibilityState === "visible") void s.ahora(); };
    window.addEventListener("online", alVolver);
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      s.detener();
      window.removeEventListener("online", alVolver);
      document.removeEventListener("visibilitychange", alVolver);
      sincro.current = null;
    };
  }, [api, yo, rechazada]);

  // Los nombres: al abrir, cada 3 minutos y apenas entra a la lista un paciente nuevo.
  const pids = useConsulta(async () => (await db.pacientes.toArray()).filter((p) => p.ocupando).map((p) => p.pid).sort().join(), [], "");
  useEffect(() => {
    if (rechazada) return;
    let vivo = true;
    const detener = repetirMientrasVisible(() => {
      void api.leerHistorias(CAMAS).then((r) => { if (vivo && r.ok) useNombresTens.getState().poner(nombresPorPid(r)); }).catch(() => undefined);
    }, NOMBRES_CADA_MS);
    return () => { vivo = false; detener(); };
  }, [api, yo, rechazada, pids]);
  useEffect(() => () => useNombresTens.getState().vaciar(), []);

  const salir = useCallback(() => {
    void cerrarSesionServidor(servicios, yo);
    void servicios.db.meta.delete(CLAVE_SESION);
    setSesion(null);
  }, [servicios, yo, setSesion]);

  return (
    <PantallasKaptus
      db={db}
      yo={yo}
      persona={buscarProfesional(yo)?.nombre ?? nombre}
      novedad={novedad}
      nombres={nombres}
      alSincronizar={() => void sincro.current?.ahora()}
      alSalir={salir}
    />
  );
}
