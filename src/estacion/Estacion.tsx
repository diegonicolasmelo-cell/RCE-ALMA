import { useEffect, useState } from "react";
import { Logo } from "../app/Logo";
import { useLlaveEstacion, useServicios } from "../app/contexto";
import { descifrarIdentidad, huellaPersona, soloEpisodios } from "@core/index";
import { AvisoHojas } from "./AvisoHojas";
import { problemaDeHojas } from "./avisoPuerta";
import { useArchivoApkLocal } from "./apkDocumento";
import { useClaveUnidad } from "./claveUnidad";
import { useIdentidadesEnMemoria } from "./identidades";
import { usePurgasPendientes } from "./purga";
import { useDatosUnidad } from "./datos";
import { reguardarEgresados } from "./reguardar";
import { Estado } from "./Estado";

/**
 * Trae las referencias cifradas, las descifra con la clave de este PC y las refresca
 * cada minuto, solo en memoria. Sin la clave, no se ve ningun nombre. Devuelve si la primera lectura ya termino (bien o mal).
 */
function useIdentidades(): boolean {
  const { api, db, local, repo } = useServicios();
  const tokenEstacion = useLlaveEstacion();
  const clave = useClaveUnidad();
  const [leidas, setLeidas] = useState(false);
  useEffect(() => {
    // En modo local la tabla ya esta sembrada y la API local no guarda nada: no se pisa.
    if (local || !tokenEstacion || !clave) return;
    const traer = async (): Promise<void> => {
      const r = await api.leerReferencias();
      if (!r.ok) return;
      const leidas = await Promise.all(soloEpisodios(r.referencias).map((ref) => descifrarIdentidad(clave, ref)));
      // Solo en memoria: nada legible queda en el disco de este PC.
      const validas = leidas.filter((x): x is NonNullable<typeof x> => x !== null);
      useIdentidadesEnMemoria.getState().reemplazar(validas);
      // Reingresos: los egresados con RUT que aun no tienen su huella la reciben aqui (nunca uno en cama: ver reguardar.ts).
      const huellas = new Map<string, string>();
      for (const i of validas) {
        const ep = i.rut ? await db.episodios.get(i.episodioId) : undefined;
        if (ep && !ep.activo && !ep.huellaPersona) huellas.set(ep.id, await huellaPersona(clave, i.rut!));
      }
      await reguardarEgresados(db, repo, [...huellas.keys()], (ep) => (ep.huellaPersona ? null : { ...ep, huellaPersona: huellas.get(ep.id)! }));
    };
    void traer().catch(() => undefined).finally(() => setLeidas(true));
    const t = setInterval(() => void traer(), 60_000);
    return () => clearInterval(t);
  }, [api, db, repo, local, tokenEstacion, clave]);
  return leidas;
}

/**
 * Kaptus estación (28-nov-2026, Diego: «Kaptus de estación hay que obviarlo y centrarlo en RCE y Kaptus
 * móvil»): queda SOLO la administración de la unidad: las llaves y el enlace para conectar los celulares,
 * la clave de la unidad y el respaldo de las hojas APK en este PC. El tablero, la entrega, la evolución
 * para ALMA, las cifras, el REM y los archivados viven en el RCE; el médico tiene su propia vista.
 */
export function Estacion({ quien, onSalir, alCambiarHojas }: { /** Contra Django: quién tiene la sesión, y cómo salir. */ readonly quien?: string; readonly onSalir?: () => void; /** Lo que impide guardar las hojas en este PC, o null (undefined: aún no se revisa): para avisarlo con la pantalla cerrada. */ readonly alCambiarHojas?: (problema: string | null | undefined) => void } = {}) {
  const { local } = useServicios();
  const datos = useDatosUnidad();
  const identidadesLeidas = useIdentidades();
  const hojas = useArchivoApkLocal(datos, identidadesLeidas);
  usePurgasPendientes(datos.pendientesPurga, datos.apks);
  const problema = problemaDeHojas(hojas);
  useEffect(() => alCambiarHojas?.(problema), [alCambiarHojas, problema]);

  return (
    <div className="estacion">
      <div className="top">
        <div className="brand">
          <h1 style={{ display: "flex", alignItems: "center", gap: 8 }}><Logo tam={28} variante="estacion" />Kaptus · Administración</h1>
          <small>Llaves de la unidad, enlace para los celulares, clave y respaldo de las hojas APK. El trabajo clínico vive en el RCE y en el celular.</small>
        </div>
        {onSalir && (
          <span className="row" role="group" aria-label="Sesión">
            <span className="small">Sesión de <b>{quien}</b></span>
            <button type="button" className="btn sm" onClick={onSalir}>Cerrar sesión o cambiar de persona</button>
          </span>
        )}
        {local && (
          <span className="row">
            <span className="demo-tag">Demostración · datos inventados</span>
            <a className="linkbtn" href="#celular">Ver el celular</a>
          </span>
        )}
      </div>
      <main>
        <AvisoHojas hojas={hojas} />
        <Estado datos={datos} hojas={hojas} />
      </main>
    </div>
  );
}
