import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { repetirMientrasVisible } from "./hooks";

/** Un `document` mínimo: solo la visibilidad y su evento. */
function documentoFalso() {
  const oyentes = new Set<() => void>();
  const doc = {
    visibilityState: "visible" as "visible" | "hidden",
    addEventListener: (_: string, f: () => void) => oyentes.add(f),
    removeEventListener: (_: string, f: () => void) => oyentes.delete(f),
    cambiar(v: "visible" | "hidden") { doc.visibilityState = v; oyentes.forEach((f) => f()); },
    oyentes
  };
  return doc;
}

describe("repetirMientrasVisible", () => {
  let doc: ReturnType<typeof documentoFalso>;
  beforeEach(() => {
    vi.useFakeTimers();
    doc = documentoFalso();
    vi.stubGlobal("document", doc);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("corre al empezar y luego a su ritmo mientras la app está a la vista", () => {
    const fn = vi.fn();
    const detener = repetirMientrasVisible(fn, 1000);
    expect(fn).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(3000);
    expect(fn).toHaveBeenCalledTimes(4);
    detener();
    vi.advanceTimersByTime(5000);
    expect(fn).toHaveBeenCalledTimes(4);
    expect(doc.oyentes.size).toBe(0);
  });

  it("en segundo plano se pausa, avisa al ocultarse y al volver corre enseguida", () => {
    const fn = vi.fn();
    const alOcultar = vi.fn();
    repetirMientrasVisible(fn, 1000, alOcultar);
    doc.cambiar("hidden");
    expect(alOcultar).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(10_000);
    expect(fn).toHaveBeenCalledTimes(1);
    doc.cambiar("visible");
    expect(fn).toHaveBeenCalledTimes(2);
    vi.advanceTimersByTime(1000);
    expect(fn).toHaveBeenCalledTimes(3);
  });
});
