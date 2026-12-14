import { LogOut, Printer, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  CAMAS_UNIDAD,
  CRITERIOS_APK,
  ETIQUETA_MODALIDAD,
  FILA_INICIALES_APK,
  GRUPO_MODALIDAD,
  apkVigente,
  camaRce,
  columnasApk,
  diaDeEstadia,
  documentoApkHtml,
  esViaAereaArtificial,
  horasDeVm,
  nombreCama,
  turnoDe,
  turnoAnterior
} from "@core/index";
import type { Episodio, ValidacionApk } from "@core/index";
import { useAhora } from "../app/hooks";
import { cerrarSesionServidor } from "../app/cerrarSesion";
import { useApp } from "../app/store";
import { useServicios } from "../app/contexto";
import { CLAVE_SESION } from "../celular/Login";
import { AbrirConRut } from "../celular/AbrirConRut";
import { VisorHoja } from "../celular/VisorHoja";
import { useCargarPacientesRce, usePacientesRce } from "../celular/pacientesRce";
import { datosDeLaTarjeta } from "../celular/pacienteALaVista";
import { alertasCama, fechaIngreso, htmlListaDelDia, textoViaCama } from "../celular/listaDia";
import type { CamaResumen } from "../celular/listaDia";
import { useDatosUnidad } from "../estacion/datos";
import { SabanaVista } from "../estacion/SabanaVista";

/**
 * Kaptus en el PC para el médico de la UCI (Diego, 28-nov-2026): «que pueda navegar entre pacientes
 * sin mayor complicación, que pueda acceder a las imágenes, a los exámenes… que vea el monitoreo… y
 * que pueda ver el APK». Solo mirar: no registra nada (el servidor rechaza cualquier registro suyo).
 * Entra con su correo y su contraseña, con el mismo enlace que los celulares. Sin evoluciones.
 */

type Filtro = "todas" | "vm" | "vni" | "apk";
const FILTROS: readonly (readonly [Filtro, string])[] = [["todas", "Todas"], ["vm", "En VM"], ["vni", "VNI / CNAF"], ["apk", "APK pendiente"]];

const p2 = (n: number): string => String(n).padStart(2, "0");

function enVm(c: CamaResumen): boolean {
  const m = c.ultimo?.ventilacion.modalidad;
  return esViaAereaArtificial(c.ep.viaAereaActual) && !!m && GRUPO_MODALIDAD[m] === "VENTILACION_MECANICA";
}
function enVniCnaf(c: CamaResumen): boolean {
  const m = c.ultimo?.ventilacion.modalidad;
  return !!m && (GRUPO_MODALIDAD[m] === "VNI" || m === "CNAF" || m === "CNAF_TQT");
}

function PildoraApk({ a }: { a: ValidacionApk | null }) {
  const clase = a ? (a.resultado === "CUMPLE" ? "good" : "crit") : "";
  return <span className={`pill ${clase}`}>{a ? `APK ${a.resultado === "CUMPLE" ? "✓" : "✗"} ${a.hora}` : "APK pendiente"}</span>;
}

