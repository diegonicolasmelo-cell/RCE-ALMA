import { afterEach, describe, expect, it } from "vitest";
import { DOTACION_DEMO, buscarProfesional, etiquetaRol, fijarDotacion, puedeRegistrar, soloLectura, sumarDotacion, tituloProfesional, vistaSegunRol } from "./dotacion";
import { reflejaRce } from "../celular/pacientesRce";

const C = "tens.uno@inventado.test";
const fila = (rol: string, correo = C) => ({ correo, nombre: "Tens Uno Inventado", turno: "", rol });

afterEach(() => { fijarDotacion(DOTACION_DEMO); });

describe("el rol TENS en la dotación", () => {
  it("reconoce TENS aunque venga con espacios o en minúsculas", () => {
    for (const rol of ["TENS", " tens ", "TENS UPC"]) {
      fijarDotacion([fila(rol)]);
      expect(buscarProfesional(C)?.rol).toBe("TENS");
    }
  });
  it("con dos filas del mismo correo manda la primera, como en el servidor", () => {
    fijarDotacion([fila("TENS"), fila("KINE_CLINICO")]);
    expect(buscarProfesional(C)?.rol).toBe("TENS");
    fijarDotacion([fila("KINE_CLINICO"), fila("TENS")]);
    expect(buscarProfesional(C)?.rol).toBe("KINE_CLINICO");
  });
  it("un rol desconocido sigue como kinesiólogo", () => {
    fijarDotacion([fila("OTRO")]);
    expect(buscarProfesional(C)?.rol).toBe("KINE_CLINICO");
  });
  it("no registra nada de kinesiología y tiene su propia vista", () => {
    expect(soloLectura("TENS")).toBe(true);
    expect(puedeRegistrar("TENS", { tipo: "PRONO" })).toBe(false);
    expect(puedeRegistrar("TENS", { tipo: "HISTORIA_MEDICA" })).toBe(false);
    expect(etiquetaRol("TENS")).toBe("TENS · controles y pertenencias");
    expect(tituloProfesional({ correo: C, nombre: "Tens Uno", turno: "T1", rol: "TENS" })).toBe("Tens Uno");
    expect(["TENS", "MEDICO", "SUPERVISION", "KINE_CLINICO", "COORDINACION", "INTERNO"].map((r) => vistaSegunRol(r as "TENS")))
      .toEqual(["tens", "medico", "supervision", "kine", "kine", "kine"]);
  });
  it("no refleja el RCE en la cola de kinesiología", () => {
    expect(reflejaRce("TENS", true)).toBe(false);
    expect(reflejaRce("TENS", false)).toBe(false);
    expect(reflejaRce(undefined, true)).toBe(false);
    expect(reflejaRce("MEDICO", false)).toBe(false);
    expect(reflejaRce("SUPERVISION", true)).toBe(false);
    expect(reflejaRce("SUPERVISION", false)).toBe(true);
    expect(reflejaRce("KINE_CLINICO", true)).toBe(true);
  });
});

describe("sumarDotacion: la fila propia que recibe un TENS", () => {
  it("no borra a los demás del teléfono compartido y manda sobre la fila guardada de ese correo", () => {
    fijarDotacion([fila("KINE_CLINICO"), fila("KINE_CLINICO", "kine.uno@inventado.test")]);
    const lista = sumarDotacion([fila("TENS")]);
    expect(lista).toHaveLength(2);
    expect(buscarProfesional(C)?.rol).toBe("TENS");
    expect(buscarProfesional("kine.uno@inventado.test")?.rol).toBe("KINE_CLINICO");
  });
});
