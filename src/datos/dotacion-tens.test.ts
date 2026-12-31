import "fake-indexeddb/auto";
import { afterEach, describe, expect, it } from "vitest";
import { DOTACION_DEMO, buscarProfesional, fijarDotacion } from "@core/index";
import { useApp } from "../app/store";
import { crearApiLocal } from "./api";
import type { ClienteApi } from "./api";
import { BaseLocal, guardarMeta, leerMeta } from "./db";
import { CLAVE_DOTACION, refrescarDotacion } from "./servicios";

const TENS = "tens.uno@inventado.test";
const KINE = "kine.uno@inventado.test";
const fila = (correo: string, rol: string) => ({ correo, nombre: "Persona Inventada", turno: "T1", rol });
const conLista = (dotacion: unknown[], parcial: boolean): ClienteApi =>
  ({ ...crearApiLocal(), local: false, leerDotacion: async () => ({ ok: true, dotacion, ...(parcial ? { parcial: true } : {}) }) });

afterEach(() => { fijarDotacion(DOTACION_DEMO); useApp.setState({ sesion: null }); });

describe("la dotación que recibe un TENS", () => {
  it("se suma a la guardada: el kinesiólogo del mismo teléfono sigue entrando", async () => {
    const db = new BaseLocal(`dotacion-tens-${Math.random()}`);
    fijarDotacion([fila(KINE, "KINE_CLINICO")]);
    expect(await refrescarDotacion(db, conLista([fila(TENS, "TENS")], true))).toBe(true);
    expect(buscarProfesional(KINE)?.rol).toBe("KINE_CLINICO");
    expect(await leerMeta<unknown[]>(db, CLAVE_DOTACION)).toHaveLength(2);
  });
  it("corrige el rol de la sesión abierta si el guardado era de una versión anterior", async () => {
    const db = new BaseLocal(`dotacion-tens-${Math.random()}`);
    fijarDotacion([fila(TENS, "KINE_CLINICO")]);
    await guardarMeta(db, CLAVE_DOTACION, []);
    useApp.setState({ sesion: { rut: TENS, nombre: "Klgo. Persona Inventada", rol: "KINE_CLINICO" } });
    await refrescarDotacion(db, conLista([fila(TENS, "TENS")], true));
    expect(useApp.getState().sesion).toEqual({ rut: TENS, nombre: "Persona Inventada", rol: "TENS" });
  });
});
