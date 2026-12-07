import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO } from "./tipos";
import { diaBalance, turnoTens } from "./tiempo";

const c = CONFIG_POR_DEFECTO;
// Diciembre = mes 11 en Date local.
const f = (d: number, h: number, min = 0): Date => new Date(2026, 11, d, h, min);

describe("turnoTens", () => {
  it("07:50 es NOCHE con la clave del dia anterior", () => {
    const t = turnoTens(f(8, 7, 50), c);
    expect(t.tipo).toBe("NOCHE");
    expect(t.clave).toBe("2026-12-07:NOCHE");
    expect(t.inicio).toEqual(f(7, 20));
    expect(t.fin).toEqual(f(8, 8));
  });

  it("08:00 es DIA", () => {
    const t = turnoTens(f(8, 8, 0), c);
    expect(t.tipo).toBe("DIA");
    expect(t.clave).toBe("2026-12-08:DIA");
    expect(t.inicio).toEqual(f(8, 8));
    expect(t.fin).toEqual(f(8, 20));
  });

  it("19:59 es DIA", () => {
    expect(turnoTens(f(8, 19, 59), c).tipo).toBe("DIA");
  });

  it("20:00 es NOCHE del mismo dia", () => {
    const t = turnoTens(f(8, 20, 0), c);
    expect(t.tipo).toBe("NOCHE");
    expect(t.clave).toBe("2026-12-08:NOCHE");
    expect(t.fin).toEqual(f(9, 8));
  });

  it("03:00 del dia 8 pertenece a la noche del 7", () => {
    expect(turnoTens(f(8, 3, 0), c).clave).toBe("2026-12-07:NOCHE");
  });

  it("con horaDia 9 y horaNoche 21, las 08:30 son NOCHE", () => {
    const t = turnoTens(f(8, 8, 30), { ...c, horaDia: 9, horaNoche: 21 });
    expect(t.tipo).toBe("NOCHE");
    expect(t.clave).toBe("2026-12-07:NOCHE");
    expect(t.inicio).toEqual(f(7, 21));
    expect(t.fin).toEqual(f(8, 9));
  });

  it("cruza el cambio de mes", () => {
    const t = turnoTens(new Date(2027, 0, 1, 2, 0), c);
    expect(t.clave).toBe("2026-12-31:NOCHE");
  });
});

describe("diaBalance", () => {
  it("las 02:10 del dia 8 pertenecen al dia de balance del 7 08:00 al 8 08:00", () => {
    const d = diaBalance(f(8, 2, 10), c);
    expect(d.inicio).toEqual(f(7, 8));
    expect(d.fin).toEqual(f(8, 8));
  });

  it("las 08:00 abren un dia de balance nuevo", () => {
    const d = diaBalance(f(8, 8, 0), c);
    expect(d.inicio).toEqual(f(8, 8));
    expect(d.fin).toEqual(f(9, 8));
  });

  it("las 21:00 siguen en el dia de balance que empezo a las 08:00", () => {
    const d = diaBalance(f(8, 21, 0), c);
    expect(d.inicio).toEqual(f(8, 8));
  });
});
