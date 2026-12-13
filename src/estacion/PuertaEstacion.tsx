import { useEffect, useRef, useState } from "react";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { CLAVE_SESION, Login } from "../celular/Login";
import { borrarMeta } from "../datos/db";
import { useConexionServidor } from "../datos/conexionServidor";
import { CLAVE_ERROR_SYNC } from "../datos/sync";
import { Estacion } from "./Estacion";
import { useIdentidadesEnMemoria } from "./identidades";

/**
 * El PC de estación y su ingreso.
 *
 * Con el Apps Script (enlace o `google.script.run`) no hay ingreso: es la estación de siempre. Contra Django pide correo
 * y contraseña, con el mismo ingreso del celular, porque el servidor no entrega ni recibe nada sin sesión. Cuando la
 * sesión termina (09:00, 21:00 o la cierra el servidor) el ingreso aparece encima y la estación queda montada pero sin
 * mostrarse: nadie ve datos y lo que estaba a medio escribir sigue ahí. Sin señal no se expulsa a nadie: `correoSesion`
 * solo cambia si lo dice el servidor.
 */
export function PuertaEstacion() {
  const { api, db, sync } = useServicios();
  const sesion = useApp((s) => s.sesion);
  const setSesion = useApp((s) => s.setSesion);
  const django = useConexionServidor((c) => c.django);
  const correoSesion = useConexionServidor((c) => c.correoSesion);
  const abierta = !django || (sesion !== null && correoSesion === sesion.rut.toLowerCase());
  /** La estación ya se mostró y nadie salió: se conserva debajo del ingreso. */
  const [montada, setMontada] = useState(abierta);
  useEffect(() => { if (abierta) setMontada(true); }, [abierta]);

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

  /** PC compartido: se va la sesión de esta persona (también la del servidor). La cola y la configuración quedan. */
  const salir = async (): Promise<void> => {
    await db.meta.delete(CLAVE_SESION);
    api.olvidarSesion();
    useIdentidadesEnMemoria.getState().vaciar();
    setMontada(false);
    setSesion(null);
  };

  return (
    <>
      {(abierta || montada) && (
        <div style={{ display: abierta ? "contents" : "none" }}>
          <Estacion {...(django && sesion ? { quien: sesion.nombre, onSalir: () => void salir() } : {})} />
        </div>
      )}
      {!abierta && (
        <div className="acceso-encima" role="dialog" aria-modal="true" aria-label={montada && sesion ? "Vuelve a entrar" : "Acceso al PC de estación"}>
          <Login pc renovar={montada && sesion ? sesion.rut : null} />
        </div>
      )}
    </>
  );
}
