import { describe, expect, it } from "vitest";
import { CLAVE_CONEXION, armarEnlace, borrarConexion, leerConexion } from "./conexion";
import { almacenMemoria } from "./prueba-falsa";

describe("leerConexion", () => {
  it("toma u y a del enlace #config, la guarda con prefijo y limpia la barra", () => {
    const almacen = almacenMemoria();
    let limpio: string | null = null;
    const url = "https://script.google.com/macros/s/ABC/exec";
    const c = leerConexion({
      hash: `#config?u=${encodeURIComponent(url)}&a=llave-1`,
      almacen,
      limpiarHash: (h) => (limpio = h)
    });
    expect(c).toEqual({ url, llave: "llave-1" });
    expect(CLAVE_CONEXION.startsWith("kaptus-tens:")).toBe(true);
    expect(JSON.parse(almacen.getItem(CLAVE_CONEXION) ?? "null")).toEqual({ url, llave: "llave-1" });
    expect(limpio).toBe("");
  });

  it("sin enlace usa lo guardado; sin nada devuelve null", () => {
    const almacen = almacenMemoria();
    expect(leerConexion({ hash: "", almacen })).toBeNull();
    almacen.setItem(CLAVE_CONEXION, JSON.stringify({ url: "http://localhost:8791", llave: "ensayo" }));
    expect(leerConexion({ hash: "", almacen })).toEqual({ url: "http://localhost:8791", llave: "ensayo" });
    borrarConexion(almacen);
    expect(leerConexion({ hash: "", almacen })).toBeNull();
  });

  it("el enlace nuevo reemplaza al guardado; uno incompleto o con url rara se ignora", () => {
    const almacen = almacenMemoria();
    almacen.setItem(CLAVE_CONEXION, JSON.stringify({ url: "https://viejo.test", llave: "v" }));
    expect(leerConexion({ hash: "#config?u=https%3A%2F%2Fnuevo.test&a=n", almacen })).toEqual({ url: "https://nuevo.test", llave: "n" });
    expect(leerConexion({ hash: "#config?u=https%3A%2F%2Fotro.test", almacen })).toEqual({ url: "https://nuevo.test", llave: "n" });
    expect(leerConexion({ hash: "#config?u=javascript%3Aalert(1)&a=x", almacen })).toEqual({ url: "https://nuevo.test", llave: "n" });
  });

  it("no usa la clave de upc-pulse", () => {
    const almacen = almacenMemoria();
    leerConexion({ hash: "#config?u=https%3A%2F%2Fs.test&a=k", almacen });
    expect([...almacen.datos.keys()].every((k) => k.startsWith("kaptus-tens:"))).toBe(true);
  });
});

describe("armarEnlace", () => {
  it("arma un enlace que leerConexion vuelve a leer igual, aunque la llave tenga signos", () => {
    const c = { url: "https://script.google.com/macros/s/ABC/exec", llave: "k+1/2=&#x" };
    const enlace = armarEnlace("https://sitio.test/app/tens/#algo-viejo", c);
    expect(enlace).not.toBeNull();
    expect(enlace!.startsWith("https://sitio.test/app/tens/#config?u=")).toBe(true);
    const hash = enlace!.slice(enlace!.indexOf("#"));
    expect(leerConexion({ hash, almacen: almacenMemoria(), limpiarHash: () => undefined })).toEqual(c);
  });

  it("no arma nada si falta la llave o una dirección no es http(s)", () => {
    expect(armarEnlace("https://sitio.test/tens/", { url: "https://s.test/exec", llave: " " })).toBeNull();
    expect(armarEnlace("https://sitio.test/tens/", { url: "javascript:alert(1)", llave: "k" })).toBeNull();
    expect(armarEnlace("sitio", { url: "https://s.test/exec", llave: "k" })).toBeNull();
  });
});
