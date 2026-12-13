import "fake-indexeddb/auto";
import { describe, expect, it, vi } from "vitest";
import type { Episodio } from "@core/index";
import { unEpisodio } from "@core/fixtures";
import { crearApiLocal } from "../datos/api";
import { BaseLocal } from "../datos/db";
import { Repositorio } from "../datos/repositorio";
import { Sincronizador } from "../datos/sync";
import { reguardarEgresados } from "./reguardar";

/** La huella (y la constancia) reguardan la ficha entera: solo desde lo último del servidor y nunca de alguien en cama. */
const egresado = unEpisodio({ id: "e", activo: false, egreso: { motivo: "ALTA", en: "2026-12-05T12:00:00.000Z" }, faseClinica: "vieja" });
const NADA = { controles: 0, eventos: 0, apk: 0, episodios: 0, error: null };

async function armar(ep: Episodio) {
  const db = new BaseLocal(`reguardar-${Math.random()}`);
  const repo = new Repositorio(db, new Sincronizador(db, crearApiLocal()));
  await db.episodios.put(ep);
  const traer = vi.spyOn(repo.sync, "traer").mockResolvedValue(NADA);
  const anotar = (visible = true) => reguardarEgresados(db, repo, ["e"], (x) => ({ ...x, huellaPersona: "h" }), () => visible);
  return { db, repo, traer, anotar, ep: async () => (await db.episodios.get("e"))!, porSubir: () => db.cola.count() };
}

describe("reguardar la ficha de un egresado", () => {
  it("parte de lo que el servidor acaba de entregar", async () => {
    const t = await armar(egresado);
    t.traer.mockImplementation(async () => { await t.db.episodios.update("e", { faseClinica: "nueva" }); return NADA; });
    await t.anotar();
    expect([(await t.ep()).huellaPersona, (await t.ep()).faseClinica, await t.porSubir()]).toEqual(["h", "nueva", 1]);
  });

  it("no toca a un paciente en cama, ni en segundo plano, ni sin señal, ni con versiones por subir", async () => {
    const enCama = await armar({ ...egresado, activo: true });
    await enCama.anotar();
    const oculta = await armar(egresado);
    await oculta.anotar(false);
    const sinRed = await armar(egresado);
    sinRed.traer.mockResolvedValue({ ...NADA, error: "SIN_CONEXION" });
    await sinRed.anotar();
    for (const t of [enCama, oculta, sinRed]) expect([(await t.ep()).huellaPersona, await t.porSubir()]).toEqual([undefined, 0]);
    const conCola = await armar(egresado);
    await conCola.repo.guardarEpisodio(egresado);
    await conCola.anotar();
    expect([(await conCola.ep()).huellaPersona, await conCola.porSubir()]).toEqual([undefined, 1]);
  });
});
