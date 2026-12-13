import { useEffect, useState } from "react";
import { KeyRound, Lock, Mail } from "lucide-react";
import { useServicios } from "../app/contexto";
import { leerPedido, olvidarPedido, recordarPedido } from "./codigoPedido";
import {
  CODIGO_SONDA_MS, LARGO_MINIMO_CLAVE, codigoEscrito, correoEscrito, esperaOtroCodigo, pasoInicial,
  revisarCodigo, revisarPrimeraVez, textoErrorCodigo, textoErrorPrimeraVez
} from "./ingreso";
import type { PasoPrimeraVez } from "./ingreso";

const CAMPO = { textAlign: "left", fontFamily: "var(--font-ui)" } as const;

/**
 * Primer ingreso contra Django (o contraseña olvidada): la persona prueba que es ella y elige su contraseña. La prueba es
 * un código que le llega al correo o, si el servidor no los envía, el PIN temporal que le da Coordinación.
 *
 * Al abrir se le pregunta al servidor (`pedirCodigo` sin correo) si envía códigos. Si dice que no, o no responde en 3 s,
 * queda el formulario del PIN de siempre.
 */
export function PrimeraVez({ correoInicial, pc = false, onLista, onVolver }: {
  readonly correoInicial: string;
  /** El PC de estación es de todos: no recuerda de quién es el código pedido. */
  readonly pc?: boolean;
  /** La contraseña quedó guardada: entrar con ella. */
  readonly onLista: (correo: string, clave: string, destino: string | null) => Promise<void>;
  readonly onVolver: () => void;
}) {
  const { api, db } = useServicios();
  const [paso, setPaso] = useState<PasoPrimeraVez | null>(null);
  /** Del formulario del PIN se vuelve al paso del código desde el que se llegó, si lo hubo. */
  const [pasoPrevio, setPasoPrevio] = useState<PasoPrimeraVez | null>(null);
  const [correo, setCorreo] = useState(correoInicial);
  const [pedidoEn, setPedidoEn] = useState(0);
  const [temporal, setTemporal] = useState("");
  const [codigo, setCodigo] = useState("");
  const [nueva, setNueva] = useState("");
  const [repetida, setRepetida] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);

  useEffect(() => {
    let vivo = true;
    void (async () => {
      const pedido = pc ? null : await leerPedido(db, api.destino(), correoInicial).catch(() => null);
      const respuesta = await Promise.race([
        api.pedirCodigo("").then((r) => r.error ?? null, () => null),
        new Promise<null>((ok) => setTimeout(() => ok(null), CODIGO_SONDA_MS))
      ]);
      if (!vivo) return;
      if (pedido) { setCorreo(pedido.correo); setPedidoEn(pedido.en); }
      setPaso(pasoInicial(respuesta, pedido));
    })();
    return () => { vivo = false; };
  }, [api, db, pc, correoInicial]);

  const irA = (p: PasoPrimeraVez, previo: PasoPrimeraVez | null = null): void => {
    setError(null);
    setPasoPrevio(previo);
    setPaso(p);
  };

  const pedir = async (): Promise<void> => {
    setError(null);
    const limpio = correoEscrito(correo);
    if (!limpio) return setError("Escribe tu correo completo.");
    setCargando(true);
    const destino = api.destino();
    const r = await api.pedirCodigo(limpio);
    setCargando(false);
    if (!r.ok) return setError(textoErrorCodigo(r.error ?? "ERROR_DESCONOCIDO"));
    const en = Date.now();
    setCorreo(limpio);
    setPedidoEn(en);
    setCodigo("");
    // Al ir a mirar el correo el teléfono puede cerrar la app: al volver, sigue en el paso del código.
    if (!pc) await recordarPedido(db, { correo: limpio, en, destino }).catch(() => undefined);
    irA("codigo");
  };

  const guardar = async (): Promise<void> => {
    const conCodigo = paso === "codigo";
    const falta = conCodigo ? revisarCodigo({ codigo, nueva, repetida }) : revisarPrimeraVez({ correo, temporal, nueva, repetida });
    setError(falta);
    const limpio = correoEscrito(correo);
    if (falta || !limpio) return;
    setCargando(true);
    const destino = api.destino();
    const r = conCodigo ? await api.definirConCodigo(limpio, codigoEscrito(codigo), nueva) : await api.definirPin(limpio, temporal.trim(), nueva);
    if (!r.ok) {
      setCargando(false);
      return setError((conCodigo ? textoErrorCodigo : textoErrorPrimeraVez)(r.error ?? "ERROR_DESCONOCIDO"));
    }
    await olvidarPedido(db).catch(() => undefined);
    await onLista(limpio, nueva, destino);
  };

  if (paso === null) {
    return (
      <div className="acceso-tarjeta" aria-busy="true">
        <p style={{ margin: 0 }}>Un momento…</p>
        <button type="button" className="btn" onClick={onVolver}>Volver</button>
      </div>
    );
  }

  const campoCorreo = (
    <div className="f">
      <label htmlFor="pv-correo"><Mail size={16} aria-hidden /> Tu correo</label>
      <input id="pv-correo" type="text" inputMode="email" autoComplete="username" autoCapitalize="none" spellCheck={false} value={correo} onChange={(e) => setCorreo(e.target.value)} style={CAMPO} />
    </div>
  );
  const camposClave = (
    <>
      <div className="f">
        <label htmlFor="pv-nueva"><Lock size={16} aria-hidden /> Contraseña nueva</label>
        <input id="pv-nueva" type="password" autoComplete="new-password" placeholder={`${LARGO_MINIMO_CLAVE} caracteres o más`} value={nueva} onChange={(e) => setNueva(e.target.value)} style={CAMPO} />
      </div>
      <div className="f">
        <label htmlFor="pv-repetida"><Lock size={16} aria-hidden /> Repite la contraseña</label>
        <input id="pv-repetida" type="password" autoComplete="new-password" value={repetida} onChange={(e) => setRepetida(e.target.value)} style={CAMPO} />
      </div>
    </>
  );
  const aviso = error && <div className="notice crit" role="alert">{error}</div>;
  const botonGuardar = <button type="submit" className="btn primary grande" disabled={cargando}>{cargando ? "Guardando…" : "Guardar contraseña e ingresar"}</button>;

  if (paso === "pedir") {
    return (
      <form className="acceso-tarjeta" aria-label="Pedir código" onSubmit={(e) => { e.preventDefault(); void pedir(); }}>
        <Titulo titulo="Crea tu contraseña" bajada="Te enviaremos un código a tu correo" />
        {campoCorreo}
        {aviso}
        <button type="submit" className="btn primary grande" disabled={cargando}>{cargando ? "Enviando…" : "Enviarme el código"}</button>
        <button type="button" className="btn" disabled={cargando} onClick={() => irA("pin", "pedir")}>Tengo un PIN de Coordinación</button>
        <button type="button" className="btn" disabled={cargando} onClick={onVolver}>Volver</button>
      </form>
    );
  }

  if (paso === "codigo") {
    return (
      <form className="acceso-tarjeta" aria-label="Escribir código" onSubmit={(e) => { e.preventDefault(); void guardar(); }}>
        <Titulo titulo="Crea tu contraseña" bajada={correo} />
        <div className="notice acc">Si ese correo es de la unidad, te llegará un código de 8 números. Puede tardar 2 minutos y dura 30. Revisa el correo no deseado y usa el último que llegó.</div>
        <div className="f">
          <label htmlFor="pv-codigo"><KeyRound size={16} aria-hidden /> Código</label>
          <input id="pv-codigo" type="text" inputMode="numeric" autoComplete="one-time-code" value={codigo} onChange={(e) => setCodigo(e.target.value)} style={CAMPO} />
        </div>
        {camposClave}
        {aviso}
        {botonGuardar}
        <OtroCodigo en={pedidoEn} cargando={cargando} onPedir={() => void pedir()} />
        {/* El servidor no avisa que se llegó al tope: sería decir que a ese correo ya se le pidieron códigos. */}
        <p className="small muted" style={{ margin: 0 }}>Hay un máximo de códigos por hora y por día: si ya pediste varios y no llega otro, pide un PIN a Coordinación.</p>
        <button type="button" className="btn" disabled={cargando} onClick={() => irA("pin", "codigo")}>No me llegó: pedir un PIN a Coordinación</button>
        <button type="button" className="btn" disabled={cargando} onClick={onVolver}>Volver</button>
      </form>
    );
  }

  return (
    <form className="acceso-tarjeta" aria-label="Primera vez" onSubmit={(e) => { e.preventDefault(); void guardar(); }}>
      <Titulo titulo="Primera vez" bajada="Crea tu contraseña" />
      <div className="notice acc">Pide a Coordinación tu PIN temporal: son 8 números y dura 24 horas. También sirve si olvidaste tu contraseña.</div>
      {campoCorreo}
      <div className="f">
        <label htmlFor="pv-temporal"><KeyRound size={16} aria-hidden /> PIN temporal</label>
        <input id="pv-temporal" type="text" inputMode="numeric" autoComplete="one-time-code" value={temporal} onChange={(e) => setTemporal(e.target.value)} style={CAMPO} />
      </div>
      {camposClave}
      {aviso}
      {botonGuardar}
      <button type="button" className="btn" disabled={cargando} onClick={() => (pasoPrevio ? irA(pasoPrevio) : onVolver())}>Volver</button>
    </form>
  );
}

function Titulo({ titulo, bajada }: { readonly titulo: string; readonly bajada: string }) {
  return (
    <div className="acceso-titulo">
      <span className="ico"><KeyRound size={28} aria-hidden /></span>
      <div>
        <h1>{titulo}</h1>
        <p style={{ overflowWrap: "anywhere" }}>{bajada}</p>
      </div>
    </div>
  );
}

/** Aparte para que la cuenta regresiva no vuelva a dibujar el formulario cada segundo. */
function OtroCodigo({ en, cargando, onPedir }: { readonly en: number; readonly cargando: boolean; readonly onPedir: () => void }) {
  const [espera, setEspera] = useState(() => esperaOtroCodigo(en));
  useEffect(() => {
    setEspera(esperaOtroCodigo(en));
    const t = setInterval(() => setEspera(esperaOtroCodigo(en)), 1000);
    return () => clearInterval(t);
  }, [en]);
  return (
    <button type="button" className="btn" disabled={cargando || espera !== null} onClick={onPedir}>
      {espera === null ? "Enviar otro código" : `Enviar otro código (en ${espera})`}
    </button>
  );
}
