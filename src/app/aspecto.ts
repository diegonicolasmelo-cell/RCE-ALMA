/** El aspecto de la app del celular: color, estilo y tema (de noche en el turno noche). Lo usan `Celular` y la vista de TENS. */

import { useEffect } from "react";
import { turnoDe } from "@core/index";
import { FONDO_DIA, FONDO_NOCHE, useColorBarras } from "./Marca";
import { temaEfectivo, useApp } from "./store";

/** `barras`: color propio de las franjas del teléfono en esta vista, o null para el del tema. */
export function useAspecto(ahora: Date, barras: string | null): void {
  const tema = useApp((s) => s.tema);
  const estilo = useApp((s) => s.estilo);
  const acento = useApp((s) => s.acento);
  useEffect(() => {
    document.documentElement.dataset["acento"] = acento;
    return () => { delete document.documentElement.dataset["acento"]; };
  }, [acento]);
  useEffect(() => {
    document.documentElement.dataset["estilo"] = estilo;
    return () => { delete document.documentElement.dataset["estilo"]; };
  }, [estilo]);
  const efectivo = temaEfectivo(tema, turnoDe(ahora).tipo);
  useColorBarras(barras ?? (efectivo === "dark" ? FONDO_NOCHE : FONDO_DIA));
  useEffect(() => {
    document.documentElement.dataset["theme"] = efectivo;
    return () => { delete document.documentElement.dataset["theme"]; };
  }, [efectivo]);
}
