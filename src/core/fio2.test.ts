import { describe, expect, it } from "vitest";
import { ESCALERA_FIO2, titularFio2 } from "./fio2";

describe("FiO₂ con flechas (Diego, 9-dic-2026)", () => {
  it("la escalera es 21, 24, 25, 26, 28, 30, 35… de a 5 hasta 100", () => {
    expect(ESCALERA_FIO2.slice(0, 8)).toEqual([21, 24, 25, 26, 28, 30, 35, 40]);
    expect(ESCALERA_FIO2.at(-1)).toBe(100);
  });
  it("▲ y ▼ van al peldaño vecino, también desde un valor escrito a mano", () => {
    expect(titularFio2("21", 1)).toBe("24");
    expect(titularFio2("28", -1)).toBe("26");
    expect(titularFio2("32", 1)).toBe("35");
    expect(titularFio2("32", -1)).toBe("30");
    expect(titularFio2("100", 1)).toBe("100");
    expect(titularFio2("21", -1)).toBe("21");
    expect(titularFio2("", 1)).toBe("21");
  });
});
