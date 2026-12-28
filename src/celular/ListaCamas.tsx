import { ArrowLeftRight, ClipboardList, LogOut, Printer, Sheet, Stethoscope, Timer, Zap } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import {
  camaRce,
  diaDeEstadia,
  CAMAS_UNIDAD,
  distingueIngreso,
  contextoFiltros,
  soloLectura,
  botonExtubacion,
  nombreCama,
  apkVigente,
  esViaAereaArtificial,
  estadoFlujoPve,
  estadoProno,
  filtrosPorCambiar,
  bnmEnCurso,
  bnmVigente,
  ETIQUETA_ELEMENTO,
  horasDeVm,
  eventosSinMonitorizar,
  columnasApk,
  documentoApkHtml,
  calcularPbw,
} from "@core/index";
import type { Control, Episodio, EventoClinico, ValidacionApk } from "@core/index";
import { useServicios } from "../app/contexto";
import { useAhora, useConsulta } from "../app/hooks";
import { useApp } from "../app/store";
import { Pildora } from "./componentes";
import { CompletarRem, IngresoRapido } from "./IngresoRapido";
import { TrasladoCama } from "./TrasladoCama";
import { useAtras } from "./Inicio";
import { ConsultaCama } from "./ConsultaCama";
import { VisorHoja } from "./VisorHoja";
import { AbrirConRut } from "./AbrirConRut";
import { MetasChips, MetasEngranaje } from "./MetasCama";
import { fechaIngreso, htmlListaDelDia, textoViaCama } from "./listaDia";
import { CompletarRce, PreguntaMismo, esNombreProvisorio } from "./ingresoRce";
import { traerDeVuelta, useReflejoRce } from "./reflejoRce";
import type { ResultadoVuelta } from "./reflejoRce";
import { borrarMeta } from "../datos/db";
import { CLAVE_ALTA_NO_ENVIADA, pidRceDe } from "../datos/sync";
export { textoViaCama };
import { usePacientesRce } from "./pacientesRce";
import { datosDeLaTarjeta, faltaRutEnRce } from "./pacienteALaVista";
import { PREFIJO_INGRESO_PENDIENTE } from "./ingresoPendiente";
import type { IngresoPendiente } from "./ingresoPendiente";
import type { PacienteConsulta } from "./ConsultaCama";

interface Fila {
  readonly ep: Episodio;
  readonly ultimo: Control | null;
  readonly eventos: readonly EventoClinico[];
  readonly apks: readonly ValidacionApk[];
}

