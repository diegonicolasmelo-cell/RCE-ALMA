/**
 * La entrada suelta de TENS (`/app/tens/`): conexión → PIN → pantallas (`Pantallas.tsx`).
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { relojDesfasado } from "./core";
import { BaseTens, guardarMetaTens } from "./datos/db";
import { crearApiTens } from "./datos/api";
import type { ApiTens, RespuestaEntrar } from "./datos/api";
import { cerrarSesion, guardarSesion, leerSesion } from "./datos/sesion";
import type { SesionTens } from "./datos/sesion";
import { borrarConexion, leerConexion } from "./datos/conexion";
import type { ConexionTens } from "./datos/conexion";
import { SincronizadorTens } from "./datos/sync";
import { Conectar } from "./ui/Conectar";
import { Entrar } from "./ui/Entrar";
import { Pantallas } from "./Pantallas";

/** Correo de quien tiene la sesión: el servidor lo usa como `autor` (sirve para R24 y para mostrar «tú»). */
const CLAVE_CORREO = "kaptus-tens:correo";

const db = new BaseTens();

function leerCorreo(): string | null {
  try {
    return localStorage.getItem(CLAVE_CORREO);
  } catch {
    return null;
  }
}

export function App() {
  const [conexion, setConexion] = useState<ConexionTens | null>(() => leerConexion());
  const [sesion, setSesion] = useState<SesionTens | null>(() => leerSesion());
  const [correo, setCorreo] = useState<string | null>(() => leerCorreo());
  const [avisoEntrar, setAvisoEntrar] = useState<string | null>(null);
  const [novedad, setNovedad] = useState(0);
  const [desfaseAlEntrar, setDesfaseAlEntrar] = useState(false);
  const sincro = useRef<SincronizadorTens | null>(null);

  const api: ApiTens | null = useMemo(() => (conexion ? crearApiTens(conexion.url, conexion.llave) : null), [conexion]);

  // Sincronización mientras haya sesión. Ante SESION se vuelve al PIN sin tocar la cola (R16).
  useEffect(() => {
    if (!api || !sesion) return;
    const s = new SincronizadorTens(db, api, () => {
      const err = s.ultimoError();
      if (err && (err.codigo === "SESION" || err.codigo === "DESACTIVADA" || err.codigo === "BLOQUEADA")) {
        cerrarSesion();
        setAvisoEntrar(
          err.codigo === "SESION"
            ? "La sesión venció. Ingresa tu PIN de nuevo: lo anotado sigue guardado en el teléfono."
            : err.codigo === "BLOQUEADA"
              ? "Tu acceso está bloqueado. Pide a coordinación que lo desbloquee. Lo anotado sigue guardado."
              : "Tu acceso fue desactivado. Lo anotado sigue guardado y se subirá con otra sesión."
        );
        setSesion(null);
      }
      setNovedad((n) => n + 1);
    });
    sincro.current = s;
    s.iniciar();
    return () => {
      s.detener();
      sincro.current = null;
    };
  }, [api, sesion]);

  const sincronizarYa = useCallback(() => {
    void sincro.current?.ahora();
  }, []);

  const alEntrar = useCallback(async (r: RespuestaEntrar, correoUsado: string) => {
    guardarSesion({ token: r.sesion, vence: r.vence, persona: r.persona });
    try {
      localStorage.setItem(CLAVE_CORREO, correoUsado.trim().toLowerCase());
    } catch {
      // Sin localStorage la app sigue; solo pierde el «tú» y el aviso de doble anotación propia.
    }
    await guardarMetaTens(db, "config", r.config);
    setDesfaseAlEntrar(relojDesfasado(r.servidorEn, new Date(), r.config));
    setCorreo(correoUsado.trim().toLowerCase());
    setAvisoEntrar(null);
    setSesion(leerSesion());
  }, []);

  const cambiarPersona = useCallback(() => {
    const s = leerSesion();
    sincro.current?.detener();
    if (s && api) void api.salir(s.token);
    cerrarSesion();
    setAvisoEntrar(null);
    setSesion(null);
  }, [api]);

  const olvidarConexion = useCallback(() => {
    sincro.current?.detener();
    cerrarSesion();
    borrarConexion();
    setSesion(null);
    setConexion(null);
  }, []);

  if (!conexion || !api) return <Conectar alConectar={setConexion} />;
  if (!sesion) {
    return (
      <Entrar
        api={api}
        aviso={avisoEntrar}
        correoPrevio={correo}
        alEntrar={alEntrar}
        alCambiarEnlace={olvidarConexion}
      />
    );
  }
  return (
    <Pantallas
      db={db}
      yo={correo}
      persona={sesion.persona.nombre}
      novedad={novedad}
      desfaseAlEntrar={desfaseAlEntrar}
      alSincronizar={sincronizarYa}
      alSalir={cambiarPersona}
      textoSalir="Cambiar de persona"
      alCambiarEnlace={olvidarConexion}
    />
  );
}
