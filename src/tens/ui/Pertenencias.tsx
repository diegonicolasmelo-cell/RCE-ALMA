/**
 * Pertenencias (PRD §9, R27–R35): bloc de notas del paciente. «Guardar» agrega una versión (nada se
 * borra; el historial muestra autor y hora). Al egreso se revisa ítem por ítem qué se entrega y a quién
 * (solo parentesco o rol) y la lista queda cerrada. Sin señal funciona igual: queda en el teléfono y
 * sube en la siguiente sincronización; si otra persona guardó antes, el servidor la rechaza (R31) y
 * aquí se ofrece recuperar el texto. En PC (≥ 768 px) hay «Imprimir» con una hoja para firmas.
 */

import { useEffect, useRef, useState } from "react";
import { Printer } from "lucide-react";
import { LIMITES_PERTENENCIAS, estadoPertenencias, itemsDeTexto, pareceRut, problemaTexto, sinLosDe } from "../core";
import type { PacienteTens, PertenenciaTens } from "../core";
import type { BaseTens, PertenenciaLocal } from "../datos/db";
import { guardarPertenencia } from "../datos/db";
import { ERROR_GUARDAR } from "./anotacion";
import type { DatosTens } from "./formato";
import { Dialogo } from "../kaptus/Dialogo";

interface Props {
  paciente: PacienteTens;
  datos: DatosTens;
  ahora: Date;
  /** Nombre de quien tiene la sesión: autor provisorio mientras la fila no sube. */
  persona: string;
  yo: string | null;
  db: BaseTens;
  alGuardado: () => void;
  /** Lo escrito sin guardar, para no perderlo al mirar otra pantalla (dentro de Kaptus). */
  borrador?: BorradorLista | undefined;
  alBorrador?: (b: BorradorLista | null) => void;
}

/** Una lista a medio escribir y la versión sobre la que se empezó: si otra persona la cambió, se avisa antes de reemplazarla. */
export interface BorradorLista { texto: string; base: { id: string | null; texto: string } }

const iguales = (a: string, b: string): boolean => a.replace(/\s+$/, "") === b.replace(/\s+$/, "");

const MOTIVOS: Record<string, string> = {
  VERSION: "Otra persona guardó la lista antes que tú.",
  CERRADA: "La lista ya estaba cerrada por una entrega.",
  RUT: "El servicio encontró algo que parece un RUT.",
  PACIENTE: "El paciente ya no está en la lista de camas.",
  EGRESADO: "Se escribió después de la salida del paciente.",
  EN_CENSO: "El paciente sigue en el censo y no se marcó «sale hoy».",
  SIN_LISTA: "No había una lista que entregar.",
  LISTA_DISTINTA: "La lista cambió mientras se revisaba la entrega.",
  LARGO: "La lista es demasiado larga.",
  FORMATO: "El servicio no reconoció los datos."
};

const dos = (n: number): string => String(n).padStart(2, "0");
/** «08-12-2026 10:05», hora del teléfono. */
export function fechaHora(iso: string): string {
  const d = new Date(iso);
  if (!Number.isFinite(d.getTime())) return "—";
  return `${dos(d.getDate())}-${dos(d.getMonth() + 1)}-${d.getFullYear()} ${dos(d.getHours())}:${dos(d.getMinutes())}`;
}

/** Quién y cuándo se hizo el cambio (hora del teléfono); si subió después, también cuándo llegó. */
export function quienYCuando(f: Pick<PertenenciaTens, "autor" | "escritoEn" | "en">): string {
  const tarde = f.en !== null && Date.parse(f.en) - Date.parse(f.escritoEn) >= 5 * 60_000;
  return `${f.autor || "—"} · ${fechaHora(f.escritoEn)}${tarde ? ` · subido ${fechaHora(f.en ?? "")}` : ""}`;
}