const haceTexto = (min: number): string => (min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`);

const TEXTO_VUELTA: Readonly<Record<ResultadoVuelta, string>> = {
  OK: "volvió a la app con sus registros. Confirma en el PC que también sigue en su cama.",
  SIN_CONEXION: "no se pudo traer de vuelta porque falló la conexión con el servidor. Inténtalo de nuevo.",
  CAMA_OCUPADA: "la cama ya tiene a otro paciente en la app. Revísala antes de seguir.",
  YA_ACTIVO: "el paciente ya está activo en la app.",
  NO_ESTA: "no se pudo traer de vuelta: el alta cambió o la app ya no la encuentra. Espera unos minutos y revisa la cama."
};

const cuando = (iso: string): string => new Date(iso).toLocaleString("es-CL", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

/** Camas como tarjetas: de cada una se va a un control o a una evaluacion puntual. */
export function ListaCamas() {
  const { repo, db, api } = useServicios();
  const sesion = useApp((s) => s.sesion)!;
  const lectura = soloLectura(sesion.rol);
  const irA = useApp((s) => s.irA);
  // Nombre y edad (24-nov-2026, Diego: por ahora todos los ven): llegan del RCE y viven en memoria.
  const pacientesRce = usePacientesRce((s) => s.porCama);
  const enlacesRce = usePacientesRce((s) => s.enlaces);
  const censoRce = usePacientesRce((s) => s.censo);
  const dudasRce = useReflejoRce((s) => s.dudas);
  const altasSinRce = useReflejoRce((s) => s.altas);
  const misCamas = useApp((s) => s.misCamas);
  const ahora = useAhora(30_000);
  const avisar = useApp((s) => s.avisar);
  /** Vuelta por confirmar: la cama, el paciente del RCE y la hora del alta que se tenían a la vista al tocar el botón. */
  const [vuelta, setVuelta] = useState<{ readonly cama: string; readonly pid: string; readonly altaEn: string; readonly nombre: string; readonly enviando: boolean } | null>(null);
  const [ingresando, setIngresando] = useState<string | null>(null);
  /** Paciente al que se le esta cambiando la cama (panel flotante con las camas libres). */
  const [trasladando, setTrasladando] = useState<Episodio | null>(null);
  /** Paciente al que se le completan la edad y el diagnostico REM. */
  const [remDe, setRemDe] = useState<Episodio | null>(null);
  const pedirEvento = useApp((s) => s.pedirEvento);
  /** Sabana abierta desde la tarjeta de una cama (Diego, 21-nov-2026: la de CUALQUIER cama, para la entrega). */
  // 6-dic-2026: la «sábana» se llama «Hoja de registro» y se abre en la consulta por cama (con Exámenes), aunque no haya controles.
  const [sabana, setSabana] = useState<{ pacientes: readonly PacienteConsulta[]; episodioId: string } | null>(null);
  /** Hoja abierta para mirar e imprimir: la APK de un paciente o la lista del día (28-nov-2026). */
  const [hoja, setHoja] = useState<{ titulo: string; html: string } | null>(null);
  /** «Completar en el RCE» (28-nov-2026): nombre, RUT y diagnóstico, o abrir la cama allá. */
  const [completar, setCompletar] = useState<Episodio | null>(null);
  useAtras(ingresando !== null || trasladando !== null || remDe !== null || sabana !== null || hoja !== null || completar !== null, () => { setIngresando(null); setTrasladando(null); setRemDe(null); setSabana(null); setHoja(null); setCompletar(null); });
  const abrirSabana = async (ep: Episodio): Promise<void> => {
    // El mismo paciente con dos episodios se ve una vez, con todos sus controles (repo.camasActivas).
    const pacientes = (await repo.camasActivas()).map(({ ep: e, controles, eventos }) => ({ ep: e, controles, eventos }))
      .sort((a, b) => a.ep.cama.localeCompare(b.ep.cama, "es", { numeric: true }));
    setSabana({ pacientes, episodioId: ep.id });
  };
  // Pedidos del «+» de la barra: ingresar en una cama libre o cambiar a un paciente de cama.
  const ingresoPedido = useApp((s) => s.ingresoPedido);
  const trasladoPedido = useApp((s) => s.trasladoPedido);

  // null mientras carga: asi una cama ocupada nunca se ve un instante como «Sin ingreso».
  const filas = useConsulta<readonly Fila[] | null>(
    async () => {
      // Una tarjeta por cama, con lo ultimo de TODOS los episodios del paciente (repo.camasActivas).
      return (await repo.camasActivas()).map((c) => ({ ep: c.ep, ultimo: c.controles.at(-1) ?? null, eventos: c.eventos, apks: c.apks ?? [] }));
    },
    [repo],
    null
  );
  /** Altas dadas aquí que no se mandaron porque el paciente siguió con cambios (episodio → hora del alta). */
  const noEnviadas = useConsulta<ReadonlyMap<string, string>>(
    async () => new Map((await db.meta.where("clave").startsWith(CLAVE_ALTA_NO_ENVIADA).toArray()).map((m) => [m.clave.slice(CLAVE_ALTA_NO_ENVIADA.length), String(m.valor)] as const)),
    [db],
    new Map()
  );

  /** Pacientes cuyo RUT o código espera en este celular a que vuelva la señal. */
  const esperando = useConsulta<ReadonlyMap<string, IngresoPendiente>>(
    async () => new Map((await db.meta.where("clave").startsWith(PREFIJO_INGRESO_PENDIENTE).toArray()).map((m) => m.valor as IngresoPendiente).map((p) => [p.episodioId, p] as const)),
    [db],
    new Map()
  );
  const correoServidor = api.correoSesion();

  useEffect(() => {
    if (!ingresoPedido) return;
    setIngresando(ingresoPedido);
    useApp.getState().pedirIngreso(null);
  }, [ingresoPedido]);
  useEffect(() => {
    const ep = trasladoPedido ? filas?.find((f) => f.ep.id === trasladoPedido)?.ep : null;
    if (!ep) return;
    setTrasladando(ep);
    useApp.getState().pedirTraslado(null);
  }, [trasladoPedido, filas]);

  const porCama = new Map((filas ?? []).map((f) => [f.ep.cama, f] as const));
  const esMiaCama = (c: string): boolean => {
    if (lectura) return false;
    if (misCamas) return misCamas.includes(c);
    const f = porCama.get(c);
    return f ? f.ep.rutTitular === sesion.rut : false;
  };
  // Las 18 camas en una columna: las mias primero (de la primera a la ultima) y despues las
  // demas, tambien en orden. Las libres van en su lugar, listas para ingresar.
  const orden = [...CAMAS_UNIDAD.filter(esMiaCama), ...CAMAS_UNIDAD.filter((c) => !esMiaCama(c))];
  const nMias = orden.filter(esMiaCama).length;
  // Una cama puede traer dos tarjetas mientras no se sepa si son el mismo paciente (juntarPorCama). `i`: solo en la primera.
  const tarjetas = orden.flatMap((cama, i): { cama: string; fila: Fila | undefined; i: number }[] => {
    const suyas = (filas ?? []).filter((f) => f.ep.cama === cama);
    return suyas.length ? suyas.map((fila, k) => ({ cama, fila, i: k ? -1 : i })) : [{ cama, fila: undefined, i }];
  });

  /** Egreso por error (27-dic-2026): se pregunta antes, con el nombre. Deshace el alta en todos los teléfonos. */
  const preguntarVuelta = (cama: string): void => {
    const n = Number(camaRce(cama));
    const pid = censoRce.get(n)?.pid;
    const altaEn = altasSinRce.get(cama);
    if (!pid || !altaEn) return avisar(`${nombreCama(cama)}: ${TEXTO_VUELTA.NO_ESTA}`);
    setVuelta({ cama, pid, altaEn, nombre: pacientesRce.get(n)?.nombre ?? "", enviando: false });
  };
  const confirmarVuelta = async (): Promise<void> => {
    if (!vuelta || vuelta.enviando) return;
    const { cama, pid, altaEn } = vuelta;
    setVuelta({ ...vuelta, enviando: true });
    try {
      // El censo pudo cambiar mientras se leía la pregunta: vale solo si el RCE sigue teniendo ahí al mismo paciente.
      const r = usePacientesRce.getState().censo.get(Number(camaRce(cama)))?.pid === pid ? await traerDeVuelta(repo, db, pid, cama, altaEn) : "NO_ESTA";
      avisar(`${nombreCama(cama)}: ${TEXTO_VUELTA[r]}`);
    } catch {
      avisar(`${nombreCama(cama)}: no se pudo guardar en este celular. Inténtalo de nuevo.`);
    } finally {
      setVuelta((v) => (v?.cama === cama ? null : v));
    }
  };

  const listaDelDia = (): string => htmlListaDelDia(filas ?? [], (ep) => datosDeLaTarjeta(ep, censoRce, pacientesRce), ahora);

  if (!filas) return <div className="cel-cuerpo"><p className="muted">Cargando camas…</p></div>;
  const enCama = trasladando ? filas.find((f) => f.ep.id === trasladando.id)?.ep ?? trasladando : null;

  return (
    <div className="cel-cuerpo" style={{ display: "grid", gap: 12 }}>
      {ingresando && <IngresoRapido key={ingresando} cama={ingresando} onCancelar={() => setIngresando(null)} />}
      {remDe && <CompletarRem ep={remDe} onCerrar={() => setRemDe(null)} />}
      {enCama && <TrasladoCama ep={enCama} ocupadas={new Set(porCama.keys())} onCerrar={() => setTrasladando(null)} />}
      {completar && <CompletarRce ep={completar} onCerrar={() => setCompletar(null)} />}
      {hoja && <VisorHoja titulo={hoja.titulo} html={hoja.html} onCerrar={() => setHoja(null)} />}
      {lectura ? (
        <>
        <p className="small muted" style={{ margin: 0 }}>Camas de la unidad. Toca «Hoja de registro» para ver los signos vitales y la ventilación, y la APK para ver la pauta; la historia y el plan están en Entrega.</p>
        <button type="button" className="btn imprimir-lista" onClick={() => setHoja({ titulo: "Lista de pacientes del día", html: listaDelDia() })}>
          <Printer size={15} aria-hidden /> Lista del día para imprimir
        </button>
        </>
      ) : (
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>Mis camas ({nMias})</h3>
        <button type="button" className="linkbtn" onClick={() => irA("elegir")}>Cambiar mis camas</button>
      </div>
      )}
      {!lectura && nMias === 0 && <p className="small muted">No elegiste camas. Puedes abrir cualquiera de abajo o usar «Cambiar mis camas».</p>}
      {tarjetas.map(({ cama, fila, i }) => {
        const encabezadoOtras = i === nMias && nMias > 0 && <h3 style={{ margin: "8px 0 0" }}>Otras camas</h3>;
        if (!fila) {
          return (
            <Fragment key={cama}>
              {encabezadoOtras}
              <article className="card stack cama-sin" style={{ padding: 12, gap: 8 }} aria-label={`Cama ${cama}`}>
                <header className="row" style={{ justifyContent: "space-between" }}>
                  <b className="cama-num">{nombreCama(cama)}</b>
                </header>
                <div className="small ink2">Sin ingreso</div>
                {altasSinRce.has(cama) && (
                  <div className="small" role="status">El RCE muestra aquí al paciente dado de alta en Kaptus el {cuando(altasSinRce.get(cama)!)}. Si ya se fue, dalo de alta en el PC. Si sigue en la unidad, tráelo de vuelta: conserva todos sus registros.</div>
                )}
                {!lectura && altasSinRce.has(cama) && vuelta?.cama !== cama && (
                  <button type="button" className="btn" aria-label={`Sigue en la unidad · ${nombreCama(cama)}`} onClick={() => preguntarVuelta(cama)}>Sigue en la unidad: traer de vuelta</button>
                )}
                {!lectura && altasSinRce.has(cama) && vuelta?.cama === cama && (
                  <div className="stack" role="group" aria-label={`Confirmar vuelta · ${nombreCama(cama)}`} style={{ gap: 8 }}>
                    <b className="small">¿{vuelta.nombre || "El paciente que muestra el RCE"} sigue en la {nombreCama(cama)}? Se deshace su alta del {cuando(vuelta.altaEn)} en todos los teléfonos.</b>
                    <button type="button" className="btn" disabled={vuelta.enviando} onClick={() => void confirmarVuelta()}>{vuelta.enviando ? "Trayendo…" : "Sí, traer de vuelta"}</button>
                    <button type="button" className="linkbtn" disabled={vuelta.enviando} onClick={() => setVuelta(null)}>Cancelar</button>
                  </div>
                )}
                {!lectura && <button type="button" className="btn primary" aria-label={`Ingresar ${nombreCama(cama)}`} onClick={() => setIngresando(cama)}>Ingresar</button>}
              </article>
            </Fragment>
          );
        }
        const { ep, ultimo, eventos, apks } = fila;
        const pacRce = datosDeLaTarjeta(ep, censoRce, pacientesRce);
        const espera = esperando.get(ep.id);
        const sinRut = faltaRutEnRce(ep, censoRce, pacRce?.rut, enlacesRce !== null);
        const minutos = ultimo ? Math.max(0, Math.round((ahora.getTime() - Date.parse(ultimo.registradoEn)) / 60000)) : null;
        const apk = apkVigente(apks, ep.id, ahora);
        const flujo = estadoFlujoPve(eventos, ahora);
        const prono = estadoProno(eventos, ahora);
        // Con via aerea natural no hay filtros ni TrachCare que cambiar.
        const cambios = esViaAereaArtificial(ep.viaAereaActual) ? filtrosPorCambiar(eventos, ahora, contextoFiltros(ep, ultimo ? [ultimo] : [])) : [];
        const duePost = flujo.bloque?.momentos.find((m) => m.estado === "TOCA");
        // Un solo boton de extubacion: fuera de protocolo antes de las 24 h de VM, PVE despues.
        const boton = botonExtubacion(ep, ultimo ? { modalidad: ultimo.ventilacion.modalidad, registradoEn: ultimo.registradoEn } : null, eventos, null, ahora);
        const pve = boton?.tipo === "PVE" ? boton.acceso : null;
        const h = horasDeVm(ep, eventos, null, ahora);
        return (
          <Fragment key={ep.id}>
          {encabezadoOtras}
          <article className="card stack tarjeta-cama" style={{ padding: 14, gap: 8 }} aria-label={`Cama ${ep.cama}`}>
            <header className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
              <span className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                <b className="cama-num">{nombreCama(ep.cama)}{distingueIngreso(ep, tarjetas.flatMap((x) => (x.fila ? [x.fila.ep] : [])))}</b>
                {/* Las flechas cambian al paciente de cama (solo a camas libres). */}
                {!lectura && <button
                  type="button"
                  className="btn-cambiar-cama"
                  aria-label={`Cambiar de cama · ${nombreCama(ep.cama)}`}
                  title="Cambiar al paciente de cama"
                  onClick={() => setTrasladando(ep)}
                >
                  <ArrowLeftRight size={17} aria-hidden />
                </button>}
                {/* 30-nov-2026 (Diego): las metas del paciente se fijan con el engranaje (no el médico). */}
                {!lectura && <MetasEngranaje ep={ep} eventos={eventos} />}
              </span>
              {/* Egreso rapido (Diego, 22-nov-2026): en todas las tarjetas, mias y de otros colegas. Abre el
                  egreso de Eventos, que pide el destino y la confirmacion: un toque no da de alta a nadie. */}
              {!lectura && <button type="button" className="btn-egresar" aria-label={`Dar de alta · ${nombreCama(ep.cama)}`} onClick={() => { pedirEvento("egreso"); irA("eventos", ep.id); }}>
                <LogOut size={15} aria-hidden /> Dar de alta
              </button>}
            </header>
            {/* 7-dic-2026 (Diego): Synapse con su logo, al lado del nombre del paciente (también para los kines). */}
            {(pacRce?.nombre || pacRce?.rut) && (
              <div className="paciente-rce con-synapse">
                <span>
                  {pacRce?.nombre && <b>{pacRce!.nombre}</b>}
                  {pacRce?.edad ? <span className="small muted"> · {pacRce!.edad} años</span> : null}
                </span>
                <AbrirConRut logo rut={pacRce?.rut ?? ""} enlaces={enlacesRce} cama={nombreCama(ep.cama)} />
              </div>
            )}
            {/* Médico UCI (28-nov-2026, Diego: «el RUT, la edad, la fecha de ingreso de cada paciente»). */}
            {lectura && (
              <div className="small ink2 ficha-medico">
                {[pacRce?.rut ? `RUT ${pacRce!.rut}` : null, `Ingreso ${fechaIngreso(ep.ingresadoEn)}`].filter(Boolean).join(" · ")}
              </div>
            )}
            {!lectura && noEnviadas.has(ep.id) && (
              <div className="small" role="status">
                El alta dada aquí el {cuando(noEnviadas.get(ep.id)!)} no se envió al RCE: hubo cambios posteriores de este paciente. Si ya se fue, dala de nuevo.{" "}
                <button type="button" className="linkbtn" onClick={() => void borrarMeta(db, CLAVE_ALTA_NO_ENVIADA + ep.id)}>Sigue en la cama</button>
              </div>
            )}
            {espera && (
              <div className="small" role="status">
                {correoServidor !== null && espera.autor.toLowerCase() !== correoServidor
                  ? "La identificación espera en este celular a que vuelva a entrar quien hizo el ingreso. Puedes mandarla tú con «Completar en el RCE»."
                  : <>La identificación espera en este celular y se manda sola al RCE con señal.{espera.ultimoError ? ` Último intento: ${espera.ultimoError}` : ""}</>}
              </div>
            )}
            {!espera && sinRut && <div className="notice warn small" role="status"><b>Falta RUT.</b> Sin él no salen completas la pauta APK ni la revisión de exámenes.</div>}
            {!lectura && !pidRceDe(ep) && dudasRce.get(ep.id) && <PreguntaMismo key={dudasRce.get(ep.id)!.pid} ep={ep} ingresoRce={dudasRce.get(ep.id)!} conRut />}
            {!lectura && (esNombreProvisorio(pacRce?.nombre) || !pacRce?.rut) && (
              <button type="button" className="linkbtn btn-completar-rce" onClick={() => setCompletar(ep)}>Completar en el RCE (nombre, RUT) ›</button>
            )}
            <div className="small ink2">
              {/* Día de estadía (25-nov-2026, Diego): el día del ingreso es el día 1. */}
              {diaDeEstadia(ep.ingresadoEn, ahora) !== null && <b className="dia-estadia">Día {diaDeEstadia(ep.ingresadoEn, ahora)} · </b>}
              {textoViaCama(ep, h)}
              {/* Sin etiqueta NAVM (Diego, 22-nov-2026): marcaba a todo ventilado > 48 h y confundía; la NAVM es un diagnóstico, no un tiempo. */}
            </div>
            {/* La edad y el diagnostico REM son para la estadistica: no se muestran, solo se avisa si faltan. */}
            {!lectura && (ep.rangoEdad === null || ep.categoriaRem === null) && (
              <button type="button" className="falta-rem" onClick={() => setRemDe(ep)}>
                Falta para el REM: {[ep.rangoEdad === null ? "edad" : null, ep.categoriaRem === null ? "diagnóstico" : null].filter(Boolean).join(" y ")} ›
              </button>
            )}
            <MetasChips ep={ep} eventos={eventos} ultimo={ultimo} pbw={calcularPbw(ep.tallaCm, ep.sexo)} />
            <div className="row" style={{ gap: 6 }}>
              {/* La pauta APK se abre al tocarla (28-nov-2026, Diego: el médico «solo mira el APK»). */}
              {apks.length > 0 ? (
                <button type="button" className="pildora-btn" aria-label={`Ver APK · ${nombreCama(ep.cama)}`} onClick={() => setHoja({ titulo: `APK · ${nombreCama(ep.cama)}`, html: documentoApkHtml({ apks: columnasApk(apks, ep.id), runPaciente: "", servicio: "UCI Adulto" }) })}>
                  <Pildora tipo={apk ? (apk.resultado === "CUMPLE" ? "good" : "crit") : ""}>{apk ? (apk.resultado === "CUMPLE" ? "APK firmada" : "APK no cumple") : "APK pendiente"} ›</Pildora>
                </button>
              ) : <Pildora tipo="">APK pendiente</Pildora>}
              {flujo.fase === "EN_CURSO" && <Pildora tipo="acc">PVE {flujo.pve.minutosTranscurridos}/{flujo.pve.duracionMin} min</Pildora>}
              {duePost && <Pildora tipo="warn">Post extub. {duePost.etiqueta}</Pildora>}
              {prono.enProno && <Pildora tipo="warn">Prono {prono.horasAcumuladas} h</Pildora>}
              {(bnmVigente(eventos) || bnmEnCurso(ultimo?.infusiones)) && <Pildora tipo="crit">BNM</Pildora>}
              {cambios.map((c) => <Pildora key={c.elemento} tipo="warn">Cambiar {ETIQUETA_ELEMENTO[c.elemento]}</Pildora>)}
              {eventosSinMonitorizar(eventos, ultimo ? [ultimo] : []).map((e) => <Pildora key={e.id} tipo="crit">Evento sin monitorización · {e.hora}</Pildora>)}
            </div>
            <div className="ultimo-control">
              <span className="small muted">Último control</span>
              {/* Solo la hora: el detalle (modo, FC, SpO2) esta en Controles y en la sabana. */}
              {ultimo ? (
                <b>
                  {ultimo.hora}
                  {minutos !== null && minutos >= 60 && <span className="hace"> · hace {haceTexto(minutos)}</span>}
                </b>
              ) : <b className="muted">sin controles</b>}
              <button type="button" className={lectura ? "btn primary ver-sabana-cama" : "linkbtn ver-sabana-cama"} aria-label={`Hoja de registro · ${nombreCama(ep.cama)}`} onClick={() => void abrirSabana(ep)}>
                <Sheet size={14} aria-hidden /> Hoja de registro
              </button>
            </div>
            {!lectura && <div className="botones-cama">
              <button type="button" className="btn primary" onClick={() => irA("cama", ep.id)}>
                <Stethoscope size={15} aria-hidden /> Monitorización
              </button>
              <button type="button" className="btn" onClick={() => irA("evaluacion", ep.id)}>
                <ClipboardList size={15} aria-hidden /> Evaluaciones
              </button>
              <button type="button" className="btn" onClick={() => irA("eventos", ep.id)}>
                <Zap size={15} aria-hidden /> Eventos
              </button>
            </div>}
            {!lectura && pve && (
              <button type="button" className={pve.destacado ? "btn primary" : "btn"} onClick={() => irA(pve.texto.startsWith("Post extubación") ? "cama" : "pve", ep.id)}>
                <Timer size={15} aria-hidden /> {pve.texto}
              </button>
            )}
            {!lectura && boton?.tipo === "FUERA_PROTOCOLO" && (
              <button type="button" className="btn" onClick={() => { pedirEvento("extub"); irA("eventos", ep.id); }}>
                <Timer size={15} aria-hidden /> Extubación fuera de protocolo
              </button>
            )}
          </article>
          </Fragment>
        );
      })}
      {sabana && (
        <ConsultaCama pacientes={sabana.pacientes} inicial={sabana.episodioId} ahora={ahora} medico={false} onCerrar={() => setSabana(null)}
          extra={(e) => {
            const pr = datosDeLaTarjeta(e, censoRce, pacientesRce);
            return (
              <>
                {lectura && <span className="small ink2">{[pr?.nombre || null, pr?.edad ? `${pr.edad} años` : null, pr?.rut ? `RUT ${pr.rut}` : null, `Ingreso ${fechaIngreso(e.ingresadoEn)}`].filter(Boolean).join(" · ")}</span>}
                <AbrirConRut logo rut={pr?.rut ?? ""} enlaces={enlacesRce} cama={nombreCama(e.cama)} />
              </>
            );
          }} />
      )}
    </div>
  );
}
