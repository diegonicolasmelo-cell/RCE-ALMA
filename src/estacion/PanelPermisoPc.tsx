import { useCallback, useEffect, useState } from "react";
import { useServicios } from "../app/contexto";
import { useConsulta } from "../app/hooks";
import { useApp } from "../app/store";
import { Aviso, Pildora } from "../celular/componentes";
import type { PcDeRespaldo } from "../datos/api";
import { useConexionServidor } from "../datos/conexionServidor";
import { borrarMeta, guardarMeta, leerMeta } from "../datos/db";
import { CLAVE_PERMISO_PC, CLAVE_PERMISO_PC_CAIDO, leerPermisoPc } from "../datos/permisoPc";
import type { PermisoPc } from "../datos/permisoPc";

function texto(error: string): string {
  switch (error) {
    case "NO_AUTORIZADO": return "Solo Coordinación o un administrador puede hacer esto.";
    case "PIN_INCORRECTO": return "La contraseña no es correcta.";
    case "USUARIO_BLOQUEADO": return "La cuenta quedó bloqueada unos minutos por contraseñas erradas.";
    case "FALTA_NOMBRE": return "Escribe un nombre para reconocer este PC.";
    case "RESPALDO_TOPE": return "Ya hay tres PC con permiso. Quita uno que no se use.";
    case "RESPALDO_NO_EXISTE": return "Ese PC ya no tenía permiso.";
    case "SIN_CONEXION": return "No hay conexión con el servidor.";
    default: return "No se pudo. Vuelve a intentarlo en un momento.";
  }
}
const fecha = (iso: string): string => (Number.isNaN(Date.parse(iso)) ? "—" : new Date(iso).toLocaleString("es-CL", { dateStyle: "short", timeStyle: "short" }));

/**
 * El permiso propio del PC de las hojas APK: lo da Coordinación en ese PC y lo quita desde cualquiera. Si el servidor lo tiene
 * apagado, no aparece.
 */
export function PanelPermisoPc() {
  const { api, db } = useServicios();
  const avisar = useApp((s) => s.avisar);
  const mio = useConsulta<PermisoPc | null>(() => leerPermisoPc(db, api.destino()), [db, api], null);
  const caido = useConsulta(() => leerMeta<boolean>(db, CLAVE_PERMISO_PC_CAIDO), [db], undefined);
  /** undefined: aún no responde. null: esta persona no puede darlo. */
  const [equipos, setEquipos] = useState<readonly PcDeRespaldo[] | null | undefined>(undefined);
  const [apagado, setApagado] = useState(true);
  const [nombre, setNombre] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [quitando, setQuitando] = useState<number | null>(null);

  const correo = useConexionServidor((c) => c.correoSesion);
  const cargar = useCallback(async (): Promise<void> => {
    if (correo === null) return;
    const r = await api.respaldoListar().catch(() => null);
    setApagado(!r || (!r.ok && r.error === "ACCION_DESCONOCIDA"));
    if (r?.ok) setEquipos(r.equipos);
    else if (r?.error === "NO_AUTORIZADO") setEquipos(null);
  }, [api, correo]);
  useEffect(() => { void cargar(); }, [cargar]);

  if (apagado && !mio && !caido) return null;

  const dar = async (): Promise<void> => {
    setError(null);
    setOcupado(true);
    const url = api.destino();
    const r = await api.respaldoAutorizar(pin, nombre.trim()).catch(() => ({ ok: false as const, error: "SIN_CONEXION" }));
    setPin("");
    if (r.ok && url) {
      await guardarMeta(db, CLAVE_PERMISO_PC, { url, permiso: r.permiso, id: r.id, nombre: r.nombre } satisfies PermisoPc);
      await borrarMeta(db, CLAVE_PERMISO_PC_CAIDO);
      avisar("Listo: este PC guardará las hojas APK aunque nadie haya entrado.");
      await cargar();
    } else setError(texto(r.ok ? "" : r.error));
    setOcupado(false);
  };
  const quitar = async (id: number): Promise<void> => {
    setError(null);
    setQuitando(null);
    const r = await api.respaldoQuitar(id).catch(() => ({ ok: false as const, error: "SIN_CONEXION" }));
    if (!r.ok) return setError(texto(r.error));
    setEquipos(r.equipos);
    if (id === mio?.id) await borrarMeta(db, CLAVE_PERMISO_PC);
  };

  return (
    <div className="card stack" id="permiso-pc">
      <h2>Permiso del PC de respaldo</h2>
      <p className="small ink2">Con este permiso el PC guarda las hojas APK de día y de noche sin que nadie entre, también la de quien se va de alta. No abre esta pantalla ni permite anotar nada, y cada RUN que usa queda registrado.</p>
      <div className="row"><Pildora tipo={mio ? "good" : ""}>{mio ? `Este PC tiene permiso: «${mio.nombre}»` : "Este PC no tiene permiso"}</Pildora></div>
      {caido && !mio && <Aviso tipo="warn" pequeno>El permiso de este PC ya no vale: lo quitaron o pasó un mes sin usarse. Mientras no se dé otro, las hojas se guardan solo cuando alguien entra.</Aviso>}
      {equipos === null && !mio && <p className="small muted">Lo da Coordinación o un administrador, entrando en este PC.</p>}
      {equipos && !mio && (
        <form className="stack" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); void dar(); }}>
          <div className="f"><label htmlFor="in-pc-nombre">Nombre de este PC</label><input id="in-pc-nombre" maxLength={40} value={nombre} onChange={(e) => setNombre(e.target.value)} style={{ textAlign: "left" }} /></div>
          <div className="f"><label htmlFor="in-pc-clave">Tu contraseña</label><input id="in-pc-clave" type="password" autoComplete="current-password" value={pin} onChange={(e) => setPin(e.target.value)} style={{ textAlign: "left" }} /></div>
          <div className="row"><button type="submit" className="btn primary" disabled={ocupado || !nombre.trim() || !pin}>Dar permiso a este PC</button></div>
        </form>
      )}
      {error && <Aviso tipo="crit" pequeno>{error}</Aviso>}
      {equipos && equipos.length > 0 && (
        <ul className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6 }}>
          {equipos.map((e) => (
            <li key={e.id}>
              <b>{e.nombre}</b> · lo dio {e.dadoPor} el {fecha(e.creado)} · último uso {fecha(e.ultimoUso)}{" "}
              {quitando === e.id
                ? <><button type="button" className="btn sm danger" onClick={() => void quitar(e.id)}>Sí, quitar el permiso</button> <button type="button" className="btn sm" onClick={() => setQuitando(null)}>No</button></>
                : <button type="button" className="btn sm" aria-label={`Quitar el permiso de ${e.nombre}`} onClick={() => setQuitando(e.id)}>Quitar</button>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
