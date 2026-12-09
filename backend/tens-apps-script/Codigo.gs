/**
 * Kaptus TENS · Pegamento con Google (Sheets, PropertiesService, LockService, Utilities, ScriptApp).
 *
 * Toda la lógica vive en Logica.gs (probada con vitest). Este archivo solo:
 *   - recibe los POST y responde JSON (doPost),
 *   - serializa las escrituras con LockService,
 *   - ofrece el «almacén» sobre las hojas de la planilla y las propiedades del script,
 *   - refresca la copia del censo cada minuto (disparador),
 *   - pone el menú «Kaptus TENS» para coordinación.
 *
 * Origen del censo (CONFIG.origenCenso):
 *   ENSAYO  (por defecto) la hoja CENSO_ENSAYO, datos ficticios.
 *   PUENTE  el puente de solo lectura (Censo.gs, proyecto aparte) que lee el RCE. Propiedades del
 *           script: PUENTE_URL y PUENTE_LLAVE (la llave de SOLO LECTURA del puente, no la del RCE).
 */

// ---------------------------------------------------------------------------
// HTTP
// ---------------------------------------------------------------------------

function doPost(e) {
  var cuerpo;
  try {
    cuerpo = JSON.parse(e.postData.contents);
  } catch (err) {
    return tensSalida({ ok: false, error: "FORMATO" });
  }
  var almacen = tensAlmacenHojas();
  var util = tensUtil();
  // La llave se revisa antes de tomar el candado: un pedido sin llave no hace esperar a nadie.
  if (!tensLlaveValida(cuerpo, almacen, util)) return tensSalida({ ok: false, error: "LLAVE" });
  var candado = LockService.getScriptLock();
  if (!candado.tryLock(10000)) return tensSalida({ ok: false, error: "OCUPADO_REINTENTAR" });
  try {
    return tensSalida(tensProcesar(cuerpo, almacen, new Date(), util));
  } catch (err) {
    console.error("Kaptus TENS doPost: " + err); // solo al registro del proyecto, nunca al cliente
    return tensSalida({ ok: false, error: "INTERNO" });
  } finally {
    candado.releaseLock();
  }
}

function tensSalida(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function tensUtil() {
  return {
    sha256: function (texto) {
      return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, String(texto), Utilities.Charset.UTF_8)
        .map(function (b) {
          var v = (b < 0 ? b + 256 : b).toString(16);
          return v.length === 1 ? "0" + v : v;
        })
        .join("");
    },
    uuid: function () {
      return Utilities.getUuid();
    }
  };
}

// ---------------------------------------------------------------------------
// Almacén sobre la planilla
// ---------------------------------------------------------------------------

/**
 * Cada hoja: fila 1 = encabezados (nombres de tensColumnas), resto = datos, todo como texto (formato
 * «@») para que Sheets no convierta fechas ISO ni identificadores. Al leer se convierte según el tipo
 * de la columna. Las columnas se ubican por su encabezado, no por su posición.
 */
function tensAlmacenHojas() {
  var libro = SpreadsheetApp.getActiveSpreadsheet();
  var columnas = tensColumnas();
  var props = PropertiesService.getScriptProperties();
  var memo = {};

  function hoja(nombre) {
    var h = libro.getSheetByName(nombre);
    if (!h) {
      h = libro.insertSheet(nombre);
      var cols = columnas[nombre].map(function (c) { return c[0]; });
      h.getRange(1, 1, 1, cols.length).setValues([cols]);
      h.setFrozenRows(1);
    }
    return h;
  }

  function tipos(nombre) {
    var t = {};
    (columnas[nombre] || []).forEach(function (c) { t[c[0]] = c[1]; });
    return t;
  }

  function aValor(celda, tipo) {
    if (celda instanceof Date) celda = celda.toISOString();
    if (celda === "" || celda === null || celda === undefined) return tipo === "b" ? false : null;
    if (tipo === "n") {
      var n = Number(celda);
      return isFinite(n) ? n : null;
    }
    if (tipo === "b") return celda === true || String(celda).toLowerCase() === "true";
    return String(celda);
  }

  function aCelda(v) {
    if (v === null || v === undefined) return "";
    var s = String(v);
    // Un texto que empieza con = + - @ Sheets lo toma como fórmula aunque la celda sea «@». El
    // apóstrofo lo deja como texto y getValues() lo devuelve sin él (obs, pertenencias, motivo).
    return /^[=+\-@]/.test(s) ? "'" + s : s;
  }

  function leer(nombre) {
    if (memo[nombre]) return JSON.parse(JSON.stringify(memo[nombre]));
    var h = libro.getSheetByName(nombre);
    if (!h || h.getLastRow() < 2) return (memo[nombre] = []).slice();
    var valores = h.getDataRange().getValues();
    var encabezado = valores[0].map(String);
    var t = tipos(nombre);
    var filas = [];
    for (var i = 1; i < valores.length; i++) {
      var o = {};
      var vacia = true;
      for (var j = 0; j < encabezado.length; j++) {
        if (!encabezado[j]) continue;
        if (valores[i][j] !== "") vacia = false;
        o[encabezado[j]] = aValor(valores[i][j], t[encabezado[j]] || "t");
      }
      if (!vacia) filas.push(o);
    }
    memo[nombre] = filas;
    return JSON.parse(JSON.stringify(filas));
  }

  function escribir(h, desdeFila, encabezado, filas) {
    if (!filas.length) return;
    var matriz = filas.map(function (o) { return encabezado.map(function (c) { return aCelda(o[c]); }); });
    h.getRange(desdeFila, 1, matriz.length, encabezado.length).setNumberFormat("@").setValues(matriz);
  }

  function encabezadoDe(h, nombre) {
    var ancho = Math.max(1, h.getLastColumn());
    var enc = h.getRange(1, 1, 1, ancho).getValues()[0].map(String).filter(function (c) { return c; });
    return enc.length ? enc : columnas[nombre].map(function (c) { return c[0]; });
  }

  return {
    leer: leer,
    agregar: function (nombre, filas) {
      if (!filas || !filas.length) return;
      var h = hoja(nombre);
      escribir(h, h.getLastRow() + 1, encabezadoDe(h, nombre), filas);
      delete memo[nombre];
    },
    reemplazar: function (nombre, filas) {
      var h = hoja(nombre);
      var cols = columnas[nombre].map(function (c) { return c[0]; });
      if (h.getLastRow() > 1) h.getRange(2, 1, h.getLastRow() - 1, Math.max(h.getLastColumn(), cols.length)).clearContent();
      h.getRange(1, 1, 1, cols.length).setValues([cols]);
      escribir(h, 2, cols, filas || []);
      delete memo[nombre];
    },
    prop: function (clave) {
      return props.getProperty(clave);
    },
    ponerProp: function (clave, valor) {
      props.setProperty(clave, String(valor));
    }
  };
}

