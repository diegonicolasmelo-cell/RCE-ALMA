import { describe, expect, it } from "vitest";
import { crearApiHttp } from "../datos/api";
import { unEpisodio } from "@core/fixtures";
import type { CamaCensoRce } from "@core/index";
import { VISTA_LIBRE, esElDeLaCama, pacienteDeEntrega, porCamaDe, textoSalvado, vistaDeIngreso } from "./pacienteALaVista";
import { textoNoGuardada } from "./EntregaCel";
import { textoIngresoRechazado } from "./ingresoRce";

/** El celular muestra a P1 en la cama 1 y el RCE ya tiene a P2 (todo inventado). */
const P1 = "pid-uno-0001", P2 = "pid-dos-0002";
const censo = (...c: CamaCensoRce[]) => porCamaDe(c);
const ep1 = unEpisodio({ id: "local-1", cama: "UCI-01", pidRce: P1 });
const sinVinculo = unEpisodio({ id: "local-1", cama: "UCI-01" });

describe("A quién se le escribe la historia", () => {
  it("el episodio vinculado y el censo de la misma lectura dicen lo mismo: ese paciente", () => {
    expect(pacienteDeEntrega(ep1, censo({ cama: 1, ocupada: true, pid: P1 }))).toEqual({ estado: "ok", pid: P1 });
    expect(pacienteDeEntrega(unEpisodio({ id: `rce-${P1}`, cama: "UCI-01" }), censo({ cama: 1, ocupada: true, pid: P1 }))).toEqual({ estado: "ok", pid: P1 });
  });
  it("la tarjeta es de P1 y la historia leída es de P2 (o al revés): no se edita ni se muestra", () => {
    expect(pacienteDeEntrega(ep1, censo({ cama: 1, ocupada: true, pid: P2 }))).toEqual({ estado: "otro" });
  });
  it("sin vínculo, el paciente del censo NO es el de la tarjeta hasta que alguien lo confirme, calce o no la hora", () => {
    for (const ingreso of ["2026-12-07 10:00", "2026-12-12 10:00"]) {
      const c: CamaCensoRce = { cama: 1, ocupada: true, pid: P2, ingreso };
      expect(pacienteDeEntrega(sinVinculo, censo(c))).toEqual({ estado: "confirmar", cama: c });
    }
  });
  it("sin vínculo y con la cama libre, el RCE aún no lo tiene; sin censo, no se sabe (o sigue la pregunta pendiente)", () => {
    expect(pacienteDeEntrega(sinVinculo, censo({ cama: 1, ocupada: false }))).toEqual({ estado: "sin-ingreso" });
    const duda: CamaCensoRce = { cama: 1, ocupada: true, pid: P2 };
    expect(pacienteDeEntrega(sinVinculo, censo(), duda)).toEqual({ estado: "confirmar", cama: duda });
    expect(pacienteDeEntrega(sinVinculo, censo({ cama: 1, ocupada: false }), duda)).toEqual({ estado: "sin-ingreso" });
    expect(pacienteDeEntrega(sinVinculo, censo())).toEqual({ estado: "desconocido" });
  });
  it("sin señal para leer el censo, o con la cama libre, vale el vínculo del episodio", () => {
    expect(pacienteDeEntrega(ep1, censo())).toEqual({ estado: "ok", pid: P1 });
    expect(pacienteDeEntrega(ep1, censo({ cama: 1, ocupada: false }))).toEqual({ estado: "ok", pid: P1 });
  });
});

describe("Lo que el ingreso dice que tenía a la vista", () => {
  it("episodio vinculado → su paciente, aunque el censo ya muestre a otro", () => {
    expect(vistaDeIngreso(ep1, censo({ cama: 1, ocupada: true, pid: P2 }))).toEqual({ pidVisto: P1 });
  });
  it("sin vínculo y cama ocupada en el RCE → hay que confirmar; libre o sin censo → «libre»", () => {
    const c: CamaCensoRce = { cama: 1, ocupada: true, pid: P2 };
    expect(vistaDeIngreso(sinVinculo, censo(c))).toEqual({ confirmar: c });
    expect(vistaDeIngreso(sinVinculo, censo({ cama: 1, ocupada: false }))).toEqual({ pidVisto: VISTA_LIBRE });
    expect(vistaDeIngreso(sinVinculo, censo())).toEqual({ pidVisto: VISTA_LIBRE });
  });
  it("nombre y RUT de la cama solo se precargan si son del paciente de la tarjeta", () => {
    expect(esElDeLaCama(ep1, censo({ cama: 1, ocupada: true, pid: P1 }))).toBe(true);
    expect(esElDeLaCama(ep1, censo({ cama: 1, ocupada: true, pid: P2 }))).toBe(false);
    expect(esElDeLaCama(sinVinculo, censo({ cama: 1, ocupada: true, pid: P2 }))).toBe(false);
    expect(esElDeLaCama(ep1, censo())).toBe(false);
  });
});

describe("Lo que viaja", () => {
  const cfg = { url: "https://ejemplo/exec", appToken: "APP", stationToken: null };
  const api = (cuerpos: Record<string, unknown>[]) => crearApiHttp(cfg, (async (_u: string, init: RequestInit) => {
    cuerpos.push(JSON.parse(String(init.body)));
    return new Response(JSON.stringify({ ok: true, cama: 1, texto: "x" }));
  }) as unknown as typeof fetch);
  it("guardarHistoria manda el pid; si no se sabe, no manda el campo", async () => {
    const c: Record<string, unknown>[] = [];
    await api(c).guardarHistoria("kine@inventado.test", 1, "Tos", P1);
    await api(c).guardarHistoria("kine@inventado.test", 1, "Tos", "");
    expect(c[0]).toMatchObject({ accion: "guardarHistoria", cama: 1, texto: "Tos", pid: P1 });
    expect(c[1]).not.toHaveProperty("pid");
  });
  it("ingresoRce manda pidVisto aparte de pid (el servidor de Diego cambia de regla si llega un pid)", async () => {
    const c: Record<string, unknown>[] = [];
    await api(c).ingresoRce("kine@inventado.test", { cama: 1, pidVisto: VISTA_LIBRE });
    expect(c[0]!["datos"]).toEqual({ cama: 1, pidVisto: "libre" });
  });
});

describe("Lo que se le dice al usuario", () => {
  it("la cama cambió de paciente: se entiende, con o sin el prefijo RCE_", () => {
    for (const e of ["OTRO_PACIENTE_EN_CAMA", "RCE_OTRO_PACIENTE_EN_CAMA"]) {
      expect(textoNoGuardada(e)).toMatch(/^En esa cama ahora hay otro paciente.*no se guardó.*sigue aquí/);
      expect(textoIngresoRechazado(e)).toMatch(/^En esa cama ahora hay otro paciente.*no se guardó/);
    }
    expect(textoNoGuardada("SIN_VINCULO")).toMatch(/a qué paciente.*sigue aquí/);
  });
  it("si la tarjeta desaparece mientras se escribe, el texto escrito se conserva; sin cambios no hay nada que salvar", () => {
    const b = { epId: "local-1", cama: "UCI-01", pid: P1, inicial: "Antes", texto: "Antes y algo más" };
    expect(textoSalvado(b, ["local-2"])).toBe("Antes y algo más");
    expect(textoSalvado(b, ["local-1"])).toBeNull();
    expect(textoSalvado({ ...b, texto: "Antes" }, [])).toBeNull();
    expect(textoSalvado({ ...b, texto: "  " }, [])).toBeNull();
    expect(textoSalvado(null, [])).toBeNull();
  });
});
