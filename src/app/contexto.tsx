import { createContext, useContext } from "react";
import { useConexionServidor } from "../datos/conexionServidor";
import type { Servicios } from "../datos/servicios";

export const ServiciosContext = createContext<Servicios | null>(null);

export function useServicios(): Servicios {
  const s = useContext(ServiciosContext);
  if (!s) throw new Error("useServicios fuera del proveedor");
  return s;
}

/** La llave de estación del servidor con el que habla la app ahora (la de Google y la de Django son distintas). */
export function useLlaveEstacion(): string | null {
  const { tokenEstacion, tokenEstacionDjango } = useServicios();
  return useConexionServidor((c) => c.django) ? tokenEstacionDjango : tokenEstacion;
}
