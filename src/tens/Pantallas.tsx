/**
 * Las pantallas de TENS, desde las camas hacia adentro: camas → paciente → anotar / resumen / pertenencias. Las usan la entrada
 * suelta (`App.tsx`) y la vista dentro de Kaptus (`VistaTens.tsx`); quién entra y con qué servicio habla lo decide cada una.
 *
 * Navegación con estado interno (sin router). Cada paso hacia adentro deja una entrada en el
 * historial (history.pushState) para que el botón atrás del teléfono vuelva un paso.
 * La app nunca espera al servidor: guarda en la base local, suma ahí y sincroniza aparte.
 */

import { useCallback, useEffect, useState } from "react";
import { CLASES_PERDIDA, CONFIG_POR_DEFECTO, relojDesfasado } from "./core";
import type { ClasePerdida, ConfigTens, RegistroTens, Totales } from "./core";
import { leerMetaTens } from "./datos/db";
import type { BaseTens } from "./datos/db";
import { estadoSync, leerErrorSync, leerRechazados } from "./datos/sync";
import type { DatosTens } from "./ui/formato";
import { hhmm } from "./ui/formato";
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

/** Lo que la base local tiene ahora. `yo`: de quién es la sesión, si hay que contar aparte lo que espera a otra persona. */
export async function cargarDatos(db: BaseTens, yo: string | null): Promise<DatosTens> {
  const [pacientes, todos, cola, estado, config, totales, rechazadosCola, error, pertenencias] = await Promise.all([
    db.pacientes.orderBy("cama").toArray(),
    db.registros.toArray(),
    db.cola.toArray(),
    estadoSync(db, yo),
    leerMetaTens<ConfigTens>(db, "config"),
    leerMetaTens<Record<string, Totales>>(db, "totales"),
    leerRechazados(db),
    leerErrorSync(db),
    db.pertenencias.toArray()
  ]);
  const idsRechazados = new Set(rechazadosCola.map((r) => r.id));
  const porId = new Map(todos.map((r) => [r.id, r]));
  return {
    ...estado,
    pacientes,
    registros: todos.filter((r) => !idsRechazados.has(r.id)),
    rechazados: rechazadosCola.map((r) => ({ ...r, registro: porId.get(r.id) ?? null })),
    porSubir: new Set(cola.filter((e) => e.estado === "pendiente").map((e) => e.id)),
    config: { ...CONFIG_POR_DEFECTO, ...(config ?? {}) },
    totalesServidor: totales ?? {},
    error,
    pertenencias
  };
}

interface Props {
  db: BaseTens;
  /** Correo de la sesión (marca «tú» y de quién es lo anotado). */
  yo: string | null;
  persona: string;
  /** Cambia cuando el sincronizador guardó algo: se vuelve a leer la base. */
  novedad: number;
  /** Las pérdidas que se ofrecen para anotar. */
  clases?: readonly ClasePerdida[];
  /** Cada persona sube solo lo suyo: se avisa lo que espera a otra (dentro de Kaptus). */
  porPersona?: boolean;
  /** Nombre por pid, solo en memoria. null: esta entrada no los muestra. */
  nombres?: ReadonlyMap<string, string> | null;
  desfaseAlEntrar?: boolean;
  alSincronizar: () => void;
  alSalir: () => void;
  textoSalir: string;
  alCambiarEnlace?: () => void;
}

