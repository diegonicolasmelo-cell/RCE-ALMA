import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BaseLocal, guardarMeta, leerMeta } from "../datos/db";
import { leerPedido, olvidarPedido, recordarPedido } from "./codigoPedido";
import { CLAVE_CODIGO_PEDIDO } from "./ingreso";

const DESTINO = "https://django.inventado.test";
const MIN = 60_000;

describe("el pedido de código que recuerda el celular", () => {
  let db: BaseLocal;
  const pedido = (hace = 0) => ({ correo: "kine.dos@inventado.test", en: Date.now() - hace, destino: DESTINO });
  const guardado = () => leerMeta(db, CLAVE_CODIGO_PEDIDO);
  beforeEach(() => {
    db = new BaseLocal(`codigo-${Math.random()}`);
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  });
  afterEach(async () => { vi.useRealTimers(); await db.delete(); });
  const pasan = async (ms: number) => { vi.advanceTimersByTime(ms); vi.useRealTimers(); await new Promise((r) => setTimeout(r, 30)); };

  it("se lee mientras vale", async () => {
    await recordarPedido(db, pedido());
    expect((await leerPedido(db, DESTINO, ""))?.correo).toBe("kine.dos@inventado.test");
  });

  it("al vencer se borra solo, con la app abierta", async () => {
    await recordarPedido(db, pedido());
    await pasan(30 * MIN + 10);
    expect(await guardado()).toBeUndefined();
  });

  it("uno que venció con la app cerrada se borra al abrirla; uno vigente se borra cuando vence", async () => {
    await guardarMeta(db, CLAVE_CODIGO_PEDIDO, pedido(31 * MIN));
    expect(await leerPedido(db, DESTINO, "")).toBeNull();
    expect(await guardado()).toBeUndefined();
    await guardarMeta(db, CLAVE_CODIGO_PEDIDO, pedido(20 * MIN));
    expect(await leerPedido(db, DESTINO, "")).not.toBeNull();
    await pasan(10 * MIN + 10);
    expect(await guardado()).toBeUndefined();
  });

  it("el de otra persona o de otro servidor no se muestra, pero no se borra", async () => {
    await recordarPedido(db, pedido());
    expect(await leerPedido(db, DESTINO, "otra@inventado.test")).toBeNull();
    expect(await leerPedido(db, "https://otro.inventado.test", "")).toBeNull();
    expect(await guardado()).toBeDefined();
    await olvidarPedido(db);
    expect(await guardado()).toBeUndefined();
  });

  it("el reloj de un pedido anterior no borra el nuevo", async () => {
    await recordarPedido(db, pedido());
    vi.advanceTimersByTime(20 * MIN);
    await recordarPedido(db, pedido());
    await pasan(10 * MIN + 10);
    expect(await guardado()).toBeDefined();
  });
});
