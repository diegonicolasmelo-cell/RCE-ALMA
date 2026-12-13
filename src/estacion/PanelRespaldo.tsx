import { useState } from "react";
import { abrirRespaldoCifrado, armarRespaldoCifrado, nombreRespaldo } from "@core/index";
import type { DocumentoRespaldo } from "@core/index";
import { useApp } from "../app/store";
import { Aviso } from "../celular/componentes";
import type { EstadoHojas } from "./apkDocumento";
import { useClaveUnidad } from "./claveUnidad";
import { esHojaSinRun } from "./hojasApk";
import type { HojasRespaldadas, ResultadoVaciado } from "./hojasApk";

function descargar(nombre: string, contenido: string): void {
  const url = URL.createObjectURL(new Blob([contenido], { type: "application/octet-stream" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = nombre;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

function verHoja(d: DocumentoRespaldo): void {
  const url = URL.createObjectURL(new Blob([d.html], { type: "text/html" }));
  const w = window.open(url, "_blank");
  if (w) w.addEventListener("load", () => w.print());
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Respaldo mensual cifrado de la carpeta local, y apertura de un respaldo en cualquier PC con la clave. */
export function PanelRespaldo({ hojas }: { readonly hojas: EstadoHojas }) {
  const avisar = useApp((s) => s.avisar);
  const clave = useClaveUnidad();
  /** Lo que lleva el último respaldo generado aquí. */
  const [incluidos, setIncluidos] = useState<HojasRespaldadas["resumen"] | null>(null);
  const [vaciado, setVaciado] = useState<ResultadoVaciado | null>(null);
  const [confirmando, setConfirmando] = useState(false);
  const [abiertos, setAbiertos] = useState<readonly DocumentoRespaldo[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!clave) {
    return (
      <div className="card stack">
        <h2>Respaldo mensual cifrado</h2>
        <p className="small muted">Instala la contraseña de la unidad en este equipo para generar o abrir respaldos.</p>
      </div>
    );
  }

  const generar = async (): Promise<void> => {
    setError(null);
    setVaciado(null);
    const r = await hojas.respaldar().catch(() => null);
    if (!r) return setError("Elige la carpeta de las hojas y confirma el permiso (sección de arriba).");
    if (r.hojas.length === 0) return setError("La carpeta no tiene hojas APK.");
    descargar(nombreRespaldo(new Date()), await armarRespaldoCifrado(clave, r.hojas, new Date()));
    setIncluidos(r.resumen);
    avisar(`Respaldo con ${r.hojas.length} hoja(s) descargado. Envíalo y confirma abajo para vaciar la carpeta.`);
  };

  const vaciar = async (): Promise<void> => {
    if (!incluidos) return;
    const r = await hojas.vaciar(incluidos).catch(() => null);
    setConfirmando(false);
    if (!r) return setError("No se pudo leer la carpeta: no se borró nada más. Revisa la carpeta y el permiso, y vuelve a intentarlo.");
    setVaciado(r);
    // Con archivos en uso se puede repetir con el mismo respaldo.
    if (r.enUso.length === 0) setIncluidos(null);
  };

  const sinRun = [...(incluidos?.keys() ?? [])].filter(esHojaSinRun).length;
  const lista = (n: readonly string[]): string => n.map((x) => `«${x}»`).join(", ");

  const abrir = async (archivo: File | undefined): Promise<void> => {
    setError(null);
    setAbiertos(null);
    if (!archivo) return;
    try {
      setAbiertos(await abrirRespaldoCifrado(clave, await archivo.text()));
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo abrir el respaldo.");
    }
  };

  return (
    <div className="card stack">
      <h2>Respaldo mensual cifrado</h2>
      <p className="small ink2">Junta las hojas APK de la carpeta en un solo archivo cifrado con la contraseña de la unidad. Ese archivo se puede enviar por correo o guardar en un disco: sin la contraseña no se lee.</p>
      <div className="row">
        <button type="button" className="btn primary" onClick={() => void generar()}>Generar el respaldo de la carpeta</button>
      </div>
      {incluidos && (
        <div className="stack" style={{ gap: 6 }}>
          <Aviso tipo="warn" pequeno>Descargaste un respaldo con {incluidos.size} hoja(s). Cuando confirmes que llegó a su destino, puedes vaciar la carpeta.</Aviso>
          {sinRun > 0 && <Aviso tipo="warn" pequeno>{sinRun === 1 ? "1 de ellas dice" : `${sinRun} de ellas dicen`} «FALTA RUN»: no son definitivas. Complétalas y genera otro respaldo.</Aviso>}
          {confirmando ? (
            <div className="row">
              <b className="small">¿Ya llegó el respaldo y quieres borrar esas hojas de la carpeta?</b>
              <button type="button" className="btn sm danger" onClick={() => void vaciar()}>Sí, vaciar</button>
              <button type="button" className="btn sm" onClick={() => setConfirmando(false)}>No</button>
            </div>
          ) : (
            <div className="row"><button type="button" className="btn sm" onClick={() => setConfirmando(true)}>Vaciar la carpeta de esas hojas</button></div>
          )}
        </div>
      )}

      {vaciado && (
        <div className="stack" role="status" aria-label="Resultado de vaciar la carpeta" style={{ gap: 6 }}>
          <Aviso tipo="good" pequeno>Se borraron {vaciado.borradas} hoja(s) que ya van en el respaldo.{vaciado.sinRun > 0 ? ` Las ${vaciado.sinRun} «FALTA RUN» siguen en la carpeta: están pendientes.` : ""}</Aviso>
          {vaciado.cambiaron.length > 0 && <Aviso tipo="warn" pequeno>Cambiaron después del respaldo y se conservan: {lista(vaciado.cambiaron)}. Genera otro respaldo para incluirlas.</Aviso>}
          {vaciado.enUso.length > 0 && <Aviso tipo="crit" pequeno>No se dejaron borrar: {lista(vaciado.enUso)}. Ciérralas si están abiertas y vuelve a vaciar.</Aviso>}
          {vaciado.ajenas.length > 0 && <Aviso tipo="warn" pequeno>No las anotó este PC y no se tocaron: {lista(vaciado.ajenas)}.</Aviso>}
        </div>
      )}

      <h3>Abrir un respaldo</h3>
      <div className="f">
        <label htmlFor="in-respaldo">Archivo de respaldo (.upcres)</label>
        <input id="in-respaldo" type="file" accept=".upcres" onChange={(e) => void abrir(e.target.files?.[0])} style={{ textAlign: "left" }} />
      </div>
      {error && <Aviso tipo="crit" pequeno>{error}</Aviso>}
      {abiertos && (
        <ul className="small" style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 4 }}>
          {abiertos.map((d) => (
            <li key={d.nombre}>{d.nombre.replace(/\.html$/i, "")} <button type="button" className="btn sm" onClick={() => verHoja(d)}>Ver / imprimir</button></li>
          ))}
        </ul>
      )}
    </div>
  );
}
