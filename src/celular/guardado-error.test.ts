import { describe, expect, it } from "vitest";
import { motivoErrorGuardado } from "./Celular";

describe("un guardado que falla en el celular se dice en pantalla (9-dic-2026)", () => {
  it("sin espacio, celular colgado y base trabada, cada uno con su indicación", () => {
    const q = new Error("x"); q.name = "QuotaExceededError";
    expect(motivoErrorGuardado(q).codigo).toBe("SIN_ESPACIO");
    expect(motivoErrorGuardado(new Error("TIEMPO_AGOTADO")).codigo).toBe("TIEMPO_AGOTADO");
    const b = new Error("x"); b.name = "DatabaseClosedError";
    expect(motivoErrorGuardado(b).codigo).toBe("BASE_TRABADA");
    expect(motivoErrorGuardado(new Error("raro")).texto).toMatch(/^No se guardó.*no cierres el control/);
  });
});
