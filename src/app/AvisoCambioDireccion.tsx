import { useEffect, useState } from "react";
import { DIRECCION_NUEVA, contarPorSubir, contarTens, enDireccionAntigua, pasoDelCambio } from "../datos/cambioDireccion";
import type { PorSubir } from "../datos/cambioDireccion";
import { useServicios } from "./contexto";
import { useConsulta, useOnline } from "./hooks";
import { useApp } from "./store";

const n = (x: number, uno: string, varios: string): string => (x === 1 ? `1 ${uno}` : `${x} ${varios}`);
/** Tras «Ahora no» vuelve a salir al abrir la app o al retomarla después de este rato. */
const ESPERA_MS = 30 * 60_000;

/**
 * «Kaptus cambió de dirección»: solo en la página de GitHub y nunca encima de un control, un evento o un código PCR (sale
 * en el ingreso y en la lista de camas). Siempre se puede seguir registrando aquí.
 */
export function AvisoCambioDireccion() {
  return enDireccionAntigua(window.location.hostname) ? <Aviso /> : null;
}

function Aviso() {
  const { db, sync, api } = useServicios();
  const sesion = useApp((s) => s.sesion);
  const vista = useApp((s) => s.vista);
  const hayBorrador = useApp((s) => Object.values(s.borradores).some((b) => b.rutAutor === s.sesion?.rut));
  const avisar = useApp((s) => s.avisar);
  const online = useOnline();
  const [oculto, setOculto] = useState<number | null>(null);
  const correo = sesion ? (api.correoSesion() ?? sesion.rut) : null;
  const propio = useConsulta<PorSubir | null>(() => contarPorSubir(db, correo), [db, correo], null);
  const [tens, setTens] = useState(0);
  const aLaVista = oculto === null && (sesion === null || vista === "camas" || vista === "elegir");

  useEffect(() => {
    const alVolver = (): void => { if (document.visibilityState === "visible") setOculto((t) => (t !== null && Date.now() - t > ESPERA_MS ? null : t)); };
    document.addEventListener("visibilitychange", alVolver);
    return () => document.removeEventListener("visibilitychange", alVolver);
  }, []);
  // Lo de TENS está en otra base: se cuenta mientras el aviso está a la vista.
  useEffect(() => {
    if (!aLaVista) return;
    const contar = (): void => { void contarTens().then(setTens).catch(() => {}); };
    contar();
    const id = setInterval(contar, 5000);
    return () => clearInterval(id);
  }, [aLaVista]);
  const mios = propio?.mios ?? 0;
  const subir = aLaVista && mios > 0 && online && sesion?.rol !== "TENS";
  useEffect(() => { if (subir) void sync.ciclo({ forzar: true }).catch(() => {}); }, [subir, sync]);

  if (!aLaVista || propio === null) return null;
  const esTens = sesion?.rol === "TENS";
  const p: PorSubir = { ...propio, mios: mios + (esTens ? tens : 0), deOtros: propio.deOtros + (esTens ? 0 : tens) };
  const paso = pasoDelCambio(p, hayBorrador, online);
  const cambiarse = paso === "listo" || paso === "otros";
  const copiar = (): void => {
    void navigator.clipboard.writeText(DIRECCION_NUEVA).then(() => avisar("Dirección copiada."), () => avisar(`Escríbela en el navegador: ${DIRECCION_NUEVA}`));
  };
  return (
    <div className="aviso-mudanza" role="alertdialog" aria-modal="true" aria-labelledby="aviso-direccion-titulo">
      <div className="card stack aviso-direccion">
        <b id="aviso-direccion-titulo" className="titulo">Kaptus cambió de dirección</b>
        <p>Esta página ya no se usará. El Kaptus nuevo es la misma app, con los mismos pacientes y siempre al día.</p>
        <div className={`notice ${paso === "listo" ? "good" : "warn"} small`} role="status">
          {paso === "guardar" && <><b>Tienes un control sin guardar.</b> Termínalo aquí antes de cambiarte.</>}
          {paso === "subiendo" && <><b>Subiendo {n(p.mios, "registro tuyo", "registros tuyos")}…</b> Espera a que termine para cambiarte.</>}
          {paso === "sin-senal" && <><b>Sin señal: {n(p.mios, "registro tuyo", "registros tuyos")} por subir.</b> Sigue aquí. Cuando vuelva la señal se suben y podrás cambiarte.</>}
          {paso === "listo" && <b>✓ Todo está subido: puedes cambiarte.</b>}
          {paso === "otros" && <>
            {sesion && <b>Lo tuyo ya está subido. </b>}
            {p.deOtros > 0 && <>{n(p.deOtros, "registro de otra persona sigue", "registros de otras personas siguen")} en este celular hasta que {p.deOtros === 1 ? "entre aquí quien lo hizo" : "entren aquí quienes los hicieron"}. </>}
            {p.rechazados > 0 && <>{n(p.rechazados, "registro no fue aceptado", "registros no fueron aceptados")} por el servidor: avisa a Coordinación. </>}
            <b>No borres este Kaptus todavía.</b>
          </>}
        </div>
        {cambiarse && (
          <ol className="pasos">
            <li>Abre el Kaptus nuevo y entra con tu <b>mismo usuario y contraseña</b>.</li>
            <li>Elige tus camas y agrégalo a la pantalla de inicio.</li>
            <li>{paso === "listo" ? "Borra el ícono antiguo." : "Deja el ícono antiguo hasta que se suba lo que falta."}</li>
          </ol>
        )}
        {cambiarse && <a className="btn primary" id="btn-kaptus-nuevo" href={DIRECCION_NUEVA} target="_blank" rel="noopener">Abrir el Kaptus nuevo</a>}
        {cambiarse && <button type="button" className="linkbtn" onClick={copiar}>Copiar la dirección: kaptus.kaironda.com/app</button>}
        <button type="button" className={cambiarse ? "linkbtn" : "btn primary"} onClick={() => setOculto(Date.now())}>{cambiarse ? "Ahora no" : "Seguir registrando aquí"}</button>
      </div>
    </div>
  );
}
