/**
 * Vigía externo de Kaptus: capa de Apps Script (reloj, red, hojas, correo). La decisión vive en Logica.gs.
 *
 * Instalación (la detalla servidor/despliegue/GUION.md):
 *  - Proyecto de Apps Script ligado a una planilla; pegar Logica.gs, Vigia.gs y appsscript.json.
 *  - Propiedad del script URL_SALUD = https://<dominio>/salud  (público, sin llaves).
 *  - Ejecutar instalarDisparador() una vez y autorizar.
 *
 * Nada de lo que se guarda o se envía contiene datos de pacientes: solo hora, código HTTP, milisegundos y
 * un motivo corto.
 */

var VIGIA_HOJA_CAIDAS = "Caídas";
var VIGIA_HOJA_SONDAS = "Sondas";
var VIGIA_PROP_ESTADO = "ESTADO_VIGIA";
var VIGIA_DIAS_SONDAS = 90;
var VIGIA_MOTIVO_MAX = 120;

/** Disparador de 5 minutos. */
function vigiaSondear() {
  var props = PropertiesService.getScriptProperties();
  var url = props.getProperty("URL_SALUD");
  if (!url) throw new Error("Falta la propiedad URL_SALUD del script.");
  if (url.indexOf("https://") !== 0 || url.charAt(url.length - 1) === "/") {
    throw new Error("URL_SALUD debe ser https://<dominio>/salud, sin barra final (una redireccion cuenta como caida).");
  }
  var libro = SpreadsheetApp.getActiveSpreadsheet();
  if (!libro) throw new Error("El script debe crearse desde la planilla (Extensiones > Apps Script): no hay planilla activa.");

  var candado = LockService.getScriptLock();
  if (!candado.tryLock(5000)) {
    console.warn("Vigia: otra ejecucion tiene el candado; se omite esta.");
    return;
  }
  try {
    // El estado se lee con el candado tomado y se guarda al final: si el correo o las hojas fallan,
    // la proxima corrida vuelve a evaluar y reintenta el evento. El correo de la bitacora va aparte: si falla, se
    // reintenta solo ese, sin repetir el de la caida.
    var guardado = vigiaLeerEstado_(props);
    var ahora = new Date().toISOString();
    var sonda = vigiaSonda_(url);
    var resultado = vigiaEvaluar(guardado, sonda, ahora);
    var motivo = sonda.ok ? "" : vigiaMotivo_(sonda);
    var bitacora = vigiaEvaluarBitacora(guardado && guardado.bitacora, sonda);

    if (resultado.evento) {
      vigiaAvisar_(resultado.evento, motivo || (guardado && guardado.motivo) || "");
    }
    var bitacoraSabida = bitacora.bitacora;
    if (bitacora.evento) {
      try {
        vigiaAvisarBitacora_(bitacora.evento, ahora);
      } catch (e) {
        console.error("Vigia: no salio el correo de la bitacora; se reintenta en la proxima corrida.");
        bitacoraSabida = (guardado && guardado.bitacora) || null;
      }
    }
    vigiaRegistrarSonda_(libro, ahora, sonda, resultado);
    if (resultado.evento) vigiaRegistrarEvento_(libro, resultado.evento, guardado, motivo);

    props.setProperty(
      VIGIA_PROP_ESTADO,
      JSON.stringify({
        estado: resultado.estado,
        desde: resultado.desde,
        fallosSeguidos: resultado.fallosSeguidos,
        // Motivo de la ultima fallida; se limpia con una sonda buena (la VUELTA lo lee de `guardado`).
        motivo: motivo,
        bitacora: bitacoraSabida
      })
    );
  } finally {
    candado.releaseLock();
  }
}

/** Hace la sonda (red y reloj) y delega la decision en vigiaClasificar (Logica.gs). */
function vigiaSonda_(url) {
  var inicio = Date.now();
  try {
    // Sin `deadline`: UrlFetchApp no lo documenta; rige el limite del servicio y vigiaClasificar cuenta
    // como fallida toda respuesta de mas de 20 s.
    var resp = UrlFetchApp.fetch(url, { muteHttpExceptions: true, followRedirects: false });
    return vigiaClasificar(resp.getResponseCode(), resp.getContentText(), Date.now() - inicio, null);
  } catch (err) {
    return vigiaClasificar(null, null, Date.now() - inicio, String(err && err.message ? err.message : err));
  }
}

function vigiaMotivo_(sonda) {
  return String(sonda.error || "sin detalle").substring(0, VIGIA_MOTIVO_MAX);
}

function vigiaLeerEstado_(props) {
  var texto = props.getProperty(VIGIA_PROP_ESTADO);
  if (!texto) return null;
  try {
    return JSON.parse(texto);
  } catch (e) {
    console.warn("Vigia: estado guardado corrupto, se arranca ARRIBA.");
    return null;
  }
}

function vigiaHoja_(libro, nombre, encabezado) {
  var hoja = libro.getSheetByName(nombre);
  if (!hoja) {
    hoja = libro.insertSheet(nombre);
    hoja.appendRow(encabezado);
    hoja.setFrozenRows(1);
  }
  return hoja;
}

