/**
 * Servidor de TENS falso, en memoria y sin red, para las pruebas de src/tens/datos (no se usa
 * fuera de *.test.ts). Deduplica por id y entrega novedades por hora de recepcion, como el servicio.
 */
import { CONFIG_POR_DEFECTO } from "../core";
import type { PacienteTens, RegistroTens } from "../core";
import type { ApiTens, RespuestaSincronizar, ResultadoTens } from "./api";

export const PACIENTES_ENSAYO: PacienteTens[] = [1, 2, 3].map((i) => ({
  pid: `pid-0${i}`,
  cama: i,
  ingreso: new Date(2026, 11, 5, 14).toISOString(),
  sexo: "F",
  rangoEdad: "60–64",
  ocupando: true,
  vistoEn: new Date(2026, 11, 8, 10).toISOString()
}));

export interface ServidorFalso {
  api: ApiTens;
  guardados: Map<string, RegistroTens>;
  estado: {
    /** Si no es null, `sincronizar` responde este error (o lanza "RED"). */
    falla: string | null;
    /** Ids que el servidor rechaza, con su motivo. */
    rechazar: Map<string, string>;
    /** Escritura apagada: con registros responde SOLO_LECTURA; sin registros, lee normal. */
    soloLectura: boolean;
    llamadas: number;
    lotes: number[];
    pacientes: PacienteTens[];
    reloj: number;
  };
}

export function servidorFalso(): ServidorFalso {
  const guardados = new Map<string, RegistroTens>();
  const estado: ServidorFalso["estado"] = {
    falla: null,
    rechazar: new Map(),
    soloLectura: false,
    llamadas: 0,
    lotes: [],
    pacientes: PACIENTES_ENSAYO,
    reloj: new Date(2026, 11, 8, 10, 0).getTime()
  };
  const tic = (): string => new Date((estado.reloj += 1000)).toISOString();

  const api: ApiTens = {
    async entrar() {
      return { ok: false, error: "PIN" };
    },
    async activar() {
      return { ok: false, error: "CODIGO" };
    },
    async salir() {
      return { ok: true };
    },
    async sincronizar(sesion, registros, desde): Promise<ResultadoTens<RespuestaSincronizar>> {
      estado.llamadas += 1;
      estado.lotes.push(registros.length);
      if (estado.falla) return { ok: false, error: estado.falla };
      if (sesion !== "token-bueno") return { ok: false, error: "SESION" };
      if (estado.soloLectura && registros.length) return { ok: false, error: "SOLO_LECTURA" };
      const aceptados: string[] = [];
      const rechazados: { id: string; motivo: string }[] = [];
      for (const r of registros) {
        const motivo = estado.rechazar.get(r.id);
        if (motivo) {
          rechazados.push({ id: r.id, motivo });
          continue;
        }
        if (!guardados.has(r.id)) guardados.set(r.id, { ...r, autor: "tens1@ensayo.cl", recibidoEn: tic() });
        aceptados.push(r.id);
      }
      const novedades = [...guardados.values()]
        .filter((r) => desde === null || (r.recibidoEn ?? "") > desde)
        .sort((a, b) => (a.recibidoEn ?? "").localeCompare(b.recibidoEn ?? ""))
        .slice(0, 500);
      const hasta = novedades.length ? (novedades[novedades.length - 1]?.recibidoEn ?? desde) : desde;
      const servidorEn = new Date(estado.reloj).toISOString();
      return {
        ok: true,
        aceptados,
        rechazados,
        novedades,
        hasta,
        pacientes: estado.pacientes,
        censoEn: servidorEn,
        totales: {},
        config: CONFIG_POR_DEFECTO,
        servidorEn,
        pertenencias: null
      };
    }
  };
  return { api, guardados, estado };
}

/** Un registro de otro telefono, ya recibido por el servidor. */
export function registroAjeno(id: string, recibidoEn: string): RegistroTens {
  return {
    id,
    pid: "pid-02",
    cama: 2,
    tipo: "PERDIDA",
    horaControl: new Date(2026, 11, 8, 9, 30).toISOString(),
    tempC: null,
    clase: "DIURESIS",
    ml: 300,
    noMedida: null,
    detalle: null,
    obs: null,
    autor: "tens2@ensayo.cl",
    corrige: null,
    anulado: false,
    motivo: null,
    recibidoEn,
    revisar: false
  };
}

/** Almacen clave-valor en memoria con la forma de localStorage. */
export function almacenMemoria(): Storage & { datos: Map<string, string> } {
  const datos = new Map<string, string>();
  return {
    datos,
    get length() {
      return datos.size;
    },
    clear: () => datos.clear(),
    getItem: (k) => datos.get(k) ?? null,
    key: (i) => [...datos.keys()][i] ?? null,
    removeItem: (k) => void datos.delete(k),
    setItem: (k, v) => void datos.set(k, String(v))
  };
}
