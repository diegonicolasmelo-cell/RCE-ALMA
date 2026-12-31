import { useEffect, useRef, useState } from "react";
import {
  ETIQUETA_ELEMENTO,
  camaRce,
  conSoporte,
  contextoFiltros,
  describirEquipos,
  equipoDeInventario,
  fechaEstandar,
  fechaEtiquetaAhora,
  fechasCorregidas,
  filtrosPorRevisar,
  hallazgosNoSeVe,
  hallazgosSugeridos,
  nombreCama,
  problemaRespuesta,
  vigenciaFiltros
} from "@core/index";
import type { ElementoCircuito, EventoClinico, HallazgoRonda, RespuestaFiltro, RespuestasFiltros } from "@core/index";
import { useServicios } from "../app/contexto";
import { useApp } from "../app/store";
import { horaDe } from "../app/util";
import { baseEvento } from "./eventos-ui";
import type { ContextoCama } from "./contextoCama";
import type { ResumenCama } from "./Inicio";
import { useCargarInventarioRce, useInventarioRce } from "./inventarioRce";
import { PanelEquipos } from "./TabControl";

/**
 * Revisión de equipos del turno noche (Manuel, 30-dic-2026): ventilador en sala y fecha de inicio de HME, TrachCare y
 * HEPA, elemento por elemento y sin «todo igual». Queda como ronda COMPLETA: la que deja entrar al control.
 */
