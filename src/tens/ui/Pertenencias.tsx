/**
 * Pertenencias (PRD §9, R27–R35): bloc de notas del paciente. «Guardar» agrega una versión (nada se
 * borra; el historial muestra autor y hora). Al egreso se revisa ítem por ítem qué se entrega y a quién
 * (solo parentesco o rol) y la lista queda cerrada. Sin señal funciona igual: queda en el teléfono y
 * sube en la siguiente sincronización; si otra persona guardó antes, el servidor la rechaza (R31) y
 * aquí se ofrece recuperar el texto. En PC (≥ 768 px) hay «Imprimir» con una hoja para firmas.
 */

import { useEffect, useState } from "react";
import { ChevronLeft, Printer } from "lucide-react";
import { LIMITES_PERTENENCIAS, estadoPertenencias, itemsDeTexto, pareceRut, problemaTexto } from "../core";
import type { PacienteTens, PertenenciaTens } from "../core";
import type { BaseTens, PertenenciaLocal } from "../datos/db";
import { guardarPertenencia } from "../datos/db";
import type { DatosTens } from "./formato";
import { cuando, demografia } from "./formato";

interface Props {
  paciente: PacienteTens;
  datos: DatosTens;
  ahora: Date;
  /** Nombre de quien tiene la sesión: autor provisorio mientras la fila no sube. */
  persona: string;
  db: BaseTens;
  alVolver: () => void;
  alGuardado: () => void;
}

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

