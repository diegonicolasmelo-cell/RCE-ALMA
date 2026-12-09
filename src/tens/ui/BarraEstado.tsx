/** Arriba de todo: turno en curso, quién está conectado (R17), sincronización y lista de camas vieja (R18). */

import { CloudOff, RefreshCw, UserRoundCog, Check, Upload } from "lucide-react";
import { turnoTens } from "../core";
import type { DatosTens } from "./formato";
import { hhmm } from "./formato";

/** Censo más viejo que esto → franja «lista de camas de las HH:MM». */
const CENSO_VIEJO_MS = 5 * 60_000;

const ERRORES: Record<string, string> = {
  RED: "Sin señal",
  OCUPADO_REINTENTAR: "Servicio ocupado",
  RESPUESTA_INVALIDA: "Sin respuesta válida",
  SOLO_LECTURA: "Servicio en solo lectura",
  LLAVE: "Enlace no válido",
  LOCAL: "Error del teléfono"
};

interface Props {
  datos: DatosTens;
  persona: string;
  ahora: Date;
  alSincronizar: () => void;
  alCambiarPersona: () => void;
  alCambiarEnlace: () => void;
}

export function BarraEstado({ datos, persona, ahora, alSincronizar, alCambiarPersona, alCambiarEnlace }: Props) {
  const turno = turnoTens(ahora, datos.config);
  const nombreTurno = turno.tipo === "DIA" ? "Turno día" : "Turno noche";
  const err = datos.error;

  let clase = "ok";
  let texto: string;
  let Icono = Check;
  if (err) {
    clase = "err";
    Icono = CloudOff;
    texto = `${ERRORES[err.codigo] ?? err.codigo}${datos.pendientes > 0 ? ` · ${datos.pendientes} por subir` : ""}`;
  } else if (datos.pendientes > 0) {
    clase = "pend";
    Icono = Upload;
    texto = `${datos.pendientes} por subir`;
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
          {err?.codigo === "LLAVE" && (
            <button type="button" className="t-btn chico peligro" onClick={alCambiarEnlace}>Otro enlace</button>
          )}
          <button type="button" className="t-btn chico" onClick={alCambiarPersona}>
            <UserRoundCog size={18} aria-hidden /> Cambiar de persona
          </button>
        </div>
      </div>
      {censoViejo && <div className="t-franja" role="status">Lista de camas de las {hhmm(datos.censoEn)}: puede no estar al día</div>}
    </header>
  );
}