function vigiaRegistrarSonda_(libro, ahora, sonda, resultado) {
  var hoja = vigiaHoja_(libro, VIGIA_HOJA_SONDAS, ["hora", "ok", "codigo", "ms", "error", "estado"]);
  hoja.appendRow([ahora, sonda.ok, sonda.codigo, sonda.ms, sonda.error || "", resultado.estado]);
  vigiaRecortarSondas_(hoja);
}

/** Borra las filas de más de 90 días (la hoja crece por el final, así que son las primeras). */
function vigiaRecortarSondas_(hoja) {
  var corte = Date.now() - VIGIA_DIAS_SONDAS * 86400000;
  var n = hoja.getLastRow() - 1;
  if (n < 1) return;
  var horas = hoja.getRange(2, 1, n, 1).getValues();
  var viejas = 0;
  while (viejas < n && Date.parse(String(horas[viejas][0])) < corte) viejas++;
  if (viejas > 0) hoja.deleteRows(2, viejas);
}

/**
 * «Caídas»: una fila por caída (inicio, fin, minutos, motivo). La CAIDA agrega la fila con fin vacío; la
 * VUELTA completa la última fila abierta.
 */
function vigiaRegistrarEvento_(libro, evento, guardado, motivo) {
  var hoja = vigiaHoja_(libro, VIGIA_HOJA_CAIDAS, ["inicio", "fin", "minutos", "motivo"]);
  if (evento.tipo === "CAIDA") {
    hoja.appendRow([evento.inicio, "", "", motivo]);
    return;
  }
  var ultima = hoja.getLastRow();
  if (ultima >= 2 && hoja.getRange(ultima, 2).getValue() === "") {
    hoja.getRange(ultima, 2, 1, 2).setValues([[evento.fin, evento.minutos]]);
  } else {
    hoja.appendRow([evento.inicio, evento.fin, evento.minutos, (guardado && guardado.motivo) || ""]);
  }
}

/** Correo a quien instaló el vigía. Solo hora, minutos y motivo corto; sin datos de pacientes. */
function vigiaHoraLocal_(iso) {
  return Utilities.formatDate(new Date(iso), "America/Santiago", "dd-MM-yyyy HH:mm");
}

function vigiaAvisar_(evento, motivo) {
  var destino = Session.getEffectiveUser().getEmail();
  var asunto;
  var cuerpo;
  if (evento.tipo === "CAIDA") {
    asunto = "Kaptus: servicio caído";
    cuerpo =
      "El servicio no responde desde " + vigiaHoraLocal_(evento.inicio) + " (hora de Santiago). Motivo: " + (motivo || "sin detalle") + ".";
  } else {
    asunto = "Kaptus: servicio recuperado";
    cuerpo =
      "El servicio volvió a responder a las " + vigiaHoraLocal_(evento.fin) + " (hora de Santiago), tras " + evento.minutos + " min caído (cuenta desde la primera sonda fallida).";
  }
  MailApp.sendEmail(destino, asunto, cuerpo);
}

/** Correo cuando la bitacora pasa al repuesto, cuando falla el repuesto y cuando todo vuelve. Sin datos de pacientes. */
var VIGIA_TEXTOS_BITACORA = {
  REPUESTO: [
    "Kaptus: se está usando la bitácora de repuesto",
    "El equipo puede seguir guardando: cada cambio queda con su anotación, pero en la bitácora de repuesto. Hay que " +
      "reparar la bitácora normal. Pasos: guion de despliegue, «Si /salud dice bitacora: repuesto»."
  ],
  POR_TRASPASAR: [
    "Kaptus: la bitácora normal anda; quedan anotaciones por devolver",
    "No hay nada que reparar por ahora: las anotaciones que quedaron en la bitácora de repuesto vuelven solas, en unos " +
      "minutos, y llega otro correo. Si en una hora no llega, mirar el guion de despliegue, «Si /salud dice bitacora: " +
      "por_traspasar»."
  ],
  SIN_REPUESTO: [
    "Kaptus: la bitácora de repuesto no funciona",
    "Hoy se puede guardar, pero si falla la bitácora normal nadie podrá. Mientras tanto, los egresos hechos en el " +
      "celular esperan en la cola, sin perderse. Pasos: guion de despliegue, «Si /salud dice " +
      "bitacora: repuesto»."
  ],
  BITACORA_OK: ["Kaptus: la bitácora volvió a la normalidad", "La bitácora normal anda y no queda nada en la de repuesto."]
};

function vigiaAvisarBitacora_(evento, ahora) {
  var textos = VIGIA_TEXTOS_BITACORA[evento.tipo];
  MailApp.sendEmail(
    Session.getEffectiveUser().getEmail(),
    textos[0],
    textos[1] + " Visto a las " + vigiaHoraLocal_(ahora) + " (hora de Santiago)."
  );
}

/** Crea el disparador de 5 minutos, sin duplicarlo. Se ejecuta una vez a mano. */
function instalarDisparador() {
  var existentes = ScriptApp.getProjectTriggers();
  for (var i = 0; i < existentes.length; i++) {
    if (existentes[i].getHandlerFunction() === "vigiaSondear") return;
  }
  ScriptApp.newTrigger("vigiaSondear").timeBased().everyMinutes(5).create();
}