/** Qué cambió respecto de la versión anterior. */
function Cambio({ f, antes }: { f: PertenenciaTens; antes: PertenenciaTens | undefined }) {
  if (!antes) return <p className="ink2">Creó la lista</p>;
  const [a, b] = [itemsDeTexto(antes.texto), itemsDeTexto(f.texto)];
  const [mas, menos] = [sinLosDe(b, a), sinLosDe(a, b)];
  if (mas.length + menos.length === 0) return <p className="ink2">Solo cambió el orden o la escritura</p>;
  return (
    <>
      {mas.length > 0 && <p><b>Agregó:</b> {mas.join(", ")}</p>}
      {menos.length > 0 && <p><b>Quitó:</b> {menos.join(", ")}</p>}
    </>
  );
}

function etiqueta(f: PertenenciaTens): string {
  if (f.tipo === "ENTREGA") return "Entrega al egreso";
  return f.version > 0 ? `Versión ${f.version}` : "Versión nueva";
}

function DetalleEntrega({ f }: { f: PertenenciaTens }) {
  return (
    <>
      <p className="ink2">
        Recibe: <b>{f.recibe ?? "—"}</b>
        {f.anticipada ? " · entregada con el paciente aún en el censo (sale hoy)" : ""}
      </p>
      <ul className="t-entrega-lista">
        {f.entrega.map((x, i) => (
          <li key={i}>
            {x.entregado ? "✓" : "✗"} {x.item}{" "}
            <span className="muted">{x.entregado ? `→ ${x.a}` : "· no se entrega"}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Pertenencias({ paciente, datos, ahora, persona, yo, db, alGuardado, borrador, alBorrador }: Props) {
  const filas = datos.pertenencias.filter((f) => f.pid === paciente.pid);
  const rechazadas = filas.filter((f) => f.estadoLocal === "rechazada");
  const est = estadoPertenencias(filas.filter((f) => f.estadoLocal !== "rechazada"));
  const porSubir = new Set(filas.filter((f) => f.estadoLocal === "pendiente").map((f) => f.id));
  const vigenteTexto = est.vigente?.texto ?? "";
  const editable = !est.cerrada && paciente.ocupando;

  const ultimoId = est.ultimo?.id ?? null;
  const [texto, setTexto] = useState(borrador?.texto ?? vigenteTexto);
  const [base, setBase] = useState(borrador?.base ?? { id: ultimoId, texto: vigenteTexto });
  /** Desde que se guarda hasta que la lista recién guardada está en pantalla: no se escribe ni se guarda otra vez. */
  const [guardando, setGuardando] = useState(false);
  const enCurso = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const cambiado = !iguales(texto, vigenteTexto);
  const sucio = cambiado && !iguales(texto, base.texto);
  // Si llega otra versión (de otra persona o la propia recién guardada) y no hay cambios sin guardar, se muestra esa.
  useEffect(() => {
    if (ultimoId === base.id) return;
    setGuardando(false);
    if (sucio) return;
    setTexto(vigenteTexto);
    setBase({ id: ultimoId, texto: vigenteTexto });
  }, [ultimoId, base.id, sucio, vigenteTexto]);
  useEffect(() => setGuardando(false), [rechazadas.length]);
  const conflicto = sucio && ultimoId !== base.id;
  const problema = problemaTexto(texto);
  useEffect(() => alBorrador?.(sucio ? { texto, base } : null), [sucio, texto, base]); // eslint-disable-line react-hooks/exhaustive-deps

  const items = itemsDeTexto(vigenteTexto);
  const [entregando, setEntregando] = useState(false);
  /** La versión que se está revisando: las marcas van por posición y solo valen para esa. */
  const revisada = useRef<string | null>(null);
  const [recibe, setRecibe] = useState("");
  const [marcas, setMarcas] = useState<{ entregado: boolean; a: string }[]>([]);
  const [saleHoy, setSaleHoy] = useState(false);
  const [confirmar, setConfirmar] = useState(false);

  const abrirEntrega = () => {
    setMarcas(items.map(() => ({ entregado: true, a: "" })));
    setRecibe("");
    setSaleHoy(false);
    revisada.current = ultimoId;
    setAviso(null);
    setError(null);
    setEntregando(true);
  };
  useEffect(() => {
    if (!entregando || ultimoId === revisada.current) return;
    setEntregando(false);
    setConfirmar(false);
    setError("La lista cambió mientras revisabas la entrega: revísala de nuevo antes de cerrar.");
  }, [entregando, ultimoId]);

  const guardar = async () => {
    if (!editable || !cambiado || problema || conflicto || enCurso.current) return;
    enCurso.current = true;
    setGuardando(true);
    setError(null);
    try {
      await guardarPertenencia(
        db,
        { pid: paciente.pid, cama: paciente.cama, tipo: "VERSION", texto: texto.replace(/\r\n/g, "\n").replace(/\s+$/, ""), entrega: [], recibe: null, anticipada: false, previo: ultimoId },
        persona,
        yo ?? ""
      );
    } catch {
      setGuardando(false);
      return setError(ERROR_GUARDAR);
    } finally {
      enCurso.current = false;
    }
    alBorrador?.(null);
    setAviso("Guardado como versión nueva. La anterior queda en el historial.");
    alGuardado();
  };

  const recibeLimpio = recibe.trim();
  const rutEnEntrega = pareceRut(recibe) || marcas.some((m) => pareceRut(m.a));
  const entregaLista = recibeLimpio !== "" && !rutEnEntrega && (!paciente.ocupando || saleHoy) && marcas.length === items.length;

  const cerrar = async () => {
    if (!entregaLista || !est.vigente || enCurso.current || ultimoId !== revisada.current) return;
    enCurso.current = true;
    setError(null);
    try {
      await guardarPertenencia(
        db,
        {
          pid: paciente.pid,
          cama: paciente.cama,
          tipo: "ENTREGA",
          texto: est.vigente.texto,
          entrega: items.map((item, i) => ({ item, entregado: marcas[i]?.entregado ?? false, a: marcas[i]?.entregado ? (marcas[i]?.a.trim() || recibeLimpio) : "" })),
          recibe: recibeLimpio,
          anticipada: paciente.ocupando && saleHoy,
          previo: ultimoId
        },
        persona,
        yo ?? ""
      );
    } catch {
      setConfirmar(false);
      return setError(ERROR_GUARDAR);
    } finally {
      enCurso.current = false;
    }
    setConfirmar(false);
    setEntregando(false);
    setAviso("Entrega registrada. La lista quedó cerrada.");
    alGuardado();
  };

  const recuperar = async (f: PertenenciaLocal) => {
    setTexto(f.texto);
    setBase({ id: ultimoId, texto: vigenteTexto });
    await db.pertenencias.delete(f.id);
    alGuardado();
  };
  const descartar = async (f: PertenenciaLocal) => {
    await db.pertenencias.delete(f.id);
    alGuardado();
  };

  const historial = [...est.cadena].reverse();
  const versiones = est.cadena.filter((f) => f.tipo === "VERSION");

  return (
    <>
      <div className="stack t-no-imprimir" style={{ padding: 10 }}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          {est.ultimo ? <span className="small ink2">Última modificación: <b>{quienYCuando(est.ultimo)}</b></span> : <span />}
          <button type="button" className="btn sm t-solo-pc" onClick={() => window.print()}><Printer size={15} aria-hidden /> Imprimir</button>
        </div>

        {aviso && rechazadas.length === 0 && <div className="notice good" role="status">{aviso}</div>}

        {est.cerrada && est.entrega && (
          <section className="card stack" style={{ padding: 12, gap: 6 }} aria-label="Lista cerrada">
            <b>Lista cerrada · entregada {porSubir.has(est.entrega.id) && <span className="pill warn">por subir</span>}</b>
            <div className="small muted">{quienYCuando(est.entrega)}</div>
            <DetalleEntrega f={est.entrega} />
            <p className="small muted" style={{ margin: 0 }}>Ya no se edita.</p>
          </section>
        )}

        {rechazadas.length > 0 && (
          <section className="stack" style={{ gap: 8 }} aria-label="No se guardaron">
            <b style={{ color: "var(--crit-ink)" }}>No se guardaron</b>
            {rechazadas.map((f) => (
              <article className="card historia-entrada" key={f.id}>
                <div className="small muted">{etiqueta(f)} de las {fechaHora(f.escritoEn).slice(-5)} · {MOTIVOS[f.motivo ?? ""] ?? "El servicio no la aceptó."}</div>
                <p className="t-pert-texto">{f.texto}</p>
                <div className="row" style={{ marginTop: 6 }}>
                  {f.tipo === "VERSION" && editable && !entregando && <button type="button" className="btn sm" onClick={() => void recuperar(f)}>Usar mi texto</button>}
                  <button type="button" className="btn sm" onClick={() => void descartar(f)}>Descartar</button>
                </div>
              </article>
            ))}
          </section>
        )}

        {error && <div className="notice crit" role="alert">{error}</div>}

        {sucio && !editable && (
          <div className="notice crit" role="alert">
            <b>Quedó una lista sin guardar</b> y aquí ya no se puede guardar:
            <p className="t-pert-texto">{texto}</p>
            <button type="button" className="btn sm" onClick={() => { setTexto(vigenteTexto); setBase({ id: ultimoId, texto: vigenteTexto }); }}>Descartar lo escrito</button>
          </div>
        )}

        {conflicto && editable && est.ultimo && (
          <div className="notice warn" role="alert">
            <b>La lista cambió mientras escribías</b> ({quienYCuando(est.ultimo)}). Ahora dice:
            <p className="t-pert-texto">{vigenteTexto || "(vacía)"}</p>
            <div className="row" style={{ marginTop: 6 }}>
              <button type="button" className="btn sm" onClick={() => { setTexto(vigenteTexto); setBase({ id: ultimoId, texto: vigenteTexto }); }}>Usar esa lista</button>
              <button type="button" className="btn sm" onClick={() => setBase({ id: ultimoId, texto: vigenteTexto })}>Seguir con lo mío</button>
            </div>
          </div>
        )}

        {editable && (
          <section className="card stack" style={{ padding: 12, gap: 8 }} aria-label="Lista vigente">
            <label htmlFor="bloc"><b>Lista de pertenencias</b> <span className="small muted">una cosa por línea · Sin nombres ni RUT</span></label>
            <textarea
              id="bloc"
              className="t-bloc"
              rows={6}
              value={texto}
              readOnly={guardando || entregando}
              maxLength={LIMITES_PERTENENCIAS.textoMax + 200}
              onChange={(e) => { setTexto(e.target.value); setAviso(null); }}
              placeholder={"Ej.:\nCelular negro con funda\nAnillo dorado\nRopa en bolsa\n(Sin nombres ni RUT)"}
            />
            {problema && <div className="notice warn" role="alert">{problema}</div>}
            <div className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap" }}>
              <span className="small muted">{itemsDeTexto(texto).length} cosas · {texto.length}/{LIMITES_PERTENENCIAS.textoMax} · queda con tu nombre y la hora</span>
              <button type="button" className="btn primary" disabled={!cambiado || problema !== null || conflicto || guardando} onClick={() => void guardar()}>Guardar</button>
            </div>
          </section>
        )}

        {!editable && !est.cerrada && (
          <section className="card stack" style={{ padding: 12, gap: 6 }} aria-label="Lista vigente">
            <b>Lista vigente</b>
            {est.vigente ? <p className="t-pert-texto">{est.vigente.texto}</p> : <p className="muted" style={{ margin: 0 }}>No se anotó ninguna lista.</p>}
            <p className="small ink2" style={{ margin: 0 }}>El paciente salió: la lista ya no se edita; falta la entrega.</p>
          </section>
        )}

        {!est.cerrada && est.vigente && items.length > 0 && !entregando && (
          <button type="button" className="btn" disabled={cambiado && editable} onClick={abrirEntrega}>
            Entrega al egreso{cambiado && editable ? " (guarda primero los cambios)" : ""}
          </button>
        )}

        {entregando && !est.cerrada && (
          <section className="card stack" style={{ padding: 12, gap: 10 }} aria-label="Entrega al egreso">
            <b>Entrega al egreso · revisión ítem por ítem</b>
            {paciente.ocupando ? (
              <label className="t-check notice warn">
                <input id="sale-hoy" type="checkbox" checked={saleHoy} onChange={(e) => setSaleHoy(e.target.checked)} />
                <span>El paciente sigue en la lista de camas. Marca esto solo si sale hoy (traslado o alta inminente): después la lista no se puede editar.</span>
              </label>
            ) : null}
            <label htmlFor="recibe" className="small"><b>Recibe (parentesco o rol, sin nombre)</b></label>
            <input id="recibe" className="t-entrada" maxLength={LIMITES_PERTENENCIAS.recibeMax} value={recibe} onChange={(e) => setRecibe(e.target.value)} placeholder="Ej.: hija, servicio de destino" />
            {items.map((item, i) => (
              <div className="t-entrega-item" key={i}>
                <label className="t-check">
                  <input
                    type="checkbox"
                    checked={marcas[i]?.entregado ?? false}
                    onChange={(e) => setMarcas(marcas.map((m, j) => (j === i ? { ...m, entregado: e.target.checked } : m)))}
                  />
                  <span><b>{item}</b> <span className="muted">· se entrega</span></span>
                </label>
                {marcas[i]?.entregado && (
                  <input
                    className="t-entrada t-entrega-a"
                    aria-label={`A quién: ${item}`}
                    maxLength={LIMITES_PERTENENCIAS.recibeMax}
                    value={marcas[i]?.a ?? ""}
                    placeholder={recibeLimpio ? `A quién (si no, ${recibeLimpio})` : "A quién (si no, quien recibe)"}
                    onChange={(e) => setMarcas(marcas.map((m, j) => (j === i ? { ...m, a: e.target.value } : m)))}
                  />
                )}
              </div>
            ))}
            {rutEnEntrega && <div className="notice warn" role="alert">Parece un RUT. Anota solo el parentesco o el rol.</div>}
            <div className="row">
              <button type="button" className="btn" style={{ flex: 1 }} onClick={() => setEntregando(false)}>Cancelar</button>
              <button type="button" className="btn primary" style={{ flex: 2 }} disabled={!entregaLista} onClick={() => setConfirmar(true)}>Revisar y cerrar</button>
            </div>
          </section>
        )}

        {/* Desde la primera versión: quién, cuándo y qué cambió (pedido de Manuel, 28-dic-2026). */}
        {historial.length > 0 && (
          <section className="stack" style={{ gap: 8 }} aria-label="Historial de pertenencias">
            <h3 style={{ margin: "4px 0 0" }}>Cambios</h3>
            {historial.map((f) => (
              <article className="card historia-entrada t-pert-version" key={f.id}>
                <div className="small muted">{quienYCuando(f)}</div>
                <div className="row"><b>{etiqueta(f)}</b>{porSubir.has(f.id) && <span className="pill warn">por subir</span>}</div>
                {f.tipo === "VERSION" && <Cambio f={f} antes={versiones[versiones.indexOf(f) - 1]} />}
                {f.tipo === "VERSION" ? <p className="t-pert-texto">{f.texto || "(vacía)"}</p> : <DetalleEntrega f={f} />}
              </article>
            ))}
          </section>
        )}
      </div>

      {confirmar && (
        <Dialogo titulo="¿Cerrar la lista de pertenencias?" alCerrar={() => setConfirmar(false)} botones={<>
          <button type="button" className="btn" onClick={() => setConfirmar(false)}>Volver</button>
          <button type="button" className="btn primary" onClick={() => void cerrar()}>Cerrar lista</button>
        </>}>
          <p style={{ margin: 0 }}>
            Se registra la entrega a «{recibeLimpio}» ({marcas.filter((m) => m.entregado).length} de {items.length} cosas) con tu nombre y
            la hora. Después la lista ya no se puede editar.
          </p>
        </Dialogo>
      )}

      <Imprimible paciente={paciente} est={est} ahora={ahora} />
    </>
  );
}

/** Hoja para imprimir (solo se ve con @media print): sin nombre ni RUT; el nombre se escribe a mano en el papel. */
function Imprimible({ paciente, est, ahora }: { paciente: PacienteTens; est: ReturnType<typeof estadoPertenencias>; ahora: Date }) {
  const versiones = est.cadena.filter((f) => f.tipo === "VERSION");
  return (
    <section className="t-imprimible" aria-label="Hoja de pertenencias para imprimir">
      <h1>Pertenencias del paciente · UPC Adulto</h1>
      <table className="t-imp-datos">
        <tbody>
          <tr><th>Cama</th><td>{paciente.cama}</td><th>Ingreso</th><td>{fechaHora(paciente.ingreso)}</td></tr>
          <tr><th>Paciente</th><td colSpan={3} className="t-imp-mano">(escribir a mano; la app no guarda nombres ni RUT)</td></tr>
          <tr><th>Impreso</th><td colSpan={3}>{fechaHora(ahora.toISOString())}</td></tr>
        </tbody>
      </table>

      <h2>Lista vigente{est.vigente ? ` · versión ${est.vigente.version || "por subir"} · ${quienYCuando(est.vigente)}` : ""}</h2>
      {est.vigente ? (
        <ol>{itemsDeTexto(est.vigente.texto).map((x, i) => <li key={i}>{x}</li>)}</ol>
      ) : (
        <p>No se anotó ninguna lista.</p>
      )}

      <h2>Estado de la entrega</h2>
      {est.entrega ? (
        <>
          <p>
            Entregada: {quienYCuando(est.entrega)}. Recibe: {est.entrega.recibe ?? "—"}.
            {est.entrega.anticipada ? " Entregada con el paciente aún en el censo (sale hoy)." : ""} Lista cerrada.
          </p>
          <table className="t-imp-tabla">
            <thead><tr><th>Cosa</th><th>Se entrega</th><th>A quién</th></tr></thead>
            <tbody>
              {est.entrega.entrega.map((x, i) => (
                <tr key={i}><td>{x.item}</td><td>{x.entregado ? "Sí" : "No"}</td><td>{x.entregado ? x.a : "—"}</td></tr>
              ))}
            </tbody>
          </table>
        </>
      ) : (
        <p>Pendiente: la lista sigue abierta.</p>
      )}

      {versiones.length > 1 && (<>
      <h2>Cambios en la lista</h2>
      <table className="t-imp-tabla">
        <thead><tr><th>Versión</th><th>Autor</th><th>Fecha</th><th>Texto</th></tr></thead>
        <tbody>
          {versiones.map((f) => (
            <tr key={f.id}>
              <td>{f.version || "por subir"}</td><td>{f.autor}</td><td>{fechaHora(f.escritoEn)}</td>
              <td><pre className="t-pert-texto">{f.texto || "(vacía)"}</pre></td>
            </tr>
          ))}
        </tbody>
      </table>
      </>)}

      <div className="t-imp-firmas">
        <div><span>Entrega (TENS): nombre y firma</span></div>
        <div><span>Recibe (parentesco o rol): nombre y firma</span></div>
      </div>
    </section>
  );
}
