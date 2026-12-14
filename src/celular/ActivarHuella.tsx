import { useEffect, useRef, useState } from "react";
import { ScanFace } from "lucide-react";
import { buscarProfesional } from "@core/index";
import { useServicios } from "../app/contexto";
import type { HuellasDelServidor, LlaveHuella } from "../datos/api";
import { useConexionServidor } from "../datos/conexionServidor";
import { fechaCorta } from "../auditoria/textos";
import { guardarPase } from "../supervision/pase";
import { activarHuellaServidor, aparato, conQue, conciliar, leerHuellaServidor, olvidarHuellaServidor, posponerOferta, telefonoSirve, textoErrorActivar } from "./huellaServidor";
import type { HuellaServidor, Reconocer } from "./huellaServidor";

const NO_SALE = "Tu huella y tu cara no salen del teléfono. Tu contraseña sigue sirviendo.";

/** La casilla y el botón que activan, iguales al entrar y en «Mi cuenta». */
function Activar({ correo, clave, onListo }: { readonly correo: string; readonly clave: string; readonly onListo: () => void }) {
  const { api, db } = useServicios();
  const [mio, setMio] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [esperando, setEsperando] = useState(false);
  const reconocer = useRef<Reconocer | undefined>(undefined);
  const activar = async (): Promise<void> => {
    setError(null);
    setEsperando(true);
    const r = await activarHuellaServidor(api, db, correo, clave, reconocer.current);
    setEsperando(false);
    if (r.ok) return onListo();
    reconocer.current = r.reconocer;
    setError(textoErrorActivar(r.error));
  };
  return (
    <>
      <label className="row" style={{ gap: 10, alignItems: "flex-start", flexWrap: "nowrap" }}>
        <input type="checkbox" checked={mio} onChange={(e) => setMio(e.target.checked)} style={{ width: 22, height: 22, flex: "none" }} />
        <span><b>Este teléfono es solo mío</b><br /><span className="small muted">Si otra persona puede desbloquearlo, entraría con tu nombre: ahí usa solo la contraseña.</span></span>
      </label>
      {error && <div className="notice crit" role="alert">{error}</div>}
      <button type="button" className="btn primary grande" disabled={!mio || !clave || esperando} onClick={() => void activar()}>{esperando ? "Esperando al teléfono…" : "Activar"}</button>
    </>
  );
}

/** Después de entrar con la contraseña, en un teléfono que puede. */
export function OfertaHuella({ correo, clave, onSeguir }: { readonly correo: string; readonly clave: string; readonly onSeguir: () => void }) {
  const { db } = useServicios();
  return (
    <>
      <div className="notice acc"><b>{conQue(aparato().ua).pregunta}</b> {NO_SALE}</div>
      <Activar correo={correo} clave={clave} onListo={onSeguir} />
      <button type="button" className="btn" onClick={() => void posponerOferta(db, correo).catch(() => undefined).then(onSeguir)}>Ahora no</button>
    </>
  );
}

/** «Mi cuenta»: los teléfonos donde está activada. No muestra nada si el servidor no la tiene encendida. */
export function HuellasDeMiCuenta({ correo }: { readonly correo: string }) {
  const { api, db } = useServicios();
  const django = useConexionServidor((c) => c.django);
  const [servidor, setServidor] = useState<HuellasDelServidor | null>(null);
  const [aqui, setAqui] = useState<HuellaServidor | null>(null);
  const [sirve, setSirve] = useState(false);
  const [abierto, setAbierto] = useState(false);
  const [clave, setClave] = useState("");
  const [porQuitar, setPorQuitar] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const vivo = useRef(true);
  const cargar = async (): Promise<void> => {
    const r = await api.huellasListar();
    if (!r.ok) return;
    const propia = await conciliar(db, correo, api.destino(), r);
    const puede = await telefonoSirve(r.rpId);
    if (!vivo.current) return;
    setAqui(propia);
    setSirve(puede);
    setServidor({ rpId: r.rpId, llaves: r.llaves });
  };
  useEffect(() => {
    vivo.current = true;
    setServidor(null);
    if (django) void cargar().catch(() => undefined);
    return () => { vivo.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [django, correo]);

  if (!django || !servidor) return null;

  const quitar = async (l: LlaveHuella): Promise<void> => {
    if (porQuitar !== l.id) return setPorQuitar(l.id);
    setPorQuitar(null);
    setError(null);
    const r = await api.huellaQuitar(l.id);
    if (!r.ok) return setError(r.error === "SIN_CONEXION" ? "Sin conexión: no se quitó. Vuelve a intentarlo con señal." : "No se pudo quitar. Vuelve a intentarlo.");
    if (r.pase) await guardarPase(db, { correo, pase: r.pase, vence: r.paseVence ?? "" });
    if ((await leerHuellaServidor(db))?.credencial === l.credencial) await olvidarHuellaServidor(db);
    await cargar();
  };
  const deOtra = aqui !== null && aqui.correo !== correo;

  return (
    <section className="stack" aria-label="Entrar con huella o Face ID" style={{ gap: 10 }}>
      <div className="pc-fila bloque">
        <ScanFace size={22} aria-hidden />
        <span>Entrar con huella o Face ID<small>{NO_SALE}</small></span>
      </div>
      {servidor.llaves.map((l) => (
        <div key={l.id} className="row" style={{ gap: 8, justifyContent: "space-between", flexWrap: "nowrap" }}>
          <span className="small">
            <b>{l.equipo}</b>{aqui?.credencial === l.credencial ? " · este teléfono" : ""}<br />
            {l.ultimoUso ? `Último uso: ${fechaCorta(l.ultimoUso)}` : `Activada: ${fechaCorta(l.creada)}`}
            {l.copiable && <><br />También sirve en tus otros teléfonos con la misma cuenta de iCloud o Google.</>}
          </span>
          <button type="button" className="btn sm" aria-label={porQuitar === l.id ? `Sí, quitar ${l.equipo}` : `Quitar ${l.equipo}`} onClick={() => void quitar(l)}>{porQuitar === l.id ? "Sí, quitar" : "Quitar"}</button>
        </div>
      ))}
      {porQuitar !== null && <p className="small muted" style={{ margin: 0 }}>Al quitarla se cierran también tus sesiones en otros equipos.</p>}
      {error && <div className="notice crit" role="alert">{error}</div>}
      {sirve && deOtra && <p className="small muted" style={{ margin: 0 }}>En este teléfono está activada la de {buscarProfesional(aqui.correo)?.nombre ?? "otra persona"}: aquí entra con tu contraseña.</p>}
      {sirve && aqui === null && !abierto && <button type="button" className="btn" onClick={() => setAbierto(true)}>Activar en este teléfono</button>}
      {sirve && aqui === null && abierto && (
        <div className="stack" style={{ gap: 10 }}>
          <div className="f">
            <label htmlFor="clave-huella">Tu contraseña</label>
            <input id="clave-huella" type="password" autoComplete="current-password" value={clave} onChange={(e) => setClave(e.target.value)} style={{ textAlign: "left", fontFamily: "var(--font-ui)" }} />
          </div>
          <Activar correo={correo} clave={clave} onListo={() => { setClave(""); setAbierto(false); void cargar().catch(() => undefined); }} />
        </div>
      )}
    </section>
  );
}
