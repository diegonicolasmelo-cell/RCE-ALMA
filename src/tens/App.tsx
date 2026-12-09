/**
 * Kaptus TENS: conexión → PIN → camas → paciente → anotar / resumen.
 *
 * Navegación con estado interno (sin router). Cada paso hacia adentro deja una entrada en el
 * historial (history.pushState) para que el botón atrás del teléfono vuelva un paso.
 * La app nunca espera al servidor: guarda en la base local, suma ahí y sincroniza aparte.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CONFIG_POR_DEFECTO, relojDesfasado } from "./core";
import type { ClasePerdida, ConfigTens, RegistroTens, Totales } from "./core";
import { BaseTens, guardarMetaTens, leerMetaTens } from "./datos/db";
import { crearApiTens } from "./datos/api";
import type { ApiTens, RespuestaEntrar } from "./datos/api";
import { cerrarSesion, guardarSesion, leerSesion } from "./datos/sesion";
import type { SesionTens } from "./datos/sesion";
import { borrarConexion, leerConexion } from "./datos/conexion";
import type { ConexionTens } from "./datos/conexion";
import { SincronizadorTens, estadoSync, leerErrorSync, leerRechazados } from "./datos/sync";
import type { DatosTens } from "./ui/formato";
import { hhmm } from "./ui/formato";
import { Conectar } from "./ui/Conectar";
import { Entrar } from "./ui/Entrar";
import { Camas } from "./ui/Camas";
import { Paciente } from "./ui/Paciente";
import { Anotar } from "./ui/Anotar";
import { Resumen } from "./ui/Resumen";
import { Pertenencias } from "./ui/Pertenencias";
import { BarraEstado } from "./ui/BarraEstado";

export type Vista =
  | { p: "camas" }
  | { p: "paciente"; pid: string }
  | { p: "anotar"; pid: string; tipo: "TEMPERATURA" | "PERDIDA"; corrige: RegistroTens | null; clase: ClasePerdida | null }
  | { p: "resumen"; pid: string }
  | { p: "pertenencias"; pid: string };

/** Correo de quien tiene la sesión: el servidor lo usa como `autor` (sirve para R24 y para mostrar «tú»). */
const CLAVE_CORREO = "kaptus-tens:correo";

const db = new BaseTens();

