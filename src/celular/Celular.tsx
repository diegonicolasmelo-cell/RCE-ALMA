import { Supervision } from "../supervision/Supervision";
import { Auditoria } from "../auditoria/Auditoria";
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, Lock, Wifi, WifiOff } from "lucide-react";
import {
  apkVigente,
  soloLectura,
  completarBorrador,
  describirEvento,
  eventosSinMonitorizar,
  crearBorradorNuevoControl,
  calcularPbw,
  esViaAereaArtificial,
  estadoProno,
  etiquetaTurno,
  exigeRevision,
  bnmEnCurso,
  bnmVigente,
  materializarControl,
  momentoDeEvaluacion,
  momentoPreciso,
  transicionSoporte,
  estadoFlujoPve,
  nombreCama,
  volumenObjetivoMl,
  turnoDe,
  validarBorrador,
  horasDeVm,
  textoVm,
  buscarProfesional,
  firmarApk,
  inicialesDe,
  marcasPorDefecto,
  mostrarCamasPrueba,
  esReintubacion
} from "@core/index";
import { distingueIngreso } from "@core/index";
import type { BorradorControl, DispositivoPosterior, Episodio, EventoClinico } from "@core/index";
import { useServicios } from "../app/contexto";
import { useAhora, useConsulta, useOnline } from "../app/hooks";
import { leerMeta } from "../datos/db";
import { CLAVE_ERROR_SYNC, textoErrorSync } from "../datos/sync";
import type { ErrorSync } from "../datos/sync";
import { ReconectarCelular } from "../app/ConectarCelular";
import { cerrarSesionServidor } from "../app/cerrarSesion";
import { useAspecto } from "../app/aspecto";
import { useApp, claveBorrador } from "../app/store";
import { AZUL_MARINO, CabeceraMarca, PaisajeCoquimbo } from "../app/Marca";
import { Ayuda, EVENTO_ATRAS, BarraInferior, CabeceraInicio, HojaMas, MisControles, PanelAvisos, PanelCuenta, TituloVista, avisosDe, avisosMedico, useBarraOculta } from "./Inicio";
import type { AccionMas, EstadoSync, ResumenCama } from "./Inicio";
import { Paisaje } from "./Paisaje";
import type { TabCelular } from "../app/store";
import { horaDe, nuevoId } from "../app/util";
import { baseEvento } from "./eventos-ui";
import { Pildora } from "./componentes";
import type { ContextoCama } from "./contextoCama";
import { EVENTO_FIN_PESTANA, EVENTO_FIN_SEGMENTO, asegurarVisible, enfocarPrimero, enfocarPrimeroEn, useFranja } from "./franja";
import { ORDEN_TABS, SEGMENTOS, ubicacionDeCampo } from "./pasos";
import { InfusionesEnCurso } from "./InfusionesEnCurso";
import { ConfirmarCoordinacion } from "./ConfirmarCoordinacion";
import { ControlSimple } from "./ControlSimple";
import { TecladoPropio } from "./TecladoPropio";
import type { SegmentoId, TabControl as TabDeControl } from "./pasos";
import { TabConciencia } from "./TabConciencia";
import { TabControl } from "./TabControl";
import { TabEventos } from "./TabEventos";
import { EntregaCel } from "./EntregaCel";
import { RevisionEquipos } from "./RevisionEquipos";
import { RondaCel } from "./RondaCel";
import { ElegirCamas, claveMisCamas } from "./ElegirCamas";
import { Evaluaciones } from "./Evaluaciones";
import { ListaCamas } from "./ListaCamas";
import { CLAVE_CODIGO_PCR, CodigoPcr } from "./CodigoPcr";
import { TabKine } from "./TabKine";
import { TabPve } from "./TabPve";
import { useCargarPacientesRce } from "./pacientesRce";
import { useReintentarIngresosRce } from "./ingresoRce";

// Solo el médico la abre: se carga bajo demanda y el celular del kinesiólogo parte más liviano.
const VistaMedico = lazy(() => import("./VistaMedico").then((m) => ({ default: m.VistaMedico })));

// 25-nov-2026 (Diego): el control es SOLO control. Secreciones, tos y deglución van al final del control (también
// en ventilados), la auscultación sale y los eventos se registran en su pantalla (tarjeta → Eventos, o el «+»).
const TABS: readonly (readonly [TabCelular, string])[] = [
  ["control", "Control"],
  ["kine", "APK"]
];

const SIN_EVENTOS: readonly EventoClinico[] = [];

/** Cuánto se espera a que el celular termine de guardar antes de soltar el botón y avisar. */
const TOPE_GUARDADO_MS = 15_000;

/** El motivo de un guardado fallido, en palabras para quien está al lado de la cama, y un código corto para la auditoría. */
export function motivoErrorGuardado(e: unknown): { codigo: string; texto: string } {
  const nombre = e instanceof Error ? e.name : "";
  const msj = e instanceof Error ? e.message : String(e ?? "");
  const lo = (nombre + " " + msj).toLowerCase();
  const sigue = " Lo escrito sigue en pantalla: no cierres el control.";
  if (/quota|espacio|storage/.test(lo)) return { codigo: "SIN_ESPACIO", texto: "No se guardó: el celular no tiene espacio. Libera espacio (fotos, videos, apps) y vuelve a Guardar." + sigue };
  if (msj === "TIEMPO_AGOTADO") return { codigo: "TIEMPO_AGOTADO", texto: "No se guardó: el celular no respondió. Revisa que Kaptus no esté abierto dos veces (otra pestaña o ventana), ciérrala y vuelve a Guardar." + sigue };
  if (/blocked|versionerror|databaseclosed|invalidstate/.test(lo)) return { codigo: "BASE_TRABADA", texto: "No se guardó: Kaptus quedó abierto dos veces en este celular. Cierra las otras pestañas o ventanas de Kaptus y vuelve a Guardar." + sigue };
  return { codigo: (nombre || "ERROR").slice(0, 40) + (msj ? ` ${msj.slice(0, 80)}` : ""), texto: `No se guardó (${(nombre || msj || "error").slice(0, 60)}). Vuelve a Guardar; si se repite, avisa a coordinación con una foto de este mensaje.` + sigue };
}

