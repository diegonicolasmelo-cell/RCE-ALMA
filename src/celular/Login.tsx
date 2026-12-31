import { guardarPase } from "../supervision/pase";
import { useEffect, useRef, useState } from "react";
import { CORREO_DEMO, buscarProfesional, buscarUsuario, tituloProfesional, vistaSegunRol } from "@core/index";
import type { Profesional } from "@core/index";
import { PIN_DEMO } from "../datos/api";
import { guardarMeta, leerMeta } from "../datos/db";
import type { ResultadoLogin } from "../datos/api";
import { refrescarDotacion } from "../datos/servicios";
import type { EstadoDotacion } from "../datos/servicios";
import { useServicios } from "../app/contexto";
import { useConexionServidor } from "../datos/conexionServidor";
import { PrimeraVez } from "./PrimeraVez";
import { leerPedido, olvidarPedido } from "./codigoPedido";
import { correoEscrito, textoErrorIngreso } from "./ingreso";
import { AZUL_MARINO, CabeceraMarca, PaisajeCoquimbo, useColorBarras } from "../app/Marca";
import { Lock, Mail, ShieldCheck, UserRound } from "lucide-react";
import { useApp } from "../app/store";
import { activarHuella, huellaDisponible, leerHuellas, olvidarHuella, verificarHuella } from "./huella";
import type { HuellaGuardada } from "./huella";
import { OfertaHuella } from "./ActivarHuella";
import { aparato, conQue, conviene, entrarConHuellaServidor, huellaParaEntrar, leerHuellaServidor, olvidarHuellaServidor, telefonoSirve, textoErrorEntrar } from "./huellaServidor";
import type { HuellaServidor } from "./huellaServidor";

/** Quien dijo «Ahora no» a la huella en este celular: no se le vuelve a ofrecer. */
const CLAVE_HUELLA_NO = "huellaNo";

export const CLAVE_SESION = "sesion";
const DURACION_SESION_MS = 12 * 3600 * 1000;

export interface SesionGuardada {
  /** Correo del profesional (el nombre del campo es historico). */
  rut: string;
  desde: number;
}

export function sesionVigente(s: SesionGuardada | undefined, ahora = Date.now()): SesionGuardada | null {
  return s && ahora - s.desde < DURACION_SESION_MS ? s : null;
}

/**
 * `renovar`: el correo de quien tiene la app abierta cuando el servidor rechaza su sesión. El ingreso se muestra encima
 * y, si entra la misma persona, sigue donde estaba.
 * `pc`: el PC de estación, que es de todos: no ofrece la huella (la del equipo no dice quién es) y, al cambiar el turno,
 * no deja escrito el correo de quien estaba.
 */
