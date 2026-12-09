/**
 * exportar_llaves_para_rce.gs — Paso 1 de la mudanza al RCE (5-dic-2026). Se pega en el proyecto de KAPTUS (no en
 * el RCE) y se corre una vez: copia las llaves del celular (huellas de la llave de la app y del PC, y la «pimienta»
 * de las contraseñas) a una hoja temporal «_llaves_para_rce» de esta planilla. La migración del RCE la lee y la BORRA.
 * Sin esto, los celulares tendrían que reconfigurarse y cada colega volver a crear su contraseña.
 */
function exportarLlavesParaRce() {
  var props = PropertiesService.getScriptProperties();
  var claves = ["APP_TOKEN_HASH", "APP_TOKEN", "STATION_TOKEN_HASH", "STATION_TOKEN", "PIN_PEPPER", "DATOS_EPOCA", "EPISODIOS_BORRADOS"];
  var libro = SpreadsheetApp.getActiveSpreadsheet();
  var h = libro.getSheetByName("_llaves_para_rce") || libro.insertSheet("_llaves_para_rce");
  h.clear();
  h.getRange(1, 1, claves.length, 2).setValues(claves.map(function (k) { return [k, props.getProperty(k) || ""]; }));
  h.hideSheet();
  Logger.log("Listo: " + claves.filter(function (k) { return props.getProperty(k); }).length + " llaves copiadas a la hoja oculta «_llaves_para_rce». Ahora corre movilMigrarCONFIRMAR() en el RCE.");
}
