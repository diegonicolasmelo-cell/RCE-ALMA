import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { BaseLocal } from "../datos/db";
import { Sincronizador } from "../datos/sync";
import { Repositorio } from "../datos/repositorio";
import { crearApiLocal } from "../datos/api";
import type { ClienteApi, DatosIngresoRce } from "../datos/api";
import { unEpisodio } from "@core/fixtures";
import { datosDePendiente, datosIngresoDe, enviarIngresoRce } from "./ingresoRce";
import { PREFIJO_INGRESO_PENDIENTE, ingresosPendientes, leerIngresoPendiente, reintentarIngresosPendientes } from "./ingresoPendiente";

/**
 * 13-dic-2026 (Diego: «Guardar el RUT»): el ingreso hecho sin señal llega solo al RCE cuando vuelve la señal,
 * con la hora del celular y el RUT; el RUT se borra del celular en cuanto el RCE responde.
 */
let n = 0;
function montar(respuesta: "sinSenal" | "ok" | "otro" | "ocupado") {
  const db = new BaseLocal(`ing-pend-${++n}-${Math.random()}`);
  const enviados: { autor: string; datos: DatosIngresoRce }[] = [];
  const estado = { respuesta };
  const api: ClienteApi = {
    ...crearApiLocal(),
    local: false,
    async ingresoRce(autor, datos) {
      enviados.push({ autor, datos });
      if (estado.respuesta === "sinSenal") throw new Error("Failed to fetch");
      if (estado.respuesta === "ocupado") return { ok: false, error: "RCE_OCUPADO" };
      if (estado.respuesta === "otro") return { ok: false, error: "OTRO_PACIENTE_EN_CAMA" };
      return { ok: true, estado: "ingresado", pid: "P-77", paciente: { cama: datos.cama, nombre: "", edad: null }, avisos: [] };
    }
  };
  const repo = new Repositorio(db, new Sincronizador(db, api));
  return { db, api, repo, enviados, estado };
}

