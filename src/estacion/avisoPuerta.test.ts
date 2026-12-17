import { describe, expect, it } from "vitest";
import { avisoPuerta, problemaDeHojas } from "./avisoPuerta";

const BIEN = new Date(2026, 11, 17, 22, 5).getTime();

describe("el aviso del PC de respaldo con la pantalla cerrada", () => {
  it("solo dice que guarda si la última lectura resultó y la carpeta está bien", () => {
    expect(avisoPuerta({ bien: BIEN, error: null }, null)).toEqual({ mal: false, texto: "Este PC sigue guardando las hojas APK. Última revisión: 22:05." });
    expect(avisoPuerta({ bien: null, error: null }, null).texto).not.toContain("sigue guardando");
  });

  it("avisa si la función está apagada, falta entrar, no hay conexión o falla la carpeta", () => {
    for (const error of ["ACCION_DESCONOCIDA", "FALTA_ENTRAR", "SIN_CONEXION"]) {
      const a = avisoPuerta({ bien: BIEN, error }, null);
      expect(a.mal).toBe(true);
      expect(a.texto).toContain("NO está recibiendo");
      expect(a.texto).toContain("22:05");
    }
    expect(avisoPuerta({ bien: BIEN, error: null }, "falta confirmar el permiso de la carpeta").texto).toContain("NO está guardando");
  });

  it("reconoce el problema de la carpeta", () => {
    expect(problemaDeHojas({ carpeta: null, permiso: null, errores: [] } as never)).toContain("no hay carpeta");
    expect(problemaDeHojas({ carpeta: "hojas", permiso: false, errores: [] } as never)).toContain("permiso");
    expect(problemaDeHojas({ carpeta: "hojas", permiso: true, errores: ["UCI-01"] } as never)).toContain("no responde");
    expect(problemaDeHojas({ carpeta: "hojas", permiso: true, errores: [] } as never)).toBeNull();
  });
});
