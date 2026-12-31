/** Camas ocupadas en orden, con sexo y rango de edad, última temperatura y mL del turno. */

import type { PacienteTens } from "../core";
import type { DatosTens } from "./formato";
import { demografia, hhmm, ml, nombreDe, temp, totalesMostrados, ultimaTemperatura } from "./formato";

interface Props {
  datos: DatosTens;
  ahora: Date;
  alAbrir: (pid: string) => void;
}

function FilaCama({ p, datos, ahora, alAbrir }: { p: PacienteTens } & Props) {
  const nombre = nombreDe(datos, p);
  const ultT = ultimaTemperatura(datos.registros, p.pid);
  const { t } = totalesMostrados(datos, p, ahora);
  return (
    <button type="button" className={`t-cama${p.ocupando ? "" : " egresado"}`} onClick={() => alAbrir(p.pid)}>
      <div className="t-cama-n"><small>CAMA</small>{p.cama}</div>
      <div className="t-cama-dem">
        {nombre && <div className="t-nombre">{nombre}</div>}
        {demografia(p)}
        {!p.ocupando && <div className="muted" style={{ fontSize: 13 }}>Fuera del censo · solo lectura</div>}
      </div>
      <div className="t-cama-datos">
        <div className="t-dato">
          <b>{ultT?.tempC != null ? temp(ultT.tempC) : "—"}</b>
          <span>{ultT ? `°C ${hhmm(ultT.horaControl)}` : "°C"}</span>
        </div>
        <div className="t-dato">
          <b>{ml(t.turno.ml)}</b>
          <span>mL turno</span>
        </div>
      </div>
    </button>
  );
}

export function Camas(props: Props) {
  const { datos } = props;
  const ocupadas = datos.pacientes.filter((p) => p.ocupando).sort((a, b) => a.cama - b.cama);
  const fuera = datos.pacientes.filter((p) => !p.ocupando).sort((a, b) => a.cama - b.cama);

  return (
    <main className="t-cuerpo">
      {datos.pacientes.length === 0 && (
        <div className="t-aviso info">
          {datos.ultima ? "No hay camas ocupadas en la lista." : "Cargando la lista de camas… hace falta señal la primera vez."}
        </div>
      )}
      {ocupadas.length > 0 && (
        <section className="t-camas" aria-label="Camas ocupadas">
          {ocupadas.map((p) => <FilaCama key={p.pid} p={p} {...props} />)}
        </section>
      )}
      {fuera.length > 0 && (
        <section className="t-camas" aria-label="Egresados recientes">
          <h2 className="t-titulo-sec" style={{ marginTop: 8 }}>Egresados recientes (solo lectura)</h2>
          {fuera.map((p) => <FilaCama key={p.pid} p={p} {...props} />)}
        </section>
      )}
    </main>
  );
}