export function MedicoPc() {
  const servicios = useServicios();
  const { db } = servicios;
  const sesion = useApp((s) => s.sesion)!;
  const setSesion = useApp((s) => s.setSesion);
  const ahora = useAhora(30_000);
  const datos = useDatosUnidad();
  useCargarPacientesRce();
  const pacientes = usePacientesRce((s) => s.porCama);
  const censo = usePacientesRce((s) => s.censo);
  const enlaces = usePacientesRce((s) => s.enlaces);
  const [filtro, setFiltro] = useState<Filtro>("todas");
  const [buscar, setBuscar] = useState("");
  const [elegido, setElegido] = useState<string | null>(null);
  const [pestana, setPestana] = useState<"monitoreo" | "apk">("monitoreo");
  const [hoja, setHoja] = useState<{ titulo: string; html: string } | null>(null);

  const camas: CamaResumen[] = useMemo(() => {
    const orden = new Map(CAMAS_UNIDAD.map((c, i) => [c, i] as const));
    return datos.episodios
      .map((ep) => ({ ep, ultimo: datos.controles.get(ep.id)?.at(-1) ?? null, eventos: datos.eventos.get(ep.id) ?? [], apks: datos.apks.get(ep.id) ?? [] }))
      .sort((a, b) => (orden.get(a.ep.cama) ?? 99) - (orden.get(b.ep.cama) ?? 99));
  }, [datos]);
  const pac = (ep: Episodio) => datosDeLaTarjeta(ep, censo, pacientes);
  const nombreDe = (ep: Episodio): string => pac(ep)?.nombre || "";

  const q = buscar.trim().toLowerCase();
  const visibles = camas.filter((c) => {
    if (filtro === "vm" && !enVm(c)) return false;
    if (filtro === "vni" && !enVniCnaf(c)) return false;
    if (filtro === "apk" && apkVigente(c.apks, c.ep.id, ahora)) return false;
    if (q && !nombreCama(c.ep.cama).toLowerCase().includes(q) && !nombreDe(c.ep).toLowerCase().includes(q) && c.ep.cama.toLowerCase() !== q) return false;
    return true;
  });
  const cuenta = (f: Filtro): number => camas.filter((c) => (f === "vm" ? enVm(c) : f === "vni" ? enVniCnaf(c) : f === "apk" ? !apkVigente(c.apks, c.ep.id, ahora) : true)).length;
  const libres = CAMAS_UNIDAD.filter((c) => !camas.some((x) => x.ep.cama === c));
  const actual = elegido ? camas.find((c) => c.ep.id === elegido) ?? null : null;

  // ↑ ↓ cambian de paciente (fuera de un campo de texto).
  useEffect(() => {
    if (!actual) return;
    const f = (e: KeyboardEvent): void => {
      if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT")) return;
      const i = camas.findIndex((c) => c.ep.id === actual.ep.id);
      const sig = camas[i + (e.key === "ArrowDown" ? 1 : -1)];
      if (sig) { e.preventDefault(); setElegido(sig.ep.id); }
    };
    window.addEventListener("keydown", f);
    return () => window.removeEventListener("keydown", f);
  }, [actual, camas]);

  const salir = async (): Promise<void> => {
    void cerrarSesionServidor(servicios, sesion.rut);
    await db.meta.delete(CLAVE_SESION);
    setSesion(null);
  };
  const t = turnoDe(ahora);

  const cabecera = (
    <header className="mpc-cab">
      <button type="button" className="mpc-marca" onClick={() => setElegido(null)} aria-label="Todas las camas">
        <span className="mpc-logo" aria-hidden>K</span>
        <span className="mpc-marca-txt"><b>Kaptus · UCI</b><small>{t.tipo === "DIA" ? "Turno día" : "Turno noche"} · {fechaIngreso(ahora.toISOString()).slice(0, 5)} · actualizado {p2(ahora.getHours())}:{p2(ahora.getMinutes())}</small></span>
        {actual && <span className="mpc-volver">← Todas las camas</span>}
      </button>
      <div className="mpc-cab-der">
        <button type="button" className="btn" onClick={() => setHoja({ titulo: "Lista de pacientes del día", html: htmlListaDelDia(camas, pac, ahora) })}>
          <Printer size={16} aria-hidden /> Lista del día para imprimir
        </button>
        <span className="mpc-quien">{sesion.nombre} · <b>solo lectura</b></span>
        <button type="button" className="btn" onClick={() => void salir()}><LogOut size={15} aria-hidden /> Salir</button>
      </div>
    </header>
  );

  return (
    <div className="mpc">
      {hoja && <VisorHoja titulo={hoja.titulo} html={hoja.html} onCerrar={() => setHoja(null)} />}
      {cabecera}
      {!actual ? (
        <>
          <div className="mpc-filtros">
            {FILTROS.map(([k, txt]) => (
              <button key={k} type="button" aria-pressed={filtro === k} onClick={() => setFiltro(k)}>{txt} ({cuenta(k)})</button>
            ))}
            <label className="mpc-buscar">
              <Search size={15} aria-hidden />
              <span className="sr-only">Buscar</span>
              <input type="search" placeholder="Cama o nombre" value={buscar} onChange={(e) => setBuscar(e.target.value)} aria-label="Buscar cama o nombre" />
            </label>
          </div>
          <main className="mpc-grilla" aria-label="Camas de la unidad">
            {visibles.length === 0 && <p className="muted">Ninguna cama con ese filtro.</p>}
            {visibles.map((c) => {
              const p = pac(c.ep);
              const a = apkVigente(c.apks, c.ep.id, ahora);
              const u = c.ultimo;
              const dia = diaDeEstadia(c.ep.ingresadoEn, ahora);
              const vit: [string, string][] = [
                ["FC", u?.fc != null ? String(u.fc) : "—"], ["SpO2", u?.spo2 != null ? String(u.spo2) : "—"],
                ["Modo", u ? ETIQUETA_MODALIDAD[u.ventilacion.modalidad] ?? "—" : "—"],
                ["FiO2", u?.ventilacion.fio2 != null ? String(u.ventilacion.fio2) : "—"], ["PEEP", u?.ventilacion.peep != null ? String(u.ventilacion.peep) : "—"]
              ];
              return (
                <button key={c.ep.id} type="button" className="mpc-tarjeta" aria-label={`Abrir ${nombreCama(c.ep.cama)}`} onClick={() => { setElegido(c.ep.id); setPestana("monitoreo"); }}>
                  <span className="mpc-t-cab">
                    <span><b className="mpc-num">{nombreCama(c.ep.cama)}</b> <b>{p?.nombre || ""}</b></span>
                    <span className="small muted">{[p?.edad ? `${p.edad} a` : null, dia !== null ? `día ${dia}` : null].filter(Boolean).join(" · ")}</span>
                  </span>
                  <span className="mpc-via">{textoViaCama(c.ep, horasDeVm(c.ep, c.eventos, null, ahora))}</span>
                  <span className="mpc-vit">
                    {vit.map(([k, v]) => <span key={k}><small>{k}</small><b>{v}</b></span>)}
                  </span>
                  <span className="mpc-t-pie">
                    <PildoraApk a={a} />
                    {alertasCama(c, ahora).map((al) => <span key={al} className="pill warn">{al}</span>)}
                    <span className="small muted mpc-hora">Último control {u?.hora ?? "—"}</span>
                  </span>
                </button>
              );
            })}
            {filtro === "todas" && !q && libres.map((l) => <div key={l} className="mpc-libre"><b>{nombreCama(l)}</b> Libre</div>)}
          </main>
        </>
      ) : (
        <div className="mpc-paciente">
          <nav className="mpc-lista" aria-label="Camas">
            <span className="mpc-lista-tit">Camas ocupadas · ↑ ↓ para cambiar</span>
            {camas.map((c) => {
              const a = apkVigente(c.apks, c.ep.id, ahora);
              return (
                <button key={c.ep.id} type="button" aria-current={c.ep.id === actual.ep.id ? "true" : undefined} onClick={() => setElegido(c.ep.id)}>
                  <b className="mpc-num">{camaRce(c.ep.cama) ?? c.ep.cama}</b>
                  <span className="mpc-lista-txt"><span>{nombreDe(c.ep) || nombreCama(c.ep.cama)}</span><small>{textoViaCama(c.ep, horasDeVm(c.ep, c.eventos, null, ahora))}</small></span>
                  <span className={`mpc-apk ${a ? (a.resultado === "CUMPLE" ? "ok" : "no") : ""}`} title={a ? `APK ${a.resultado === "CUMPLE" ? "cumple" : "no cumple"}` : "APK pendiente"}>{a ? (a.resultado === "CUMPLE" ? "✓" : "✗") : "—"}</span>
                </button>
              );
            })}
          </nav>
          {pacientePc({ c: actual, camas, pestana, setPestana, onIr: setElegido, ahora, onHoja: setHoja })}
        </div>
      )}
    </div>
  );

  // Se llama como función (no como componente): así la sábana no se vuelve a montar en cada repintado.
  function pacientePc({ c, camas: lista, pestana: pe, setPestana: setPe, onIr, ahora: ah, onHoja }: {
    c: CamaResumen; camas: readonly CamaResumen[]; pestana: "monitoreo" | "apk"; setPestana: (p: "monitoreo" | "apk") => void;
    onIr: (id: string) => void; ahora: Date; onHoja: (h: { titulo: string; html: string }) => void;
  }) {
    const p = pac(c.ep);
    const i = lista.findIndex((x) => x.ep.id === c.ep.id);
    const ant = lista[i - 1], sig = lista[i + 1];
    const dia = diaDeEstadia(c.ep.ingresadoEn, ah);
    const controles = datos.controles.get(c.ep.id) ?? [];
    return (
      <section className="mpc-detalle" aria-label={`Paciente · ${nombreCama(c.ep.cama)}`}>
        <div className="mpc-ficha">
          <div className="mpc-ficha-izq">
            <button type="button" className="mpc-flecha" aria-label="Cama anterior" disabled={!ant} onClick={() => ant && onIr(ant.ep.id)}>‹</button>
            <div>
              <div className="mpc-ficha-tit"><b className="mpc-num grande">{nombreCama(c.ep.cama)}</b> <b className="mpc-nombre">{p?.nombre || ""}</b> {p?.edad ? <span className="muted">{p.edad} años</span> : null}</div>
              <div className="small ink2">
                {[p?.rut ? `RUT ${p.rut}` : null, `Ingreso ${fechaIngreso(c.ep.ingresadoEn)}`, dia !== null ? `día ${dia} de estadía` : null].filter(Boolean).join(" · ")} · <b>{textoViaCama(c.ep, horasDeVm(c.ep, c.eventos, null, ah))}</b>
              </div>
            </div>
            <button type="button" className="mpc-flecha" aria-label="Cama siguiente" disabled={!sig} onClick={() => sig && onIr(sig.ep.id)}>›</button>
          </div>
          <AbrirConRut rut={p?.rut ?? ""} enlaces={enlaces} cama={nombreCama(c.ep.cama)} conLis />
        </div>
        <div className="mpc-pestanas" role="tablist" aria-label="Qué ver">
          <button type="button" role="tab" aria-selected={pe === "monitoreo"} onClick={() => setPe("monitoreo")}>Monitoreo</button>
          <button type="button" role="tab" aria-selected={pe === "apk"} onClick={() => setPe("apk")}>APK</button>
          {pe === "apk" && c.apks.length > 0 && (
            <button type="button" className="btn mpc-imprimir" onClick={() => onHoja({ titulo: `APK · ${nombreCama(c.ep.cama)}`, html: documentoApkHtml({ apks: columnasApk(c.apks, c.ep.id), runPaciente: p?.rut ?? "", servicio: "UCI Adulto" }) })}>
              <Printer size={15} aria-hidden /> Imprimir la pauta (hoja oficial)
            </button>
          )}
        </div>
        {pe === "monitoreo" ? (
          <div className="mpc-sabana">
            <SabanaVista ep={c.ep} controles={controles} eventos={c.eventos} ahora={ah} fija="sabana" />
            <p className="small muted" style={{ margin: "8px 0 0" }}>Cada columna es un control de Kaptus. Las evoluciones del kinesiólogo no se muestran en esta vista.</p>
          </div>
        ) : (
          <ApkPc c={c} ahora={ah} />
        )}
      </section>
    );
  }
}