/** Ejecuta fn con el candado del script; si no lo obtiene en 30 s, avisa y no hace nada. */
function tensConCandado(fn) {
  var candado = LockService.getScriptLock();
  if (!candado.tryLock(30000)) throw new Error("El servicio está ocupado; intenta de nuevo en un minuto.");
  try {
    return fn();
  } finally {
    candado.releaseLock();
  }
}

// ---------------------------------------------------------------------------
// Censo (disparador de un minuto)
// ---------------------------------------------------------------------------

function tensRefrescoPorReloj() {
  var almacen = tensAlmacenHojas();
  var origen = tensLeerConfig(almacen).origenCenso;
  if (origen === "PUENTE") {
    // Si el puente falla o responde algo raro, la copia y su hora se conservan (R18); queda el código.
    var censo = tensCensoDelPuente();
    var r2 = censo.ok ? tensConCandado(function () { return tensAplicarCensoPuente(almacen, censo); }) : censo;
    almacen.ponerProp("CENSO_ESTADO", r2.ok ? censo.estado : r2.error);
    almacen.ponerProp("CENSO_ESTADO_EN", new Date().toISOString());
    if (!r2.ok) console.warn("Kaptus TENS: censo no refrescado (" + r2.error + ").");
    return;
  }
  if (origen !== "ENSAYO") {
    console.warn("Kaptus TENS: origenCenso «" + origen + "» no existe; se usa ENSAYO o PUENTE.");
    return;
  }
  var r = tensConCandado(function () {
    return tensRefrescarCenso(almacen, new Date(), almacen.leer("CENSO_ENSAYO"));
  });
  if (!r.ok) console.warn("Kaptus TENS: censo no refrescado (" + r.error + ").");
}

/** Pide la copia limpia al puente. La llave del puente va solo en el cuerpo del POST. */
function tensCensoDelPuente() {
  var props = PropertiesService.getScriptProperties();
  var url = props.getProperty("PUENTE_URL");
  var llave = props.getProperty("PUENTE_LLAVE");
  if (!url || !llave) return { ok: false, error: "PUENTE_CONFIG" };
  var r;
  try {
    r = UrlFetchApp.fetch(url, {
      method: "post",
      contentType: "text/plain;charset=utf-8",
      payload: JSON.stringify({ llave: llave, accion: "censo" }),
      muteHttpExceptions: true,
      followRedirects: true
    });
  } catch (err) {
    return { ok: false, error: "RED" };
  }
  if (r.getResponseCode() !== 200) return { ok: false, error: "RED" };
  var cuerpo;
  try { cuerpo = JSON.parse(r.getContentText()); } catch (err) { return { ok: false, error: "FORMATO_CENSO" }; }
  return tensCensoDesdePuente(cuerpo);
}

