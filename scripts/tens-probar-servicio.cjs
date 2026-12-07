/**
 * Prueba de humo del servicio de Kaptus TENS ya montado en Apps Script.
 *
 *   TENS_URL=<direccion /exec> TENS_LLAVE=<llave de la unidad> npm run tens:probar
 *
 * No entra con ningun PIN, no crea registros y no muestra la llave. Comprueba tres cosas:
 *   1. con una llave equivocada el servicio responde LLAVE;
 *   2. con la llave buena y una accion que no existe responde ACCION;
 *   3. con la llave buena y una sesion inventada, `sincronizar` responde SESION.
 * Si las tres salen bien, el servicio esta publicado, la llave es la correcta y el
 * pegamento con la planilla contesta. Sale con codigo distinto de cero si algo falla.
 */
const url = (process.env.TENS_URL || "").trim();
const llave = (process.env.TENS_LLAVE || "").trim();

if (!/^https:\/\/\S+$/.test(url) || llave === "") {
  console.error("Faltan TENS_URL (https://…/exec) y TENS_LLAVE en el entorno. No las escribas en el chat ni en un archivo del repositorio.");
  process.exit(2);
}

async function pedir(cuerpo) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "text/plain;charset=utf-8" },
    body: JSON.stringify(cuerpo),
    redirect: "follow"
  });
  const texto = await r.text();
  try {
    return JSON.parse(texto);
  } catch {
    return { ok: false, error: `RESPUESTA_NO_JSON (HTTP ${r.status})` };
  }
}

const pasos = [
  ["llave equivocada → LLAVE", { llave: "no-es-la-llave", accion: "sincronizar", sesion: "x", registros: [], desde: null }, "LLAVE"],
  ["llave buena, acción inexistente → ACCION", { llave, accion: "no-existe" }, "ACCION"],
  ["llave buena, sesión inventada → SESION", { llave, accion: "sincronizar", sesion: "sesion-inventada", registros: [], desde: null }, "SESION"]
];

(async () => {
  let fallas = 0;
  for (const [nombre, cuerpo, esperado] of pasos) {
    let visto;
    try {
      const r = await pedir(cuerpo);
      visto = r && r.ok === false ? String(r.error) : "ok:true (no se esperaba)";
    } catch (e) {
      visto = "RED";
    }
    const bien = visto === esperado;
    if (!bien) fallas++;
    console.log(`${bien ? "OK   " : "FALLA"} ${nombre}${bien ? "" : ` · respondió ${visto}`}`);
  }
  console.log(fallas === 0 ? "\nEl servicio responde y la llave es la correcta." : `\n${fallas} de ${pasos.length} pasos fallaron.`);
  process.exit(fallas === 0 ? 0 : 1);
})();
