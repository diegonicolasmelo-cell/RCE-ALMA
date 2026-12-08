import { useEffect } from "react";
import { create } from "zustand";
import type { EquipoRce } from "@core/index";
import { useServicios } from "../app/contexto";
import { repetirMientrasVisible } from "../app/hooks";

/**
 * Inventario de equipos del RCE para la sala en 8 bits (25-nov-2026). Vive en memoria; se pide al
 * abrir la ronda y cada 2 minutos. Los cambios hechos en el teléfono se reflejan al tiro (antes de
 * que el RCE los reciba): así se pueden hacer varios movimientos seguidos, que quedan en la cola.
 */
interface EstadoInventario {
  equipos: readonly EquipoRce[];
  cargado: boolean;
  poner: (lista: readonly EquipoRce[]) => void;
  ubicar: (nombre: string, cama: number | null, enUso: boolean) => void;
  /** Ubica un equipo en un depósito o en una cama (sin uso), tal como lo dejó el RCE. */
  ubicarEn: (nombre: string, tipo: string, cama: number | null, detalle?: string) => void;
  /** El n.º de serie recién guardado (28-nov-2026), antes de que vuelva a leerse el inventario. */
  ponerSerie: (nombre: string, serie: string) => void;
  /** Un equipo recién cargado a la bodega (28-nov-2026), antes de volver a leer el inventario. */
  sumar: (e: EquipoRce) => void;
}

export const useInventarioRce = create<EstadoInventario>((set) => ({
  equipos: [],
  cargado: false,
  poner: (lista) => set({ equipos: lista, cargado: true }),
  ubicarEn: (nombre, tipo, cama, detalle) => set((s) => ({
    equipos: s.equipos.map((e) => (e.nombre.toLowerCase() === nombre.toLowerCase() ? { ...e, ubicacion: tipo, cama: tipo === "CAMA" ? cama : null, enUso: false, detalle: tipo === "PRESTAMO" ? (detalle ?? "") : "" } : e))
  })),
  sumar: (e) => set((s) => (s.equipos.some((x) => x.nombre.toLowerCase() === e.nombre.toLowerCase()) ? s : { equipos: [...s.equipos, e].sort((a, b) => a.nombre.localeCompare(b.nombre, "es", { numeric: true })) })),
  ponerSerie: (nombre, serie) => set((s) => ({
    equipos: s.equipos.map((e) => (e.nombre.toLowerCase() === nombre.toLowerCase() ? { ...e, serie } : e))
  })),
  ubicar: (nombre, cama, enUso) => set((s) => ({
    equipos: s.equipos.map((e) => (e.nombre.toLowerCase() === nombre.toLowerCase() ? { ...e, ubicacion: cama === null ? "PASILLO" : "CAMA", cama, enUso } : e))
  }))
}));

export function useCargarInventarioRce(): void {
  const { api } = useServicios();
  useEffect(() => {
    let vivo = true;
    const cargar = (): void => {
      if (typeof navigator !== "undefined" && navigator.onLine === false) return;
      void api.leerInventario().then((r) => { if (vivo && r.ok) useInventarioRce.getState().poner(r.equipos); }).catch(() => {});
    };
    // Solo con la app a la vista: en segundo plano se pausa y al volver se pide enseguida.
    const detener = repetirMientrasVisible(cargar, 2 * 60_000);
    return () => { vivo = false; detener(); };
  }, [api]);
}
