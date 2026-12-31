/**
 * Las pantallas de TENS dentro de Kaptus, con el marco, las tarjetas y la consulta por cama de la app: camas → control, y aparte
 * lo guardado (hoja de registro, resumen y pertenencias). Cada paso hacia adentro deja una entrada en el historial, para que el
 * botón atrás del teléfono vuelva un paso. Nunca espera al servidor: guarda en la base local y sincroniza aparte.
 */

import { useCallback, useEffect, useState } from "react";
import { Wifi, WifiOff, X } from "lucide-react";
import { etiquetaTurno, turnoDe } from "@core/index";
import { AZUL_MARINO, CabeceraMarca, PaisajeCoquimbo } from "../../app/Marca";
import { useAspecto } from "../../app/aspecto";
import { useApp } from "../../app/store";
import { BotonHorizontal } from "../../celular/Horizontal";
import { CabeceraInicio, PanelCuenta } from "../../celular/Inicio";
import { TecladoPropio } from "../../celular/TecladoPropio";
import { usePellizco } from "../../celular/pellizco";
import { relojDesfasado } from "../core";
import { cargarDatos } from "../Pantallas";
import { cambiarMio, leerMios } from "../datos/db";
import type { BaseTens } from "../datos/db";
import { estadoSync } from "../datos/sync";
import { CENSO_VIEJO_MS, ERRORES } from "../ui/BarraEstado";
import { Pertenencias } from "../ui/Pertenencias";
import type { BorradorLista } from "../ui/Pertenencias";
import { CONTROL_VACIO, controlVacio, textoControl } from "../ui/anotacion";
import type { ControlTens } from "../ui/anotacion";
import type { DatosTens } from "../ui/formato";
import { camasEnOrden, cuando, demografia, hhmm, nombreDe } from "../ui/formato";
import { Camas, ElegirPacientes } from "./Camas";
import type { Pestana } from "./Camas";
import { Control } from "./Control";
import { Dialogo } from "./Dialogo";
import { Hoja } from "./Hoja";
import { Resumen } from "./Resumen";

type Vista = { p: "camas" } | { p: "elegir" } | { p: "control"; pid: string } | { p: "consulta"; pid: string; pestana: Pestana };
const PESTANAS: readonly (readonly [Pestana, string])[] = [["hoja", "Hoja de registro"], ["resumen", "Resumen"], ["pertenencias", "Pertenencias"]];

interface Props {
  db: BaseTens;
  /** Correo de la sesión (marca «tú» y de quién es lo anotado). */
  yo: string;
  persona: string;
  /** Cambia cuando el sincronizador guardó algo: se vuelve a leer la base. */
  novedad: number;
  /** Nombre por pid, solo en memoria. */
  nombres: ReadonlyMap<string, string>;
  alSincronizar: () => void;
  alSalir: () => void;
}

