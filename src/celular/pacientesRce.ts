import { useEffect } from "react";
import { create } from "zustand";
import { CAMAS_UNIDAD, camaRce } from "@core/index";
import type { CamaCensoRce, EnlacesRce, PacienteRce, Profesional } from "@core/index";
import { useServicios } from "../app/contexto";
import { repetirMientrasVisible } from "../app/hooks";
import { useApp } from "../app/store";
import { useConexionServidor } from "../datos/conexionServidor";
import { porCamaDe } from "./pacienteALaVista";
import { aplicarReflejoRce } from "./reflejoRce";

/**
 * Nombre y edad del paciente de cada cama (Diego, 24-nov-2026: «dejemos que todos vean el nombre
 * por mientras… luego lo adaptamos a privacidad»). Llegan del RCE por el mismo enlace de la
 * historia y viven SOLO en la memoria de la app: nunca se escriben en el disco del teléfono ni en
 * el servidor de Kaptus. Se apaga desde el RCE (CONFIG.KAPTUS_NOMBRES_CELULAR = FALSE).
 */
interface EstadoPacientesRce {
  porCama: ReadonlyMap<number, PacienteRce>;
  /** Synapse y cobas (28-nov-2026): las direcciones de la CONFIG del RCE; null = sin botones. */
  enlaces: EnlacesRce | null;
  poner: (lista: readonly PacienteRce[], enlaces?: EnlacesRce | null, censo?: readonly CamaCensoRce[]) => void;
  /** El último censo leído, por cama: qué paciente tenía a la vista quien abre un formulario (12-dic-2026). */
  censo: ReadonlyMap<number, CamaCensoRce>;
  /**
   * Lo que el RCE acaba de responder de un ingreso, sin esperar el próximo censo: quién ocupa la cama y sus datos. Si era
   * de otro paciente, lo del anterior se REEMPLAZA: su nombre o su RUT no pueden quedar en la tarjeta del nuevo.
   */
  ponerIngresado: (p: PacienteRce, pid: string, faltaRut: boolean | undefined) => void;
  /**
   * 6-dic-2026: residente a cargo (R1, R2…) por EPISODIO del RCE (pid). Se lee de la asignación vigente del RCE cada
   * vez que llega el censo: no se fija a nadie. Una cama sin asignación no aparece aquí.
   */
  residentePorPid: ReadonlyMap<string, string>;
  ponerResidentes: (censo: readonly CamaCensoRce[]) => void;
}

// El RUT y el nombre viven SOLO aquí, en memoria (zustand sin persistencia): al cerrar la app se borran.
export const usePacientesRce = create<EstadoPacientesRce>((set) => ({
  porCama: new Map(),
  enlaces: null,
  censo: new Map(),
  poner: (lista, enlaces = null, censo = []) => set((s) => ({ porCama: new Map(lista.map((p) => [p.cama, p] as const)), enlaces, censo: new Map([...s.censo, ...porCamaDe(censo)]) })),
  ponerIngresado: (p, pid, faltaRut) => set((s) => {
    const c = s.censo.get(p.cama);
    const mismo = pid !== "" && c?.pid === pid;
    const { faltaRut: _antes, ...fila }: CamaCensoRce = mismo ? c : { cama: p.cama, ocupada: true, ...(pid ? { pid } : {}) };
    const falta = faltaRut ?? (mismo ? _antes : undefined);
    return {
      porCama: new Map(s.porCama).set(p.cama, { ...(mismo ? s.porCama.get(p.cama) : {}), ...p }),
      ...(pid ? { censo: new Map(s.censo).set(p.cama, { ...fila, ...(falta === undefined ? {} : { faltaRut: falta }) }) } : {})
    };
  }),
  residentePorPid: new Map(),
  ponerResidentes: (censo) => set({ residentePorPid: new Map(censo.filter((c) => c.ocupada && c.pid && c.residente).map((c) => [c.pid!, c.residente!] as const)) })
}));

/**
 * Solo un perfil que escribe refleja lo del RCE (el médico y el TENS no suben nada de kinesiología). Django tampoco se lo
 * acepta a Supervisión (mira el perfil de quien sube, no el titular): quedaría trabado en la cola.
 */
export function reflejaRce(rol: Profesional["rol"] | undefined, django: boolean): boolean {
  return rol !== undefined && rol !== "MEDICO" && rol !== "TENS" && !(django && rol === "SUPERVISION");
}

const CADA_MS = 3 * 60_000;

/** Pide nombre y edad al abrir y cada 3 minutos mientras la app está a la vista y con señal. */
export function useCargarPacientesRce(): void {
  const { api, repo, db } = useServicios();
  const django = useConexionServidor((c) => c.django);
  const escribe = useApp((s) => reflejaRce(s.sesion?.rol, django));
  useEffect(() => {
    if (api.local) return;
    let vivo = true;
    const camas = CAMAS_UNIDAD.map((c) => camaRce(c)).filter((n): n is number => n !== null);
    const cargar = (): void => {
      if (typeof navigator !== "undefined" && navigator.onLine === false) return;
      const pedidoEn = new Date();
      void api.leerHistorias(camas).then((r) => {
        if (!vivo || !r.ok) return;
        usePacientesRce.getState().poner(r.pacientes ?? [], r.enlaces ?? null, r.censo);
        if (r.censo) usePacientesRce.getState().ponerResidentes(r.censo);
        // Lo hecho en el RCE (ingresos, altas, cambios de cama y de vía aérea) se refleja aquí (28-nov-2026).
        if (escribe && r.censo?.length) void aplicarReflejoRce(r.censo, repo, db, new Date(), pedidoEn).catch(() => {});
      }).catch(() => {});
    };
    // Solo con la app a la vista: en segundo plano se pausa y al volver se pide enseguida.
    const detener = repetirMientrasVisible(cargar, CADA_MS);
    return () => { vivo = false; detener(); };
  }, [api, repo, db, escribe]);
}
