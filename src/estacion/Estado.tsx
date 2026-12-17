import { useLlaveEstacion, useServicios } from "../app/contexto";
import { useConsulta, useOnline } from "../app/hooks";
import { useApp } from "../app/store";
import { leerMeta } from "../datos/db";
import { useConexionServidor } from "../datos/conexionServidor";
import { CLAVE_CONEXION, CLAVE_SESION_SERVIDOR, CLAVE_TOKEN_ESTACION, CLAVE_TOKEN_ESTACION_DJANGO } from "../datos/servicios";
import { CLAVE_PERMISO_PC, CLAVE_PERMISO_PC_CAIDO } from "../datos/permisoPc";
import { CLAVE_ERROR_SYNC, textoErrorSync } from "../datos/sync";
import type { ErrorSync } from "../datos/sync";
import { Aviso, Pildora } from "../celular/componentes";
import type { DatosUnidad } from "./datos";
import { useIdentidadesEnMemoria } from "./identidades";
import { PanelClave } from "./PanelClave";
import { PanelLlave } from "./PanelLlave";
import { PanelPermisoPc } from "./PanelPermisoPc";
import { PanelRespaldo } from "./PanelRespaldo";
import { archivoLocalSoportado } from "./archivoLocal";
import type { EstadoHojas } from "./apkDocumento";
import { HojasSinRun } from "./HojasSinRun";

