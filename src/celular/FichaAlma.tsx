import { X } from "lucide-react";
import { BotonHorizontal } from "./Horizontal";
import { useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { ETIQUETA_MODALIDAD, calcularDerivados, calcularGlasgow, calcularPbw, claseModoAlma, describirEvento, nombreCama, sedoanalgesiaActiva, turnoDe } from "@core/index";
import type { Control, Episodio, EventoClinico } from "@core/index";
import { SabanaVista } from "../estacion/SabanaVista";
import { usePellizco } from "./pellizco";
import { ventilacionDeLaHoja } from "../estacion/sabana";
import { iniciales } from "../estacion/util";

const n = (v: number | null | undefined, u = ""): string => (v === null || v === undefined ? "—" : `${v}${u}`);

/** Los seis datos de arriba, en el orden en que se copian a ALMA. */
function signosAlma(c: Control, pbw: number): readonly { etiqueta: string; valor: string; extra?: string }[] {
  const d = calcularDerivados(c, pbw);
  const gcs = c.glasgow ? calcularGlasgow(c.glasgow, c.viaAerea).display : "—";
  const sas = sedoanalgesiaActiva(c.infusiones) ? n(c.sas) : c.vigilia ? ({ VIGIL_ALERTA: "vigil", SOMNOLIENTO: "somnol.", ESTUPOROSO: "estupor", COMA: "coma" } as const)[c.vigilia] : "—";
  return [
    { etiqueta: "FC", valor: n(c.fc) },
    { etiqueta: "PA", valor: c.pas !== null && c.pad !== null ? `${c.pas}/${c.pad}` : "—", ...(d.pam !== null ? { extra: `PAM ${d.pam}` } : {}) },
    { etiqueta: "Glasgow", valor: gcs },
    { etiqueta: sedoanalgesiaActiva(c.infusiones) ? "SAS" : "Vigilia", valor: sas },
    { etiqueta: "SpO₂", valor: n(c.spo2, "%") },
    { etiqueta: "FiO₂", valor: n(c.ventilacion.fio2, "%") }
  ];
}

/**
 * Un control en una sola pantalla, para pasarlo a ALMA desde el celular: arriba los signos que
 * se copian (FC, PA, Glasgow, SAS, SpO2 y FiO2) y abajo la ventilacion en el orden de la hoja,
 * solo con lo anotado, para mirarlo y tipearlo a mano en ALMA. (El tachado al tocar un campo se
 * sacó el 26-nov-2026: Diego, «no me resulta útil».)
 * La sabana completa queda a un toque.
 */
/** Lo que la ficha necesita de cada paciente. */
export interface PacienteFicha {
  readonly ep: Episodio;
  readonly controles: readonly Control[];
  readonly eventos: readonly EventoClinico[];
  /** El control que se muestra de esta cama (p. ej. el tuyo de este turno); si falta, el ultimo. */
  readonly elegido?: string;
}

/**
 * El ultimo control de cada cama en grande, de a una cama: ‹ › pasan a la cama anterior o
 * siguiente. Se monta FUERA de la lista con scroll (en .app-cel): dentro de ella el iPhone
 * instalado la dejaba pegada (ver docs/PLAN-MAESTRO.md, seccion 17).
 */
export function FichaAlma({ pacientes, inicial, ahora, onCerrar, vistaInicial = "control", extraSabana }: { pacientes: readonly PacienteFicha[]; inicial: { readonly episodioId: string; readonly controlId: string }; ahora: Date; onCerrar: () => void; vistaInicial?: "control" | "sabana" | "evaluaciones"; /** Algo más bajo el título de la sábana (p. ej. Synapse y los datos del paciente). */ extraSabana?: (ep: Episodio) => ReactNode }) {
  // Solo las camas con algun control, en el orden de las camas.
  const camas = pacientes.filter((p) => p.controles.length > 0);
  const [idx, setIdx] = useState(() => Math.max(0, camas.findIndex((p) => p.ep.id === inicial.episodioId)));
  const [vista, setVista] = useState<"control" | "sabana" | "evaluaciones">(vistaInicial);
  const pellizco = usePellizco<HTMLDivElement>(vista !== "control");
  // Control elegido a mano en la fila «C1 · C2 · C3…» (sugerencia de Alvaro, 20-nov-2026); al cambiar de cama se suelta.
  const [ctlElegido, setCtlElegido] = useState<string | null>(null);
  const pac = camas[idx];
  if (!pac) return null;
  const { ep, controles, eventos } = pac;
  const ordenados = [...controles].sort((a, b) => a.registradoEn.localeCompare(b.registradoEn));
  // En la cama que se toco, el control tocado; en las demas, el ultimo.
  const base = (ep.id === inicial.episodioId ? ordenados.find((x) => x.id === inicial.controlId) : undefined) ?? ordenados.find((x) => x.id === pac.elegido) ?? ordenados[ordenados.length - 1]!;
  // Todos los controles de ese paciente en el turno del control tocado, de cualquier colega (Diego, 21-nov-2026).
  const turnoBase = turnoDe(new Date(base.registradoEn)).clave;
  const delDia = ordenados.filter((x) => turnoDe(new Date(x.registradoEn)).clave === turnoBase);
  const c = (ctlElegido ? delDia.find((x) => x.id === ctlElegido) : undefined) ?? base;
  const pbw = calcularPbw(ep.tallaCm, ep.sexo);
  const clase = claseModoAlma(c.ventilacion.modalidad);
  // Fuera de VM (CNAF, VNI, O2) el formulario de ALMA no aplica: se muestra solo lo anotado.
  // La ventilacion en el orden de la hoja (las mismas filas de la sabana), solo lo que tiene dato.
  const campos = ventilacionDeLaHoja(c, pbw, ep.monitoreo);
  const evento = c.eventoId ? eventos.find((e) => e.id === c.eventoId) : undefined;
  const ir = (d: number): void => {
    setIdx((i) => Math.min(camas.length - 1, Math.max(0, i + d)));
    setCtlElegido(null);
  };
  const anterior = camas[idx - 1];
  const siguiente = camas[idx + 1];
  const capa = (nodo: JSX.Element): JSX.Element => createPortal(nodo, document.querySelector(".app-cel") ?? document.body);

  const pieCamas = (
    <div className="fa-pie">
      <button type="button" className="btn sm" aria-label={anterior ? `Cama anterior · ${nombreCama(anterior.ep.cama)}` : "Cama anterior"} disabled={!anterior} onClick={() => ir(-1)}>{anterior ? `‹ ${nombreCama(anterior.ep.cama)}` : "Primera cama"}</button>
      <button type="button" className="btn sm primary" aria-label={siguiente ? `Cama siguiente · ${nombreCama(siguiente.ep.cama)}` : "Cama siguiente"} disabled={!siguiente} onClick={() => ir(1)}>{siguiente ? `Siguiente: ${nombreCama(siguiente.ep.cama)} ›` : "Última cama"}</button>
    </div>
  );

  const pestanas = (
    <div className="fa-pestanas" role="tablist" aria-label="Qué ver">
      <button type="button" role="tab" aria-selected={vista === "control"} onClick={() => setVista("control")}>Control</button>
      {/* 2-dic-2026 (Diego: «cuando me meto a controles debe aparecer un acceso a la sábana igual»). */}
      <button type="button" role="tab" aria-selected={vista === "sabana"} onClick={() => setVista("sabana")}>Hoja de registro</button>
      <button type="button" role="tab" aria-selected={vista === "evaluaciones"} onClick={() => setVista("evaluaciones")}>Evaluaciones</button>
    </div>
  );

  if (vista !== "control") {
    const titulo = vista === "sabana" ? "Hoja de registro" : "Evaluaciones";
    return capa(
      <div className="sabana-cel fa-capa" role="dialog" aria-label={`${titulo} · ${nombreCama(ep.cama)}`}>
        <div className="sabana-cel-cab">
          <button type="button" className="fa-flecha fa-cerrar" aria-label="Volver" onClick={onCerrar}><X size={18} aria-hidden /></button>
          <h2>{titulo} · {nombreCama(ep.cama)}</h2>
          <BotonHorizontal />
        </div>
        {extraSabana && <div className="sabana-cel-extra">{extraSabana(ep)}</div>}
        {pestanas}
        <div className="sabana-cel-cuerpo" ref={pellizco.ref}>
          {/* Dos dedos acercan o alejan; el resto de la app no tiene zoom. */}
          <div className="sabana-zoom" style={{ zoom: pellizco.zoom }}>
            <SabanaVista ep={ep} controles={controles} eventos={eventos} ahora={ahora} resaltar={c.id} fija={vista} />
          </div>
          <div className="zoom-ctrl" role="group" aria-label="Tamaño">
            <button type="button" aria-label="Alejar" onClick={() => pellizco.setZoom(pellizco.zoom - 0.25)}>−</button>
            <button type="button" aria-label="Tamaño normal" onClick={() => pellizco.setZoom(1)}>{Math.round(pellizco.zoom * 100)} %</button>
            <button type="button" aria-label="Acercar" onClick={() => pellizco.setZoom(pellizco.zoom + 0.25)}>+</button>
          </div>
        </div>
        {/* Tambien aqui se pasa de cama en cama (Diego, 21-nov-2026: la sabana de cualquier cama, para la entrega). */}
        {camas.length > 1 && pieCamas}
      </div>
    );
  }

  const densidad = campos.length > 15 ? "compacta" : campos.length > 10 ? "media" : "grande";
  return capa(
    <div className={`sabana-cel fa-capa ficha-alma ${densidad}${delDia.length > 1 ? " con-controles" : ""}`} role="dialog" aria-label={`Control · ${nombreCama(ep.cama)} · ${c.hora}`}>
      <div className="fa-cab">
        <button type="button" className="fa-flecha fa-cerrar" aria-label="Volver" onClick={onCerrar}><X size={18} aria-hidden /></button>
        <div className="fa-tit">
          <b>{nombreCama(ep.cama)} · {c.hora}</b>
          <span>{ETIQUETA_MODALIDAD[c.ventilacion.modalidad] ?? ""} · {iniciales(c.rutAutor)} · cama {idx + 1} de {camas.length}</span>
        </div>
        <span className="fa-flecha fa-hueco" aria-hidden />
      </div>
      {pestanas}
      {delDia.length > 1 && (
        <div className="fa-controles" role="group" aria-label="Controles del turno de este paciente">
          {delDia.map((x, i) => (
            <button key={x.id} type="button" aria-pressed={x.id === c.id} onClick={() => setCtlElegido(x.id)}>
              <b>C{i + 1}</b> {x.hora}
            </button>
          ))}
        </div>
      )}
      {evento && <div className="fa-evento">⚑ {describirEvento(evento, eventos)} · {evento.hora}</div>}
      <div className="fa-signos" aria-label="Signos vitales">
        {signosAlma(c, pbw).map((s) => (
          <div key={s.etiqueta} className="fa-dato">
            <b>{s.valor}</b>
            <span>{s.etiqueta}{s.extra ? ` · ${s.extra}` : ""}</span>
          </div>
        ))}
      </div>
      <div className="fa-t">{clase ? "Ventilación mecánica · orden de la hoja" : `${ETIQUETA_MODALIDAD[c.ventilacion.modalidad] ?? "Soporte"} · orden de la hoja`}</div>
      <ul className="fa-campos" aria-label="Ventilación">
        {campos.map((f) => (
          <li key={f.etiqueta}>
            <div className="fa-par">
              <span>{f.etiqueta}</span>
              <b>{f.valor}</b>
            </div>
          </li>
        ))}
      </ul>
      {/* Un solo lugar para moverse entre camas (abajo, a la mano); la sabana esta en las pestañas. */}
      {pieCamas}
    </div>
  );
}
