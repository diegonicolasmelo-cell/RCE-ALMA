import { useCallback, useEffect, useRef, useState } from "react";
import { cerrarSesionServidor } from "../app/cerrarSesion";
import { useServicios } from "../app/contexto";
import { useConsulta } from "../app/hooks";
import { useApp } from "../app/store";
import { Login } from "../celular/Login";
import { borrarMeta, leerMeta } from "../datos/db";
import { useConexionServidor } from "../datos/conexionServidor";
import { CLAVE_PERMISO_PC_CAIDO, leerPermisoPc } from "../datos/permisoPc";
import { CLAVE_ERROR_SYNC } from "../datos/sync";
import { avisoPuerta } from "./avisoPuerta";
import { Estacion } from "./Estacion";
import { useIdentidadesEnMemoria } from "./identidades";

/** Con el permiso propio del PC, cada cuánto baja lo de las hojas sin nadie adentro. */
const HOJAS_CADA_MS = 5 * 60_000;

/**
 * El PC de estación y su ingreso.
 *
 * Con el Apps Script (enlace o `google.script.run`) no hay ingreso: es la estación de siempre. Contra Django pide correo
 * y contraseña, con el mismo ingreso del celular, porque el servidor no entrega ni recibe nada sin sesión. Cuando la
 * sesión termina (09:00, 21:00 o la cierra el servidor) el ingreso aparece encima y la estación queda montada pero sin
 * mostrarse: nadie ve datos y, si vuelve la misma persona, lo que tenía abierto sigue ahí. Si entra otra, parte de nuevo:
 * lo abierto puede mostrar el RUN de las hojas o dejar a un clic vaciar la carpeta. Sin señal no se expulsa a nadie: `correoSesion`
 * solo cambia si lo dice el servidor.
 *
 * El PC con permiso propio para las hojas APK (`permisoPc.ts`) las sigue guardando sin nadie adentro: la estación corre debajo
 * del ingreso, sin mostrarse.
 */
export function PuertaEstacion() {
  const servicios = useServicios();
  const { api, db, sync } = servicios;
  const sesion = useApp((s) => s.sesion);
  const setSesion = useApp((s) => s.setSesion);
  const django = useConexionServidor((c) => c.django);
  const correoSesion = useConexionServidor((c) => c.correoSesion);
  // El TENS no ve lo de kinesiología, tampoco si entró por el celular en este mismo navegador.
  const abierta = !django || (sesion !== null && sesion.rol !== "TENS" && correoSesion === sesion.rut.toLowerCase());
  const conPermiso = useConsulta(async () => (await leerPermisoPc(db, api.destino())) !== null, [db, api, django], false) && django;
  /**
   * `montada`: la estación ya se mostró y nadie salió; se conserva debajo del ingreso. `dueno`: de quién es lo abierto
   * (null: se abrió sin ingreso, con el Apps Script). Se decide antes de dibujar, para que otra persona no lo vea.
   */
  const [vista, setVista] = useState<{ montada: boolean; dueno: string | null; vez: number }>({ montada: abierta, dueno: null, vez: 0 });
  const { montada, dueno, vez } = vista;
  if (abierta && django && sesion && (!montada || dueno !== sesion.rut)) {
    setVista({ montada: true, dueno: sesion.rut, vez: dueno === null ? vez : vez + 1 });
  } else if (abierta && !montada) setVista({ ...vista, montada: true });
  else if (django && sesion === null && dueno !== null) setVista({ montada: false, dueno: null, vez: vez + 1 }); // salió
  useEffect(() => { if (!montada) useIdentidadesEnMemoria.getState().vaciar(); }, [montada]);

  // Al entrar, un ciclo enseguida y sin esperar los reintentos que se programaron mientras no había sesión.
  const pidioEntrar = useRef(false);
  useEffect(() => {
    if (!abierta) { pidioEntrar.current = true; return; }
    if (!pidioEntrar.current) return;
    pidioEntrar.current = false;
    if (!django) return;
    // El aviso de «tu sesión terminó» ya no vale: si algo falla de nuevo, el ciclo lo vuelve a poner.
    void borrarMeta(db, CLAVE_ERROR_SYNC).then(() => sync.ciclo({ forzar: true })).catch(() => undefined);
  }, [abierta, django, db, sync]);

  /** Lo último que pasó al traer lo de las hojas: no se dice que el PC guarda si hace rato que no puede. */
  const [lectura, setLectura] = useState<{ readonly bien: number | null; readonly error: string | null }>({ bien: null, error: null });
  const [problemaHojas, setProblemaHojas] = useState<string | null | undefined>(undefined);
  const traerHojas = useCallback(() => void sync.traerParaHojas().catch(() => "ERROR").then((error) => setLectura((l) => (error ? { ...l, error } : { bien: Date.now(), error: null }))), [sync]);
  const solo = conPermiso && !abierta;
  useEffect(() => {
    if (!solo) return;
    traerHojas();
    const t = setInterval(traerHojas, HOJAS_CADA_MS);
    return () => clearInterval(t);
  }, [solo, traerHojas]);

  /** El servidor rechazó el permiso: se dice aquí, porque desde entonces nadie guarda las hojas con la pantalla cerrada. */
  const caido = useConsulta(async () => (await leerMeta<boolean>(db, CLAVE_PERMISO_PC_CAIDO)) === true, [db], false);
  const aviso = solo ? avisoPuerta(lectura, problemaHojas)
    : caido && django && !abierta ? { mal: true, texto: "Este PC ya NO guarda solo las hojas APK: su permiso se quitó o venció. Tiene que entrar alguien." } : null;

  /** PC compartido: se va la sesión de esta persona (también la del servidor). La cola y la configuración quedan. */
  const salir = (): void => {
    if (sesion) void cerrarSesionServidor(servicios, sesion.rut);
    setSesion(null);
  };

  return (
    <>
      {(abierta || montada || conPermiso) && (
        <div key={vez} style={{ display: abierta ? "contents" : "none" }}>
          <Estacion alCambiarHojas={setProblemaHojas} {...(django && sesion ? { quien: sesion.nombre, onSalir: salir } : {})} />
        </div>
      )}
      {!abierta && (
        <div className="acceso-encima" role="dialog" aria-modal="true" aria-label={montada && sesion ? "Vuelve a entrar" : "Acceso al PC de estación"}>
          {aviso && <p className={aviso.mal ? "small" : "small muted"} role="status" style={{ textAlign: "center", ...(aviso.mal ? { color: "var(--crit-ink)", fontWeight: 600 } : {}) }}>{aviso.texto}</p>}
          <Login pc renovar={montada && sesion ? sesion.rut : null} />
        </div>
      )}
    </>
  );
}
