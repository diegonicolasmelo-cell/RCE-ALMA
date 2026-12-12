import { beforeEach, describe, expect, it } from "vitest";
import { crearApiRemota } from "./api";
import { olvidarMudanza, useMudanza } from "./mudanza";
import { textoErrorSync } from "./sync";

const ENLACE = "https://ejemplo.github.io/kaptus/#config?u=https%3A%2F%2Fscript.google.com%2Fmacros%2Fs%2FNUEVO%2Fexec&a=LLAVE";
const mudado = { ok: false, error: "SERVIDOR_MUDADO", enlace: ENLACE };

describe("baja del servidor antiguo", () => {
  beforeEach(() => olvidarMudanza());

  it("el servidor antiguo responde SERVIDOR_MUDADO: la app anota el enlace (también en el login)", async () => {
    const api = crearApiRemota({ post: async () => mudado, get: async () => mudado }, { appToken: "x", stationToken: null });
    const r = await api.login("a@b", "1234");
    expect(r.ok).toBe(false);
    expect(useMudanza.getState().enlace).toBe(ENLACE);
  });

  it("la lectura también lo anota, y una respuesta buena del servidor nuevo lo olvida", async () => {
    let respuesta: Record<string, unknown> = mudado;
    const api = crearApiRemota({ post: async () => respuesta, get: async () => respuesta }, { appToken: "x", stationToken: null });
    await api.leer(null);
    expect(useMudanza.getState().enlace).toBe(ENLACE);
    respuesta = { ok: true, episodios: [], controles: [], eventos: [], apk: [], servidorEn: "" };
    await api.leer(null);
    expect(useMudanza.getState().enlace).toBeNull();
  });

  it("el error se explica en palabras", () => {
    expect(textoErrorSync("SERVIDOR_MUDADO")).toMatch(/Cambiar ahora/);
  });
});
