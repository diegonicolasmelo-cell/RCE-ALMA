import { describe, expect, it } from "vitest";
import { derivarClave } from "./cifrado";
import { ID_VERIFICACION, cifrarIdentidad, crearReferenciaVerificacion, descifrarIdentidad, referenciaCorresponde, soloEpisodios } from "./referencias";
import { asegurarPayloadSinIdentidad, contieneDatoIdentificable } from "./sanitizar";

const clave = (p: string) => derivarClave(p, 1000);
const identidad = { episodioId: "ep-1", nombre: "Rojas, Pedro", rut: "12345678-5", ficha: null, edad: 64, diagnostico: "Neumonía grave" };

describe("referencias cifradas (identidad en la nube)", () => {
  it("ida y vuelta: con la clave se recupera nombre y RUT", async () => {
    const k = await clave("contraseña-de-la-unidad");
    const ref = await cifrarIdentidad(k, identidad, new Date("2026-11-04T12:00:00Z"));
    expect(await descifrarIdentidad(k, ref)).toEqual(identidad);
  });

  it("lo que sale a la nube es un bloque ilegible con llaves neutras: ni nombre ni RUT ni encabezados que los delaten", async () => {
    const k = await clave("contraseña-de-la-unidad");
    const ref = await cifrarIdentidad(k, identidad, new Date());
    expect(Object.keys(ref).sort()).toEqual(["dato", "episodioId", "registradoEn"]);
    // Todo lo que va en claro (llaves y demás campos). El bloque se revisa aparte: es base64
    // al azar y cerca de 1 de cada 90 trae «rut» por casualidad.
    expect(JSON.stringify({ ...ref, dato: "" })).not.toMatch(/Rojas|Pedro|12345678|nombre|rut/i);
    // El bloque tiene forma de cifrado: un JSON en claro trae llaves y comillas que base64 no admite.
    expect(ref.dato).toMatch(/^v1\.[A-Za-z0-9+/]{16}\.[A-Za-z0-9+/]+={0,2}$/);
    // Y no es el texto claro solo codificado. Aquí se buscan valores y llaves completos, que el azar no produce.
    const [, ...partes] = ref.dato.split(".");
    const decodificado = partes.map((p) => new TextDecoder().decode(Uint8Array.from(atob(p), (c) => c.charCodeAt(0)))).join("");
    expect(decodificado).not.toMatch(/Rojas|Pedro|12345678|"nombre"|"rut"|Neumonía/);
    expect(contieneDatoIdentificable(ref)).toEqual([]);
    expect(() => asegurarPayloadSinIdentidad(ref)).not.toThrow();
  });

  it("sin la clave correcta no se puede leer", async () => {
    const ref = await cifrarIdentidad(await clave("contraseña-de-la-unidad"), identidad, new Date());
    expect(await descifrarIdentidad(await clave("otra-contraseña-cualquiera"), ref)).toBeNull();
  });

  it("la fila de verificación detecta la contraseña equivocada y no cuenta como paciente", async () => {
    const buena = await clave("contraseña-de-la-unidad");
    const v = await crearReferenciaVerificacion(buena, new Date());
    expect(v.episodioId).toBe(ID_VERIFICACION);
    expect(await referenciaCorresponde(buena, v)).toBe(true);
    expect(await referenciaCorresponde(await clave("contraseña-equivocada"), v)).toBe(false);
    const p = await cifrarIdentidad(buena, identidad, new Date());
    expect(soloEpisodios([v, p])).toEqual([p]);
  });
});