export function Pantallas({ db, yo, persona, novedad, clases = CLASES_PERDIDA, porPersona = false, nombres = null, desfaseAlEntrar = false, alSincronizar, alSalir, textoSalir, alCambiarEnlace }: Props) {
  const [vista, setVista] = useState<Vista>({ p: "camas" });
  const [foto, setFoto] = useState<DatosTens | null>(null);
  const [ahora, setAhora] = useState(() => new Date());
  /** Lo propio sin subir al pedir la salida: se avisa antes de salir. */
  const [porSalir, setPorSalir] = useState<number | null>(null);
  const [desfaseEntrada, setDesfaseEntrada] = useState(desfaseAlEntrar);

  const recargar = useCallback(() => {
    setAhora(new Date());
    void cargarDatos(db, porPersona ? yo : null).then(setFoto, () => undefined);
  }, [db, yo, porPersona]);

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

  // Cada pantalla empieza arriba (si no, Anotar se abre a la altura en que quedó Paciente). En Kaptus se desplaza #raiz.
  useEffect(() => {
    window.scrollTo(0, 0);
    document.getElementById("raiz")?.scrollTo(0, 0);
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
  }, [recargar, novedad]);

  const pedirSalir = (): void => {
    if (!porPersona) return alSalir();
    void estadoSync(db, yo).then((e) => {
      const mias = e.pendientes - e.deOtros + e.pertenenciasMias;
      if (mias > 0) setPorSalir(mias); else alSalir();
    }, alSalir);
  };

  if (!foto) return <div className="t-app" />;
  const datos: DatosTens = { ...foto, nombres };

  const config = datos.config;
  // R25: se compara la hora del servidor con la hora del teléfono en el MISMO momento (la última
  // sincronización), no con la de ahora: un servidorEn guardado hace 10 min no es un reloj desfasado.
  const desfasado =
    datos.servidorEn !== null && datos.ultima !== null
      ? relojDesfasado(datos.servidorEn, new Date(datos.ultima), config)
      : desfaseEntrada;

  if (desfasado) {
    return (
      <div className="t-bloqueo" role="alert">
        <h2>La hora del teléfono no coincide</h2>
        <p>
          El reloj de este teléfono difiere en más de {config.minutosReloj} minutos de la hora del servidor
          {datos.servidorEn ? ` (servidor: ${hhmm(datos.servidorEn)})` : ""}. Corrige la hora del teléfono (ajuste automático) para poder anotar.
        </p>
        <button type="button" className="t-btn prim" onClick={() => { setDesfaseEntrada(false); alSincronizar(); }}>
          Ya la corregí, revisar de nuevo
        </button>
      </div>
    );
  }

  const barra = (
    <BarraEstado
      datos={datos}
      persona={persona}
      ahora={ahora}
      alSincronizar={alSincronizar}
      alSalir={pedirSalir}
      textoSalir={textoSalir}
      {...(alCambiarEnlace ? { alCambiarEnlace } : {})}
    />
  );

  const dialogoSalir = porSalir !== null && (
    <div className="t-velo" role="dialog" aria-modal="true" aria-labelledby="titulo-salir">
      <div className="t-dialogo">
        <h3 id="titulo-salir">{porSalir === 1 ? "Tienes 1 anotación sin subir" : `Tienes ${porSalir} anotaciones sin subir`}</h3>
        <p className="ink2">Quedan guardadas en este teléfono y solo suben cuando vuelvas a entrar tú, en este mismo teléfono.</p>
        <div className="t-dialogo-botones">
          <button type="button" className="t-btn prim" onClick={() => setPorSalir(null)}>Volver</button>
          <button type="button" className="t-btn" onClick={alSalir}>Cerrar sesión igual</button>
        </div>
      </div>
    </div>
  );

  const paciente = "pid" in vista ? datos.pacientes.find((p) => p.pid === vista.pid) ?? null : null;

  if (vista.p !== "camas" && !paciente) {
    return (
      <div className="t-app">
        {barra}
        {dialogoSalir}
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
      {dialogoSalir}
      {vista.p === "camas" && <Camas datos={datos} ahora={ahora} alAbrir={(pid) => navegar({ p: "paciente", pid })} />}
      {vista.p === "paciente" && paciente && (
        <Paciente
          paciente={paciente}
          datos={datos}
          ahora={ahora}
          yo={yo}
          db={db}
          clases={clases}
          alVolver={volver}
          alAnotar={(tipo, corrige, clase) => navegar({ p: "anotar", pid: paciente.pid, tipo, corrige, clase: clase ?? null })}
          alResumen={() => navegar({ p: "resumen", pid: paciente.pid })}
          alPertenencias={() => navegar({ p: "pertenencias", pid: paciente.pid })}
          alGuardado={() => { recargar(); alSincronizar(); }}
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
          clases={clases}
          yo={yo}
          db={db}
          alVolver={volver}
          alGuardado={() => { recargar(); alSincronizar(); volver(); }}
        />
      )}
      {vista.p === "resumen" && paciente && <Resumen paciente={paciente} datos={datos} ahora={ahora} alVolver={volver} />}
      {vista.p === "pertenencias" && paciente && (
        <main className="t-cuerpo">
          <button type="button" className="t-volver t-no-imprimir" onClick={volver}>‹ Paciente</button>
          <h2 className="t-no-imprimir">Pertenencias · Cama {paciente.cama}</h2>
          <Pertenencias
            paciente={paciente}
            datos={datos}
            ahora={ahora}
            persona={persona}
            yo={yo}
            db={db}
            alGuardado={() => { recargar(); alSincronizar(); }}
          />
        </main>
      )}
    </div>
  );
}