// ---------------------------------------------------------------------------
// Menú de coordinación
// ---------------------------------------------------------------------------

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu("Kaptus TENS")
    .addItem("Preparar hojas", "tensMenuPreparar")
    .addItem("Crear llave de la unidad", "tensMenuCrearLlave")
    .addSeparator()
    .addItem("Activar persona (código)", "tensMenuActivar")
    .addItem("Desbloquear persona", "tensMenuDesbloquear")
    .addItem("Desactivar persona", "tensMenuDesactivar")
    .addSeparator()
    .addItem("Archivar egresados", "tensMenuArchivar")
    .addItem("Instalar refresco del censo (cada minuto)", "tensMenuDisparador")
    .addToUi();
}

function tensPreguntarCorreo(titulo) {
  var ui = SpreadsheetApp.getUi();
  var r = ui.prompt(titulo, "Correo de la persona (como está en DOTACION):", ui.ButtonSet.OK_CANCEL);
  if (r.getSelectedButton() !== ui.Button.OK) return null;
  var correo = r.getResponseText().trim();
  return correo || null;
}

/**
 * Crea las hojas que falten (hoy nueve, con PERTENENCIAS) con sus encabezados, la configuración por defecto y
 * la pimienta. Una hoja que ya existe no se toca: en una planilla montada, volver a correrlo solo agrega las nuevas.
 */
function tensMenuPreparar() {
  var almacen = tensAlmacenHojas();
  var libro = SpreadsheetApp.getActiveSpreadsheet();
  var columnas = tensColumnas();
  Object.keys(columnas).forEach(function (nombre) {
    if (!libro.getSheetByName(nombre)) almacen.reemplazar(nombre, []);
  });
  if (!almacen.leer("CONFIG").length) {
    var c = tensConfigPorDefecto();
    var filas = Object.keys(c).map(function (k) { return { clave: k, valor: c[k] }; });
    filas.push({ clave: "escritura", valor: "true" });
    filas.push({ clave: "origenCenso", valor: "ENSAYO" });
    almacen.reemplazar("CONFIG", filas);
  }
  if (!almacen.prop("PIMIENTA")) almacen.ponerProp("PIMIENTA", Utilities.getUuid() + Utilities.getUuid());
  SpreadsheetApp.getUi().alert("Hojas listas. Siguiente paso: «Crear llave de la unidad».");
}

/** Crea la llave de la unidad. Se muestra UNA vez; Google guarda solo su huella. */
function tensMenuCrearLlave() {
  var ui = SpreadsheetApp.getUi();
  var almacen = tensAlmacenHojas();
  if (almacen.prop("LLAVE_HASH")) {
    var r = ui.alert("Ya hay una llave", "Crear otra deja sin conexión a todos los teléfonos hasta que reciban el enlace nuevo. ¿Seguir?", ui.ButtonSet.YES_NO);
    if (r !== ui.Button.YES) return;
  }
  var llave = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, "");
  almacen.ponerProp("LLAVE_HASH", tensUtil().sha256(llave));
  tensAuditar(almacen, new Date(), Session.getEffectiveUser().getEmail(), "llave_creada", "");
  ui.alert("Llave de la unidad (cópiala ahora: no se vuelve a mostrar)", llave, ui.ButtonSet.OK);
}

function tensMenuActivar() {
  var correo = tensPreguntarCorreo("Código de activación");
  if (!correo) return;
  var codigo = tensConCandado(function () {
    return tensCodigoActivacion(tensAlmacenHojas(), correo, tensUtil(), new Date());
  });
  var ui = SpreadsheetApp.getUi();
  if (!codigo) ui.alert("No hay una persona activa con ese correo en DOTACION.");
  else ui.alert("Código para " + correo + " (un solo uso; entrégalo en persona)", codigo, ui.ButtonSet.OK);
}

function tensMenuDesbloquear() {
  var correo = tensPreguntarCorreo("Desbloquear persona");
  if (!correo) return;
  var ok = tensConCandado(function () { return tensDesbloquear(tensAlmacenHojas(), correo, new Date()); });
  SpreadsheetApp.getUi().alert(ok ? "Desbloqueada." : "No hay nadie con ese correo en DOTACION.");
}

function tensMenuDesactivar() {
  var correo = tensPreguntarCorreo("Desactivar persona");
  if (!correo) return;
  var ok = tensConCandado(function () { return tensDesactivar(tensAlmacenHojas(), correo, new Date()); });
  SpreadsheetApp.getUi().alert(ok ? "Desactivada; su sesión se cerró. Lo que anotó queda." : "No hay nadie con ese correo en DOTACION.");
}

function tensMenuArchivar() {
  var r = tensConCandado(function () { return tensArchivar(tensAlmacenHojas(), new Date()); });
  SpreadsheetApp.getUi().alert("Registros archivados: " + r.movidos + ".");
}

function tensMenuDisparador() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === "tensRefrescoPorReloj") ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger("tensRefrescoPorReloj").timeBased().everyMinutes(1).create();
  tensRefrescoPorReloj();
  var origen = tensLeerConfig(tensAlmacenHojas()).origenCenso;
  SpreadsheetApp.getUi().alert("Refresco del censo instalado: cada minuto, desde " +
    (origen === "PUENTE" ? "el puente del censo (PUENTE)." : "la hoja CENSO_ENSAYO."));
}
