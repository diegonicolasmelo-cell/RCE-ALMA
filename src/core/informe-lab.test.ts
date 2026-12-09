import { describe, expect, it } from "vitest";
import { leerInformeLab } from "./informe-lab";

const INFORME = `  Nombre : PACIENTE , DE PRUEBA
   Nº RUT :  11111111-1        Fecha de Ingreso :  04/09/2026  03:40:04
  Hemoglobina   **  6.86.8   g/dlg/dl
  Hematocrito   **  20.220.2  %%
 Gases Arteriales -
 pH     *  7.482     7.350 - 7.450
  Presión CO2   *  31.6   mm/Hg
  Exceso de Base   0.8   mmoL/L
  Bicarbonato   25.1   mmoL/L
  Presión O2   93.70   mm/Hg
  FIO2   40.00
 PO2 / FIO2   2.34   mmHg/%
  Saturacion de O2  *  98.1  %
 Na+   142.00  mmol/L
 K+   3.20  mmol/L
  Lactato  *  0.70  mmol/L
  Proteina C Reactiva  *  175.0  mg/l
  Recuento de Leucocitos  14.20  x10³/µL`;

describe("leerInformeLab", () => {
  it("se queda con la gasometría, Hb y K, y la hora de la toma (sin nombre ni RUT)", () => {
    const r = leerInformeLab(INFORME);
    expect(r.hora).toBe("03:40");
    expect(r.valores).toMatchObject({ PH: 7.482, PACO2: 31.6, PAO2: 93.7, HCO3: 25.1, EB: 0.8, FIO2: 40, PAFI: 234, SATO2: 98.1, LACTATO: 0.7, HB: 6.8, HTO: 20.2, K: 3.2, NA: 142, PCR: 175, LEUCOCITOS: 14.2 });
    expect(JSON.stringify(r)).not.toMatch(/11111111|PACIENTE/);
  });
  it("texto sin valores: nada", () => { expect(leerInformeLab("hola").valores).toEqual({}); });
});