export function Login({ renovar = null, pc = false }: { readonly renovar?: string | null; readonly pc?: boolean }) {
  useColorBarras(AZUL_MARINO);
  const { api, db, local } = useServicios();
  const setSesion = useApp((s) => s.setSesion);
  const django = useConexionServidor((c) => c.django);
  const [rut, setRut] = useState((!pc && renovar) || "");
  const [pin, setPin] = useState("");
  const [nuevoPin, setNuevoPin] = useState("");
  const [fase, setFase] = useState<"ingreso" | "definir" | "primera" | "huella" | "huellaServidor">("ingreso");
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const [conHuella, setConHuella] = useState(false);
  const [huellas, setHuellas] = useState<readonly HuellaGuardada[]>([]);
  const [porActivar, setPorActivar] = useState<Profesional | null>(null);
  /** La huella que verifica el servidor (Django), activada en este teléfono, y la oferta de activarla. */
  const [delServidor, setDelServidor] = useState<HuellaServidor | null>(null);
  const [oferta, setOferta] = useState<{ readonly prof: Profesional; readonly clave: string } | null>(null);

  useEffect(() => {
    if (pc) return;
    void (async () => {
      const disponible = await huellaDisponible();
      setConHuella(disponible);
      if (disponible) setHuellas((await leerHuellas(db)).filter((h) => buscarProfesional(h.correo)));
    })();
  }, [db, pc]);

  useEffect(() => {
    let vivo = true;
    void (async () => {
      const h = pc || !django ? null : huellaParaEntrar(await leerHuellaServidor(db), api.destino(), window.location.hostname, renovar);
      const puede = h !== null && (await telefonoSirve(h.rpId));
      if (vivo) setDelServidor(puede ? h : null);
    })().catch(() => undefined);
    return () => { vivo = false; };
  }, [api, db, django, pc, renovar]);

  // Fue a mirar el código a su correo y el teléfono cerró la app: vuelve directo a escribirlo (una vez por apertura).
  const reviso = useRef(false);
  useEffect(() => {
    if (!django || pc || renovar || reviso.current) return;
    reviso.current = true;
    void leerPedido(db, api.destino(), "").then((pedido) => {
      if (!pedido) return;
      setRut((r) => r || pedido.correo);
      setFase((f) => (f === "ingreso" ? "primera" : f));
    }).catch(() => undefined);
  }, [api, db, django, pc, renovar]);

  /** Abre la sesion de esta persona (despues de la contrasena o de la huella). */
  const abrirSesion = async (elegido: Profesional): Promise<void> => {
    const prof = buscarProfesional(elegido.correo) ?? elegido;   // la lista pudo llegar recién, con otro rol
    // El PC de estación muestra lo de kinesiología guardado en ese equipo: el TENS no lo ve.
    if (pc && vistaSegunRol(prof.rol) === "tens") {
      void api.cerrarSesion();
      setFase("ingreso");
      setPin("");
      return setError("El perfil TENS entra desde el celular, no desde el PC de estación.");
    }
    await olvidarPedido(db).catch(() => undefined);   // entró: al volver al ingreso no hay ningún código que escribir
    await guardarMeta(db, CLAVE_SESION, { rut: prof.correo, desde: Date.now() } satisfies SesionGuardada);
    useConexionServidor.setState({ sesionRechazada: false });
    if (prof.correo === renovar) return;
    setSesion({ rut: prof.correo, nombre: tituloProfesional(prof), rol: prof.rol });
    // Cada ingreso pregunta cuales son hoy tus camas (el médico, de solo lectura, las ve todas).
    // Supervisión (Enfermería) llega a sus pautas; no elige camas.
    useApp.setState(prof.rol === "MEDICO" ? { vista: "camas", misCamas: [] } : prof.rol === "SUPERVISION" || prof.rol === "TENS" ? { vista: "camas", misCamas: [] } : { vista: "elegir" });
  };

  const entrarConHuella = async (h: HuellaGuardada): Promise<void> => {
    setError(null);
    const prof = buscarProfesional(h.correo);
    if (!prof) return setError("Esa persona ya no está en la hoja «usuarios»: entra con correo y contraseña.");
    // Django entrega una sesión por turno (mudanza, bloque 5): la huella no la renueva, la contraseña sí.
    if (api.necesitaPin(prof.correo)) {
      setRut(prof.correo);
      return setError("Para abrir tu sesión del turno hace falta la contraseña: entra con ella.");
    }
    setCargando(true);
    const r = await verificarHuella(h);
    setCargando(false);
    if (r.ok) {
      // 9-dic-2026 (Diego): la entrada con huella o Face ID queda en la auditoría, igual que la de contraseña. Sin
      // señal no se frena a nadie: el registro se pierde, la sesión se abre igual.
      void api.entradaHuella(prof.correo).catch(() => undefined);
      return abrirSesion(prof);
    }
    setError(r.error === "CANCELADO" ? "No se confirmó la huella. Vuelve a intentarlo o entra con tu contraseña." : "No se pudo usar la huella en este celular. Entra con tu contraseña.");
  };

  const entrarConServidor = async (h: HuellaServidor): Promise<void> => {
    setError(null);
    setCargando(true);
    const r = await entrarConHuellaServidor(api, h);
    if (r.ok && !buscarProfesional(r.correo)) await refrescarDotacion(db, api);
    setCargando(false);
    if (!r.ok) return setError(textoErrorEntrar(r.error));
    const prof = buscarProfesional(r.correo);
    if (!prof) return setError("Entraste, pero no llegó la lista de la unidad. Revisa la señal y vuelve a intentar.");
    if (r.pase) await guardarPase(db, { correo: prof.correo, pase: r.pase, vence: r.paseVence ?? "" });
    return abrirSesion(prof);
  };

  const activar = async (): Promise<void> => {
    if (!porActivar) return;
    setError(null);
    setCargando(true);
    const r = await activarHuella(db, porActivar.correo, porActivar.nombre);
    setCargando(false);
    if (!r.ok) return setError(r.error === "CANCELADO" ? "No se activó la huella. Puedes intentarlo de nuevo o seguir sin ella." : "Este celular no pudo guardar la huella. Sigue con tu contraseña.");
    await abrirSesion(porActivar);
  };

  const sinHuella = async (): Promise<void> => {
    if (!porActivar) return;
    const no = (await leerMeta<string[]>(db, CLAVE_HUELLA_NO)) ?? [];
    await guardarMeta(db, CLAVE_HUELLA_NO, [...new Set([...no, porActivar.correo])]);
    await abrirSesion(porActivar);
  };

  /** La contraseña ya fue aceptada: guarda el pase, ofrece la huella una vez y abre la sesión. */
  const terminarIngreso = async (prof: Profesional, r: Extract<ResultadoLogin, { ok: true }>, clave = ""): Promise<void> => {
    await olvidarPedido(db).catch(() => undefined);   // aquí también: puede cerrar la app en la pregunta de la huella
    // Supervisión y Coordinación: el pase de las pautas IAAS (12 h) queda en este equipo.
    if (r.pase) await guardarPase(db, { correo: prof.correo, pase: r.pase, vence: r.paseVence ?? "" });
    // El servidor verifica la huella: se ofrece esa y no la de este equipo, que en Django no abre el turno.
    if (r.huella) {
      const ofrecer = (await conviene(db, prof.correo, api.destino(), r.huella, prof.correo === renovar).catch(() => false)) && !pc;
      if (!ofrecer) return abrirSesion(prof);
      setPin("");
      setOferta({ prof, clave });
      return setFase("huellaServidor");
    }
    // En un celular con lector, se ofrece la huella una vez (salvo que ya la tenga o dijo que no).
    const yaTiene = huellas.some((h) => h.correo === prof.correo);
    const dijoNo = ((await leerMeta<string[]>(db, CLAVE_HUELLA_NO)) ?? []).includes(prof.correo);
    if (conHuella && !yaTiene && !dijoNo && prof.correo !== renovar) {
      setPin("");
      setPorActivar(prof);
      return setFase("huella");
    }
    return abrirSesion(prof);
  };

  /**
   * Django: primero la contraseña y después la dotación, que solo se entrega con sesión. Por eso un teléfono nuevo, sin
   * lista guardada, entra con el correo escrito.
   */
  const entrarDjango = async (usuario: string, clave: string, destino = api.destino()): Promise<void> => {
    setError(null);
    const conocido = buscarUsuario(usuario);
    const correo = conocido?.correo ?? correoEscrito(usuario);
    if (!correo) return setError("Escribe tu correo completo.");
    setCargando(true);
    const r = await api.login(correo, clave, destino);
    const lista = r.ok ? refrescarDotacion(db, api) : null;
    if (lista && !conocido) await lista;
    setCargando(false);
    if (!r.ok) {
      if (r.error === "PIN_NO_DEFINIDO") { setRut(correo); return setFase("primera"); }
      return setError(textoErrorIngreso(r.error));
    }
    const prof = buscarProfesional(r.correo) ?? conocido;
    if (!prof) return setError("Tu contraseña es correcta, pero no llegó la lista de la unidad. Revisa la señal y vuelve a tocar «Ingresar».");
    return terminarIngreso(prof, r, clave);
  };

  const entrar = async (): Promise<void> => {
    if (django) return entrarDjango(rut, pin);
    setError(null);
    // Un colega recien agregado a la hoja: se vuelve a pedir la dotacion antes de rechazarlo.
    let prof = buscarUsuario(rut);
    let estado: EstadoDotacion = true;
    if (!prof && !local) {
      setCargando(true);
      estado = await refrescarDotacion(db, api);
      setCargando(false);
      prof = buscarUsuario(rut);
    }
    if (!prof) {
      return setError(
        local ? "Ese usuario no está en la dotación de la unidad."
        : estado === "servidor" ? "El servidor todavía no entrega la lista de usuarios: en Apps Script falta pegar el Codigo.gs nuevo y publicar una nueva versión."
        : estado === "vacia" ? "La hoja «usuarios» está vacía: en el editor de Apps Script ejecuta cargarDotacion."
        : estado === "llave" ? "Este equipo tiene una llave antigua de la app (se crearon llaves nuevas). Abre de nuevo el enlace para celulares que muestra el PC en Estado → «Llaves de la unidad»."
        : estado === "direccion" ? "La dirección del servidor guardada en este equipo no responde como la app. Revisa que la implementación tenga acceso «Cualquier persona» y vuelve a abrir el enlace para celulares del PC."
        : estado === "red" ? "Sin conexión con el servidor: revisa la señal o el wifi y vuelve a intentar."
        : typeof estado === "string" && estado.startsWith("otro:") ? `El servidor respondió un error (${estado.slice(5)}). Avísale a coordinación.`
        : "Ese correo no está en la hoja «usuarios» de la unidad. Pide a coordinación que lo agregue."
      );
    }
    setCargando(true);
    const r = await api.login(prof.correo, pin);
    setCargando(false);
    if (r.ok) return terminarIngreso(prof, r);
    if (r.error === "PIN_NO_DEFINIDO") return setFase("definir");
    setError(
      r.error === "PIN_INCORRECTO" ? "Contraseña incorrecta."
      : r.error === "SIN_CONEXION" ? "Sin conexión: el primer ingreso del día necesita red."
      : r.error === "USUARIO_NO_ENCONTRADO" ? "Ese correo no está en la hoja «usuarios» de la unidad."
      : r.error === "TOKEN_INVALIDO" ? "Este equipo tiene una llave antigua de la app. Abre de nuevo el enlace para celulares que muestra el PC en «Llaves de la unidad»."
      : r.error === "RESPUESTA_NO_ES_LA_APP" ? "La dirección del servidor guardada en este equipo no responde como la app. Vuelve a abrir el enlace para celulares del PC."
      : "No se pudo ingresar."
    );
  };

  /** Primer ingreso: la contraseña que escribio queda como suya, si la repite igual. */
  const definir = async (): Promise<void> => {
    const prof = buscarUsuario(rut);
    if (!prof) return;
    if (pin.length < 4) return setError("La contraseña debe tener al menos 4 caracteres.");
    if (nuevoPin !== pin) return setError("Las dos contraseñas no coinciden.");
    setCargando(true);
    const r = await api.definirPin(prof.correo, "", nuevoPin);
    setCargando(false);
    if (!r.ok) return setError("No se pudo guardar la contraseña.");
    setNuevoPin("");
    setFase("ingreso");
    await entrar();
  };

  // Quien ya entra con la que verifica el servidor no necesita la de este equipo.
  const deEsteEquipo = huellas.filter((h) => !django || h.correo !== delServidor?.correo);

  if (fase === "huella" && porActivar) {
    return (
      <div className="acceso">
        <CabeceraMarca />
        <div className="acceso-tarjeta">
        <div className="acceso-titulo"><span className="ico"><UserRound size={28} aria-hidden /></span><div><h1>Hola, {porActivar.nombre}</h1></div></div>
        <div className="notice acc">
          <b>¿Entrar con tu huella en este celular?</b> La próxima vez no tendrás que escribir la contraseña: el teléfono te pedirá la huella (o tu cara o el PIN de pantalla). La huella no sale del teléfono; ni la app ni Google la ven.
        </div>
        {error && <div className="notice crit" role="alert">{error}</div>}
        <button type="button" className="btn primary grande" disabled={cargando} onClick={() => void activar()}>{cargando ? "Esperando la huella…" : "Usar mi huella"}</button>
        <button type="button" className="btn" disabled={cargando} onClick={() => void sinHuella()}>Ahora no</button>
        <p className="small muted" style={{ margin: 0 }}>Solo en este celular y solo para ti. Si cambias de teléfono, entras una vez con la contraseña y la activas de nuevo.</p>
        </div>
        <PaisajeCoquimbo />
      </div>
    );
  }

  if (fase === "huellaServidor" && oferta) {
    return (
      <div className="acceso">
        <CabeceraMarca />
        <div className="acceso-tarjeta">
          <div className="acceso-titulo"><span className="ico"><UserRound size={28} aria-hidden /></span><div><h1>Hola, {oferta.prof.nombre}</h1></div></div>
          <OfertaHuella correo={oferta.prof.correo} clave={oferta.clave} onSeguir={() => void abrirSesion(oferta.prof)} />
        </div>
        <PaisajeCoquimbo />
      </div>
    );
  }

  if (fase === "primera" && django) {
    return (
      <div className="acceso">
        <CabeceraMarca />
        <PrimeraVez
          pc={pc}
          correoInicial={buscarUsuario(rut)?.correo ?? correoEscrito(rut) ?? ""}
          onVolver={() => { setError(null); setFase("ingreso"); }}
          onLista={async (correo, clave, destino) => {
            // Si el ingreso falla (por ejemplo, se fue la señal), la contraseña nueva ya vale: queda escrita para reintentar.
            setRut(correo);
            if (api.destino() === destino) setPin(clave);
            setFase("ingreso");
            await entrarDjango(correo, clave, destino);
          }}
        />
        <PaisajeCoquimbo />
      </div>
    );
  }

  return (
    <div className="acceso">
    <CabeceraMarca />
    <form
      className="acceso-tarjeta"
      onSubmit={(e) => {
        e.preventDefault();
        void (fase === "definir" ? definir() : entrar());
      }}
    >
      <div className="acceso-titulo">
        <span className="ico"><UserRound size={28} aria-hidden /></span>
        <div>
          <h1>Acceso al sistema</h1>
          <p>{renovar && pc ? "La sesión de este PC terminó: entra con tu usuario para seguir. Si eres la misma persona, lo que tenías abierto sigue ahí." : renovar ? "Tu sesión terminó: vuelve a entrar para seguir. Lo que anotaste sigue guardado." : "Ingresa con tu usuario y contraseña"}</p>
        </div>
      </div>

      {delServidor && django && fase !== "definir" && (
        <div className="stack" aria-label="Entrar con huella o Face ID">
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn primary grande btn-huella" style={{ flex: 1 }} disabled={cargando} onClick={() => void entrarConServidor(delServidor)}>
              <HuellaIcono /> {conQue(aparato().ua).entrar} · {buscarProfesional(delServidor.correo)?.nombre ?? delServidor.correo}
            </button>
            <button type="button" className="btn sm" disabled={cargando} aria-label="Quitar de este teléfono" onClick={() => void olvidarHuellaServidor(db).then(() => setDelServidor(null))}>Quitar</button>
          </div>
          <div className="o-sep"><span>o con tu correo</span></div>
        </div>
      )}

      {fase !== "definir" ? (
        <>
          <div className="f">
            <label htmlFor="rut"><Mail size={16} aria-hidden /> Usuario</label>
            <input
              id="rut"
              inputMode="email"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              value={rut}
              placeholder={django ? "tu correo" : "tu correo o tu nombre"}
              onChange={(e) => setRut(e.target.value)}
              style={{ textAlign: "left", fontFamily: "var(--font-ui)" }}
            />
          </div>
          <div className="f">
            <label htmlFor="pin"><Lock size={16} aria-hidden /> Contraseña</label>
            <input id="pin" type="password" autoComplete="current-password" value={pin} onChange={(e) => setPin(e.target.value)} style={{ textAlign: "left", fontFamily: "var(--font-ui)" }} />
          </div>
        </>
      ) : (
        <>
          <div className="notice acc">Es tu primer ingreso: la contraseña que escribiste quedará como tuya. Repítela para confirmarla. Con ella se firman la APK y tus controles.</div>
          <div className="f">
            <label htmlFor="npin">Repite la contraseña</label>
            <input id="npin" type="password" autoComplete="new-password" value={nuevoPin} onChange={(e) => setNuevoPin(e.target.value)} style={{ textAlign: "left", fontFamily: "var(--font-ui)" }} />
          </div>
        </>
      )}

      {error && <div className="notice crit" role="alert">{error}</div>}
      <button type="submit" className="btn primary grande" disabled={cargando}>
        {fase !== "definir" ? "Ingresar →" : "Guardar contraseña e ingresar"}
      </button>
      {django && fase !== "definir" && ["Es mi primera vez", "Olvidé mi contraseña"].map((texto) => (
        <button key={texto} type="button" className="btn" disabled={cargando} onClick={() => { setError(null); setFase("primera"); }}>{texto}</button>
      ))}
      {fase !== "definir" && deEsteEquipo.length > 0 && (
        <div className="stack" aria-label="Entrar con huella">
          <div className="o-sep"><span>o</span></div>
          {deEsteEquipo.map((h) => (
            <div key={h.correo} className="row" style={{ gap: 8 }}>
              <button type="button" className="btn grande btn-huella" style={{ flex: 1 }} disabled={cargando} onClick={() => void entrarConHuella(h)}>
                <HuellaIcono /> Entrar con huella · {buscarProfesional(h.correo)?.nombre ?? h.correo}
              </button>
              <button
                type="button"
                className="btn sm"
                aria-label={`Quitar la huella de ${buscarProfesional(h.correo)?.nombre ?? h.correo}`}
                onClick={() => void olvidarHuella(db, h.correo).then(() => setHuellas((l) => l.filter((x) => x.correo !== h.correo)))}
              >
                Quitar
              </button>
            </div>
          ))}
        </div>
      )}

      <p className="acceso-pie"><ShieldCheck size={16} aria-hidden /> Acceso seguro y confidencial <span aria-hidden>|</span> Kaptus</p>
      {local && <div className="notice new small">Modo demostración (sin servidor): correo <b>{CORREO_DEMO}</b> (o cualquier nombre de la dotación) y contraseña <b className="mono">{PIN_DEMO.toLowerCase()}</b>. Los datos son inventados y quedan solo en este dispositivo.</div>}
    </form>
    <PaisajeCoquimbo />
    </div>
  );
}

/** Huella dactilar dibujada (sin emoji: el Chrome del hospital no trae los nuevos). */
function HuellaIcono() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true" style={{ verticalAlign: "-4px", marginRight: 6 }}>
      <path d="M6.5 5.5A8 8 0 0 1 20 11.5" />
      <path d="M4 9.5a8 8 0 0 0-.2 3.5" />
      <path d="M8 18.5c1-1.8 1.5-3.8 1.5-6a2.5 2.5 0 0 1 5 0c0 2.6-.4 4.8-1.3 6.8" />
      <path d="M12 12.5c0 3-.7 5.6-2 7.7" />
      <path d="M17.2 14.5c-.2 2-.7 3.8-1.4 5.3" />
      <path d="M6.3 16.5c.5-1.3.7-2.6.7-4a5 5 0 0 1 9.5-2.2" />
    </svg>
  );
}