/** La APK del episodio: el turno de ahora arriba y la grilla de las últimas pautas (1 / 0 / N/A). */
function ApkPc({ c, ahora }: { c: CamaResumen; ahora: Date }) {
  const cols = columnasApk(c.apks, c.ep.id).slice(-10);
  const hoy = apkVigente(c.apks, c.ep.id, ahora);
  const antes = c.apks.filter((a) => a.episodioId === c.ep.id && a.turno === turnoAnterior(ahora).clave).at(-1) ?? null;
  const conObs = cols.filter((a) => a.observacion.trim());
  const marca = (m: string | undefined): JSX.Element => <span className={`mpc-marca-apk ${m === "1" ? "ok" : m === "0" ? "no" : ""}`}>{m === "NA" ? "N/A" : m ?? ""}</span>;
  const ddmm = (f: string): string => `${f.slice(8, 10)}-${f.slice(5, 7)}`;
  return (
    <div className="mpc-apk-vista">
      <div className={`notice ${hoy ? (hoy.resultado === "CUMPLE" ? "good" : "crit") : "warn"}`}>
        <b>{turnoDe(ahora).tipo === "DIA" ? "Turno día" : "Turno noche"}: {hoy ? (hoy.resultado === "CUMPLE" ? "APK cumple" : "APK no cumple") : "APK pendiente"}</b>
        {hoy && <> · firmada a las {hoy.hora} por {hoy.siglas}</>}
        {antes && <> · turno anterior: {antes.resultado === "CUMPLE" ? "cumple" : "no cumple"} · {antes.hora} · {antes.siglas}</>}
      </div>
      {cols.length === 0 ? (
        <p className="muted">Todavía no hay pautas APK firmadas en este episodio.</p>
      ) : (
        <div className="scroll-x">
          <table className="mpc-tabla-apk">
            <thead>
              <tr>
                <th>Pauta de cotejo · preparación para KTR</th>
                {cols.map((a) => <th key={a.id}><b>{ddmm(a.fecha)}</b><br /><small>{String(a.turno).endsWith("DIA") ? "Día" : "Noche"} · {a.hora}</small></th>)}
              </tr>
            </thead>
            <tbody>
              {CRITERIOS_APK.map((cr, i) => (
                <tr key={cr.texto}><td>{cr.texto}</td>{cols.map((a) => <td key={a.id}>{marca(a.marcas[i])}</td>)}</tr>
              ))}
              <tr className="mpc-apk-firma"><td>{FILA_INICIALES_APK}</td>{cols.map((a) => <td key={a.id}>{a.siglas}</td>)}</tr>
              <tr><td><b>Resultado</b></td>{cols.map((a) => <td key={a.id} className={a.resultado === "CUMPLE" ? "mpc-ok" : "mpc-no"}>{a.resultado === "CUMPLE" ? "Cumple" : "No cumple"}</td>)}</tr>
            </tbody>
          </table>
        </div>
      )}
      {conObs.map((a) => <div key={a.id} className="mpc-obs"><b>Observación del {ddmm(a.fecha)} · {a.hora}:</b> {a.observacion}</div>)}
      <p className="small muted" style={{ margin: 0 }}>1 = sí · 0 = no · N/A = no corresponde. Una pauta con algún 0 queda como «no cumple».</p>
    </div>
  );
}