export function RevisionEquipos({ r, ahora, rutAutor, textoBoton, conOtro = false, onLista }: {
  r: ResumenCama; ahora: Date; rutAutor: string; textoBoton: string; conOtro?: boolean; onLista: () => void;
}) {
  const { repo } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const { ep, eventos, controles } = r;
  const ctxF = contextoFiltros(ep, controles);
  const vig = filtrosPorRevisar(eventos, ahora, ctxF);
  const hepaFijo = vigenciaFiltros(eventos, ahora, ctxF).some((v) => v.estado === "POR_ESTADIA");
  const ultimo = controles[controles.length - 1] ?? null;
  const conectado = ep.viaAereaActual !== "NATURAL" && (ultimo ? conSoporte(ultimo.ventilacion.modalidad) : ep.viaAereaActual === "TET");
  // Ingresado desde el PC, el celular puede no tener sus equipos: se ofrecen los que el RCE tiene en la cama, como en la Ronda.
  useCargarInventarioRce();
  const inventario = useInventarioRce((s) => s.equipos);
  const delRce = ep.equipos.length ? [] : inventario.filter((e) => e.cama === camaRce(ep.cama)).map((e) => equipoDeInventario(e, e.enUso));
  const conVentilador = ep.equipos.some((e) => e.tipo === "VENTILADOR");
  const [salaVista, setSalaVista] = useState(false);
  const [respuestas, setRespuestas] = useState<RespuestasFiltros>({});
  const [otro, setOtro] = useState("");
  const [guardando, setGuardando] = useState(false);
  const enCurso = useRef(false);
  // Si cambian los equipos, la sala que se confirmó ya no es esta.
  const sala = JSON.stringify(ep.equipos);
  useEffect(() => setSalaVista(false), [sala]);

  const responder = (el: ElementoCircuito, x: RespuestaFiltro): void => setRespuestas((l) => ({ ...l, [el]: x }));
  const falta = (salaVista ? null : "Falta: ventilador en sala.") ?? vig.map((v) => problemaRespuesta(v, respuestas[v.elemento], ahora)).find((x) => x !== null) ?? null;

  const usarDelRce = async (): Promise<void> => {
    if (enCurso.current) return;
    enCurso.current = true;
    try {
      await repo.registrarEvento({ ...baseEvento(ep, rutAutor, new Date()), tipo: "CAMBIO_EQUIPOS", equipos: delRce });
    } catch {
      avisar("No se guardaron los equipos: inténtalo de nuevo.");
    } finally {
      enCurso.current = false;
    }
  };
  const guardar = async (): Promise<void> => {
    if (falta || enCurso.current) return;
    enCurso.current = true;
    setGuardando(true);
    try {
      // El cambio de filtro queda 1 s antes de la ronda, como en la ronda de siempre.
      const t = Date.now();
      const enCambio = new Date(t - 1000);
      // Solo lo que hoy corresponde: un cambio de equipos pudo quitar un filtro ya respondido.
      const vigentes: RespuestasFiltros = Object.fromEntries(vig.map((v) => [v.elemento, respuestas[v.elemento]]));
      const cambios = fechasCorregidas(vig, vigentes).map(({ elemento, fecha }): EventoClinico => {
        const b = baseEvento(ep, rutAutor, enCambio);
        return elemento === "HME" ? { ...b, tipo: "CAMBIO_HMEF", fechaEtiqueta: fecha } : { ...b, tipo: "CAMBIO_FILTRO", elemento, fechaEtiqueta: fecha };
      });
      const noSeVe = hallazgosNoSeVe(vigentes);
      const hallazgos: HallazgoRonda[] = [
        ...noSeVe,
        ...hallazgosSugeridos([...eventos, ...cambios], ahora, ctxF).filter((h) => !noSeVe.some((x) => x.elemento === h.elemento)),
        ...(otro.trim() ? [{ texto: otro.trim().slice(0, 140) }] : [])
      ];
      for (const c of cambios) await repo.registrarEvento(c);
      await repo.registrarEvento({ ...baseEvento(ep, rutAutor, new Date(t)), hora: horaDe(new Date(t)), tipo: "RONDA_EQUIPOS", hallazgos, completa: true });
      avisar(hallazgos.length ? `${nombreCama(ep.cama)}: equipos revisados, ${hallazgos.length} por resolver.` : `${nombreCama(ep.cama)}: equipos revisados, todo en orden.`);
      onLista();
    } catch {
      avisar("No se guardó la revisión. Lo respondido sigue en pantalla: inténtalo de nuevo.");
      // Solo se suelta si falló: si guardó, la pantalla se va y un toque de más no repite la revisión.
      enCurso.current = false;
      setGuardando(false);
    }
  };

  return (
    <div className="revision-equipos">
      <p className="small muted" style={{ margin: 0 }}>Una vez por paciente en el turno noche. Mira cada equipo y la fecha escrita en su etiqueta.</p>
      <section className="ronda-sec" role="group" aria-label="Ventilador en sala">
        <h3>Ventilador en sala</h3>
        <PanelEquipos ctx={{ ep, rutAutor, ahora, ultimo } as unknown as ContextoCama} />
        <div className="rev-ops">
          {delRce.length > 0
            ? <button type="button" className="chip" onClick={() => void usarDelRce()}>Usar lo del RCE: {describirEquipos(delRce)}</button>
            : (conVentilador || !conectado) && <button type="button" className="chip" aria-pressed={salaVista} onClick={() => setSalaVista(true)}>{conVentilador ? "Coincide" : "Sin ventilador en sala"}</button>}
        </div>
        {!conVentilador && conectado && delRce.length === 0 && <p className="small rev-vence" style={{ margin: 0 }}>Está conectado: toca «cambiar». Anota el ventilador que tiene.</p>}
      </section>
      {vig.map((v) => {
        const x = respuestas[v.elemento];
        const nombre = ETIQUETA_ELEMENTO[v.elemento];
        const problema = x ? problemaRespuesta(v, x, ahora) : null;
        return (
          <section key={v.elemento} className="ronda-sec" role="group" aria-label={nombre}>
            <h3>{nombre}</h3>
            <p style={{ margin: 0 }}>
              {v.cambiadoEn ? <>Fecha de inicio: <b>{fechaEstandar(v.cambiadoEn)}</b>{v.desdeIngreso ? " (ingreso o vía aérea nueva)" : ""}</> : "Sin fecha anotada"}
              {v.venceFecha && <span className={v.estado === "VIGENTE" ? "small muted" : "small rev-vence"}> · {v.estado === "VENCIDO" ? "venció" : "cambiar"} el {fechaEstandar(v.venceFecha)}</span>}
            </p>
            <div className="rev-ops">
              {v.cambiadoEn && <button type="button" className="chip" aria-pressed={x?.tipo === "COINCIDE"} onClick={() => responder(v.elemento, { tipo: "COINCIDE" })}>Coincide</button>}
              <button type="button" className="chip" aria-pressed={x?.tipo === "FECHA"} onClick={() => { if (x?.tipo !== "FECHA") responder(v.elemento, { tipo: "FECHA", fecha: "" }); }}>{v.cambiadoEn ? "Otra fecha" : "Escribir fecha"}</button>
              <button type="button" className="chip" aria-pressed={x?.tipo === "NO_SE_VE"} onClick={() => responder(v.elemento, { tipo: "NO_SE_VE" })}>No se ve</button>
            </div>
            {x?.tipo === "FECHA" && (
              <label className="ronda-filtro">
                <span>Nueva fecha de inicio{x.fecha && <small><b>{fechaEstandar(x.fecha)}</b></small>}</span>
                <input type="date" value={x.fecha} max={fechaEtiquetaAhora(ahora)} onChange={(e) => responder(v.elemento, { tipo: "FECHA", fecha: e.target.value })} aria-label={`Fecha de inicio del ${nombre}`} />
              </label>
            )}
            {problema && <p className="small rev-vence" role="alert" style={{ margin: 0 }}>{problema}</p>}
          </section>
        );
      })}
      {hepaFijo && <p className="small muted" style={{ margin: 0 }}>Filtro HEPA: uno por estadía (PB / AVEA), no se cambia.</p>}
      {conOtro && <input type="text" className="ronda-otro" placeholder="Otro hallazgo (opcional)" maxLength={140} value={otro} onChange={(e) => setOtro(e.target.value)} aria-label="Otro hallazgo" />}
      {falta && <p className="small muted" id="rev-falta" style={{ margin: 0 }}>{falta}</p>}
      <button type="button" id="btn-revision-lista" className="btn primary" disabled={falta !== null || guardando} aria-describedby={falta ? "rev-falta" : undefined} onClick={() => void guardar()}>{textoBoton}</button>
    </div>
  );
}
