/**
 * Vigía externo de Kaptus: lógica pura (sin UrlFetchApp, SpreadsheetApp ni reloj).
 *
 * Recibe el estado anterior, el resultado de una sonda y la hora actual como texto ISO, y devuelve el
 * estado nuevo y, si corresponde, un evento. Se prueba en Node (src/kaptus-vigia/vigia.test.ts).
 *
 * Reglas:
 *  - Una sonda es buena solo si `ok === true`. Cualquier otra cosa (ok:false, 200 sin ok:true, 503,
 *    timeout o error de red) cuenta como fallida.
 *  - Sin estado anterior se arranca ARRIBA: una primera sonda fallida solo suma `fallosSeguidos`.
 *  - Se declara CAIDA a la 2.ª fallida seguida (cada 5 min); el inicio es la hora de la 1.ª fallida.
 *  - La VUELTA es a la primera sonda buena estando ABAJO.
 *  - Aparte de las caidas, la bitacora (`bitacora` de /salud): con el servidor arriba puede decir "repuesto" (la normal
 *    esta rota: los cambios se guardan, pero se anotan en la de repuesto), "por_traspasar" (la normal ya anda; quedan
 *    anotaciones por devolver) o "sin_repuesto" (la normal anda; la de repuesto no). Avisa al cambiar, una vez, y otra
 *    cuando vuelve a "ok". Solo un "ok" dice que volvio: una sonda fallida, null o un valor desconocido no dicen nada y
 *    se conserva lo ultimo que se supo. Con "falla" el servidor responde 503 y sale por el aviso de caida.
 */

var VIGIA_FALLOS_PARA_CAIDA = 2;

function vigiaEvaluar(anterior, sonda, ahora) {
  var previo = anterior || { estado: "ARRIBA", desde: ahora, fallosSeguidos: 0 };
  var fallida = !(sonda && sonda.ok === true);

  if (previo.estado === "ABAJO") {
    if (fallida) {
      return {
        estado: "ABAJO",
        desde: previo.desde,
        fallosSeguidos: previo.fallosSeguidos + 1,
        evento: null
      };
    }
    var minutos = Math.round((Date.parse(ahora) - Date.parse(previo.desde)) / 60000);
    return {
      estado: "ARRIBA",
      desde: ahora,
      fallosSeguidos: 0,
      evento: { tipo: "VUELTA", inicio: previo.desde, fin: ahora, minutos: minutos }
    };
  }

  // ARRIBA
  if (!fallida) {
    return {
      estado: "ARRIBA",
      desde: previo.fallosSeguidos === 0 ? previo.desde : ahora,
      fallosSeguidos: 0,
      evento: null
    };
  }
  var fallos = previo.fallosSeguidos + 1;
  // `desde` guarda la hora de la primera fallida de la racha mientras sigue ARRIBA.
  var inicio = previo.fallosSeguidos === 0 ? ahora : previo.desde;
  if (fallos >= VIGIA_FALLOS_PARA_CAIDA) {
    return {
      estado: "ABAJO",
      desde: inicio,
      fallosSeguidos: fallos,
      evento: { tipo: "CAIDA", inicio: inicio, fin: null, minutos: null }
    };
  }
  return { estado: "ARRIBA", desde: inicio, fallosSeguidos: fallos, evento: null };
}

var VIGIA_BITACORA = ["ok", "repuesto", "por_traspasar", "sin_repuesto"];
var VIGIA_LIMITE_LENTO_MS = 20000;
var VIGIA_MOTIVO_LARGO = 120;

/**
 * Reduce una respuesta de /salud a la sonda {ok, ms, codigo, error}. Pura: no guarda el cuerpo.
 * `codigo` es null si no hubo respuesta (timeout o error de red; entonces `error` trae el motivo).
 * Es buena solo con HTTP 200, cuerpo JSON con `ok === true` y respuesta en 20 s o menos.
 */
function vigiaClasificar(codigo, cuerpoTexto, ms, error) {
  function corto(t) {
    return String(t).substring(0, VIGIA_MOTIVO_LARGO);
  }
  if (codigo === null || codigo === undefined) {
    return { ok: false, ms: ms, codigo: null, error: corto(error || "Sin respuesta") };
  }
  if (codigo !== 200) return { ok: false, ms: ms, codigo: codigo, error: "HTTP " + codigo };
  var okJson = false;
  var bitacora = null;
  try {
    var cuerpo = JSON.parse(cuerpoTexto);
    okJson = !!cuerpo && cuerpo.ok === true;
    if (okJson && VIGIA_BITACORA.indexOf(cuerpo.bitacora) >= 0) bitacora = cuerpo.bitacora;
  } catch (e) {
    okJson = false;
  }
  if (!okJson) return { ok: false, ms: ms, codigo: codigo, error: "200 sin ok:true" };
  if (ms > VIGIA_LIMITE_LENTO_MS) return { ok: false, ms: ms, codigo: codigo, error: "Lento (>20 s)" };
  return { ok: true, ms: ms, codigo: codigo, error: null, bitacora: bitacora };
}

/**
 * Cambio de la bitacora entre la ultima que se supo (`anterior`; sin ninguna, "ok") y esta sonda.
 * Devuelve {bitacora, evento}; `evento` es null o {tipo: "REPUESTO" | "POR_TRASPASAR" | "SIN_REPUESTO" | "BITACORA_OK"}.
 */
function vigiaEvaluarBitacora(anterior, sonda) {
  var previa = anterior || "ok";
  var ahora = sonda && sonda.ok === true && sonda.bitacora ? sonda.bitacora : previa;
  if (ahora === previa) return { bitacora: previa, evento: null };
  return { bitacora: ahora, evento: { tipo: ahora === "ok" ? "BITACORA_OK" : ahora.toUpperCase() } };
}