/** Estado de la sincronizacion y de la identidad en este equipo. */
export function Estado({ datos, hojas }: { datos: DatosUnidad; hojas: EstadoHojas }) {
  const { sync, db, config, local } = useServicios();
  const tokenEstacion = useLlaveEstacion();
  const django = useConexionServidor((c) => c.django);
  const quien = useApp((s) => s.sesion?.rut);
  const avisar = useApp((s) => s.avisar);
  const online = useOnline();
  const pendientes = useConsulta(() => sync.pendientes(), [sync], 0);
  const errorSync = useConsulta(() => leerMeta<ErrorSync>(db, CLAVE_ERROR_SYNC), [db], undefined);
  const bloqueadas = useConsulta(() => sync.bloqueadas(), [sync], []);
  // Contra Django cada registro sube con la sesión de quien lo firma (0 sin sesión: con el Apps Script, siempre).
  const deOtra = useConsulta(() => sync.deOtraPersona(), [sync, quien], 0);
  const ultima = useConsulta(() => leerMeta<number>(db, "ultimaSubida"), [db], undefined);

  const { carpeta, permiso } = hojas;
  const elegir = async (): Promise<void> => {
    const nombre = await hojas.elegir();
    if (nombre !== null) avisar(`Las hojas APK se copiarán en la carpeta «${nombre}» de este equipo.`);
  };
  const rehacer = async (): Promise<void> => {
    const sin = await hojas.rehacer();
    avisar(sin === null ? "No se pudo leer la carpeta. Revisa que siga en su lugar y el permiso."
      : sin.length > 0 ? `Hojas APK revisadas. No están en la carpeta y el RCE no entregó su RUN para rehacerlas: ${sin.join(", ")}.` : "Hojas APK revisadas.");
  };

  const sincronizar = async (): Promise<void> => {
    // No espera el reintento programado: sube ya lo pendiente.
    const r = await sync.ciclo({ forzar: true });
    const error = r.empuje.error ?? r.lectura.error;
    avisar(error ? `No se pudo sincronizar. ${textoErrorSync(error)}` : r.empuje.pendientes > (await sync.deOtraPersona()) ? `Quedan ${r.empuje.pendientes} por subir: se siguen enviando.` : "Sincronizado.");
  };

  const olvidar = async (): Promise<void> => {
    await db.meta.bulkDelete([CLAVE_CONEXION, CLAVE_TOKEN_ESTACION, CLAVE_TOKEN_ESTACION_DJANGO, CLAVE_SESION_SERVIDOR, CLAVE_PERMISO_PC, CLAVE_PERMISO_PC_CAIDO, "sesion", "claveUnidad"]);
    await db.identidades.clear();
    useIdentidadesEnMemoria.getState().vaciar();
    window.location.reload();
  };

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="card stack">
        <h2>Sincronización</h2>
        <div className="row">
          <Pildora tipo={online ? "good" : "crit"}>{online ? "En línea" : "Sin conexión"}</Pildora>
          <Pildora tipo={pendientes > 0 ? "warn" : "good"}>{pendientes} por subir</Pildora>
          {bloqueadas.length > 0 && <Pildora tipo="crit">{bloqueadas.length} bloqueadas</Pildora>}
          <span className="small muted">Última subida: {ultima ? new Date(ultima).toLocaleTimeString("es-CL") : "—"}</span>
        </div>
        <div className="row"><button type="button" className="btn" onClick={() => void sincronizar()}>Sincronizar ahora</button></div>
        {errorSync && (
          <Aviso tipo="crit" pequeno>
            No sube desde las {new Date(errorSync.en).toLocaleTimeString("es-CL", { hour: "2-digit", minute: "2-digit" })}. {textoErrorSync(errorSync.error)}
            {errorSync.error === "TOKEN_INVALIDO" ? " En este PC: abre el enlace para otro PC que se copia desde el PC que creó las llaves." : ""}
          </Aviso>
        )}
        {deOtra > 0 && (
          <Aviso tipo="warn" pequeno>
            Hay {deOtra} por subir que esta sesión no puede enviar. {deOtra === 1 ? "Sigue guardado" : "Siguen guardados"} en este PC: lo que firmó otra persona sube cuando ella entre aquí, y los cambios del propio PC, cuando entre cualquier kinesiólogo.
          </Aviso>
        )}
        {bloqueadas.length > 0 && (
          <Aviso tipo="crit" pequeno>
            El servidor rechazó {bloqueadas.length} registro(s) por contener datos identificables. Es un defecto, no la red: no se reintentan. {bloqueadas[0]?.ultimoError}
          </Aviso>
        )}
        <p className="small muted">Cada cambio se guarda primero en este equipo y se sube en segundo plano. Si se corta a medias, reintentar no duplica nada.</p>
      </div>

      <PanelClave datos={datos} />

      <div className="card stack" id="hojas-apk">
        <h2>Copia local de las hojas APK</h2>
        {!archivoLocalSoportado() ? (
          <Aviso tipo="warn" pequeno>Este navegador no permite guardar en una carpeta. Usa Chrome o Edge en el PC que hará de respaldo.</Aviso>
        ) : (
          <>
            <div className="row">
              <Pildora tipo={carpeta !== null ? "good" : ""}>{carpeta !== null ? `Carpeta: ${carpeta}` : "Sin carpeta elegida"}</Pildora>
              {carpeta !== null && permiso === false && <Pildora tipo="warn">Falta confirmar el permiso</Pildora>}
              {hojas.sinRun.length > 0 && <Pildora tipo="warn">{hojas.sinRun.length} sin RUN</Pildora>}
              {hojas.errores.length > 0 && <Pildora tipo="crit">{hojas.errores.length} con error al guardar</Pildora>}
            </div>
            <div className="row">
              <button type="button" className="btn" onClick={() => void elegir()}>{carpeta !== null ? "Cambiar carpeta" : "Elegir carpeta"}</button>
              {carpeta !== null && <button type="button" className="btn" onClick={() => void hojas.confirmarPermiso()}>Confirmar permiso</button>}
              {carpeta !== null && <button type="button" className="btn sm" onClick={() => void hojas.revisar()}>Comprobar</button>}
              {carpeta !== null && permiso && !local && <button type="button" className="btn" disabled={hojas.ocupado} onClick={() => void rehacer()}>Rehacer hojas faltantes</button>}
            </div>
            {!local && carpeta === null && !hojas.deRespaldo && (
              <p className="small ink2">Este PC no guarda hojas. Lo hace un solo PC de la unidad: si es este, elige la carpeta.</p>
            )}
            <HojasSinRun hojas={hojas} />
          </>
        )}
        <p className="small muted">
          Se elige en el PC que queda siempre encendido. Mientras la estación esté abierta ahí, cada firma de APK actualiza el archivo del paciente en esa carpeta. El RUN lo toma del RCE mientras el paciente está en cama; si no lo tiene, la hoja queda rotulada «FALTA RUN» y no cuenta como guardada hasta completarse. Es la ÚNICA copia: ya no hay copia en la nube. Si el PC estuvo cerrado, se pone al día al abrir. Si el navegador se reinicia, puede pedir confirmar el permiso con un clic. La carpeta contiene RUN: debe estar en un disco protegido; para sacar las hojas del PC usa el respaldo cifrado de abajo.
        </p>
      </div>

      {django && <PanelPermisoPc />}

      <PanelLlave />

      <PanelRespaldo hojas={hojas} />

      <div className="card stack">
        <h2>Este equipo</h2>
        <div className="row">
          <Pildora tipo={local ? "new" : "acc"}>{local ? "Modo demostración (sin servidor)" : django ? "Conectado al servidor de Kaptus" : "Conectado a Apps Script"}</Pildora>
          <Pildora tipo={tokenEstacion || local ? "good" : "warn"}>{tokenEstacion || local ? "Con llave de estación" : "Sin llave de estación"}</Pildora>
          <Pildora>{datos.identidades.size} identidades locales</Pildora>
        </div>
        {!local && !tokenEstacion && (
          <Aviso tipo="warn" pequeno>
            {django ? <>Este PC recibe y sube los datos de la unidad, pero no tiene la llave de estación de este servidor: no ve nombres y <b>no borra la identidad guardada de quien se va de alta</b>. Mira «Llaves de la unidad».</> : <>Este equipo no tiene la llave de estación, así que ve la unidad sin nombres. Si otro PC ya la tiene, abre aquí el enlace que muestra ese PC en «Llaves de la unidad» una vez; si es el primer PC, créala en «Llaves de la unidad».</>}
          </Aviso>
        )}
        {!local && (
          <div className="row">
            <button type="button" className="btn sm" onClick={() => void olvidar()}>Borrar la configuración y las llaves de este equipo</button>
            <span className="small muted">Úsalo si el equipo cambia de lugar o de responsable.</span>
          </div>
        )}
        <p className="small muted">
          Nombre y RUT se guardan en la nube solo CIFRADOS (un bloque ilegible por paciente) y se leen con la contraseña de la unidad en cada PC, para poder abrir Sinapse. El celular nunca los recibe y se borran al dar de alta.
          {config.sinapseUrl === "" && " El enlace a Sinapse está desactivado: falta configurar VITE_SINAPSE_URL."}
        </p>
      </div>
    </div>
  );
}
