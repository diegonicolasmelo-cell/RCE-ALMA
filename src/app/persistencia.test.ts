import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { CLAVE_BORRADORES, VIGENCIA_BORRADOR_MS, borradoresVigentes, restaurarBorradores } from "./persistencia";
import { BaseLocal, guardarMeta } from "../datos/db";
import { claveBorrador, useApp } from "./store";
import { crearBorradorNuevoControl } from "@core/index";
import { unEpisodio } from "@core/fixtures";

const borrador = crearBorradorNuevoControl(unEpisodio(), null, "x");
const guardado = (t: number) => ({ guardadoEn: t, borradores: { "ep-1": borrador } });

describe("borradores que sobreviven al cierre de la app", () => {
  const ahora = 1_000_000_000;

  it("recupera un borrador reciente", () => {
    expect(borradoresVigentes(guardado(ahora - 60_000), ahora)).toEqual({ [claveBorrador(borrador.episodioId, "x")]: borrador });
  });

  it("descarta uno de hace más de 12 h: arrastraría un contexto clínico que ya cambió", () => {
    expect(borradoresVigentes(guardado(ahora - VIGENCIA_BORRADOR_MS - 1), ahora)).toEqual({});
  });

  it("sin nada guardado devuelve vacío", () => {
    expect(borradoresVigentes(undefined, ahora)).toEqual({});
  });
});

describe("al actualizarse la app no se pierde el control a medio llenar", () => {
  // Formato de develop: borradores y editados por episodio, sin autor en la clave.
  const AUTOR = "kine.uno@inventado.test";
  const ep = unEpisodio();
  const aMedias = { ...crearBorradorNuevoControl(ep, null, AUTOR), fc: "87" };

  it("editado hace 1 minuto: se retoma al abrir la cama (modo «enlace», sin sesión del servidor)", async () => {
    const db = new BaseLocal(`persistencia-${Math.random()}`);
    const hace1min = Date.now() - 60_000;
    await guardarMeta(db, CLAVE_BORRADORES, { guardadoEn: hace1min, borradores: { [ep.id]: aMedias }, editados: { [ep.id]: hace1min } });
    useApp.setState({ borradores: {}, editados: {}, sesion: { rut: AUTOR, nombre: "Kine Uno Inventada", rol: "KINE_CLINICO" } });
    await restaurarBorradores(db);
    useApp.getState().irA("cama", ep.id);
    expect(useApp.getState().borradores[claveBorrador(ep.id, AUTOR)]).toMatchObject({ fc: "87", rutAutor: AUTOR });
    expect(useApp.getState().editados).toEqual({ [claveBorrador(ep.id, AUTOR)]: hace1min });
  });

  it("con el formato nuevo, guardar y restaurar conserva cada hora de edición", async () => {
    const db = new BaseLocal(`persistencia-${Math.random()}`);
    const clave = claveBorrador(ep.id, AUTOR);
    await guardarMeta(db, CLAVE_BORRADORES, { guardadoEn: Date.now(), borradores: { [clave]: aMedias }, editados: { [clave]: 123 } });
    await restaurarBorradores(db);
    expect(useApp.getState().editados).toEqual({ [clave]: 123 });
  });
});