async function cargarDatos(): Promise<DatosTens> {
  const [pacientes, todos, cola, estado, config, totales, rechazadosCola, error, pertenencias] = await Promise.all([
    db.pacientes.orderBy("cama").toArray(),
    db.registros.toArray(),
    db.cola.toArray(),
    estadoSync(db),
    leerMetaTens<ConfigTens>(db, "config"),
    leerMetaTens<Record<string, Totales>>(db, "totales"),
    leerRechazados(db),
    leerErrorSync(db),
    db.pertenencias.toArray()
  ]);
  const idsRechazados = new Set(rechazadosCola.map((r) => r.id));
  const porId = new Map(todos.map((r) => [r.id, r]));
  return {
    pacientes,
    registros: todos.filter((r) => !idsRechazados.has(r.id)),
    rechazados: rechazadosCola.map((r) => ({ ...r, registro: porId.get(r.id) ?? null })),
    porSubir: new Set(cola.filter((e) => e.estado === "pendiente").map((e) => e.id)),
    pendientes: estado.pendientes,
    ultima: estado.ultima,
    servidorEn: estado.servidorEn,
    censoEn: estado.censoEn,
    config: { ...CONFIG_POR_DEFECTO, ...(config ?? {}) },
    totalesServidor: totales ?? {},
    error,
    pertenencias
  };
}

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
  const [vista, setVista] = useState<Vista>({ p: "camas" });
  const [datos, setDatos] = useState<DatosTens | null>(null);
  const [ahora, setAhora] = useState(() => new Date());
  const [desfaseAlEntrar, setDesfaseAlEntrar] = useState(false);
  const sincro = useRef<SincronizadorTens | null>(null);

  const api: ApiTens | null = useMemo(() => (conexion ? crearApiTens(conexion.url, conexion.llave) : null), [conexion]);

  const recargar = useCallback(() => {
    setAhora(new Date());
    void cargarDatos().then(setDatos, () => undefined);
  }, []);

  // Historial: la primera entrada es Camas; atrás desde Paciente vuelve a Camas.
  useEffect(() => {
    history.replaceState({ vista: { p: "camas" } }, "");
    const alVolver = (e: PopStateEvent) => {
      const v = (e.state as { vista?: Vista } | null)?.vista;
      setVista(v ?? { p: "camas" });
    };
    window.addEventListener("popstate", alVolver);
    return () => window.removeEventListener("popstate", alVolver);
  }, []);

  // Cada pantalla empieza arriba (si no, Anotar se abre a la altura en que quedó Paciente).
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [vista]);

  const navegar = useCallback((v: Vista) => {
    history.pushState({ vista: v }, "");
    setVista(v);
  }, []);
  const volver = useCallback(() => history.back(), []);

  // Reloj de pantalla (turno en curso, frescura) y foto de la base.
  useEffect(() => {
    recargar();
    const t = setInterval(recargar, 20_000);
    return () => clearInterval(t);
  }, [recargar]);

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
      recargar();
    });
    sincro.current = s;
    s.iniciar();
    return () => {
      s.detener();
      sincro.current = null;
    };
  }, [api, sesion, recargar]);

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
    setVista({ p: "camas" });
    history.replaceState({ vista: { p: "camas" } }, "");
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
  if (!datos) return <div className="t-app" />;

  const config = datos.config;
  // R25: se compara la hora del servidor con la hora del teléfono en el MISMO momento (la última
  // sincronización), no con la de ahora: un servidorEn guardado hace 10 min no es un reloj desfasado.
  const desfasado =
    datos.servidorEn !== null && datos.ultima !== null
      ? relojDesfasado(datos.servidorEn, new Date(datos.ultima), config)
      : desfaseAlEntrar;

  if (desfasado) {
    return (
      <div className="t-bloqueo" role="alert">
        <h2>La hora del teléfono no coincide</h2>
        <p>
          El reloj de este teléfono difiere en más de {config.minutosReloj} minutos de la hora del servidor
          {datos.servidorEn ? ` (servidor: ${hhmm(datos.servidorEn)})` : ""}. Corrige la hora del teléfono (ajuste automático) para poder anotar.
        </p>
        <button type="button" className="t-btn prim" onClick={() => { setDesfaseAlEntrar(false); sincronizarYa(); }}>
          Ya la corregí, revisar de nuevo
        </button>
      </div>
    );
  }

  const barra = (
    <BarraEstado
      datos={datos}
      persona={sesion.persona.nombre}
      ahora={ahora}
      alSincronizar={sincronizarYa}
      alCambiarPersona={cambiarPersona}
      alCambiarEnlace={olvidarConexion}
    />
  );

  const paciente = "pid" in vista ? datos.pacientes.find((p) => p.pid === vista.pid) ?? null : null;

  if (vista.p !== "camas" && !paciente) {
    return (
      <div className="t-app">
        {barra}
        <div className="t-cuerpo">
          <div className="t-aviso warn">Este paciente ya no está en la lista de camas del teléfono.</div>
          <button type="button" className="t-btn ancho" onClick={volver}>Volver a camas</button>
        </div>
      </div>
    );
  }

  return (
    <div className="t-app">
      {barra}
      {vista.p === "camas" && <Camas datos={datos} ahora={ahora} alAbrir={(pid) => navegar({ p: "paciente", pid })} />}
      {vista.p === "paciente" && paciente && (
        <Paciente
          paciente={paciente}
          datos={datos}
          ahora={ahora}
          yo={correo}
          db={db}
          alVolver={volver}
          alAnotar={(tipo, corrige, clase) => navegar({ p: "anotar", pid: paciente.pid, tipo, corrige, clase: clase ?? null })}
          alResumen={() => navegar({ p: "resumen", pid: paciente.pid })}
          alPertenencias={() => navegar({ p: "pertenencias", pid: paciente.pid })}
          alGuardado={() => { recargar(); sincronizarYa(); }}
        />
      )}
      {vista.p === "anotar" && paciente && (
        <Anotar
          key={`${vista.tipo}-${vista.clase ?? ""}-${vista.corrige?.id ?? "nuevo"}`}
          paciente={paciente}
          tipo={vista.tipo}
          corrige={vista.corrige}
          claseFija={vista.corrige ? null : vista.clase}
          datos={datos}
          yo={correo}
          db={db}
          alVolver={volver}
          alGuardado={() => { recargar(); sincronizarYa(); volver(); }}
        />
      )}
      {vista.p === "resumen" && paciente && <Resumen paciente={paciente} datos={datos} ahora={ahora} alVolver={volver} />}
      {vista.p === "pertenencias" && paciente && (
        <Pertenencias
          paciente={paciente}
          datos={datos}
          ahora={ahora}
          persona={sesion.persona.nombre}
          db={db}
          alVolver={volver}
          alGuardado={() => { recargar(); sincronizarYa(); }}
        />
      )}
    </div>
  );
}
