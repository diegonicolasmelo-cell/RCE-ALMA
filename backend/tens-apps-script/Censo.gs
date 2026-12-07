/**
 * Kaptus TENS · Puente del censo (capa 2 de 3).
 *
 * Proyecto de Apps Script INDEPENDIENTE (no ligado a ninguna planilla), PRIVADO: no se comparte con
 * nadie. Lleva dos archivos: Logica.gs (las reglas, probadas con vitest) y este.
 *
 *   capa 1  RCE-KINE (de Diego): su planilla y su llave. No se le pide ningún cambio.
 *   capa 2  ESTE puente: lee el RCE por PLANILLA o por LLAVE, guarda SOLO la copia limpia del censo
 *           (pid, cama, ingreso, sexo, rango de edad), su hora y el último código de estado, y la sirve
 *           con una llave de SOLO LECTURA propia. No escribe en el RCE ni en ninguna planilla.
 *   capa 3  el servicio de TENS (Codigo.gs, CONFIG.origenCenso = PUENTE) pide la copia cada minuto.
 *
 * Propiedades del script (Configuración del proyecto → Propiedades del script):
 *   ORIGEN            PLANILLA o LLAVE
 *   RCE_PLANILLA_ID   (PLANILLA) id de la planilla del RCE; la cuenta que corre el puente debe poder abrirla
 *   RCE_URL, RCE_LLAVE (LLAVE) URL /exec del RCE y la llave de la app del celular del RCE
 *   RCE_CAMAS         opcional, camas reales de la unidad (por defecto 18; las de más arriba son de prueba)
 *   RCE_ZONA          opcional, zona del RCE (por defecto America/Santiago, su CONFIG.TIMEZONE)
 *   LECTURA_LLAVE_HASH la huella de la llave de solo lectura (la pone nuevaLlaveLectura)
 * Las escribe el puente: CENSO_FILAS, CENSO_EN, ESTADO, ESTADO_EN, ULTIMA_CONSULTA.
 *
 * La llave del RCE viaja solo en el cuerpo del POST al RCE: nunca en una URL, nunca en un registro,
 * nunca en una respuesta.
 */

// ---------------------------------------------------------------------------
// Web: la única acción es leer la copia limpia
// ---------------------------------------------------------------------------

function doPost(e) {
  var cuerpo = null;
  try {
    cuerpo = JSON.parse(e.postData.contents);
  } catch (err) {
    cuerpo = null;
  }
  var r = tensPuenteAtender(cuerpo, censoAlmacen(), censoUtil());
  return ContentService.createTextOutput(JSON.stringify(r)).setMimeType(ContentService.MimeType.JSON);
}

// ---------------------------------------------------------------------------
// Disparador por tiempo (cada 1 minuto)
// ---------------------------------------------------------------------------

function refrescarCenso() {
  var props = PropertiesService.getScriptProperties();
  var candado = LockService.getScriptLock();
  if (!candado.tryLock(20000)) return;
  try {
    var ahora = new Date();
    var origen = String(props.getProperty("ORIGEN") || "").trim().toUpperCase();
    // En LLAVE cada consulta deja una fila en la auditoría del RCE: no más de una cada 2 minutos.
    if (!tensPuenteToca(origen, props.getProperty("ULTIMA_CONSULTA"), ahora)) return;
    props.setProperty("ULTIMA_CONSULTA", ahora.toISOString());
    var resultado;
    try {
      if (origen === "PLANILLA") resultado = censoDesdePlanilla(props);
      else if (origen === "LLAVE") resultado = censoDesdeLlave(props);
      else resultado = { ok: false, error: "ORIGEN" };
    } catch (err) {
      resultado = { ok: false, error: censoCodigoExcepcion(err) };
    }
    var g = tensPuenteGuardar(censoAlmacen(), ahora, resultado);
    if (!g.ok) console.warn("Puente del censo: copia conservada (" + g.error + ").");
  } finally {
    candado.releaseLock();
  }
}

/** Para ejecutar a mano desde el editor: informa solo conteos y el código de estado. */
function probarCenso() {
  var props = PropertiesService.getScriptProperties();
  props.deleteProperty("ULTIMA_CONSULTA"); // que la prueba consulte ya, aunque sea LLAVE
  refrescarCenso();
  var filas = [];
  try { filas = JSON.parse(props.getProperty("CENSO_FILAS") || "[]"); } catch (e) { filas = []; }
  Logger.log("Origen: " + (props.getProperty("ORIGEN") || "(sin ORIGEN)") +
    " · estado: " + (props.getProperty("ESTADO") || "-") + " a las " + (props.getProperty("ESTADO_EN") || "-") +
    " · camas ocupadas en la copia: " + filas.length +
    " · copia del " + (props.getProperty("CENSO_EN") || "(nunca)"));
}

/** Para ejecutar a mano: crea la llave de SOLO LECTURA del puente. Se muestra UNA vez; se guarda su huella. */
function nuevaLlaveLectura() {
  var llaveLectura = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, "");
  PropertiesService.getScriptProperties().setProperty("LECTURA_LLAVE_HASH", censoUtil().sha256(llaveLectura));
  Logger.log("Llave de solo lectura del puente (cópiala ahora a PUENTE_LLAVE del servicio de TENS; no se vuelve a mostrar): " + llaveLectura);
}

