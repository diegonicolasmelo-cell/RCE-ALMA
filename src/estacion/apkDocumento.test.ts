import { describe, expect, it } from "vitest";
import { unEpisodio } from "@core/fixtures";
import { marcaLocalApk, nombreArchivoApk, runParaApk } from "./apkDocumento";

describe("respaldo de las hojas APK sin identidad (13-dic-2026)", () => {
  it("un paciente sin identidad tiene nombre de archivo propio (cama y episodio) y la casilla RUN en blanco", () => {
    const ep = unEpisodio({ id: "0f1e2d3c-aaaa-bbbb-cccc-000000000001", cama: "UCI-05" });
    expect(runParaApk(null)).toBe("");
    expect(nombreArchivoApk(ep, null)).toBe("APK UCI-05 0f1e2d3c");
  });

  it("la marca local distingue la hoja escrita sin RUN: si la identidad llega después, se vuelve a escribir", () => {
    const identidad = { episodioId: "ep-1", nombre: "Paciente de prueba", rut: "11111111-1", ficha: null };
    expect(marcaLocalApk("F1", identidad)).toBe("F1");
    expect(marcaLocalApk("F1", null)).not.toBe(marcaLocalApk("F1", identidad));
  });
});