describe("ingreso al RCE sin señal", () => {
  it("guarda RUT, código y residente (no el nombre ni el diagnóstico) y avisa que se mandará solo", async () => {
    const s = montar("sinSenal");
    const ep = unEpisodio({ id: "ep-9", cama: "UCI-03", ingresadoEn: "2026-12-13T14:05:00.000Z" });
    await s.db.episodios.put(ep);
    const r = await enviarIngresoRce(s, "colega@x.cl", { cama: 3, ts: "13-12 11:05", rut: "12.345.678-5", codHospital: "", residente: "R2", nombre: "Pedro Rojas", diagnostico: "NAC", edad: 64 }, ep);
    expect(r).toMatchObject({ ok: false, sinSenal: true });
    expect(r.texto).toMatch(/se manda solo/);
    const p = await leerIngresoPendiente(s.db, "ep-9");
    expect(p).toMatchObject({ episodioId: "ep-9", autor: "colega@x.cl", rut: "12.345.678-5", residente: "R2", edad: 64 });
    expect(JSON.stringify(p)).not.toMatch(/Pedro|Rojas|NAC/);
  });

  it("sin identificación no guarda nada en el celular", async () => {
    const s = montar("sinSenal");
    const ep = unEpisodio({ id: "ep-1" });
    await s.db.episodios.put(ep);
    await enviarIngresoRce(s, "c@x.cl", { cama: 1, rut: "", codHospital: "" }, ep);
    expect(await ingresosPendientes(s.db)).toHaveLength(0);
  });

  it("al volver la señal lo manda con la hora del celular y el RUT, a nombre de quien ingresó, y borra el RUT", async () => {
    const s = montar("sinSenal");
    const ep = unEpisodio({ id: "ep-9", cama: "UCI-03", ingresadoEn: "2026-12-13T14:05:00.000Z" });
    await s.db.episodios.put(ep);
    await enviarIngresoRce(s, "colega@x.cl", { cama: 3, rut: "12.345.678-5", codHospital: "CP-1", residente: "R1", edad: 64 }, ep);
    s.estado.respuesta = "ok";
    const avisos = await reintentarIngresosPendientes(s.db, async (p) => enviarIngresoRce(s, p.autor, datosDePendiente((await s.db.episodios.get(p.episodioId))!, p), ep));
    expect(avisos).toEqual([expect.objectContaining({ episodioId: "ep-9", ok: true })]);
    const ultimo = s.enviados[s.enviados.length - 1]!;
    expect(ultimo.autor).toBe("colega@x.cl");
    expect(ultimo.datos).toMatchObject({ rut: "12.345.678-5", codHospital: "CP-1", residente: "R1", edad: 64, ts: datosIngresoDe(ep).ts });
    expect(ultimo.datos.ts).not.toBe("");
    expect(await s.db.meta.where("clave").startsWith(PREFIJO_INGRESO_PENDIENTE).count()).toBe(0);
    expect((await s.db.episodios.get("ep-9"))?.pidRce).toBe("P-77");
  });

  it("si sigue sin señal, el pendiente se queda para el próximo intento", async () => {
    const s = montar("sinSenal");
    const ep = unEpisodio({ id: "ep-9" });
    await s.db.episodios.put(ep);
    await enviarIngresoRce(s, "c@x.cl", { cama: 1, rut: "12.345.678-5" }, ep);
    const avisos = await reintentarIngresosPendientes(s.db, (p) => enviarIngresoRce(s, p.autor, datosDePendiente(ep, p), ep));
    expect(avisos).toHaveLength(0);
    expect(await ingresosPendientes(s.db)).toHaveLength(1);
  });

  it("si el RCE lo rechaza (otro paciente en la cama), avisa y borra el RUT igual", async () => {
    const s = montar("sinSenal");
    const ep = unEpisodio({ id: "ep-9" });
    await s.db.episodios.put(ep);
    await enviarIngresoRce(s, "c@x.cl", { cama: 1, rut: "12.345.678-5" }, ep);
    s.estado.respuesta = "otro";
    const avisos = await reintentarIngresosPendientes(s.db, (p) => enviarIngresoRce(s, p.autor, datosDePendiente(ep, p), ep));
    expect(avisos[0]).toMatchObject({ ok: false });
    expect(avisos[0]!.texto).toMatch(/otro paciente/);
    expect(await ingresosPendientes(s.db)).toHaveLength(0);
  });

  it("si el RCE está ocupado, el RUT no se pierde: espera, sin renovar el plazo, y entra después", async () => {
    const s = montar("ocupado");
    const ep = unEpisodio({ id: "ep-9" });
    await s.db.episodios.put(ep);
    const r = await enviarIngresoRce(s, "c@x.cl", { cama: 1, rut: "12.345.678-5" }, ep);
    expect(r).toMatchObject({ ok: false, espera: true });
    const antes = (await leerIngresoPendiente(s.db, "ep-9"))!.guardadoEn;
    const pasada = () => reintentarIngresosPendientes(s.db, (p) => enviarIngresoRce(s, p.autor, datosDePendiente(ep, p), ep));
    expect(await pasada()).toHaveLength(0);
    expect((await leerIngresoPendiente(s.db, "ep-9"))!.guardadoEn).toBe(antes);
    s.estado.respuesta = "ok";
    expect((await pasada())[0]).toMatchObject({ ok: true });
    expect(await ingresosPendientes(s.db)).toHaveLength(0);
  });

  it("a las 12 horas se borra el RUT y se avisa", async () => {
    const s = montar("sinSenal");
    const ep = unEpisodio({ id: "ep-9" });
    await s.db.episodios.put(ep);
    await enviarIngresoRce(s, "c@x.cl", { cama: 1, rut: "12.345.678-5" }, ep);
    const enviados = s.enviados.length;
    const avisos = await reintentarIngresosPendientes(s.db, (p) => enviarIngresoRce(s, p.autor, datosDePendiente(ep, p), ep), Date.now() + 12 * 3600 * 1000 + 1000);
    expect(avisos[0]!.texto).toMatch(/12 horas/);
    expect(s.enviados.length).toBe(enviados);
    expect(await ingresosPendientes(s.db)).toHaveLength(0);
  });

  it("si el paciente ya se fue de alta antes de que vuelva la señal, el RUT se borra sin mandarse", async () => {
    const s = montar("sinSenal");
    const ep = unEpisodio({ id: "ep-9" });
    await s.db.episodios.put(ep);
    await enviarIngresoRce(s, "c@x.cl", { cama: 1, rut: "12.345.678-5" }, ep);
    await s.db.episodios.put({ ...ep, activo: false });
    s.estado.respuesta = "ok";
    const antes = s.enviados.length;
    await reintentarIngresosPendientes(s.db, (p) => enviarIngresoRce(s, p.autor, datosDePendiente(ep, p), ep));
    expect(s.enviados.length).toBe(antes);
    expect(await ingresosPendientes(s.db)).toHaveLength(0);
  });

  it("un envío con señal (p. ej. «Completar en el RCE») borra lo que esperaba", async () => {
    const s = montar("sinSenal");
    const ep = unEpisodio({ id: "ep-9" });
    await s.db.episodios.put(ep);
    await enviarIngresoRce(s, "c@x.cl", { cama: 1, rut: "12.345.678-5" }, ep);
    s.estado.respuesta = "ok";
    await enviarIngresoRce(s, "c@x.cl", { cama: 1, rut: "12.345.678-5", nombre: "X" }, ep);
    expect(await ingresosPendientes(s.db)).toHaveLength(0);
  });
});
