import { describe, expect, it } from "vitest";
import { aplicarValoresRce, conAjustesRce, idsAnulados } from "./ajustes-rce";
import { controlParaRce } from "./para-rce";
import { sinAnulados } from "./eventos";
import { unControl, unEpisodio, unEvento, unaVentilacion } from "./fixtures";
import type { EventoClinico } from "./tipos";

const ajuste = (over: Record<string, unknown>, en = "2026-12-08T13:00:00.000Z"): EventoClinico =>
  unEvento({ tipo: "AJUSTE_RCE", motivo: "Duplicado", origen: "RCE", registradoEn: en, ...over } as never);

describe("lo editado por Coordinación en el PC llega al celular (8-dic-2026)", () => {
  it("un control anulado en el RCE deja de verse; restaurado, vuelve", () => {
    const a = unControl({ id: "c-1" }), b = unControl({ id: "c-2" });
    const anula = ajuste({ objeto: "control", objetoId: "c-1", accion: "ANULA" });
    expect(conAjustesRce([a, b], [anula]).map((c) => c.id)).toEqual(["c-2"]);
    const vuelve = ajuste({ objeto: "control", objetoId: "c-1", accion: "RESTAURA", motivo: "Restaurado" }, "2026-12-08T14:00:00.000Z");
    expect(conAjustesRce([a, b], [anula, vuelve]).map((c) => c.id)).toEqual(["c-1", "c-2"]);
  });

  it("un evento anulado en el celular y restaurado en el PC vuelve a contar; las marcas no se muestran", () => {
    const imt = unEvento({ id: "ev-i", tipo: "IMT", registradoEn: "2026-12-08T10:00:00.000Z" } as never);
    const anula = unEvento({ id: "ev-a", tipo: "ANULACION_EVENTO", anulaId: "ev-i", motivo: "no se hizo", registradoEn: "2026-12-08T11:00:00.000Z" } as never);
    expect(sinAnulados([imt, anula]).map((e) => e.id)).toEqual([]);
    const vuelve = ajuste({ id: "aj-1", objeto: "evento", objetoId: "ev-i", accion: "RESTAURA", motivo: "Restaurado" }, "2026-12-08T12:00:00.000Z");
    expect(sinAnulados([imt, anula, vuelve]).map((e) => e.id)).toEqual(["ev-i"]);
    expect(idsAnulados([imt, anula, vuelve]).has("ev-i")).toBe(false);
  });

  it("los valores corregidos reemplazan a los anotados (vale la última corrección)", () => {
    const c = unControl({ id: "c-1", fc: 400, spo2: 95, ventilacion: unaVentilacion({ modalidad: "ACVC", vtProgramado: 26, frProgramada: 450, peep: 8 }) });
    const r = conAjustesRce([c], [
      ajuste({ objeto: "control", objetoId: "c-1", accion: "VALORES", valores: { KAP_FC: 90, VENT_VT: 450 } }),
      ajuste({ objeto: "control", objetoId: "c-1", accion: "VALORES", valores: { KAP_FC: 92, VENT_FR: 18 } }, "2026-12-08T14:00:00.000Z")
    ])[0]!;
    expect(r.fc).toBe(92);
    expect(r.ventilacion.vtProgramado).toBe(450);
    expect(r.spo2).toBe(95);
    expect(c.fc).toBe(400);   // el original no se toca
  });

  it("ida y vuelta: lo corregido con los nombres del RCE vuelve a salir igual hacia el RCE", () => {
    const ep = unEpisodio();
    const base = unControl({ ventilacion: unaVentilacion({ modalidad: "CPAP_PS", peep: 8, presion: 10, fio2: 40, vtEspirado: 400, frTotal: 20 }) });
    const v = { KAP_FC: 88, KAP_PAS: 120, KAP_PAD: 60, VENT_SPO2: 96, SED_SAS: 3, VENT_VT: 420, VENT_FR: 22, VENT_PEEP: 10, VENT_PS: 12, VENT_FIO2: 35, RESP_SECR_QTY: "moderada", VENT_MODO: "ACVC" };
    const d = controlParaRce(aplicarValoresRce(base, v), ep)!.datos;
    expect(d).toMatchObject({ KAP_FC: 88, KAP_PAS: 120, KAP_PAD: 60, VENT_SPO2: 96, SED_SAS: 3, VENT_FIO2: 35, VENT_PEEP: 10, VENT_MODO: "ACVC", RESP_SECR_QTY: "moderada", VENT_VT: 420 });
  });

  it("VNI: EPAP e IPAP vuelven a la PEEP y la presión del celular; «auto» es tose y deglute", () => {
    const c = unControl({ ventilacion: unaVentilacion({ modalidad: "VNI_ST", peep: 6, presion: 12 }) });
    const r = aplicarValoresRce(c, { VENT_EPAP: 8, VENT_IPAP: 14, RESP_SECR_QTY: "auto" });
    expect(r.ventilacion.peep).toBe(8);
    expect(r.ventilacion.presion).toBe(14);
    expect(r.kineResp.cantidad).toBe("TOSE_DEGLUTE");
  });

  it("un dato borrado en el PC queda vacío; un nombre desconocido no rompe nada", () => {
    const c = unControl({ fc: 80 });
    const r = aplicarValoresRce(c, { KAP_FC: null, NO_EXISTE: 5 });
    expect(r.fc).toBeNull();
  });
});
