import { liveQuery } from "dexie";
import { useCallback, useEffect, useState } from "react";

/**
 * Suscribe un componente a una consulta de IndexedDB: se vuelve a ejecutar cada
 * vez que cambian las tablas que lee, sin pedirle nada al servidor.
 */
export function useConsulta<T>(consulta: () => Promise<T> | T, deps: readonly unknown[], inicial: T): T {
  // El valor queda asociado a las dependencias con que se consulto: si cambian (otra cama), no
  // se devuelve el resultado anterior mientras llega el nuevo. Asi una cama nunca se muestra
  // un instante con los eventos o controles de otra.
  const clave = JSON.stringify(deps.map((d) => (typeof d === "object" && d !== null ? "obj" : d)));
  const [estado, setEstado] = useState<{ clave: string; valor: T }>({ clave, valor: inicial });
  useEffect(() => {
    const sub = liveQuery(consulta).subscribe({
      next: (valor) => setEstado({ clave, valor }),
      error: (e: unknown) => console.error("Error en consulta local", e)
    });
    return () => sub.unsubscribe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return estado.clave === clave ? estado.valor : inicial;
}

export function useOnline(): boolean {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const on = (): void => setOnline(true);
    const off = (): void => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  return online;
}

/**
 * Fecha actual que se refresca cada `ms` (cronometros, "hace X min", turno vigente).
 * Los ritmos lentos (≥ 10 s, p. ej. 30 s) se alinean al reloj: el tic cae en :00 y :30, asi la hora
 * HH:MM que se muestra cambia justo al cambiar el minuto. Con la app en segundo plano no se refresca
 * y al volver se pone al dia enseguida. Los ritmos rapidos (cronometro del codigo PCR) no cambian.
 */
export function useAhora(ms = 1000): Date {
  const [ahora, setAhora] = useState(() => new Date());
  useEffect(() => {
    if (ms < 10_000) {
      const t = setInterval(() => setAhora(new Date()), ms);
      return () => clearInterval(t);
    }
    const tic = (): void => { if (document.visibilityState !== "hidden") setAhora(new Date()); };
    let t: ReturnType<typeof setInterval> | undefined;
    const arranque = setTimeout(() => { tic(); t = setInterval(tic, ms); }, ms - (Date.now() % ms));
    const alVolver = (): void => { if (document.visibilityState === "visible") setAhora(new Date()); };
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      clearTimeout(arranque);
      clearInterval(t);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [ms]);
  return ahora;
}

/**
 * Ejecuta `fn` ahora y luego cada `ms`, solo mientras la pagina esta visible: con la pantalla apagada
 * o la app en segundo plano se pausa (no gasta bateria ni datos) y al volver a primer plano se ejecuta
 * enseguida y retoma el ritmo. `alOcultar` corre al pasar a segundo plano (p. ej. un ultimo envio).
 * Devuelve la funcion que lo detiene.
 */
export function repetirMientrasVisible(fn: () => void, ms: number, alOcultar?: () => void): () => void {
  const visible = (): boolean => typeof document === "undefined" || document.visibilityState !== "hidden";
  let t: ReturnType<typeof setInterval> | undefined;
  const arrancar = (): void => {
    clearInterval(t);
    t = setInterval(fn, ms);
  };
  const alCambiar = (): void => {
    if (visible()) {
      fn();
      arrancar();
    } else {
      clearInterval(t);
      t = undefined;
      alOcultar?.();
    }
  };
  if (visible()) {
    fn();
    arrancar();
  }
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", alCambiar);
  return () => {
    clearInterval(t);
    if (typeof document !== "undefined") document.removeEventListener("visibilitychange", alCambiar);
  };
}

/**
 * Cuanto sube el teclado del sistema desde el borde inferior de la pantalla.
 * Permite anclar la franja de opciones justo encima del teclado (no se puede
 * poner dentro de la barra de sugerencias del propio teclado).
 */
export function useAlturaTeclado(): number {
  const [alto, setAlto] = useState(0);
  const medir = useCallback(() => {
    const vv = window.visualViewport;
    if (!vv) return setAlto(0);
    setAlto(Math.max(0, Math.round(window.innerHeight - (vv.offsetTop + vv.height))));
  }, []);
  useEffect(() => {
    const vv = window.visualViewport;
    medir();
    vv?.addEventListener("resize", medir);
    vv?.addEventListener("scroll", medir);
    return () => {
      vv?.removeEventListener("resize", medir);
      vv?.removeEventListener("scroll", medir);
    };
  }, [medir]);
  return alto;
}