export function Celular() {
  const servicios = useServicios();
  const { repo, sync, db, api } = servicios;
  const sesion = useApp((s) => s.sesion)!;
  const camaId = useApp((s) => s.camaId);
  const vista = useApp((s) => s.vista);
  const misCamas = useApp((s) => s.misCamas);
  const setMisCamas = useApp((s) => s.setMisCamas);
  const irA = useApp((s) => s.irA);
  const tab = useApp((s) => s.tab);
  const setTab = useApp((s) => s.setTab);
  const segPedido = useApp((s) => s.segPedido);
  const pedirSegmento = useApp((s) => s.pedirSegmento);
  const [segActual, setSegActual] = useState(0);
  /** Mientras la pantalla se desplaza por un "Siguiente", el scroll no cambia el segmento marcado. */
  const navegandoHasta = useRef(0);
  // 8-dic-2026 (Álvaro: el mismo control 07:12 cinco veces): mientras se guarda, otro toque a «Guardar» no hace nada.
  const guardandoRef = useRef(false);
  const borradores = useApp((s) => s.borradores);
  const avisar = useApp((s) => s.avisar);
  const setSesion = useApp((s) => s.setSesion);
  const salir = (): void => { void cerrarSesionServidor(servicios, sesion.rut); setSesion(null); };
  const franja = useFranja();
  const online = useOnline();
  // Cada 30 s alineado al reloj (cambia justo al cambiar el minuto), no cada segundo: un tic por segundo
  // re-renderizaba todo el árbol del celular. Nada de aquí muestra segundos (el cronómetro del código PCR
  // tiene su propio reloj). Lo que se GUARDA usa la hora real del momento (new Date()), no este valor.
  const ahora = useAhora(30_000);
  useCargarPacientesRce();
  useReintentarIngresosRce(online);

  // Camas de prueba (23-nov-2026): solo para quien ve lo que está en prueba (columna «museo») o es tester
  // (columna «tester», 28-nov-2026: Álvaro).
  mostrarCamasPrueba(buscarProfesional(sesion.rut)?.museo === true || buscarProfesional(sesion.rut)?.tester === true);
  // Un paciente por cama, la misma regla que la lista (repo.camasActivas): con un ingreso duplicado, «Guardar y
  // siguiente» no vuelve a mostrar al mismo paciente, y el control ve los registros de todos sus episodios.
  const camas = useConsulta(() => repo.camasActivas(), [repo], []);
  const episodios = useMemo(() => camas.map((c) => c.ep), [camas]);
  /** Los episodios del mismo paciente que se muestran juntos con `id` (el propio, si no tiene repetidos). */
  const grupoDe = (id: string): readonly string[] => camas.find((c) => c.juntados.includes(id))?.juntados ?? [id];
  // Médico UCI (24-nov-2026): solo lectura, ve todas las camas como si fueran suyas (orden y Entrega).
  const lectura = soloLectura(sesion.rol);
  const esMia = (e: { cama: string; rutTitular: string }): boolean => lectura || (misCamas ? misCamas.includes(e.cama) : e.rutTitular === sesion.rut);
  const mias = episodios.filter(esMia);

  // Un codigo PCR en curso manda: al abrir la app se vuelve a el.
  useEffect(() => {
    void leerMeta(db, CLAVE_CODIGO_PCR).then((g) => { if (g) useApp.setState({ vista: "pcr" }); });
  }, [db]);

  // Sesion restaurada: recuperar las camas de hoy; si nunca las eligio, preguntarlas.
  useEffect(() => {
    if (misCamas !== null) return;
    if (lectura) { setMisCamas([]); if (useApp.getState().vista === "elegir") useApp.setState({ vista: "camas" }); return; }
    void leerMeta<string[]>(db, claveMisCamas(sesion.rut)).then((g) => {
      if (g) setMisCamas(g);
      else useApp.setState({ vista: "elegir" });
    });
  }, [db, sesion.rut, misCamas, setMisCamas, lectura]);
  // El paciente elegido se busca tambien directo en la base: recien ingresado, la lista de
  // activos todavia no lo trae y no hay que saltar a otra cama mientras tanto.
  const elegido = useConsulta<Episodio | null | "cargando">(async () => (camaId ? (await db.episodios.get(camaId)) ?? null : null), [db, camaId], "cargando");
  const buscandoElegido = camaId !== null && elegido === "cargando" && !episodios.some((e) => e.id === camaId);
  const ep = buscandoElegido
    ? null
    : episodios.find((e) => e.id === camaId) ?? (camaId ? camas.find((c) => c.juntados.includes(camaId))?.ep : undefined) ?? (elegido !== "cargando" && elegido?.activo ? elegido : null) ?? mias[0] ?? episodios[0] ?? null;

  // De TODOS los episodios del paciente (si quedo repetido en su cama), en orden de hora.
  const idsPaciente = ep ? grupoDe(ep.id).join(",") : "";
  const deTodos = async <T extends { registradoEn: string }>(leer: (id: string) => Promise<readonly T[]>): Promise<readonly T[]> =>
    idsPaciente ? (await Promise.all(idsPaciente.split(",").map(leer))).flat().sort((a, b) => a.registradoEn.localeCompare(b.registradoEn)) : [];
  const controles = useConsulta(() => deTodos((id) => repo.controlesDe(id)), [repo, idsPaciente], []);
  // null = todavía leyendo: no se confunde con «sin eventos» (pediría una revisión ya hecha).
  const eventosLeidos = useConsulta<readonly EventoClinico[] | null>(() => deTodos((id) => repo.eventosDe(id)), [repo, idsPaciente], null);
  const eventos = eventosLeidos ?? SIN_EVENTOS;
  const apks = useConsulta(() => deTodos((id) => repo.apkDe(id)), [repo, idsPaciente], []);
  const pendientes = useConsulta(() => sync.pendientes(), [sync], 0);
  const errorSync = useConsulta(() => leerMeta<ErrorSync>(db, CLAVE_ERROR_SYNC), [db], undefined);
  /** «Sincronizar ahora»: no espera el reintento programado y dice que paso. */
  const sincronizarAhora = async (): Promise<void> => {
    const r = await sync.ciclo({ forzar: true });
    const error = r.empuje.error ?? r.lectura.error;
    avisar(error ? `No se pudo sincronizar. ${textoErrorSync(error)}` : r.empuje.pendientes > (await sync.deOtraPersona()) ? `Quedan ${r.empuje.pendientes} por subir: se siguen enviando.` : "Sincronizado.");
  };
  const deOtra = useConsulta(() => sync.deOtraPersona(), [sync, sesion.rut], 0);
  const avisoDeOtra = deOtra > 0 ? (
    <div style={{ padding: "8px 14px 0" }}><div className="notice new small" role="status" aria-label="Registros de otra persona">
      {deOtra === 1 ? "Hay 1 registro de otra persona por subir" : `Hay ${deOtra} registros de otra persona por subir`} en este celular. {deOtra === 1 ? "Sigue guardado y sube" : "Siguen guardados y suben"} cuando ella entre con su contraseña.
    </div></div>
  ) : null;
  const avisoLlave = errorSync?.error === "TOKEN_INVALIDO" ? <div style={{ padding: "8px 14px 0" }}><ReconectarCelular /></div> : null;

  // --- Inicio: resumen de las camas (avisos y «Controles»), apariencia y paneles ---
  // Solo se calcula en las vistas del inicio: dentro de un paciente no se muestra y no debe competir con su registro.
  const enInicio = vista === "camas" || vista === "controles" || vista === "ayuda" || vista === "entrega" || vista === "ronda" || vista === "paisaje";
  const resumen = useConsulta<readonly ResumenCama[]>(
    async () => (enInicio ? (await repo.camasActivas()).map((c) => ({ ep: c.ep, controles: c.controles, eventos: c.eventos })) : []),
    [repo, enInicio],
    []
  );
  useAspecto(ahora, vista === "pcr" ? "#d03b3b" : vista === "elegir" ? AZUL_MARINO : null);
  const [hojaMas, setHojaMas] = useState<"menu" | AccionMas | null>(null);
  const [panel, setPanel] = useState<"cuenta" | "avisos" | null>(null);
  const barraOculta = useBarraOculta();

  // --- Boton «atras» del telefono: retrocede dentro de la app en vez de cerrarla ---
  // Se deja una entrada de historial «de guardia»: al tocar atras se consume, la app retrocede un
  // paso y la repone. En Pacientes, el primer atras avisa; el segundo (antes de 2,5 s) sale.
  const estadoAtras = useRef({ panel, hojaMas, vista, misCamas: misCamas !== null });
  estadoAtras.current = { panel, hojaMas, vista, misCamas: misCamas !== null };
  useEffect(() => {
    const guardia = (): void => window.history.pushState({ kapta: true }, "", window.location.href);
    if (!(window.history.state as { kapta?: boolean } | null)?.kapta) guardia();
    let salirHasta = 0;
    let reponer: ReturnType<typeof setTimeout> | undefined;
    const alAtras = (): void => {
      const st = estadoAtras.current;
      const ev = new Event(EVENTO_ATRAS, { cancelable: true });
      const teclado = document.activeElement as HTMLElement | null;
      if (document.body.classList.contains("teclado-propio") && teclado?.blur) { teclado.blur(); franja.cerrar(); return guardia(); }
      if (st.vista === "pcr") { window.dispatchEvent(new Event(EVENTO_ATRAS, { cancelable: true })); return guardia(); }
      if (st.panel) { setPanel(null); return guardia(); }
      if (st.hojaMas) { setHojaMas(null); return guardia(); }
      if (!window.dispatchEvent(ev)) return guardia();
      if (st.vista !== "camas" && !(st.vista === "elegir" && !st.misCamas)) { franja.cerrar(); irA("camas"); return guardia(); }
      // En Pacientes: el primer atras avisa; si se repite pronto, se deja salir.
      if (Date.now() < salirHasta) return;
      salirHasta = Date.now() + 2500;
      avisar("Toca atrás otra vez para salir.");
      clearTimeout(reponer);
      reponer = setTimeout(() => { if ((window.history.state as { kapta?: boolean } | null)?.kapta !== true) guardia(); }, 2500);
    };
    window.addEventListener("popstate", alAtras);
    return () => { window.removeEventListener("popstate", alAtras); clearTimeout(reponer); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  /** Deslizar desde el borde derecho abre el panel de la cuenta. */
  const toque = useRef<number | null>(null);

  const faltaRevision = exigeRevision(eventos, ahora);
  // Si aparece con un control abierto, el teclado propio no queda encima.
  useEffect(() => { if (vista === "cama" && faltaRevision) franja.cerrar(); }, [vista, faltaRevision]); // eslint-disable-line react-hooks/exhaustive-deps

  const ultimo = controles.at(-1) ?? null;
  const base = useMemo<BorradorControl | null>(
    () => (ep ? { ...crearBorradorNuevoControl(ep, ultimo, sesion.rut, eventos), esControlApoyo: !esMia(ep) } : null),
    // La base se recalcula si cambia la cama, el ultimo control o la via aerea (un evento la cambia);
    // las ediciones viven en el store.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ep?.id, ultimo?.id, ep?.viaAereaActual, eventos.at(-1)?.id, sesion.rut, misCamas]
  );

  // --- Segmentos: una pantalla larga por pestana; "Siguiente" lleva al segmento que sigue ---
  const segmentos = useCallback((): HTMLElement[] => [...document.querySelectorAll<HTMLElement>("#cuerpo [data-seg]")], []);
  const marcar = useCallback((i: number): void => {
    segmentos().forEach((el, k) => (k === i ? el.setAttribute("data-activo", "true") : el.removeAttribute("data-activo")));
    setSegActual(i);
  }, [segmentos]);
  const irASeg = useCallback((i: number): void => {
    const el = segmentos()[i];
    if (!el) return;
    franja.cerrar();
    marcar(i);
    navegandoHasta.current = Date.now() + 700;
    el.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [segmentos, marcar, franja]);

  // Al cambiar de pestana (o de cama): arriba y primer segmento, salvo que haya uno pedido.
  useEffect(() => {
    const t = setTimeout(() => {
      if (useApp.getState().segPedido) return;
      document.getElementById("cuerpo")?.scrollTo({ top: 0 });
      marcar(0);
    }, 30);
    return () => clearTimeout(t);
  }, [tab, camaId, vista]); // eslint-disable-line react-hooks/exhaustive-deps

  // Llevar la pantalla a un segmento pedido (p. ej. el dato que falta al guardar).
  useEffect(() => {
    if (!segPedido) return;
    const t = setTimeout(() => {
      const i = segmentos().findIndex((el) => el.dataset["seg"] === segPedido);
      pedirSegmento(null);
      if (i >= 0) irASeg(i);
    }, 40);
    return () => clearTimeout(t);
  }, [segPedido]); // eslint-disable-line react-hooks/exhaustive-deps

  // El segmento activo sigue al scroll y al foco.
  useEffect(() => {
    const cuerpo = document.getElementById("cuerpo");
    if (!cuerpo) return;
    const alScroll = (): void => {
      if (Date.now() < navegandoHasta.current) return;
      const tope = cuerpo.getBoundingClientRect().top + 90;
      const lista = segmentos();
      let idx = 0;
      lista.forEach((el, k) => { if (el.getBoundingClientRect().top <= tope) idx = k; });
      if (cuerpo.scrollTop + cuerpo.clientHeight >= cuerpo.scrollHeight - 4) idx = Math.max(idx, lista.length - 1);
      marcar(idx);
    };
    const alFoco = (e: FocusEvent): void => {
      const el = e.target as HTMLElement | null;
      const seg = el?.closest<HTMLElement>("[data-seg]");
      const i = seg ? segmentos().indexOf(seg) : -1;
      if (i < 0 || !seg || !el?.matches("input")) return;
      const cambio = !seg.hasAttribute("data-activo");
      marcar(i);
      // Esperar a que el teclado termine de abrir (y se oculte la cabecera) antes de medir.
      setTimeout(() => {
        if (cambio) {
          navegandoHasta.current = Date.now() + 700;
          seg.scrollIntoView({ behavior: "smooth", block: "start" });
          setTimeout(() => asegurarVisible(el), 380);
        } else asegurarVisible(el);
      }, 260);
    };
    cuerpo.addEventListener("scroll", alScroll, { passive: true });
    cuerpo.addEventListener("focusin", alFoco);
    return () => {
      cuerpo.removeEventListener("scroll", alScroll);
      cuerpo.removeEventListener("focusin", alFoco);
    };
  }, [tab, vista, ep?.id, segmentos, marcar]);

  // "Sig." en la ultima casilla de un cuadro: muestra el cuadro siguiente completo y, si
  // tiene casillas, enfoca la primera; si no (p. ej. PIC sin monitoreo), cierra el teclado.
  useEffect(() => {
    const alFinSeg = (e: Event): void => {
      if (useApp.getState().tab === "control") return;
      const lista = segmentos();
      const i = lista.findIndex((el) => el.dataset["seg"] === (e as CustomEvent<string>).detail);
      const sig = lista[i + 1];
      if (i < 0 || !sig) return;
      e.preventDefault();
      marcar(i + 1);
      navegandoHasta.current = Date.now() + 700;
      sig.scrollIntoView({ behavior: "smooth", block: "start" });
      if (!enfocarPrimeroEn(sig)) franja.cerrar();
    };
    window.addEventListener(EVENTO_FIN_SEGMENTO, alFinSeg);
    return () => window.removeEventListener(EVENTO_FIN_SEGMENTO, alFinSeg);
  }, [franja, segmentos, marcar]);

  // "Sig." del teclado al terminar los casilleros de Monitoreo sigue en Ventilacion.
  useEffect(() => {
    const alFin = (e: Event): void => {
      const st = useApp.getState();
      if (st.vista !== "cama" || st.tab !== "control") return;
      e.preventDefault();
      st.setTab("kine");
      setTimeout(() => {
        if (!enfocarPrimero()) franja.cerrar();
      }, 80);
    };
    window.addEventListener(EVENTO_FIN_PESTANA, alFin);
    return () => window.removeEventListener(EVENTO_FIN_PESTANA, alFin);
  }, [franja]);

  // Abrir la monitorizacion de un paciente con un evento sin su control (desde la tarjeta, la
  // campana o el «+») liga ese control al evento: no depende de haber llegado desde Eventos.
  const sinControl = ep ? eventosSinMonitorizar(eventos, ultimo ? [ultimo] : [])[0] : undefined;
  useEffect(() => {
    if (vista !== "cama" || !ep || !sinControl || sinControl.episodioId !== ep.id) return;
    const st = useApp.getState();
    if (st.eventoMonitorizar?.episodioId === ep.id) return;
    st.monitorizarEvento({ episodioId: ep.id, eventoId: sinControl.id, texto: describirEvento(sinControl, eventos), hora: sinControl.hora });
  }, [vista, ep?.id, sinControl?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Solo se cambia la cama elegida si ese paciente ya no esta (p. ej. se dio de alta).
  useEffect(() => {
    if (ep && camaId !== ep.id && !buscandoElegido) useApp.setState({ camaId: ep.id });
  }, [ep, camaId, buscandoElegido]);

  const turno = turnoDe(ahora);
  const estadoSync: EstadoSync = { online, pendientes, noSube: Boolean(errorSync) && pendientes > deOtra, sincronizar: () => void sincronizarAhora() };
  // El médico no tiene tareas de kinesiología: sin campana de pendientes.
  const avisos = lectura ? avisosMedico(resumen, (rut) => buscarProfesional(rut)?.rol === "MEDICO", ahora) : avisosDe(resumen, estadoSync, esMia, ahora);
  /** Franja fina de las vistas de un paciente: quien registra, el turno y la conexion. */
  const cabecera = (
      <div className="cel-top">
        <span>{sesion.nombre} · {etiquetaTurno(turno)}</span>
        <button type="button" className="linkbtn" style={{ padding: 0, ...(estadoSync.noSube ? { color: "var(--crit-ink)" } : {}) }} onClick={() => void sincronizarAhora()} aria-label="Sincronizar ahora">
          {online ? <Wifi size={14} aria-hidden /> : <WifiOff size={14} aria-hidden />} {online ? "En línea" : "Sin señal"}{pendientes > 0 ? ` · ${pendientes} por subir` : ""}{estadoSync.noSube ? " · no sube" : ""}
        </button>
      </div>
  );
  const conMuseo = buscarProfesional(sesion.rut)?.museo === true;
  const cabeceraInicio = <CabeceraInicio nombre={sesion.nombre} sync={estadoSync} nAvisos={avisos.length} onAvisos={() => setPanel("avisos")} onCuenta={() => setPanel("cuenta")} {...(conMuseo ? { onMuseo: () => irA("paisaje") } : {})} />;
  /** Las vistas del inicio: saludo arriba, barra abajo, y encima la hoja del «+» y los paneles. */
  const marcoInicio = (contenido: JSX.Element, v: typeof vista = vista): JSX.Element => (
    <div
      className={`app-cel inicio${lectura ? " medico" : ""}`}
      onTouchStart={(e) => { const x = e.touches[0]?.clientX ?? 0; toque.current = x > window.innerWidth - 28 ? x : null; }}
      onTouchMove={(e) => { if (toque.current !== null && toque.current - (e.touches[0]?.clientX ?? 0) > 44) { toque.current = null; setPanel("cuenta"); } }}
    >
      {sesion.rol === "SUPERVISION" ? (
        <div className="sup-cabeza-ini">
          {cabeceraInicio}
          <button type="button" className="btn sm sup-volver" onClick={() => useApp.setState({ verRegistro: false })}><ChevronLeft size={16} aria-hidden /> Pautas</button>
        </div>
      ) : cabeceraInicio}
      {avisoLlave}
      {avisoDeOtra}
      {contenido}
      <ConfirmarCoordinacion />
      {!lectura && <BarraInferior vista={v} oculta={barraOculta} soloLectura={lectura} onIr={(x) => irA(x)} onMas={() => setHojaMas("menu")} onEvaluar={() => setHojaMas("evaluacion")} />}
      {hojaMas && !lectura && <HojaMas key={hojaMas} accionInicial={hojaMas === "menu" ? null : hojaMas} episodios={episodios} esMia={esMia} onCerrar={() => setHojaMas(null)} />}
      {panel === "cuenta" && <PanelCuenta nombre={sesion.nombre} rol={sesion.rol} turno={turno} nMias={mias.length} sync={estadoSync} onCerrar={() => setPanel(null)} onSalir={salir} />}
      {panel === "avisos" && <PanelAvisos avisos={avisos} medico={lectura} onCerrar={() => setPanel(null)} />}
      <TecladoPropio />
    </div>
  );
  const vistaInicio = vista === "controles"
    ? <><TituloVista>Controles</TituloVista><MisControles resumen={resumen} rut={sesion.rut} ahora={ahora} /></>
    : vista === "ayuda"
      ? <><TituloVista>Ayuda</TituloVista><Ayuda sync={estadoSync} /></>
      : vista === "entrega"
        ? <><TituloVista>Entrega</TituloVista><EntregaCel resumen={resumen.filter((r) => esMia(r.ep))} ahora={ahora} /></>
      : vista === "ronda"
        ? <><TituloVista>Ronda de equipos</TituloVista><RondaCel resumen={resumen} ahora={ahora} rutAutor={sesion.rut} /></>
      : vista === "paisaje" && conMuseo
        ? <><TituloVista>Museo</TituloVista><Paisaje autor={sesion.rut} /></>
        : null;

  // Sin pacientes (o con la cama elegida ya dada de alta): las camas de la unidad, con las
  // libres listas para ingresar a pie de cama. Nunca una pantalla sin salida.
  // Solo lectura: ninguna vista que registre (control, eventos, evaluaciones, PVE, ronda, código PCR).
  // 30-nov-2026 (Diego): el médico ve UNA pantalla (camas en una línea, la sábana al tocar), sin menú.
  if (lectura) return marcoInicio(<Suspense fallback={<p className="muted" style={{ padding: 16 }}>Cargando…</p>}><VistaMedico /></Suspense>, "camas");
  if (buscandoElegido && vista === "cama") return <div className="app-cel">{cabecera}<p className="muted" style={{ padding: 16 }}>Cargando…</p></div>;
  if (vista === "supervision" && sesion.rol === "COORDINACION") return <Supervision onVolver={() => irA("camas")} />;
  if (vista === "pcr") return <div className="app-cel"><CodigoPcr /><TecladoPropio /></div>;
  if (vista === "elegir") return <div className="app-cel inicio elegir"><CabeceraMarca mini />{cabeceraInicio}<ElegirCamas /><PaisajeCoquimbo />{panel === "cuenta" && <PanelCuenta nombre={sesion.nombre} rol={sesion.rol} turno={turno} nMias={mias.length} sync={estadoSync} onCerrar={() => setPanel(null)} onSalir={salir} />}</div>;
  if (vista === "auditoria" && buscarProfesional(sesion.rut)?.admin) return marcoInicio(<><TituloVista>Auditoría</TituloVista><Auditoria /></>);
  if (vistaInicio) return marcoInicio(vistaInicio);
  if (!ep || !base || vista === "camas") return marcoInicio(<ListaCamas />, "camas");

  // Un borrador de una version anterior de la app se completa con los campos nuevos.
  const b = completarBorrador(borradores[claveBorrador(ep.id, sesion.rut)], base);
  const editar = (fn: (x: BorradorControl) => BorradorControl): void => useApp.getState().editar(ep.id, base, (x) => fn(completarBorrador(x, base)));
  const pbw = calcularPbw(ep.tallaCm, ep.sexo);
  const ctx: ContextoCama = { ep, ultimo, controles, eventos, apks, b, editar, pbw, ahora, rutAutor: sesion.rut };

  const prono = estadoProno(eventos, ahora);

  const guardar = async (ir: "camas" | "siguiente" | "anterior" = "camas"): Promise<void> => {
    if (guardandoRef.current) return;
    guardandoRef.current = true;
    // 9-dic-2026 (Diego: a una colega «aprieta guardar y no pasa nada»): guardar es LOCAL (no depende de la señal),
    // pero si el celular falla al escribir (sin espacio, base trabada por otra ventana de Kaptus) el error se perdía
    // en silencio y, si la escritura quedaba colgada, el botón no volvía a responder. Ahora hay tope de tiempo, el
    // motivo se dice en pantalla y queda en la auditoría del servidor (sin datos clínicos).
    let tope: ReturnType<typeof setTimeout> | undefined;
    try {
      await Promise.race([
        guardarUnaVez(ir),
        new Promise<never>((_, no) => { tope = setTimeout(() => no(new Error("TIEMPO_AGOTADO")), TOPE_GUARDADO_MS); })
      ]);
    } catch (e) {
      const motivo = motivoErrorGuardado(e);
      avisar(motivo.texto);
      void api.reportarError(sesion.rut, `guardar_control: ${motivo.codigo}`).catch(() => undefined);
    } finally {
      if (tope) clearTimeout(tope);
      guardandoRef.current = false;
    }
  };
  const guardarUnaVez = async (ir: "camas" | "siguiente" | "anterior"): Promise<void> => {
    // La pantalla mira el reloj cada 30 s: si recién dieron las 20:00, no se cuela un control sin la revisión.
    if (exigeRevision(eventos, new Date())) return avisar("Antes del control, revisa los equipos de la sala. Lo escrito no se pierde.");
    // «Guardar y firmar APK» (25-nov-2026, Diego): si quien guarda no la firmó en este turno, al guardar
    // se firma sola (todo en 1, como el botón de la APK) y se avisa «APK firmada». Una APK que NO cumple
    // se sigue marcando a mano en la pestaña APK.
    const apkActual = apkVigente(apks, ep.id, new Date(), sesion.rut);
    const sinApk = apkActual === null;
    // Extubación desde el modo (28-nov-2026): el control se valida con la vía con que QUEDA el paciente.
    const extubando = !!b.extubar && ep.viaAereaActual === "TET";
    // Intubación desde el modo (10-dic-2026): el control se valida con la vía con que QUEDA (TOT).
    const intubando = !extubando && !!b.intubar && ep.viaAereaActual === "NATURAL";
    const problemas = validarBorrador(b, {
      apkVigente: apkActual,
      viaAerea: extubando ? "NATURAL" : intubando ? "TET" : ep.viaAereaActual,
      modalidadAnterior: ultimo?.ventilacion.modalidad ?? null,
      ahora: new Date()
    }).filter((p) => !(sinApk && p.campo === "apk" && /firmar la APK/.test(p.mensaje)));
    if (problemas.length > 0) {
      // Un valor imposible no «falta»: está en la casilla equivocada (24-nov-2026). Se va primero a esa.
      const imposibles = problemas.filter((p) => p.mensaje.includes("no es posible"));
      const primero = imposibles[0] ?? problemas[0];
      if (primero) {
        const u = ubicacionDeCampo(primero.campo);
        setTab(u.tab);
        if (u.tab === "control") {
          // En la hoja del control, al dato que falta (el teclado propio se abre ahi).
          setTimeout(() => document.querySelector<HTMLElement>(`#cuerpo [data-campo="${primero.campo}"]`)?.focus(), 80);
        } else pedirSegmento(u.seg);
      }
      avisar(imposibles.length ? `Revisa: ${imposibles.map((p) => p.mensaje).join("; ")}.` : `Falta: ${problemas.map((p) => p.mensaje).join(", ")}.`);
      return;
    }
    const t = new Date();
    let apkRecien = false;
    if (sinApk) {
      const prof = buscarProfesional(sesion.rut);
      await repo.firmarApk(firmarApk({ id: nuevoId(), episodioId: ep.id, rutAutor: sesion.rut, siglas: inicialesDe(prof?.nombre ?? ""), ahora: t, marcas: marcasPorDefecto(ep.viaAereaActual) }));
      apkRecien = true;
    }
    // La hora que vale es la REAL del control (puede ser unos minutos antes de guardarlo).
    const horaReal = momentoDeEvaluacion(b.horaControl || horaDe(t), t);
    const realControl = horaReal ? momentoPreciso(horaReal, t) : t;
    // Si se llego aqui desde un evento, este control lo monitoriza y queda ligado a el.
    const pendiente = useApp.getState().eventoMonitorizar;
    let ligado = pendiente?.episodioId === ep.id ? pendiente : null;
    // Extubación programada fuera de protocolo, elegida en el modo (Diego, 28-nov-2026: «que quede de forma
    // inmediata una monitorización»): primero el evento con su motivo y su hora real; el control queda ligado a
    // él y además cuenta como el control inmediato post extubación de la vigilancia de la PVE.
    let extEv: EventoClinico | null = null;
    const extPorProtocolo = extubando && !!b.extubar?.conPve;
    if (extubando && (b.extubar?.motivo || extPorProtocolo)) {
      const realExt = momentoDeEvaluacion(b.extubar?.hora || horaDe(t), t) ?? t;
      const disp: DispositivoPosterior = b.modalidad === "CNAF" ? "CNAF" : b.modalidad === "VNI_CPAP" || b.modalidad === "VNI_ST" ? "VMNI" : b.modalidad === "AIRE_AMBIENTE" ? "AIRE_AMBIENTE" : "O2_CONVENCIONAL";
      // Tras una PVE superada la extubación es POR PROTOCOLO (Diego, 7-dic-2026): sin motivo «sin PVE».
      extEv = { ...baseEvento(ep, sesion.rut, realExt), tipo: "EXTUBACION_PROGRAMADA", dispositivo: disp, ...(extPorProtocolo ? {} : { sinPve: b.extubar?.motivo }) } as EventoClinico;
      await repo.registrarEvento(extEv);
      ligado = { episodioId: ep.id, eventoId: extEv.id, texto: extPorProtocolo ? "Extubación (PVE superada)" : "Extubación fuera de protocolo", hora: extEv.hora };
    }
    // Intubación elegida en el modo (Diego, 10-dic-2026): primero el evento con su tubo y su hora real (o
    // reintubación, si ya se retiró la vía en el episodio); el control queda ligado a él como su monitorización.
    let intEv: EventoClinico | null = null;
    if (intubando && b.intubar) {
      const realInt = momentoDeEvaluacion(b.intubar.hora || horaDe(t), t) ?? t;
      intEv = { ...baseEvento(ep, sesion.rut, realInt), tipo: "REINTUBACION", via: "TET", calibre: b.intubar.calibre.trim(), fijacionCm: b.intubar.cm.trim() } as EventoClinico;
      await repo.registrarEvento(intEv);
      ligado = { episodioId: ep.id, eventoId: intEv.id, texto: esReintubacion(intEv, eventos) ? "Reintubación" : "Intubación", hora: intEv.hora };
    }
    const evPrevio = extEv ?? intEv;
    const enControl = evPrevio && realControl.getTime() <= new Date(evPrevio.registradoEn).getTime() ? new Date(new Date(evPrevio.registradoEn).getTime() + 1000) : realControl;
    const control = { ...materializarControl(b, { id: nuevoId(), numero: controles.length + 1, ahora: enControl, viaAerea: extEv ? "NATURAL" : intEv ? "TET" : ep.viaAereaActual, monitoreo: ep.monitoreo }), ...(ligado ? { eventoId: ligado.eventoId } : {}) };
    // Un control normal que cae en un momento post extubación (30, 60, 120 min) queda como esa reevaluación.
    const momentoPost = extEv ? "EXTUB" : estadoFlujoPve(eventos, realControl).bloque?.momentos.find((m) => m.estado === "TOCA")?.id ?? null;
    const automaticos = await repo.guardarControl(control);
    if (momentoPost) {
      const g = control.glasgow;
      await repo.registrarEvento({ ...baseEvento(ep, sesion.rut, new Date(new Date(control.registradoEn).getTime() + 1)), tipo: "REEVAL_POST_EXTUB", momento: momentoPost,
        fc: control.fc, pam: control.pas !== null && control.pad !== null ? Math.round((control.pas + 2 * control.pad) / 3) : null, gcs: null,
        ...(g && g.ocular !== null && g.verbal !== null && g.motora !== null ? { glasgow: `${g.ocular}-${g.verbal}-${g.motora}` } : {}),
        fr: control.ventilacion.frTotal, fio2: control.ventilacion.fio2, spo2: control.spo2, trabajoResp: "", manejoSecreciones: "" } as EventoClinico);
    }
    // Cambio de soporte (p. ej. CPAP+PS a tubo T / HME): desvinculacion o reconexion, con su hora real.
    // Extubar no es desvincular (Diego, 7-dic-2026): con extubación no se registra desvinculación.
    const tr = extubando || intubando ? null : transicionSoporte(ultimo?.ventilacion.modalidad ?? null, b.modalidad, ep.viaAereaActual);
    if (tr) {
      const real = momentoDeEvaluacion(b.horaEvento || horaDe(t), t) ?? t;
      await repo.registrarEvento({ ...baseEvento(ep, sesion.rut, t), hora: horaDe(real), realizadaEn: real.toISOString(), tipo: tr.tipo, desde: tr.desde, hasta: tr.hasta });
    }
    useApp.getState().descartar(ep.id);
    franja.cerrar();
    setTab("control");
    if (ligado) useApp.getState().monitorizarEvento(null);
    // Guardado el control: a las tarjetas de las camas, o directo al control del paciente siguiente o anterior.
    const destino = ir === "siguiente" ? siguientePaciente : ir === "anterior" ? anteriorPaciente : null;
    if (destino) irA("cama", destino.id);
    else irA("camas");
    const etiq: Record<string, string> = { EXTUB: "inmediato", "30MIN": "de 30 min", "60MIN": "de 60 min", "120MIN": "de 120 min" };
    const conEvento = (extEv ? ` ${extPorProtocolo ? "Extubación por protocolo" : "Extubación fuera de protocolo"} registrada: este control es el inmediato post extubación; los de 30, 60 y 120 min son controles normales.` : momentoPost ? ` Queda como el control ${etiq[momentoPost] ?? "de reevaluación"} post extubación.` : tr ? ` ${tr.texto} registrada.` : ligado ? ` Ligado a: ${ligado.texto}.` : "") +
      (automaticos.length ? ` Registrado solo: ${automaticos.map((e) => (e.tipo === "FIN_BNM" ? "suspensión de BNM" : e.tipo === "SUSPENSION_DVA" ? "suspensión de DVA" : "suspensión de sedación")).join(" y ")}.` : "");
    const sigue = destino ? ` Sigue ${nombreCama(destino.cama)}.` : "";
    const apkTxt = apkRecien ? " APK firmada." : "";
    avisar(online ? `Guardado ${ep.cama} ${control.hora}.${apkTxt}${conEvento}${sigue}` : `Guardado ${ep.cama} ${control.hora}.${apkTxt}${conEvento}${sigue} Sin señal: se sube cuando vuelva la conexión.`);
    void sync.ciclo();
  };

  const enTabControl = ORDEN_TABS.includes(tab as TabDeControl);
  // El paciente siguiente: primero mis camas y despues las demas, en orden de cama.
  const ordenCamas = [...episodios.filter(esMia), ...episodios.filter((e) => !esMia(e))];
  const iCama = ordenCamas.findIndex((e) => e.id === ep.id);
  const siguientePaciente = ordenCamas[iCama + 1] ?? null;
  const anteriorPaciente = iCama > 0 ? ordenCamas[iCama - 1] ?? null : null;
  const botonesGuardar = (
    <>
      {anteriorPaciente && (
        <button type="button" id="btn-guardar-anterior" className="btn guardar-lado" onClick={() => void guardar("anterior")}>
          ‹ Guardar y anterior · {anteriorPaciente.cama.slice(-2)}{distingueIngreso(anteriorPaciente, episodios)}
        </button>
      )}
      <button type="button" id="btn-guardar-control" data-guardar className="btn guardar-principal" onClick={() => void guardar()}>Guardar</button>
      {siguientePaciente && (
        <button type="button" id="btn-guardar-siguiente" className="btn primary guardar-lado" onClick={() => void guardar("siguiente")}>
          Guardar y siguiente · {siguientePaciente.cama.slice(-2)}{distingueIngreso(siguientePaciente, episodios)} ›
        </button>
      )}
    </>
  );
  const defsSeg = enTabControl ? SEGMENTOS[tab as TabDeControl] : [];
  const iTab = ORDEN_TABS.indexOf(tab as TabDeControl);
  const ultimoSeg = enTabControl && iTab === ORDEN_TABS.length - 1 && segActual >= defsSeg.length - 1;
  const siguiente = (): void => {
    if (segActual < defsSeg.length - 1) return irASeg(segActual + 1);
    const prox = ORDEN_TABS[iTab + 1];
    if (prox) { franja.cerrar(); setTab(prox); }
  };
  const atras = (): void => {
    if (segActual > 0) return irASeg(segActual - 1);
    const prev = ORDEN_TABS[iTab - 1];
    if (prev) { franja.cerrar(); const ult = SEGMENTOS[prev].at(-1); if (ult) pedirSegmento(ult.id); setTab(prev); }
  };
  const renderSeg = (id: SegmentoId): JSX.Element =>
    id === "inf" ? <InfusionesEnCurso ctx={ctx} /> :
    ["fc", "pa", "modo", "vent"].includes(id) ? <TabControl ctx={ctx} paso={id} /> :
    ["neuro", "glasgow", "sas"].includes(id) ? <TabConciencia ctx={ctx} paso={id} /> :
    <TabKine ctx={ctx} paso={id} />;
  const cuerpoSegmentos = (
    <>
      {defsSeg.map((d) => <div key={d.id} className="segmento" data-seg={d.id}>{renderSeg(d.id)}</div>)}
      <div className="seg-relleno" aria-hidden />
    </>
  );
  const cuerpo = tab === "control" ? <ControlSimple ctx={ctx} /> : enTabControl ? cuerpoSegmentos : tab === "motora" ? <TabKine ctx={ctx} paso="tf" /> : <TabEventos ctx={ctx} onCambioVia={(t, cambiaVia) => { franja.cerrar(); if (cambiaVia) useApp.getState().descartar(ep.id); setTab("control"); avisar(t); }} />;


  const volver = (
    <button type="button" className="linkbtn" style={{ padding: 0 }} onClick={() => { franja.cerrar(); irA("camas"); }}>‹ Pacientes</button>
  );
  // "lun 9 nov": la fecha va al lado del titulo, en la misma linea.
  const fecha = ahora.toLocaleDateString("es-CL", { weekday: "short", day: "numeric", month: "short" }).replace(/[,.]/g, "");
  /** Titulo de cada vista de la cama: «Control · Cama 2  lun 9 nov». */
  const titulo = (que: string) => (
    <div className="ctl-cabeza">
      {volver}
      <h1>{que} · {nombreCama(ep.cama)}{distingueIngreso(ep, episodios)}</h1>
      <span className="fecha">{fecha}</span>
      {!esMia(ep) && <Pildora>de apoyo</Pildora>}
    </div>
  );
  /** Banda del paciente, a lo ancho y en dos lineas: la via aerea, y el peso ideal con el Vt por kilo. */
  const banda = (
    <div className="banda" aria-label="Vía aérea y peso ideal">
      <div className="l1">
        <Lock size={13} aria-label="Vía aérea fija: solo la cambia un evento" />
        <span>
          {esViaAereaArtificial(ep.viaAereaActual)
            ? <><b>{ep.viaAereaActual} {ep.calibreVia}</b>{ep.viaAereaActual === "TET" && ep.fijacionCm ? <> · {ep.fijacionCm}{/\d/.test(ep.fijacionCm) ? " cm" : ""}</> : null}{textoVm(horasDeVm(ep, eventos, controles[0]?.registradoEn ?? null, ahora)) ? <> · {textoVm(horasDeVm(ep, eventos, controles[0]?.registradoEn ?? null, ahora))}</> : null}</>
            : <b>Vía aérea natural</b>}
        </span>
        {prono.enProno && <Pildora tipo="warn">Prono {prono.horasAcumuladas} h</Pildora>}
        {(bnmVigente(eventos) || bnmEnCurso(ultimo?.infusiones)) && <Pildora tipo="crit">BNM</Pildora>}
      </div>
      <div className="l2">PI {String(pbw).replace(".", ",")} kg · Vt 6-8 ml/kg: {volumenObjetivoMl(pbw, 6)}-{volumenObjetivoMl(pbw, 8)} ml · talla {ep.tallaCm} cm</div>
    </div>
  );

  /** Tras un evento que cambia la via aerea: directo al control post evento. */
  const alCambiarVia = (texto: string, cambiaVia = true): void => {
    franja.cerrar();
    // Si cambio la via, lo anotado antes era con la via anterior: el control parte de cero.
    if (cambiaVia) useApp.getState().descartar(ep.id);
    irA("cama", ep.id);
    avisar(texto);
  };

  if (vista === "eventos") {
    return (
      <div className="app-cel">
        {cabecera}
        {titulo("Eventos")}
        <div className="cel-cuerpo" style={{ display: "grid", gap: 12 }}>
          <TabEventos ctx={ctx} onCambioVia={alCambiarVia} />
        </div>
        <TecladoPropio />
      </div>
    );
  }

  if (vista === "pve") {
    return (
      <div className="app-cel">
        {cabecera}
        {titulo("PVE")}
        {banda}
        <div className="cel-cuerpo" id="cuerpo" style={{ alignContent: "start" }}>
          <TabPve ctx={ctx} />
        </div>
        <TecladoPropio />
      </div>
    );
  }

  if (vista === "evaluacion") {
    return (
      <div className="app-cel">
        {cabecera}
        {titulo("Evaluaciones")}
        <Evaluaciones ctx={ctx} />
        <TecladoPropio />
      </div>
    );
  }

  // Turno noche (Manuel, 30-dic-2026): el primer control de cada paciente parte por la revisión de equipos. Lo que ya
  // estaba escrito vive en el borrador y sigue ahí. Eventos, PVE, evaluaciones y código PCR no pasan por aquí.
  if (faltaRevision) {
    return (
      <div className="app-cel">
        {cabecera}
        {titulo("Equipos")}
        <div className="cel-cuerpo" style={{ alignContent: "start" }}>
          {eventosLeidos === null
            ? <p className="muted">Cargando…</p>
            : <RevisionEquipos key={ep.id} r={{ ep, controles, eventos }} ahora={ahora} rutAutor={sesion.rut} textoBoton="Continuar al control" onLista={() => undefined} />}
        </div>
        <TecladoPropio />
      </div>
    );
  }

  return (
    <div className={`app-cel${franja.activa ? " teclado" : ""}`}>
      {cabecera}

      {titulo("Control")}
      {banda}

      <div className="ph-tabs" role="tablist">
        {TABS.map(([k, t]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => { franja.cerrar(); setTab(k); }}>{t}</button>
        ))}
      </div>

      {enTabControl && (
        <div className="pasos" role="navigation" aria-label="Secciones">
          <div className="pasos-lista">
            {defsSeg.map((d, i) => (
              <button key={d.id} type="button" className="paso-chip" aria-current={i === segActual ? "step" : undefined} onClick={() => irASeg(i)}>
                {d.corto}
              </button>
            ))}
          </div>
        </div>
      )}

      <div id="cuerpo" className="cel-cuerpo" style={{ paddingBottom: franja.activa ? 120 : undefined }}>
        {cuerpo}
      </div>

      <div className="cel-pie">
        <div className="cel-guardar" style={{ display: "flex", gap: 8 }}>
          {enTabControl ? (
            <>
              <button type="button" className="btn" disabled={iTab === 0 && segActual === 0} onClick={atras}>‹ Atrás</button>
              {ultimoSeg ? (
                botonesGuardar
              ) : (
                <>
                  <button type="button" className="btn primary" style={{ flex: 1 }} onClick={siguiente}>Siguiente ›</button>
                  <button type="button" id="btn-guardar-control" data-guardar className="btn" onClick={() => void guardar()}>Guardar</button>
                </>
              )}
            </>
          ) : (
            botonesGuardar
          )}
        </div>
      </div>
      <TecladoPropio />
    </div>
  );
}
