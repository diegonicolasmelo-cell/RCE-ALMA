/** Arriba de todo: turno en curso, quién está conectado (R17), sincronización y lista de camas vieja (R18). */

import { CloudOff, RefreshCw, UserRoundCog, Check, Upload } from "lucide-react";
import { turnoTens } from "../core";
import type { DatosTens } from "./formato";
import { hhmm } from "./formato";

/** Censo más viejo que esto → franja «lista de camas de las HH:MM». */
export const CENSO_VIEJO_MS = 5 * 60_000;

export const ERRORES: Record<string, string> = {
  RED: "Sin señal",
  OCUPADO_REINTENTAR: "Servicio ocupado",
  RESPUESTA_INVALIDA: "Sin respuesta válida",
  SOLO_LECTURA: "Servicio en solo lectura",
  LLAVE: "Enlace no válido",
  SESION: "Vuelve a entrar",
  NO_ES_TENS: "Tu cuenta no es de TENS",
  ACCION: "Servicio no disponible",
  LOCAL: "Error del teléfono"
};

interface Props {
  datos: DatosTens;
  persona: string;
  ahora: Date;
  alSincronizar: () => void;
  alSalir: () => void;
  textoSalir: string;
  alCambiarEnlace?: () => void;
}

export function BarraEstado({ datos, persona, ahora, alSincronizar, alSalir, textoSalir, alCambiarEnlace }: Props) {
  const turno = turnoTens(ahora, datos.config);
  const nombreTurno = turno.tipo === "DIA" ? "Turno día" : "Turno noche";
  const err = datos.error;
  const mios = datos.pendientes - datos.deOtros + datos.pertenenciasMias;
  const ajenos = datos.deOtros + datos.pertenenciasDeOtros;

  let clase = "ok";
  let texto: string;
  let Icono = Check;
  if (err) {
    clase = "err";
    Icono = CloudOff;
    texto = `${ERRORES[err.codigo] ?? err.codigo}${mios > 0 ? ` · ${mios} por subir` : ""}`;
  } else if (mios > 0) {
    clase = "pend";
    Icono = Upload;
    texto = `${mios} por subir`;
  } else {
    texto = datos.ultima ? `Al día ${hhmm(datos.ultima)}` : "Sin sincronizar";
    if (!datos.ultima) Icono = RefreshCw;
  }

  const censoT = datos.censoEn ? Date.parse(datos.censoEn) : NaN;
  const censoViejo = Number.isFinite(censoT) && ahora.getTime() - censoT > CENSO_VIEJO_MS;

  return (
    <header className="t-barra">
      <div className="t-barra-fila">
        <div className="t-turno">
          {nombreTurno} <span className="mono ink2" style={{ fontSize: 15, fontWeight: 600 }}>{hhmm(turno.inicio)}–{hhmm(turno.fin)}</span>
        </div>
        <button type="button" className={`t-sync ${clase}`} onClick={alSincronizar} aria-label={`Sincronización: ${texto}. Tocar para sincronizar ahora`}>
          <Icono size={18} aria-hidden /> {texto}
        </button>
      </div>
      <div className="t-barra-fila">
        <div className="t-persona">{persona}</div>
        <div style={{ display: "flex", gap: 8, flex: "none" }}>
          {err?.codigo === "LLAVE" && alCambiarEnlace && (
            <button type="button" className="t-btn chico peligro" onClick={alCambiarEnlace}>Otro enlace</button>
          )}
          <button type="button" className="t-btn chico" onClick={alSalir}>
            <UserRoundCog size={18} aria-hidden /> {textoSalir}
          </button>
        </div>
      </div>
      {censoViejo && <div className="t-franja" role="status">Lista de camas de las {hhmm(datos.censoEn)}: puede no estar al día</div>}
      {ajenos > 0 && (
        <div className="t-franja" role="status">
          {ajenos === 1 ? "Hay 1 anotación de otra persona sin subir: sube" : `Hay ${ajenos} anotaciones de otras personas sin subir: suben`} cuando esa persona entre en este teléfono
        </div>
      )}
    </header>
  );
}