export function Pertenencias({ paciente, datos, ahora, persona, db, alVolver, alGuardado }: Props) {
  const filas = datos.pertenencias.filter((f) => f.pid === paciente.pid);
  const rechazadas = filas.filter((f) => f.estadoLocal === "rechazada");
  const est = estadoPertenencias(filas.filter((f) => f.estadoLocal !== "rechazada"));
  const porSubir = new Set(filas.filter((f) => f.estadoLocal === "pendiente").map((f) => f.id));
  const vigenteTexto = est.vigente?.texto ?? "";
  const editable = !est.cerrada && paciente.ocupando;

  const [texto, setTexto] = useState(vigenteTexto);
  const [aviso, setAviso] = useState<string | null>(null);
  // Si llega otra versión (de otra persona o la propia ya subida) y no hay cambios sin guardar, se muestra esa.
  const [base, setBase] = useState(vigenteTexto);
  useEffect(() => {
    if (vigenteTexto !== base) {
      if (texto === base) setTexto(vigenteTexto);
      setBase(vigenteTexto);
    }
  }, [vigenteTexto, base, texto]);

  const cambiado = texto.replace(/\s+$/, "") !== vigenteTexto.replace(/\s+$/, "");
  const problema = problemaTexto(texto);

  const items = itemsDeTexto(vigenteTexto);
  const [entregando, setEntregando] = useState(false);
  const [recibe, setRecibe] = useState("");
  const [marcas, setMarcas] = useState<{ entregado: boolean; a: string }[]>([]);
  const [saleHoy, setSaleHoy] = useState(false);
  const [confirmar, setConfirmar] = useState(false);

  const abrirEntrega = () => {
    setMarcas(items.map(() => ({ entregado: true, a: "" })));
    setRecibe("");
    setSaleHoy(false);
    setEntregando(true);
  };

  const guardar = async () => {
    if (!editable || !cambiado || problema) return;
    await guardarPertenencia(
      db,
      { pid: paciente.pid, cama: paciente.cama, tipo: "VERSION", texto: texto.replace(/\r\n/g, "\n").replace(/\s+$/, ""), entrega: [], recibe: null, anticipada: false, previo: est.ultimo?.id ?? null },
      persona
    );
    setAviso("Guardado como versión nueva. La anterior queda en el historial.");
    alGuardado();
  };

  const recibeLimpio = recibe.trim();
  const rutEnEntrega = pareceRut(recibe) || marcas.some((m) => pareceRut(m.a));
  const entregaLista = recibeLimpio !== "" && !rutEnEntrega && (!paciente.ocupando || saleHoy) && marcas.length === items.length;

  const cerrar = async () => {
    if (!entregaLista || !est.vigente) return;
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
        previo: est.ultimo?.id ?? null
      },
      persona
    );
    setConfirmar(false);
    setEntregando(false);
    setAviso("Entrega registrada. La lista quedó cerrada.");
    alGuardado();
  };

  const recuperar = async (f: PertenenciaLocal) => {
    setTexto(f.texto);
    await db.pertenencias.delete(f.id);
    alGuardado();
  };
  const descartar = async (f: PertenenciaLocal) => {
    await db.pertenencias.delete(f.id);
    alGuardado();
  };

  const historial = [...est.cadena].reverse();
  const huboCambios = est.cadena.filter((f) => f.tipo === "VERSION").length > 1;

  return (
    <>
      <main className="t-cuerpo t-no-imprimir">
        <div className="t-cab">
          <button type="button" className="t-volver" onClick={alVolver}><ChevronLeft size={24} aria-hidden /> Paciente</button>
          <button type="button" className="t-btn chico t-solo-pc" onClick={() => window.print()}><Printer size={18} aria-hidden /> Imprimir</button>
        </div>
        <div>
          <h2 style={{ fontSize: 22, fontWeight: 800 }}>Pertenencias · Cama <span className="mono">{paciente.cama}</span></h2>
          <p className="ink2">{demografia(paciente)} · ingreso {cuando(paciente.ingreso, ahora)}</p>
        </div>

        {aviso && rechazadas.length === 0 && <div className="t-aviso info" role="status">{aviso}</div>}

        {est.cerrada && est.entrega && (
          <section className="t-tarjeta t-pert-cerrada" aria-label="Lista cerrada">
            <h3 className="t-titulo-sec">Lista cerrada · entregada</h3>
            <p style={{ marginTop: 6 }}>
              {fechaHora(est.entrega.en ?? est.entrega.escritoEn)} · {est.entrega.autor}
              {porSubir.has(est.entrega.id) && <span className="t-pendiente" style={{ marginLeft: 8 }}>por subir</span>}
            </p>
            <DetalleEntrega f={est.entrega} />
            <p className="muted" style={{ marginTop: 6 }}>Ya no se edita.</p>
          </section>
        )}

        {rechazadas.length > 0 && (
          <section className="t-tarjeta t-rechazos" aria-label="No se guardaron">
            <h3 className="t-titulo-sec" style={{ color: "var(--crit-ink)" }}>No se guardaron</h3>
            <div className="t-lista">
              {rechazadas.map((f) => (
                <div className="t-item" key={f.id}>
                  <div className="t-item-meta">{etiqueta(f)} de las {fechaHora(f.escritoEn).slice(-5)} · {MOTIVOS[f.motivo ?? ""] ?? "El servicio no la aceptó."}</div>
                  <pre className="t-pert-texto">{f.texto}</pre>
                  <div className="t-item-acciones">
                    {f.tipo === "VERSION" && editable && (
                      <button type="button" className="t-btn chico" onClick={() => void recuperar(f)}>Usar mi texto</button>
                    )}
                    <button type="button" className="t-btn chico" onClick={() => void descartar(f)}>Descartar</button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {editable && (
          <section className="t-tarjeta" aria-label="Lista vigente">
            <div className="t-campo">
              <label htmlFor="bloc">Lista {est.vigente ? `(versión ${est.vigente.version || "nueva"})` : ""} · una cosa por línea · Sin nombres ni RUT</label>
              <textarea
                id="bloc"
                className="t-bloc"
                value={texto}
                maxLength={LIMITES_PERTENENCIAS.textoMax + 200}
                onChange={(e) => { setTexto(e.target.value); setAviso(null); }}
                placeholder={"Ej.:\nCelular negro con funda\nAnillo dorado\nRopa en bolsa\n(Sin nombres ni RUT)"}
              />
            </div>
            {problema && <div className="t-aviso warn" role="alert" style={{ marginTop: 8 }}>{problema}</div>}
            <div className="t-pert-pie">
              <span className="muted">{itemsDeTexto(texto).length} cosas · {texto.length}/{LIMITES_PERTENENCIAS.textoMax}</span>
              <button type="button" className="t-btn prim" disabled={!cambiado || problema !== null} onClick={() => void guardar()}>Guardar</button>
            </div>
          </section>
        )}

        {!editable && !est.cerrada && (
          <section className="t-tarjeta" aria-label="Lista vigente">
            <h3 className="t-titulo-sec">Lista vigente</h3>
            {est.vigente ? <pre className="t-pert-texto">{est.vigente.texto}</pre> : <p className="muted">No se anotó ninguna lista.</p>}
            <p className="ink2" style={{ marginTop: 6 }}>El paciente salió: la lista ya no se edita; falta la entrega.</p>
          </section>
        )}

        {!est.cerrada && est.vigente && items.length > 0 && !entregando && (
          <button type="button" className="t-btn ancho" disabled={cambiado && editable} onClick={abrirEntrega}>
            Entrega al egreso{cambiado && editable ? " (guarda primero los cambios)" : ""}
          </button>
        )}

        {entregando && !est.cerrada && (
          <section className="t-tarjeta t-entrega" aria-label="Entrega al egreso">
            <h3 className="t-titulo-sec">Entrega al egreso · revisión ítem por ítem</h3>
            {paciente.ocupando ? (
              <label className="t-check t-aviso warn">
                <input id="sale-hoy" type="checkbox" checked={saleHoy} onChange={(e) => setSaleHoy(e.target.checked)} />
                <span>El paciente sigue en la lista de camas. Marca esto solo si sale hoy (traslado o alta inminente): después la lista no se puede editar.</span>
              </label>
            ) : null}
            <div className="t-campo">
              <label htmlFor="recibe">Recibe (parentesco o rol, sin nombre)</label>
              <input id="recibe" maxLength={LIMITES_PERTENENCIAS.recibeMax} value={recibe} onChange={(e) => setRecibe(e.target.value)} placeholder="Ej.: hija, servicio de destino" />
            </div>
            <div className="t-lista">
              {items.map((item, i) => (
                <div className="t-item t-entrega-item" key={i}>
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
                      className="t-entrega-a"
                      aria-label={`A quién: ${item}`}
                      maxLength={LIMITES_PERTENENCIAS.recibeMax}
                      value={marcas[i]?.a ?? ""}
                      placeholder={recibeLimpio ? `A quién (si no, ${recibeLimpio})` : "A quién (si no, quien recibe)"}
                      onChange={(e) => setMarcas(marcas.map((m, j) => (j === i ? { ...m, a: e.target.value } : m)))}
                    />
                  )}
                </div>
              ))}
            </div>
            {rutEnEntrega && <div className="t-aviso warn" role="alert">Parece un RUT. Anota solo el parentesco o el rol.</div>}
            <div className="t-dialogo-botones">
              <button type="button" className="t-btn" onClick={() => setEntregando(false)}>Cancelar</button>
              <button type="button" className="t-btn prim" disabled={!entregaLista} onClick={() => setConfirmar(true)}>Revisar y cerrar</button>
            </div>
          </section>
        )}

        {/* El historial es de cambios: con una sola versión no hay nada que mostrar (pedido de Manuel, 9-dic-2026). */}
        {huboCambios && (
        <section className="t-tarjeta" aria-label="Historial de pertenencias">
          <h3 className="t-titulo-sec">Cambios</h3>
          <div className="t-lista">
            {historial.map((f) => (
              <div className="t-item t-pert-version" key={f.id}>
                <div className="t-item-fila">
                  <span className="t-item-valor">{etiqueta(f)}</span>
                  {porSubir.has(f.id) && <span className="t-pendiente">por subir</span>}
                </div>
                <div className="t-item-meta">{f.autor || "—"} · {fechaHora(f.en ?? f.escritoEn)}</div>
                {f.tipo === "VERSION" ? <pre className="t-pert-texto">{f.texto || "(vacía)"}</pre> : <DetalleEntrega f={f} />}
              </div>
            ))}
          </div>
        </section>
        )}
      </main>

      {confirmar && (
        <div className="t-velo" role="dialog" aria-modal="true" aria-labelledby="titulo-cerrar">
          <div className="t-dialogo">
            <h3 id="titulo-cerrar">¿Cerrar la lista de pertenencias?</h3>
            <p className="ink2">
              Se registra la entrega a «{recibeLimpio}» ({marcas.filter((m) => m.entregado).length} de {items.length} cosas) con tu nombre y
              la hora. Después la lista ya no se puede editar.
            </p>
            <div className="t-dialogo-botones">
              <button type="button" className="t-btn" onClick={() => setConfirmar(false)}>Volver</button>
              <button type="button" className="t-btn prim" onClick={() => void cerrar()}>Cerrar lista</button>
            </div>
          </div>
        </div>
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

      <h2>Lista vigente{est.vigente ? ` · versión ${est.vigente.version || "por subir"} · ${est.vigente.autor} · ${fechaHora(est.vigente.en ?? est.vigente.escritoEn)}` : ""}</h2>
      {est.vigente ? (
        <ol>{itemsDeTexto(est.vigente.texto).map((x, i) => <li key={i}>{x}</li>)}</ol>
      ) : (
        <p>No se anotó ninguna lista.</p>
      )}

      <h2>Estado de la entrega</h2>
      {est.entrega ? (
        <>
          <p>
            Entregada el {fechaHora(est.entrega.en ?? est.entrega.escritoEn)} por {est.entrega.autor}. Recibe: {est.entrega.recibe ?? "—"}.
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
              <td>{f.version || "por subir"}</td><td>{f.autor}</td><td>{fechaHora(f.en ?? f.escritoEn)}</td>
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