export function PantallasKaptus({ db, yo, persona, novedad, nombres, alSincronizar, alSalir }: Props) {
  const [vista, setVista] = useState<Vista>({ p: "camas" });
  /** Controles y listas de pertenencias a medio escribir, por paciente; solo en memoria. */
  const [controles, setControles] = useState<Record<string, ControlTens>>({});
  const [listas, setListas] = useState<Record<string, BorradorLista>>({});
  const [foto, setFoto] = useState<DatosTens | null>(null);
  const [ahora, setAhora] = useState(() => new Date());
  const [cuenta, setCuenta] = useState(false);
  /** Lo propio sin subir al pedir la salida: se avisa antes de salir. */
  const [porSalir, setPorSalir] = useState<number | null>(null);
  const avisar = useApp((s) => s.avisar);
  const pellizco = usePellizco<HTMLDivElement>(vista.p === "consulta" && vista.pestana === "hoja");
  // Cada pantalla de la consulta empieza arriba. Con llaves: Chrome nuevo devuelve una promesa y React la tomaría por limpieza.
  useEffect(() => { void pellizco.ref.current?.scrollTo(0, 0); }, [vista]); // eslint-disable-line react-hooks/exhaustive-deps
  useAspecto(ahora, vista.p === "elegir" ? AZUL_MARINO : null);

  const recargar = useCallback(() => {
    setAhora(new Date());
    void Promise.all([cargarDatos(db, yo), leerMios(db, yo)]).then(([d, mios]) => setFoto({ ...d, mios: new Set(mios) }), () => undefined);
  }, [db, yo]);

  // Historial: la primera entrada es Camas.
  useEffect(() => {
    history.replaceState({ vista: { p: "camas" } }, "");
    const alVolver = (e: PopStateEvent) => setVista((e.state as { vista?: Vista } | null)?.vista ?? { p: "camas" });
    window.addEventListener("popstate", alVolver);
    return () => window.removeEventListener("popstate", alVolver);
  }, []);
  const navegar = (v: Vista): void => { history.pushState({ vista: v }, ""); setVista(v); };
  /** De un paciente o pestaña a otro sin acumular pasos: atrás vuelve a donde se partió. */
  const cambiar = (v: Vista): void => { history.replaceState({ vista: v }, ""); setVista(v); };
  const volver = (): void => history.back();

  // Reloj de pantalla (turno en curso, frescura) y foto de la base.
  useEffect(() => {
    recargar();
    const t = setInterval(recargar, 20_000);
    return () => clearInterval(t);
  }, [recargar, novedad]);

  if (!foto) return <div className="app-cel inicio" />;
  const datos: DatosTens = { ...foto, nombres };

  // R25: se compara la hora del servidor con la del teléfono en el MISMO momento (la última sincronización), no con la de ahora.
  if (datos.servidorEn !== null && datos.ultima !== null && relojDesfasado(datos.servidorEn, new Date(datos.ultima), datos.config)) {
    return (
      <div className="t-bloqueo" role="alert">
        <h2>La hora del teléfono no coincide</h2>
        <p>El reloj de este teléfono difiere en más de {datos.config.minutosReloj} minutos de la hora del servidor (servidor: {hhmm(datos.servidorEn)}). Corrige la hora del teléfono (ajuste automático) para poder anotar.</p>
        <button type="button" className="btn primary" onClick={alSincronizar}>Ya la corregí, revisar de nuevo</button>
      </div>
    );
  }

  const { mios, otras } = camasEnOrden(datos);
  const orden = [...mios, ...otras];
  const cama = (pid: string): string => { const p = datos.pacientes.find((x) => x.pid === pid); return p ? `cama ${p.cama}` : "un paciente que ya no está en la lista"; };
  const sinGuardar = new Set(Object.keys(controles).filter((pid) => !controlVacio(controles[pid] ?? CONTROL_VACIO)));
  const listasSinGuardar = Object.keys(listas);
  const algoEscrito = sinGuardar.size + listasSinGuardar.length > 0;
  const pedirSalir = (): void => {
    setCuenta(false);
    void estadoSync(db, yo).then((e) => e.pendientes - e.deOtros + e.pertenenciasMias, () => 0).then((mias) => { if (mias > 0 || algoEscrito) setPorSalir(mias); else alSalir(); });
  };

  const pendientes = datos.pendientes - datos.deOtros + datos.pertenenciasMias;
  const ajenos = datos.deOtros + datos.pertenenciasDeOtros;
  const err = datos.error?.codigo ?? null;
  const online = err !== "RED" && navigator.onLine;
  const sync = { online, pendientes, noSube: err !== null && err !== "RED" && pendientes > 0, sincronizar: alSincronizar };
  const turno = turnoDe(ahora);

  const encima = (
    <>
      {porSalir !== null && (
        <Dialogo titulo={porSalir === 0 ? "Tienes algo sin guardar" : porSalir === 1 ? "Tienes 1 anotación sin subir" : `Tienes ${porSalir} anotaciones sin subir`} alCerrar={() => setPorSalir(null)} botones={<>
          <button type="button" className="btn" onClick={alSalir}>Cerrar sesión igual</button>
          <button type="button" className="btn primary" onClick={() => setPorSalir(null)}>Volver</button>
        </>}>
          {porSalir > 0 && <p style={{ margin: 0 }}>Quedan guardadas en este teléfono y solo suben cuando vuelvas a entrar tú, en este mismo teléfono.</p>}
          {sinGuardar.size > 0 && <p style={{ margin: 0 }}><b>Se pierde el control sin guardar</b> en: {[...sinGuardar].map(cama).join(", ")}.</p>}
          {listasSinGuardar.length > 0 && <p style={{ margin: 0 }}><b>Se pierde la lista de pertenencias sin guardar</b> en: {listasSinGuardar.map(cama).join(", ")}.</p>}
        </Dialogo>
      )}
      <TecladoPropio />
    </>
  );
  /** Lo que Kaptus dice arriba cuando la lista o la conexión no están bien. */
  const avisos = (
    <>
      {err !== null && err !== "RED" && <div className="notice crit small t-aviso-marco" role="status">{ERRORES[err] ?? err}</div>}
      {datos.censoEn && ahora.getTime() - Date.parse(datos.censoEn) > CENSO_VIEJO_MS && <div className="notice warn small t-aviso-marco" role="status">Lista de camas de las {hhmm(datos.censoEn)}: puede no estar al día</div>}
      {ajenos > 0 && <div className="notice warn small t-aviso-marco" role="status">{ajenos === 1 ? "Hay 1 anotación de otra persona sin subir: sube" : `Hay ${ajenos} anotaciones de otras personas sin subir: suben`} cuando esa persona entre en este teléfono</div>}
    </>
  );
  const cabeceraInicio = <CabeceraInicio nombre={persona} sync={sync} nAvisos={0} onCuenta={() => setCuenta(true)} />;
  const panelCuenta = cuenta && <PanelCuenta nombre={persona} rol="TENS" turno={turno} nMias={mios.length} sync={sync} onCerrar={() => setCuenta(false)} onSalir={pedirSalir} />;

  if (vista.p === "elegir") {
    return (
      <div className="app-cel inicio elegir">
        <CabeceraMarca mini />
        {cabeceraInicio}
        <ElegirPacientes datos={datos} alMarcar={(pid) => void cambiarMio(db, yo, pid).then(recargar)} alListo={volver} />
        <PaisajeCoquimbo />
        {panelCuenta}
        {encima}
      </div>
    );
  }
  if (vista.p === "camas") {
    return (
      <div className="app-cel inicio">
        {cabeceraInicio}
        {avisos}
        <Camas datos={datos} ahora={ahora} sinGuardar={sinGuardar} listaSinGuardar={new Set(listasSinGuardar)} alControl={(pid) => navegar({ p: "control", pid })} alConsultar={(pid, pestana) => navegar({ p: "consulta", pid, pestana })} alElegir={() => navegar({ p: "elegir" })} />
        {panelCuenta}
        {encima}
      </div>
    );
  }

  const paciente = datos.pacientes.find((p) => p.pid === vista.pid);
  if (!paciente) {
    const escrito = [textoControl(controles[vista.pid] ?? CONTROL_VACIO), listas[vista.pid]?.texto].filter(Boolean).join(" · Pertenencias: ");
    return (
      <div className="app-cel">
        <div className="cel-cuerpo">
          <div className="notice warn">Este paciente ya no está en la lista de camas del teléfono.</div>
          {escrito && <div className="notice crit" role="alert">Quedó sin guardar: {escrito}</div>}
          <button type="button" className="btn" onClick={volver}>Volver a los pacientes</button>
        </div>
        {encima}
      </div>
    );
  }
  const lugar = orden.findIndex((p) => p.pid === paciente.pid);
  const anterior = lugar > 0 ? orden[lugar - 1] ?? null : null;
  const siguiente = lugar >= 0 ? orden[lugar + 1] ?? null : null;
  const guardado = (): void => { recargar(); alSincronizar(); };

  if (vista.p === "control") {
    const valor = controles[paciente.pid] ?? CONTROL_VACIO;
    return (
      <div className="app-cel">
        <div className="cel-top">
          <span>{persona} · {etiquetaTurno(turno)}</span>
          <button type="button" className="linkbtn" style={{ padding: 0, ...(sync.noSube ? { color: "var(--crit-ink)" } : {}) }} onClick={alSincronizar} aria-label="Sincronizar ahora">
            {online ? <Wifi size={14} aria-hidden /> : <WifiOff size={14} aria-hidden />} {online ? "En línea" : "Sin señal"}{pendientes > 0 ? ` · ${pendientes} por subir` : ""}{sync.noSube ? " · no sube" : ""}
          </button>
        </div>
        <div className="ctl-cabeza">
          <button type="button" className="linkbtn" style={{ padding: 0 }} onClick={volver}>‹ Pacientes</button>
          <h1>Control · Cama {paciente.cama}</h1>
          <span className="fecha">{ahora.toLocaleDateString("es-CL", { weekday: "short", day: "numeric", month: "short" }).replace(/[,.]/g, "")}</span>
        </div>
        <div className="banda" aria-label="Paciente">
          <div className="l1" style={{ justifyContent: "space-between" }}>
            <b>{nombreDe(datos, paciente)}</b>
            <button type="button" className="linkbtn t-enlace-banda" style={{ padding: 0 }} onClick={() => navegar({ p: "consulta", pid: paciente.pid, pestana: "hoja" })}>Hoja de registro ›</button>
          </div>
          <div className="l2">{demografia(paciente)} · ingreso {cuando(paciente.ingreso, ahora)}</div>
        </div>
        {avisos}
        {paciente.ocupando ? (
          <Control
            key={paciente.pid}
            paciente={paciente} datos={datos} ahora={ahora} yo={yo} db={db}
            valor={valor}
            alCambiar={(c) => setControles((x) => ({ ...x, [paciente.pid]: c }))}
            anterior={anterior} siguiente={siguiente}
            alIr={(p) => cambiar({ p: "control", pid: p.pid })}
            alGuardado={(texto, destino) => {
              avisar(online ? texto : `${texto} Sin señal: se sube cuando vuelva la conexión.`);
              guardado();
              // Si mientras guardaba se volvió atrás, ya no hay de dónde salir.
              const enPantalla = (history.state as { vista?: Vista } | null)?.vista;
              if (enPantalla?.p !== "control" || enPantalla.pid !== paciente.pid) return;
              if (destino) cambiar({ p: "control", pid: destino.pid }); else volver();
            }}
          />
        ) : (
          <div className="cel-cuerpo">
            <div className="notice warn">Este paciente ya no aparece en el censo: sus registros son de solo lectura.</div>
            {!controlVacio(valor) && <>
              <div className="notice crit" role="alert">Quedó un control sin guardar: {textoControl(valor)}. El paciente ya no está en la lista de camas y no se puede guardar aquí.</div>
              <button type="button" className="btn" onClick={() => { setControles((x) => ({ ...x, [paciente.pid]: CONTROL_VACIO })); volver(); }}>Descartar lo escrito</button>
            </>}
          </div>
        )}
        {encima}
      </div>
    );
  }

  const { pestana } = vista;
  const ir = (pid: string, a: Pestana): void => { pellizco.setZoom(1); cambiar({ p: "consulta", pid, pestana: a }); };
  return (
    <div className="app-cel">
      <div className="sabana-cel fa-capa consulta-cama" role="dialog" aria-label={`Consulta · Cama ${paciente.cama}`}>
        <div className="sabana-cel-cab t-no-imprimir">
          <button type="button" className="fa-flecha fa-cerrar" aria-label="Volver" onClick={volver}><X size={18} aria-hidden /></button>
          <h2>{PESTANAS.find(([k]) => k === pestana)?.[1]} · Cama {paciente.cama}</h2>
          {pestana === "hoja" && <BotonHorizontal />}
        </div>
        <div className="sabana-cel-extra t-no-imprimir">
          <span className="paciente-rce"><b>{nombreDe(datos, paciente)}</b><span className="small muted"> · {demografia(paciente)} · ingreso {cuando(paciente.ingreso, ahora)}</span></span>
          {!paciente.ocupando && <span className="pill warn">Fuera del censo · solo lectura</span>}
        </div>
        <div className="t-no-imprimir">{avisos}</div>
        <div className="fa-pestanas t-no-imprimir" role="tablist" aria-label="Qué ver">
          {PESTANAS.map(([k, t]) => <button key={k} type="button" role="tab" aria-selected={pestana === k} onClick={() => ir(paciente.pid, k)}>{t}</button>)}
        </div>
        <div className="sabana-cel-cuerpo" ref={pellizco.ref}>
          {pestana === "hoja" && (
            <>
              <div className="sabana-zoom" style={{ zoom: pellizco.zoom }}><Hoja key={paciente.pid} paciente={paciente} datos={datos} ahora={ahora} yo={yo} db={db} alGuardado={guardado} /></div>
              <div className="zoom-ctrl" role="group" aria-label="Tamaño">
                <button type="button" aria-label="Alejar" onClick={() => pellizco.setZoom(pellizco.zoom - 0.25)}>−</button>
                <button type="button" aria-label="Tamaño normal" onClick={() => pellizco.setZoom(1)}>{Math.round(pellizco.zoom * 100)} %</button>
                <button type="button" aria-label="Acercar" onClick={() => pellizco.setZoom(pellizco.zoom + 0.25)}>+</button>
              </div>
            </>
          )}
          {pestana === "resumen" && <Resumen paciente={paciente} datos={datos} ahora={ahora} avisar={avisar} />}
          {pestana === "pertenencias" && (
            <Pertenencias
              key={paciente.pid}
              paciente={paciente} datos={datos} ahora={ahora} persona={persona} yo={yo} db={db} alGuardado={guardado}
              borrador={listas[paciente.pid]}
              alBorrador={(t) => setListas(({ [paciente.pid]: _, ...x }) => (t === null ? x : { ...x, [paciente.pid]: t }))}
            />
          )}
        </div>
        {orden.length > 1 && lugar >= 0 && (
          <div className="fa-pie t-no-imprimir">
            <button type="button" className="btn sm" disabled={!anterior} onClick={() => anterior && ir(anterior.pid, "hoja")}>{anterior ? `‹ Cama ${anterior.cama}` : "‹"}</button>
            <button type="button" className="btn sm primary" disabled={!siguiente} onClick={() => siguiente && ir(siguiente.pid, "hoja")}>{siguiente ? `Siguiente: Cama ${siguiente.cama} ›` : "›"}</button>
          </div>
        )}
      </div>
      {encima}
    </div>
  );
}
