import { describe, expect, it } from "vitest";
import { claveBorrador, temaEfectivo, useApp } from "./store";
import { borradoresDeOtros, borradoresVigentes } from "./persistencia";
import { crearBorradorNuevoControl } from "@core/index";
import { unEpisodio } from "@core/fixtures";

describe("apariencia dia / noche", () => {
  it("en automatico sigue al turno", () => {
    expect(temaEfectivo("auto", "DIA")).toBe("light");
    expect(temaEfectivo("auto", "NOCHE")).toBe("dark");
  });
  it("la eleccion de la persona manda sobre el turno", () => {
    expect(temaEfectivo("dia", "NOCHE")).toBe("light");
    expect(temaEfectivo("noche", "DIA")).toBe("dark");
  });
});

describe("M2: borradores en un teléfono compartido", () => {
  const A = "kine.a@inventado.test";
  const B = "kine.b@inventado.test";
  const sesion = (rut: string) => useApp.setState({ sesion: { rut, nombre: "Inventada", rol: "KINE_CLINICO" } });
  const ep = unEpisodio();
  const base = (autor: string) => crearBorradorNuevoControl(ep, null, autor);
  const escribir = (autor: string, fc: string) => useApp.getState().editar(ep.id, base(autor), (b) => ({ ...b, fc }));
  const de = (autor: string) => useApp.getState().borradores[claveBorrador(ep.id, autor)];

  it("B no retoma ni firma el de A; el de A sigue ahí para A, aunque B guarde o descarte el suyo", () => {
    useApp.setState({ borradores: {}, editados: {} });
    sesion(A);
    escribir(A, "80");
    sesion(B);
    expect(de(B)).toBeUndefined();
    escribir(B, "99");
    expect(de(B)).toMatchObject({ rutAutor: B, fc: "99" });
    useApp.getState().irA("cama", ep.id);
    useApp.getState().descartar(ep.id);
    expect(de(B)).toBeUndefined();
    expect(de(A)).toMatchObject({ rutAutor: A, fc: "80" });
    expect(borradoresDeOtros(useApp.getState().borradores, B)).toEqual({ [claveBorrador(ep.id, A)]: de(A) });
  });

  it("uno guardado por la versión anterior (solo con el episodio) vuelve a su autor", () => {
    const vigentes = borradoresVigentes({ guardadoEn: 1000, borradores: { [ep.id]: base(A) } }, 2000);
    expect(Object.keys(vigentes)).toEqual([claveBorrador(ep.id, A)]);
  });
});