// ---------------------------------------------------------------------------
// Camino PLANILLA: hoja CAMAS_ESTADO del RCE, solo las columnas necesarias
// ---------------------------------------------------------------------------

function censoDesdePlanilla(props) {
  var id = props.getProperty("RCE_PLANILLA_ID");
  if (!id) return { ok: false, error: "CONFIG" };
  var hoja = SpreadsheetApp.openById(id).getSheetByName("CAMAS_ESTADO");
  if (!hoja) return { ok: false, error: "FORMATO_CENSO" };
  var ancho = hoja.getLastColumn();
  var alto = hoja.getLastRow();
  if (ancho < 1 || alto < 2) return { ok: false, error: "FORMATO_CENSO" };
  // Fila 1 = título, fila 2 = nombres de columna (v2/esquema.gs). Se ubican por nombre.
  var cabeza = hoja.getRange(1, 1, 2, ancho).getValues();
  var fe = cabeza[1].map(String).indexOf("ID_CAMA") >= 0 ? 1 : (cabeza[0].map(String).indexOf("ID_CAMA") >= 0 ? 0 : -1);
  if (fe < 0) return { ok: false, error: "FORMATO_CENSO" };
  var encabezado = cabeza[fe].map(function (x) { return String(x).trim(); });
  var desde = fe + 2;
  var n = alto - desde + 1;
  var nombres = [];
  var columnas = [];
  tensColumnasCamasRce().forEach(function (nombre) {
    var c = encabezado.indexOf(nombre);
    if (c < 0) return; // falta: la lógica lo nota y el refresco falla
    nombres.push(nombre);
    columnas.push(n > 0 ? hoja.getRange(desde, c + 1, n, 1).getValues() : []);
  });
  var matriz = [nombres];
  for (var i = 0; i < Math.max(0, n); i++) matriz.push(columnas.map(function (col) { return col[i][0]; }));
  return tensCensoDesdeHoja(matriz, censoZona(props), censoNumCamas(props));
}

// ---------------------------------------------------------------------------
// Camino LLAVE: acción «historias» del servicio del celular del RCE, de a 20 camas
// ---------------------------------------------------------------------------

function censoDesdeLlave(props) {
  var url = props.getProperty("RCE_URL");
  var llaveRce = props.getProperty("RCE_LLAVE");
  if (!url || !llaveRce) return { ok: false, error: "CONFIG" };
  var total = censoNumCamas(props);
  var camas = [];
  for (var c = 1; c <= total; c++) camas.push(c);
  var respuestas = [];
  for (var i = 0; i < camas.length; i += 20) {
    var r = UrlFetchApp.fetch(url, {
      method: "post",
      contentType: "text/plain;charset=utf-8",
      payload: JSON.stringify({ token: llaveRce, accion: "historias", camas: camas.slice(i, i + 20) }),
      muteHttpExceptions: true,
      followRedirects: true
    });
    if (r.getResponseCode() !== 200) return { ok: false, error: "RED" };
    var cuerpo;
    try { cuerpo = JSON.parse(r.getContentText()); } catch (e) { return { ok: false, error: "FORMATO_CENSO" }; }
    respuestas.push(cuerpo);
  }
  return tensCensoDesdeHistorias(respuestas, censoZona(props), camas);
}

// ---------------------------------------------------------------------------
// Utilidades
// ---------------------------------------------------------------------------

/** Almacén mínimo para la lógica: solo propiedades del script (la copia son ~18 filas). */
function censoAlmacen() {
  var props = PropertiesService.getScriptProperties();
  return {
    leer: function () { return []; },
    agregar: function () {},
    reemplazar: function () {},
    prop: function (clave) { return props.getProperty(clave); },
    ponerProp: function (clave, valor) { props.setProperty(clave, String(valor)); }
  };
}

function censoUtil() {
  return {
    sha256: function (texto) {
      return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, String(texto), Utilities.Charset.UTF_8)
        .map(function (b) {
          var v = (b < 0 ? b + 256 : b).toString(16);
          return v.length === 1 ? "0" + v : v;
        })
        .join("");
    },
    uuid: function () { return Utilities.getUuid(); }
  };
}

/** Desfase (minutos respecto de UTC) de la zona del RCE en cada instante: respeta el horario de verano. */
function censoZona(props) {
  var tz = props.getProperty("RCE_ZONA") || "America/Santiago";
  return function (ms) {
    var z = Utilities.formatDate(new Date(ms), tz, "Z"); // p. ej. "-0300"
    var signo = z.charAt(0) === "-" ? -1 : 1;
    return signo * (parseInt(z.substr(1, 2), 10) * 60 + parseInt(z.substr(3, 2), 10));
  };
}

function censoNumCamas(props) {
  var n = parseInt(props.getProperty("RCE_CAMAS") || "18", 10);
  return n >= 1 && n <= 40 ? n : 18;
}

/** Solo un código: el texto de una excepción no se guarda. */
function censoCodigoExcepcion(err) {
  var m = String((err && err.message) || err || "").toLowerCase();
  if (/permis|access|acceso|not found|no se encontr|autoriz/.test(m)) return "SIN_ACCESO";
  if (/address|dns|timeout|tiempo|unavailable|network|urlfetch/.test(m)) return "RED";
  return "ERROR";
}
