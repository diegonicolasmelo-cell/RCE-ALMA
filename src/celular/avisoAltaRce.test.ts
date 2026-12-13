import { describe, expect, it } from "vitest";
import { avisoAltaRce } from "./avisoAltaRce";

describe("aviso del alta en el RCE", () => {
  it("sin señal dice que queda guardada y sale sola, no que se haga en el PC", () => {
    const t = avisoAltaRce("Cama 7", { ok: false, error: "SIN_CONEXION" });
    expect(t).toContain("se envía sola");
    expect(t).not.toContain("PC");
  });
  it("si el RCE la rechaza, manda a revisarla en el PC", () => expect(avisoAltaRce("Cama 7", { ok: false, error: "RCE_EN_OTRA_CAMA" })).toContain("revísala en el PC"));
  it("confirmada o ya libre", () => {
    expect(avisoAltaRce("Cama 7", { ok: true, estado: "egresado" })).toBe("Cama 7: dada de alta también en el RCE.");
    expect(avisoAltaRce("Cama 7", { ok: true, estado: "ya_estaba" })).toBe("Cama 7: el RCE ya la tenía libre.");
  });
});
