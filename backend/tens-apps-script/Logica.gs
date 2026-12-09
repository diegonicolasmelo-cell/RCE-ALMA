/**
 * Kaptus TENS · Lógica del servicio.
 *
 * JavaScript puro: corre igual en Apps Script (V8) y en Node (evaluado con node:vm por las pruebas
 * y por el servidor de ensayo). No usa ningún global de Apps Script: todo lo que depende del
 * entorno llega por parámetro.
 *
 *   almacen: { leer(hoja) -> objetos[], agregar(hoja, objetos[]), reemplazar(hoja, objetos[]),
 *              prop(clave) -> texto|null, ponerProp(clave, texto) }
 *   ahora:   Date del servidor.
 *   util:    { sha256(texto) -> hex, uuid() -> texto }
 *
 * Propiedades que lee: LLAVE_HASH (sha256 de la llave de la unidad), PIMIENTA, CENSO_EN.
 * Nunca guarda ni registra un PIN, un código de activación, una sesión ni la llave en claro.
 * Nunca devuelve nombre, RUT, edad exacta ni diagnóstico de un paciente.
 *
 * Solo funciones de nivel superior (sin import/export ni variables globales).
 */

// ---------------------------------------------------------------------------
// Esquema y configuración
// ---------------------------------------------------------------------------

/** Columnas de cada hoja: [nombre, tipo] con tipo t = texto, n = número, b = sí/no. */
function tensColumnas() {
  var registro = [
    ["id", "t"], ["pid", "t"], ["cama", "n"], ["tipo", "t"], ["horaControl", "t"], ["tempC", "n"],
    ["clase", "t"], ["ml", "n"], ["noMedida", "t"], ["obs", "t"], ["autor", "t"], ["corrige", "t"],
    ["anulado", "b"], ["motivo", "t"], ["recibidoEn", "t"], ["revisar", "b"]
  ];
  return {
    REGISTROS: registro,
    ARCHIVO: registro.concat([["archivadoEn", "t"]]),
    CENSO: [["pid", "t"], ["cama", "n"], ["ingreso", "t"], ["sexo", "t"], ["rangoEdad", "t"], ["ocupando", "b"], ["vistoEn", "t"]],
    // Origen ficticio mientras no exista la consulta del RCE (P01). Imita lo que entregaría el RCE.
    CENSO_ENSAYO: [["pid", "t"], ["cama", "n"], ["ingreso", "t"], ["sexo", "t"], ["edad", "n"]],
    DOTACION: [
      ["correo", "t"], ["nombre", "t"], ["turno", "t"], ["rol", "t"], ["estado", "t"], ["sal", "t"],
      ["huella", "t"], ["fallos", "n"], ["bloqueada", "b"], ["codigoHuella", "t"]
    ],
    SESIONES: [["huella", "t"], ["correo", "t"], ["abierta", "t"], ["vence", "t"], ["equipo", "t"], ["cerrada", "t"]],
    CONFIG: [["clave", "t"], ["valor", "t"]],
    AUDITORIA: [["en", "t"], ["quien", "t"], ["accion", "t"], ["detalle", "t"]],
    // Pertenencias (R27–R35): una fila por versión de la lista o por la entrega al egreso. Solo se agregan.
    PERTENENCIAS: [
      ["id", "t"], ["pid", "t"], ["cama", "n"], ["version", "n"], ["tipo", "t"], ["texto", "t"], ["entrega", "t"],
      ["recibe", "t"], ["anticipada", "b"], ["cerrada", "b"], ["previo", "t"], ["autor", "t"], ["correo", "t"],
      ["escritoEn", "t"], ["en", "t"]
    ]
  };
}

function tensConfigPorDefecto() {
  return { horaDia: 8, horaNoche: 20, tempMin: 34, tempMax: 41, mlMax: 2000, minutosDoble: 30, minutosReloj: 5, horasAtras: 24 };
}

function tensClases() {
  return ["DIURESIS", "VOMITO", "DEPOSICION", "DRENAJE", "SNG", "OTRA"];
}

/** Rangos quinquenales del REM 28: los mismos de src/core/catalogos.ts. */
function tensRangosEdad() {
  return ["0–4", "5–9", "10–14", "15–19", "20–24", "25–29", "30–34", "35–39", "40–44",
    "45–49", "50–54", "55–59", "60–64", "65–69", "70–74", "75–79", "80 y más"];
}

function tensRangoEdad(edad) {
  if (typeof edad !== "number" || !isFinite(edad) || edad < 0) return "";
  var r = tensRangosEdad();
  return r[Math.min(r.length - 1, Math.floor(edad / 5))];
}

/** Hoja CONFIG (clave | valor) sobre los valores por defecto. */
function tensLeerConfig(almacen) {
  var config = tensConfigPorDefecto();
  var escritura = true;
  var origenCenso = "ENSAYO";
  var filas = almacen.leer("CONFIG") || [];
  for (var i = 0; i < filas.length; i++) {
    var clave = String(filas[i].clave === null || filas[i].clave === undefined ? "" : filas[i].clave).trim();
    var valor = filas[i].valor;
    var texto = valor === null || valor === undefined ? "" : String(valor).trim();
    if (Object.prototype.hasOwnProperty.call(config, clave)) {
      var n = Number(texto);
      if (texto !== "" && isFinite(n)) config[clave] = n;
    } else if (clave === "escritura") {
      escritura = !(valor === false || /^(false|no|0)$/i.test(texto));
    } else if (clave === "origenCenso" && texto) {
      origenCenso = texto.toUpperCase();
    }
  }
  return { config: config, escritura: escritura, origenCenso: origenCenso };
}

// ---------------------------------------------------------------------------
// Tiempo (mismas reglas que src/tens/core/tiempo.ts, en hora local)
// ---------------------------------------------------------------------------

function tensALas(f, h, diasAntes) {
  return new Date(f.getFullYear(), f.getMonth(), f.getDate() - (diasAntes || 0), h, 0, 0, 0);
}

function tensTurno(f, c) {
  var inicioDia = tensALas(f, c.horaDia);
  var inicioNoche = tensALas(f, c.horaNoche);
  if (f >= inicioDia && f < inicioNoche) return { tipo: "DIA", inicio: inicioDia, fin: inicioNoche };
  var inicio = f < inicioDia ? tensALas(f, c.horaNoche, 1) : inicioNoche;
  return { tipo: "NOCHE", inicio: inicio, fin: tensALas(inicio, c.horaDia, -1) };
}

function tensDiaBalance(f, c) {
  var inicioHoy = tensALas(f, c.horaDia);
  var inicio = f < inicioHoy ? tensALas(f, c.horaDia, 1) : inicioHoy;
  return { inicio: inicio, fin: tensALas(inicio, c.horaDia, -1) };
}

// ---------------------------------------------------------------------------
// Vigentes y totales (mismas reglas que src/tens/core/vigentes.ts y sumas.ts)
// ---------------------------------------------------------------------------

/** Entre dos correcciones del mismo registro: recibidoEn mayor (null = más nueva); empate, id mayor. */
function tensMasNuevo(a, b) {
  if (a.recibidoEn !== b.recibidoEn) {
    if (a.recibidoEn === null || a.recibidoEn === undefined) return a;
    if (b.recibidoEn === null || b.recibidoEn === undefined) return b;
    var ta = Date.parse(a.recibidoEn);
    var tb = Date.parse(b.recibidoEn);
    if (ta !== tb) return ta > tb ? a : b;
  }
  return a.id > b.id ? a : b;
}

/** Índices de una lista de registros: por id y los hijos (correcciones) de cada uno. */
function tensIndice(regs) {
  var porId = {};
  var orden = [];
  for (var i = 0; i < regs.length; i++) {
    if (!Object.prototype.hasOwnProperty.call(porId, regs[i].id)) orden.push(regs[i].id);
    porId[regs[i].id] = regs[i];
  }
  var hijos = {};
  var raices = [];
  for (var j = 0; j < orden.length; j++) {
    var r = porId[orden[j]];
    if (r.corrige !== null && r.corrige !== undefined && Object.prototype.hasOwnProperty.call(porId, r.corrige) && r.corrige !== r.id) {
      (hijos[r.corrige] = hijos[r.corrige] || []).push(r);
    } else {
      raices.push(r);
    }
  }
  return { porId: porId, hijos: hijos, raices: raices };
}

/** Último eslabón vigente de la cadena que parte en `raiz` (puede ser una anulación). */
function tensResolver(raiz, hijos) {
  var actual = raiz;
  var visto = {};
  visto[actual.id] = true;
  for (;;) {
    var candidatos = hijos[actual.id];
    if (!candidatos || !candidatos.length) break;
    var ganador = candidatos.reduce(tensMasNuevo);
    if (visto[ganador.id]) break;
    visto[ganador.id] = true;
    actual = ganador;
  }
  return actual;
}

function tensVigentes(regs) {
  var ix = tensIndice(regs);
  var salida = [];
  for (var i = 0; i < ix.raices.length; i++) {
    var v = tensResolver(ix.raices[i], ix.hijos);
    if (!v.anulado) salida.push(v);
  }
  return salida;
}

function tensSumaVacia() {
  var s = { ml: 0, porClase: {}, sinMedir: {} };
  var clases = tensClases();
  for (var i = 0; i < clases.length; i++) {
    s.porClase[clases[i]] = 0;
    s.sinMedir[clases[i]] = 0;
  }
  return s;
}

function tensAcumular(s, r) {
  if (tensClases().indexOf(r.clase) < 0) return;
  if (r.noMedida !== null && r.noMedida !== undefined && String(r.noMedida).trim() !== "") {
    s.sinMedir[r.clase] += 1;
    return;
  }
  if (typeof r.ml === "number" && Math.floor(r.ml) === r.ml && r.ml > 0) {
    s.ml += r.ml;
    s.porClase[r.clase] += r.ml;
  }
}

/** Totales de turno, día de balance y desde el ingreso de un paciente (R4–R7). */
function tensTotales(registros, paciente, ahora, config) {
  var c = tensConfigPorDefecto();
  for (var k in config || {}) if (Object.prototype.hasOwnProperty.call(c, k)) c[k] = config[k];
  var t = { turno: tensSumaVacia(), dia: tensSumaVacia(), ingreso: tensSumaVacia() };
  var turno = tensTurno(ahora, c);
  var dia = tensDiaBalance(ahora, c);
  var desdeIngreso = Date.parse(paciente.ingreso);
  var vig = tensVigentes(registros);
  for (var i = 0; i < vig.length; i++) {
    var r = vig[i];
    if (r.pid !== paciente.pid || r.tipo !== "PERDIDA") continue;
    var h = Date.parse(r.horaControl);
    if (!(h >= desdeIngreso)) continue;
    tensAcumular(t.ingreso, r);
    if (h >= dia.inicio.getTime() && h < dia.fin.getTime()) tensAcumular(t.dia, r);
    if (h >= turno.inicio.getTime() && h < turno.fin.getTime()) tensAcumular(t.turno, r);
  }
  return t;
}

// ---------------------------------------------------------------------------
// Utilidades
// ---------------------------------------------------------------------------

function tensError(codigo) {
  return { ok: false, error: codigo };
}

function tensNormalizarCorreo(c) {
  return typeof c === "string" ? c.trim().toLowerCase() : "";
}

function tensAuditar(almacen, ahora, quien, accion, detalle) {
  almacen.agregar("AUDITORIA", [{ en: ahora.toISOString(), quien: quien || "", accion: accion, detalle: detalle || "" }]);
}

function tensDesactivada(p) {
  return String(p.estado || "").trim().toUpperCase() === "DESACTIVADA";
}

function tensBuscarPersona(dotacion, correo) {
  for (var i = 0; i < dotacion.length; i++) {
    if (tensNormalizarCorreo(dotacion[i].correo) === correo && correo) return i;
  }
  return -1;
}

function tensHuellaPin(util, almacen, sal, pin) {
  return util.sha256(String(sal) + String(pin) + (almacen.prop("PIMIENTA") || ""));
}

function tensHuellaCodigo(util, almacen, codigo) {
  return util.sha256("codigo:" + String(codigo).trim().toUpperCase() + (almacen.prop("PIMIENTA") || ""));
}

/** Cierra todas las sesiones abiertas de una persona (R21). */
function tensCerrarSesiones(almacen, correo, cuando) {
  var sesiones = almacen.leer("SESIONES") || [];
  var cambio = false;
  for (var i = 0; i < sesiones.length; i++) {
    if (tensNormalizarCorreo(sesiones[i].correo) === correo && !sesiones[i].cerrada) {
      sesiones[i].cerrada = cuando;
      cambio = true;
    }
  }
  if (cambio) almacen.reemplazar("SESIONES", sesiones);
}

/** Suma un fallo; al quinto bloquea y cierra sus sesiones (R14, R21). Devuelve el error a responder. */
function tensFallo(almacen, dotacion, i, ahora, motivo) {
  var p = dotacion[i];
  p.fallos = (Number(p.fallos) || 0) + 1;
  var correo = tensNormalizarCorreo(p.correo);
  if (p.fallos >= 5) {
    p.bloqueada = true;
    almacen.reemplazar("DOTACION", dotacion);
    tensCerrarSesiones(almacen, correo, ahora.toISOString());
    tensAuditar(almacen, ahora, correo, "bloqueo", "5 intentos fallidos");
    return tensError("BLOQUEADA");
  }
  almacen.reemplazar("DOTACION", dotacion);
  tensAuditar(almacen, ahora, correo, "fallo", motivo);
  return tensError(motivo);
}

// ---------------------------------------------------------------------------
// Entrada HTTP
// ---------------------------------------------------------------------------

function tensLlaveValida(cuerpo, almacen, util) {
  var huella = almacen.prop("LLAVE_HASH");
  return Boolean(huella) && cuerpo !== null && typeof cuerpo === "object" &&
    typeof cuerpo.llave === "string" && cuerpo.llave !== "" && util.sha256(cuerpo.llave) === huella;
}

/** Punto de entrada: nunca lanza ni devuelve detalles internos. */
function tensProcesar(cuerpo, almacen, ahora, util) {
  try {
    if (!tensLlaveValida(cuerpo, almacen, util)) return tensError("LLAVE");
    switch (cuerpo.accion) {
      case "entrar": return tensEntrar(cuerpo, almacen, ahora, util);
      case "activar": return tensActivar(cuerpo, almacen, ahora, util);
      case "sincronizar": return tensSincronizar(cuerpo, almacen, ahora, util);
      case "salir": return tensSalir(cuerpo, almacen, ahora, util);
      default: return tensError("ACCION");
    }
  } catch (e) {
    return tensError("INTERNO");
  }
}

// ---------------------------------------------------------------------------
// Ingreso y sesiones
// ---------------------------------------------------------------------------

function tensAbrirSesion(almacen, persona, ahora, util, equipo) {
  var token = (util.uuid() + util.uuid()).replace(/-/g, "");
  var vence = new Date(ahora.getTime() + 13 * 3600000);
  var correo = tensNormalizarCorreo(persona.correo);
  // De paso se olvidan las sesiones vencidas hace más de un día.
  var limite = ahora.getTime() - 24 * 3600000;
  var sesiones = (almacen.leer("SESIONES") || []).filter(function (s) { return Date.parse(s.vence) > limite; });
  sesiones.push({
    huella: util.sha256(token), correo: correo, abierta: ahora.toISOString(), vence: vence.toISOString(),
    equipo: typeof equipo === "string" ? equipo.slice(0, 60) : "", cerrada: null
  });
  almacen.reemplazar("SESIONES", sesiones);
  tensAuditar(almacen, ahora, correo, "entrar", "");
  return {
    ok: true,
    sesion: token,
    vence: vence.toISOString(),
    persona: { nombre: String(persona.nombre || ""), rol: String(persona.rol || "TENS") },
    config: tensLeerConfig(almacen).config,
    servidorEn: ahora.toISOString()
  };
}

function tensEntrar(cuerpo, almacen, ahora, util) {
  var correo = tensNormalizarCorreo(cuerpo.correo);
  var dotacion = almacen.leer("DOTACION") || [];
  var i = tensBuscarPersona(dotacion, correo);
  if (i < 0) return tensError("PIN"); // no revela si el correo existe
  var p = dotacion[i];
  if (tensDesactivada(p)) return tensError("DESACTIVADA");
  if (p.bloqueada) return tensError("BLOQUEADA");
  if (!p.huella || !p.sal) return tensError("SIN_ACTIVAR");
  if (typeof cuerpo.pin !== "string" || tensHuellaPin(util, almacen, p.sal, cuerpo.pin) !== p.huella) {
    return tensFallo(almacen, dotacion, i, ahora, "PIN");
  }
  if (Number(p.fallos) > 0) {
    p.fallos = 0;
    almacen.reemplazar("DOTACION", dotacion);
  }
  return tensAbrirSesion(almacen, p, ahora, util, cuerpo.equipo);
}

/** Primer PIN (o PIN nuevo) con el código de un solo uso que entrega coordinación (R15). */
function tensActivar(cuerpo, almacen, ahora, util) {
  var correo = tensNormalizarCorreo(cuerpo.correo);
  var dotacion = almacen.leer("DOTACION") || [];
  var i = tensBuscarPersona(dotacion, correo);
  if (i < 0) return tensError("CODIGO");
  var p = dotacion[i];
  if (tensDesactivada(p)) return tensError("DESACTIVADA");
  if (p.bloqueada) return tensError("BLOQUEADA");
  if (!p.codigoHuella || typeof cuerpo.codigo !== "string" || tensHuellaCodigo(util, almacen, cuerpo.codigo) !== p.codigoHuella) {
    return tensFallo(almacen, dotacion, i, ahora, "CODIGO");
  }
  if (typeof cuerpo.pin !== "string" || !/^[0-9]{4,8}$/.test(cuerpo.pin)) return tensError("PIN");
  p.sal = util.uuid().replace(/-/g, "");
  p.huella = tensHuellaPin(util, almacen, p.sal, cuerpo.pin);
  p.codigoHuella = null;
  p.fallos = 0;
  almacen.reemplazar("DOTACION", dotacion);
  tensAuditar(almacen, ahora, correo, "activar", "");
  return tensAbrirSesion(almacen, p, ahora, util, cuerpo.equipo);
}

/** Persona dueña de una sesión vigente, o null. */
function tensSesionVigente(almacen, token, ahora, util) {
  if (typeof token !== "string" || !token) return null;
  var huella = util.sha256(token);
  var sesiones = almacen.leer("SESIONES") || [];
  var s = null;
  for (var i = 0; i < sesiones.length; i++) {
    if (sesiones[i].huella === huella) { s = sesiones[i]; break; }
  }
  if (!s || s.cerrada || !(Date.parse(s.vence) > ahora.getTime())) return null;
  var dotacion = almacen.leer("DOTACION") || [];
  var j = tensBuscarPersona(dotacion, tensNormalizarCorreo(s.correo));
  if (j < 0 || tensDesactivada(dotacion[j]) || dotacion[j].bloqueada) return null;
  return dotacion[j];
}

function tensSalir(cuerpo, almacen, ahora, util) {
  if (typeof cuerpo.sesion !== "string" || !cuerpo.sesion) return tensError("SESION");
  var huella = util.sha256(cuerpo.sesion);
  var sesiones = almacen.leer("SESIONES") || [];
  for (var i = 0; i < sesiones.length; i++) {
    if (sesiones[i].huella === huella && !sesiones[i].cerrada) {
      sesiones[i].cerrada = ahora.toISOString();
      almacen.reemplazar("SESIONES", sesiones);
      tensAuditar(almacen, ahora, tensNormalizarCorreo(sesiones[i].correo), "salir", "");
      break;
    }
  }
  return { ok: true };
}

// ---------------------------------------------------------------------------
// Sincronizar
// ---------------------------------------------------------------------------

function tensTextoCorto(v, max) {
  if (v === null || v === undefined) return null;
  if (typeof v !== "string") return undefined;
  var t = v.trim();
  return t === "" ? null : t.slice(0, max);
}

/** Registro limpio con solo los campos de RegistroTens, o null si la forma no es válida. */
function tensNormalizarRegistro(b) {
  if (!b || typeof b !== "object") return null;
  if (typeof b.pid !== "string" || !b.pid || b.pid.length > 64) return null;
  if (typeof b.cama !== "number" || !isFinite(b.cama)) return null;
  if (b.tipo !== "TEMPERATURA" && b.tipo !== "PERDIDA") return null;
  var h = typeof b.horaControl === "string" ? Date.parse(b.horaControl) : NaN;
  if (!isFinite(h)) return null;
  var corrige = b.corrige === null || b.corrige === undefined ? null : b.corrige;
  if (corrige !== null && (typeof corrige !== "string" || !corrige || corrige.length > 64)) return null;
  var anulado = b.anulado === true;
  var tempC = b.tempC === null || b.tempC === undefined ? null : b.tempC;
  if (tempC !== null && (typeof tempC !== "number" || !isFinite(tempC))) return null;
  var clase = b.clase === null || b.clase === undefined ? null : b.clase;
  if (clase !== null && tensClases().indexOf(clase) < 0) return null;
  var ml = b.ml === null || b.ml === undefined ? null : b.ml;
  if (ml !== null && (typeof ml !== "number" || Math.floor(ml) !== ml || ml <= 0)) return null;
  var noMedida = tensTextoCorto(b.noMedida, 60);
  var obs = tensTextoCorto(b.obs, 140);
  var motivo = tensTextoCorto(b.motivo, 140);
  if (noMedida === undefined || obs === undefined || motivo === undefined) return null;
  if (anulado && corrige === null) return null;
  if (!anulado) {
    if (b.tipo === "TEMPERATURA" && tempC === null) return null;
    if (b.tipo === "PERDIDA" && (clase === null || (ml === null && noMedida === null))) return null;
  }
  return {
    id: b.id, pid: b.pid, cama: b.cama, tipo: b.tipo, horaControl: new Date(h).toISOString(),
    tempC: tempC === null ? null : Math.round(tempC * 10) / 10,
    clase: clase, ml: ml, noMedida: noMedida, obs: obs, autor: "", corrige: corrige,
    anulado: anulado, motivo: motivo, recibidoEn: null, revisar: false
  };
}

/** ¿La cadena a la que pertenece `id` está anulada, o `id` es él mismo una anulación? (R12) */
function tensCadenaAnulada(ix, id) {
  var r = ix.porId[id];
  if (r.anulado) return true;
  var visto = {};
  while (r.corrige !== null && r.corrige !== undefined && Object.prototype.hasOwnProperty.call(ix.porId, r.corrige) && !visto[r.id]) {
    visto[r.id] = true;
    r = ix.porId[r.corrige];
  }
  return Boolean(tensResolver(r, ix.hijos).anulado);
}

function tensPacienteVisible(p) {
  return { pid: p.pid, cama: p.cama, ingreso: p.ingreso, sexo: p.sexo === "M" || p.sexo === "F" ? p.sexo : null,
    rangoEdad: p.rangoEdad || "", ocupando: Boolean(p.ocupando), vistoEn: p.vistoEn };
}

function tensSincronizar(cuerpo, almacen, ahora, util) {
  var persona = tensSesionVigente(almacen, cuerpo.sesion, ahora, util);
  if (!persona) return tensError("SESION");
  var cfg = tensLeerConfig(almacen);
  var entrantes = Array.isArray(cuerpo.registros) ? cuerpo.registros : [];
  // Pertenencias: solo si el teléfono las manda (aunque sea vacío). Un teléfono viejo no las ve.
  var conPertenencias = Array.isArray(cuerpo.pertenencias);
  var pertEntrantes = conPertenencias ? cuerpo.pertenencias : [];
  if ((entrantes.length || pertEntrantes.length) && !cfg.escritura) return tensError("SOLO_LECTURA");

  var autor = tensNormalizarCorreo(persona.correo);
  var recibido = ahora.toISOString();
  var censo = almacen.leer("CENSO") || [];
  var censoPorPid = {};
  for (var c = 0; c < censo.length; c++) censoPorPid[censo[c].pid] = censo[c];

  var todos = almacen.leer("REGISTROS") || [];
  var ix = tensIndice(todos);
  var aceptados = [];
  var rechazados = [];
  var nuevos = [];

  for (var i = 0; i < entrantes.length; i++) {
    var b = entrantes[i];
    var id = b && typeof b.id === "string" && b.id && b.id.length <= 64 ? b.id : null;
    if (!id) { rechazados.push({ id: b && b.id !== undefined ? String(b.id).slice(0, 64) : "", motivo: "FORMATO" }); continue; }
    if (Object.prototype.hasOwnProperty.call(ix.porId, id)) { aceptados.push(id); continue; }
    var r = tensNormalizarRegistro(b);
    if (!r) { rechazados.push({ id: id, motivo: "FORMATO" }); continue; }
    var pac = censoPorPid[r.pid];
    if (!pac) { rechazados.push({ id: id, motivo: "PACIENTE" }); continue; }
    if (r.corrige !== null) {
      if (!Object.prototype.hasOwnProperty.call(ix.porId, r.corrige)) { rechazados.push({ id: id, motivo: "CORRIGE" }); continue; }
      if (tensCadenaAnulada(ix, r.corrige)) { rechazados.push({ id: id, motivo: "ANULADO" }); continue; }
    }
    r.autor = autor;
    r.recibidoEn = recibido;
    r.revisar = !pac.ocupando && Date.parse(r.horaControl) > Date.parse(pac.vistoEn);
    nuevos.push(r);
    todos.push(r);
    ix = tensIndice(todos);
    aceptados.push(id);
  }

  if (nuevos.length) {
    almacen.agregar("REGISTROS", nuevos);
    var auditoria = [];
    for (var n = 0; n < nuevos.length; n++) {
      if (nuevos[n].corrige !== null) {
        auditoria.push({ en: recibido, quien: autor, accion: nuevos[n].anulado ? "anular" : "corregir",
          detalle: nuevos[n].id + " reemplaza a " + nuevos[n].corrige });
      }
    }
    if (auditoria.length) almacen.agregar("AUDITORIA", auditoria);
  }

  // Novedades: lo recibido después de `desde`, máximo 500, sin partir un mismo instante de recepción
  // (si se partiera, lo que queda con ese instante nunca llegaría porque `hasta` ya lo pasó).
  var desde = typeof cuerpo.desde === "string" ? cuerpo.desde : "";
  var lista = todos.filter(function (x) { return x.recibidoEn && (!desde || x.recibidoEn > desde); });
  lista.sort(function (x, y) { return x.recibidoEn < y.recibidoEn ? -1 : x.recibidoEn > y.recibidoEn ? 1 : (x.id < y.id ? -1 : 1); });
  var novedades = lista;
  if (lista.length > 500) {
    var corte = lista[499].recibidoEn;
    novedades = lista.slice(0, 500);
    if (lista[500].recibidoEn === corte) {
      novedades = novedades.filter(function (x) { return x.recibidoEn < corte; });
      if (!novedades.length) novedades = lista.filter(function (x) { return x.recibidoEn === corte; });
    }
  }
  var hasta = novedades.length ? novedades[novedades.length - 1].recibidoEn : (desde || null);

  // Pacientes: los que ocupan cama y los que salieron hace menos de 7 días (R19, solo lectura).
  var limite = ahora.getTime() - 7 * 86400000;
  var pacientes = censo
    .filter(function (p) { return p.ocupando || Date.parse(p.vistoEn) >= limite; })
    .map(tensPacienteVisible)
    .sort(function (x, y) { return x.cama - y.cama; });
  var porPid = {};
  for (var t = 0; t < todos.length; t++) (porPid[todos[t].pid] = porPid[todos[t].pid] || []).push(todos[t]);
  var totales = {};
  for (var q = 0; q < pacientes.length; q++) {
    totales[pacientes[q].pid] = tensTotales(porPid[pacientes[q].pid] || [], pacientes[q], ahora, cfg.config);
  }

  var salida = {
    ok: true,
    aceptados: aceptados,
    rechazados: rechazados,
    novedades: novedades,
    hasta: hasta,
    pacientes: pacientes,
    censoEn: almacen.prop("CENSO_EN") || null,
    totales: totales,
    config: cfg.config,
    servidorEn: recibido
  };
  if (conPertenencias) {
    var pert = tensPertenenciasRecibir(pertEntrantes, persona, censoPorPid, almacen, ahora);
    salida.pertenencias = {
      aceptados: pert.aceptados,
      rechazados: pert.rechazados,
      filas: tensPertenenciasVisibles(almacen.leer("PERTENENCIAS") || [], pacientes)
    };
  }
  return salida;
}

// ---------------------------------------------------------------------------
// Pertenencias (R27–R35)
// ---------------------------------------------------------------------------
//
// Un bloc de notas por paciente (pid). Cada «Guardar» agrega una fila VERSION con el texto completo;
// nada se borra. La entrega al egreso agrega una fila ENTREGA que cierra la lista. Cada fila nueva
// trae `previo` = id de la última fila que vio el teléfono: si en el servidor ya hay otra más nueva,
// se rechaza con VERSION (el servidor manda; R31). El texto no puede llevar un RUT (R33).

function tensLimitesPertenencias() {
  return { textoMax: 2000, lineasMax: 60, recibeMax: 40 };
}

/** ¿El texto parece traer un RUT chileno? (12.345.678-5, 12345678-5, 12345678K). Igual que src/tens/core/pertenencias.ts. */
function tensPareceRut(texto) {
  var t = String(texto === null || texto === undefined ? "" : texto);
  return /(^|[^\d.])\d{1,2}\.?\d{3}\.?\d{3}\s*[-‐‑–]\s*[\dkK](?![\dA-Za-z])/.test(t) ||
    /(^|[^\d.])\d{1,2}\.?\d{3}\.?\d{3}[kK](?![\dA-Za-z])/.test(t);
}

/** Las cosas de la lista: una por línea, sin viñeta inicial ni líneas vacías. Igual que src/tens/core/pertenencias.ts. */
function tensItemsDeTexto(texto) {
  var lineas = String(texto === null || texto === undefined ? "" : texto).split(/\r?\n/);
  var items = [];
  for (var i = 0; i < lineas.length; i++) {
    var l = lineas[i].replace(/^\s*(?:[-*•·]\s*)?/, "").trim();
    if (l) items.push(l);
  }
  return items;
}

/** Estado de la lista de un paciente a partir de sus filas: última fila, versión vigente y si está cerrada. */
function tensPertEstado(filas) {
  var orden = (filas || []).slice().sort(function (a, b) { return (Number(a.version) || 0) - (Number(b.version) || 0); });
  var ultimo = orden.length ? orden[orden.length - 1] : null;
  var vigente = null;
  var cerrada = false;
  for (var i = 0; i < orden.length; i++) {
    if (orden[i].tipo === "VERSION") vigente = orden[i];
    if (orden[i].tipo === "ENTREGA" || orden[i].cerrada === true) cerrada = true;
  }
  return { ultimo: ultimo, vigente: vigente, cerrada: cerrada, version: ultimo ? Number(ultimo.version) || orden.length : 0 };
}

/** Paciente que el teléfono puede ver: ocupando, o fuera del censo hace menos de 7 días (R19). */
function tensPacienteEnVista(p, ahora) {
  return Boolean(p) && (p.ocupando || Date.parse(p.vistoEn) >= ahora.getTime() - 7 * 86400000);
}

/** Valida la revisión ítem por ítem contra la lista vigente; devuelve los ítems limpios o un código de rechazo. */
function tensPertEntrega(b, vigente, lim) {
  var recibe = typeof b.recibe === "string" ? b.recibe.trim() : "";
  if (!recibe || recibe.length > lim.recibeMax) return { error: "FORMATO" };
  if (tensPareceRut(recibe)) return { error: "RUT" };
  var esperados = tensItemsDeTexto(vigente.texto);
  if (!esperados.length) return { error: "SIN_LISTA" };
  if (!Array.isArray(b.entrega) || b.entrega.length !== esperados.length) return { error: "LISTA_DISTINTA" };
  var items = [];
  for (var i = 0; i < esperados.length; i++) {
    var x = b.entrega[i];
    if (!x || typeof x !== "object" || x.item !== esperados[i] || typeof x.entregado !== "boolean") return { error: "LISTA_DISTINTA" };
    var a = typeof x.a === "string" ? x.a.trim() : "";
    if (a.length > lim.recibeMax) return { error: "FORMATO" };
    if (tensPareceRut(a)) return { error: "RUT" };
    items.push({ item: esperados[i], entregado: x.entregado, a: x.entregado ? (a || recibe) : "" });
  }
  return { recibe: recibe, items: items };
}

/**
 * Recibe las filas nuevas de pertenencias de un teléfono. Idempotente por id. Rechazos: FORMATO,
 * PACIENTE (no visible), CERRADA (ya entregada), VERSION (otra persona guardó antes), RUT, LARGO,
 * EGRESADO (versión escrita después de la salida), SIN_LISTA, LISTA_DISTINTA, EN_CENSO (entrega sin
 * marcar «sale hoy» de un paciente que sigue en el censo).
 */
function tensPertenenciasRecibir(entrantes, persona, censoPorPid, almacen, ahora) {
  var lim = tensLimitesPertenencias();
  var todos = almacen.leer("PERTENENCIAS") || [];
  var ids = {};
  var porPid = {};
  for (var i = 0; i < todos.length; i++) {
    ids[todos[i].id] = true;
    (porPid[todos[i].pid] = porPid[todos[i].pid] || []).push(todos[i]);
  }
  var correo = tensNormalizarCorreo(persona.correo);
  var autor = String(persona.nombre || "").trim().slice(0, 60) || correo;
  var en = ahora.toISOString();
  var aceptados = [];
  var rechazados = [];
  var nuevas = [];
  var auditoria = [];

  for (var k = 0; k < entrantes.length; k++) {
    var b = entrantes[k];
    var id = b && typeof b.id === "string" && b.id && b.id.length <= 64 ? b.id : null;
    if (!id) { rechazados.push({ id: b && b.id !== undefined ? String(b.id).slice(0, 64) : "", motivo: "FORMATO" }); continue; }
    if (ids[id]) { aceptados.push(id); continue; }
    if (typeof b.pid !== "string" || !b.pid || b.pid.length > 64 || (b.tipo !== "VERSION" && b.tipo !== "ENTREGA")) {
      rechazados.push({ id: id, motivo: "FORMATO" }); continue;
    }
    var escrito = typeof b.escritoEn === "string" ? Date.parse(b.escritoEn) : NaN;
    var previo = b.previo === null || b.previo === undefined ? null : b.previo;
    if (!isFinite(escrito) || (previo !== null && (typeof previo !== "string" || previo.length > 64))) {
      rechazados.push({ id: id, motivo: "FORMATO" }); continue;
    }
    var pac = censoPorPid[b.pid];
    if (!tensPacienteEnVista(pac, ahora)) { rechazados.push({ id: id, motivo: "PACIENTE" }); continue; }
    var estado = tensPertEstado(porPid[b.pid]);
    if (estado.cerrada) { rechazados.push({ id: id, motivo: "CERRADA" }); continue; }
    if (previo !== (estado.ultimo ? estado.ultimo.id : null)) { rechazados.push({ id: id, motivo: "VERSION" }); continue; }

    var fila = {
      id: id, pid: b.pid, cama: pac.cama, version: estado.version + 1, tipo: b.tipo, texto: "", entrega: "",
      recibe: "", anticipada: false, cerrada: false, previo: previo, autor: autor, correo: correo,
      escritoEn: new Date(escrito).toISOString(), en: en
    };
    if (b.tipo === "VERSION") {
      if (typeof b.texto !== "string") { rechazados.push({ id: id, motivo: "FORMATO" }); continue; }
      var texto = b.texto.replace(/\r\n/g, "\n").replace(/\s+$/, "");
      if (texto.length > lim.textoMax || texto.split("\n").length > lim.lineasMax) { rechazados.push({ id: id, motivo: "LARGO" }); continue; }
      if (tensPareceRut(texto)) { rechazados.push({ id: id, motivo: "RUT" }); continue; }
      // Se escribe mientras el paciente está; una versión escrita después de su salida no entra (R30).
      if (!pac.ocupando && escrito > Date.parse(pac.vistoEn)) { rechazados.push({ id: id, motivo: "EGRESADO" }); continue; }
      fila.texto = texto;
    } else {
      if (!estado.vigente) { rechazados.push({ id: id, motivo: "SIN_LISTA" }); continue; }
      var anticipada = b.anticipada === true;
      if (pac.ocupando && !anticipada) { rechazados.push({ id: id, motivo: "EN_CENSO" }); continue; }
      var e = tensPertEntrega(b, estado.vigente, lim);
      if (e.error) { rechazados.push({ id: id, motivo: e.error }); continue; }
      fila.texto = estado.vigente.texto;
      fila.entrega = JSON.stringify(e.items);
      fila.recibe = e.recibe;
      fila.anticipada = anticipada && Boolean(pac.ocupando);
      fila.cerrada = true;
    }
    nuevas.push(fila);
    todos.push(fila);
    ids[id] = true;
    (porPid[b.pid] = porPid[b.pid] || []).push(fila);
    aceptados.push(id);
    auditoria.push({ en: en, quien: correo, accion: fila.tipo === "ENTREGA" ? "pertenencias_entrega" : "pertenencias_version",
      detalle: fila.pid + " v" + fila.version });
  }
  if (nuevas.length) {
    almacen.agregar("PERTENENCIAS", nuevas);
    almacen.agregar("AUDITORIA", auditoria);
  }
  return { aceptados: aceptados, rechazados: rechazados };
}

/** Filas de pertenencias de los pacientes visibles, para los teléfonos: sin el correo del autor. */
function tensPertenenciasVisibles(todas, pacientes) {
  var visibles = {};
  for (var i = 0; i < pacientes.length; i++) visibles[pacientes[i].pid] = true;
  var salida = [];
  for (var j = 0; j < todas.length; j++) {
    var f = todas[j];
    if (!visibles[f.pid]) continue;
    var entrega = [];
    if (f.entrega) {
      try { entrega = JSON.parse(f.entrega); } catch (e) { entrega = []; }
    }
    salida.push({
      id: f.id, pid: f.pid, cama: f.cama, version: Number(f.version) || 0, tipo: f.tipo, texto: f.texto || "",
      entrega: Array.isArray(entrega) ? entrega : [], recibe: f.recibe || null, anticipada: f.anticipada === true,
      cerrada: f.cerrada === true, previo: f.previo || null, autor: f.autor || "", escritoEn: f.escritoEn, en: f.en
    });
  }
  salida.sort(function (a, b) { return a.pid < b.pid ? -1 : a.pid > b.pid ? 1 : a.version - b.version; });
  return salida;
}

// ---------------------------------------------------------------------------
// Censo
// ---------------------------------------------------------------------------

/** Fila del origen → paciente sin nombre, RUT, edad exacta ni diagnóstico; null si la forma no calza. */
function tensPacienteDesdeFila(f, vistoEn) {
  if (!f || typeof f !== "object") return null;
  if (typeof f.pid !== "string" || !f.pid.trim()) return null;
  if (typeof f.cama !== "number" || Math.floor(f.cama) !== f.cama || f.cama <= 0) return null;
  var ingreso = typeof f.ingreso === "string" ? Date.parse(f.ingreso) : NaN;
  if (!isFinite(ingreso)) return null;
  if (!(f.sexo === "M" || f.sexo === "F" || f.sexo === null || f.sexo === undefined || f.sexo === "")) return null;
  var rango = "";
  if (typeof f.edad === "number") rango = tensRangoEdad(f.edad);
  else if (typeof f.rangoEdad === "string" && tensRangosEdad().indexOf(f.rangoEdad) >= 0) rango = f.rangoEdad;
  return { pid: f.pid.trim(), cama: f.cama, ingreso: new Date(ingreso).toISOString(),
    sexo: f.sexo === "M" || f.sexo === "F" ? f.sexo : null, rangoEdad: rango, ocupando: true, vistoEn: vistoEn };
}

/**
 * Refresca la copia del censo. Si el origen trae algo con forma inesperada no toca la copia:
 * mejor una lista vieja con su hora que camas equivocadas (PRD §7).
 */
function tensRefrescarCenso(almacen, ahora, filasOrigen) {
  try {
    if (!Array.isArray(filasOrigen)) return tensError("FORMATO_CENSO");
    var vistoEn = ahora.toISOString();
    var nuevos = [];
    var vistos = {};
    for (var i = 0; i < filasOrigen.length; i++) {
      var p = tensPacienteDesdeFila(filasOrigen[i], vistoEn);
      if (!p || vistos[p.pid]) {
        tensAuditar(almacen, ahora, "sistema", "censo_rechazado", "fila " + (i + 1) + " con forma inesperada");
        return tensError("FORMATO_CENSO");
      }
      vistos[p.pid] = true;
      nuevos.push(p);
    }
    var anteriores = almacen.leer("CENSO") || [];
    for (var j = 0; j < anteriores.length; j++) {
      if (!vistos[anteriores[j].pid]) {
        var a = tensPacienteVisible(anteriores[j]);
        a.ocupando = false; // vistoEn queda en la última vez que apareció
        nuevos.push(a);
      }
    }
    almacen.reemplazar("CENSO", nuevos);
    almacen.ponerProp("CENSO_EN", vistoEn);
    return { ok: true, ocupadas: filasOrigen.length };
  } catch (e) {
    return tensError("FORMATO_CENSO");
  }
}

// ---------------------------------------------------------------------------
// Censo real (P01): lectura del RCE-KINE por un puente de solo lectura
// ---------------------------------------------------------------------------
//
// Tres capas: (1) el RCE con su llave; (2) el puente (Censo.gs, proyecto independiente y privado) que
// lee el RCE por PLANILLA o por LLAVE, guarda solo la copia limpia y la sirve con una llave de
// SOLO LECTURA propia; (3) el servicio de TENS (Codigo.gs, origenCenso = PUENTE) que la pide.
// Todo lo de abajo es puro: las funciones de Google las pone el pegamento.
//
// Zona horaria. El RCE guarda la hora de ingreso como texto local 'yyyy-MM-dd HH:mm' en la zona de su
// CONFIG.TIMEZONE (America/Santiago por defecto). `zona` es el desfase en minutos respecto de UTC
// (Chile: −180 en verano, −240 en invierno) o una función `desfase(msUtc) -> minutos` que da el desfase
// vigente en ese instante (en Apps Script, Utilities.formatDate(…, "Z")). La conversión pregunta el
// desfase dos veces (en la hora leída como si fuera UTC y en la primera aproximación), lo que da el
// resultado exacto todo el año. LÍMITE: en la hora que no existe (Chile adelanta el reloj de 00:00 a
// 01:00 en septiembre) y en la hora que se repite (atrasa de 00:00 a 23:00 en abril) el resultado puede
// quedar corrido en una hora; el texto del RCE no dice cuál de las dos 23:xx fue.

/** Encabezados de la hoja CAMAS_ESTADO del RCE que el camino PLANILLA necesita (y ninguno más). */
function tensColumnasCamasRce() {
  return ["ID_CAMA", "OCUPADA", "PATIENT_ID", "SEXO", "EDAD", "FECHA_INGRESO", "TS_INGRESO"];
}

function tensDesfaseEn(zona, ms) {
  if (typeof zona === "number") return isFinite(zona) ? zona : NaN;
  if (typeof zona === "function") {
    var d = zona(ms);
    return typeof d === "number" && isFinite(d) ? d : NaN;
  }
  return NaN;
}

/** 'yyyy-MM-dd HH:mm' (o 'yyyy-MM-dd' = 00:00) en hora local de `zona` → ISO UTC, o null. */
function tensLocalAIso(texto, zona) {
  var m = /^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}):(\d{2}))?$/.exec(String(texto === null || texto === undefined ? "" : texto).trim());
  if (!m) return null;
  var y = +m[1], mo = +m[2], d = +m[3];
  var h = m[4] === undefined ? 0 : +m[4], mi = m[5] === undefined ? 0 : +m[5];
  if (mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59) return null;
  var local = Date.UTC(y, mo - 1, d, h, mi);
  if (new Date(local).getUTCDate() !== d) return null; // 31 de febrero y parecidos
  var d1 = tensDesfaseEn(zona, local);
  if (!isFinite(d1)) return null;
  var d2 = tensDesfaseEn(zona, local - d1 * 60000);
  if (!isFinite(d2)) return null;
  return new Date(local - d2 * 60000).toISOString();
}

/** Una fecha (Date de Sheets) → 'yyyy-MM-dd HH:mm' en hora local de `zona`, o "". */
function tensTextoLocal(fecha, zona) {
  var ms = fecha.getTime();
  var d = tensDesfaseEn(zona, ms);
  if (!isFinite(ms) || !isFinite(d)) return "";
  return new Date(ms + d * 60000).toISOString().slice(0, 16).replace("T", " ");
}

function tensEsFecha(v) {
  return Object.prototype.toString.call(v) === "[object Date]";
}

/**
 * Fila limpia del censo para tensRefrescarCenso: SOLO pid, cama, ingreso (ISO), sexo y rango de edad.
 * null si falta lo indispensable (pid, cama o ingreso). Sexo y edad son opcionales en el RCE: un valor
 * irreconocible queda en null / "" en vez de tumbar el refresco. La edad exacta no sale de aquí.
 */
function tensFilaCensoLimpia(pid, cama, ingresoTexto, sexo, edad, zona) {
  var p = String(pid === null || pid === undefined ? "" : pid).trim();
  if (!/^[A-Za-z0-9-]{8,64}$/.test(p)) return null; // misma forma que acepta el RCE (svc_movil.gs)
  if (typeof cama !== "number" || Math.floor(cama) !== cama || cama < 1 || cama > 40) return null;
  var ingreso = tensLocalAIso(ingresoTexto, zona);
  if (!ingreso) return null;
  var s = String(sexo === null || sexo === undefined ? "" : sexo).trim().toUpperCase();
  var e = typeof edad === "number" ? edad : (/^\s*\d{1,3}\s*$/.test(String(edad === null || edad === undefined ? "" : edad)) ? parseInt(edad, 10) : NaN);
  return {
    pid: p, cama: cama, ingreso: ingreso, sexo: s === "M" || s === "F" ? s : null,
    rangoEdad: isFinite(e) && e >= 0 && e <= 120 ? tensRangoEdad(Math.floor(e)) : ""
  };
}

/** Cama y pid repetidos → la lista no es confiable. */
function tensSinRepetidos(filas) {
  var camas = {}, pids = {};
  for (var i = 0; i < filas.length; i++) {
    if (camas[filas[i].cama] || pids[filas[i].pid]) return false;
    camas[filas[i].cama] = true;
    pids[filas[i].pid] = true;
  }
  return true;
}

/** Código propio para un error del RCE (nunca se copia su texto). */
function tensCodigoErrorRce(error) {
  var e = String(error || "").toUpperCase();
  if (e.indexOf("ENLACE_APAGADO") >= 0) return "RCE_APAGADO";
  if (e.indexOf("TOKEN_INVALIDO") >= 0 || e.indexOf("LLAVE") >= 0) return "SIN_ACCESO";
  if (e.indexOf("OCUPADO") >= 0) return "RCE_OCUPADO";
  return "RCE_ERROR";
}

/**
 * Camino LLAVE: respuesta(s) de la acción «historias» del servicio del celular del RCE
 * (v2/svc_movil.gs mov_historiasDesdeRce). Se usa SOLO `censo[]`; `historias[]`, `pacientes[]`
 * (nombre, RUT), `enlaces` y todo lo demás se ignoran. `camasPedidas` (opcional): cada cama pedida
 * debe venir exactamente una vez, porque el RCE omite en silencio una cama ocupada con pid raro.
 */
function tensCensoDesdeHistorias(respuesta, zona, camasPedidas) {
  try {
    var lista = Array.isArray(respuesta) ? respuesta : [respuesta];
    if (!lista.length) return tensError("FORMATO_CENSO");
    var censo = [];
    for (var i = 0; i < lista.length; i++) {
      var r = lista[i];
      if (!r || typeof r !== "object") return tensError("FORMATO_CENSO");
      if (r.ok !== true) return tensError(tensCodigoErrorRce(r.error));
      if (r.estado === "apagado") return tensError("RCE_APAGADO"); // enlace apagado: viene sin censo
      if (!Array.isArray(r.censo)) return tensError("FORMATO_CENSO");
      censo = censo.concat(r.censo);
    }
    var filas = [];
    var vistas = {};
    for (var j = 0; j < censo.length; j++) {
      var c = censo[j];
      if (!c || typeof c !== "object") return tensError("FORMATO_CENSO");
      var cama = c.cama;
      if (typeof cama !== "number" || Math.floor(cama) !== cama || cama < 1 || cama > 40 || vistas[cama]) return tensError("FORMATO_CENSO");
      vistas[cama] = true;
      if (c.ocupada === false) continue;
      if (c.ocupada !== true) return tensError("FORMATO_CENSO");
      var f = tensFilaCensoLimpia(c.pid, cama, c.ingreso, c.sexo, c.edad, zona);
      if (!f) return tensError("FORMATO_CENSO");
      filas.push(f);
    }
    if (Array.isArray(camasPedidas)) {
      for (var k = 0; k < camasPedidas.length; k++) if (!vistas[camasPedidas[k]]) return tensError("FORMATO_CENSO");
      if (Object.keys(vistas).length !== camasPedidas.length) return tensError("FORMATO_CENSO");
    }
    if (!tensSinRepetidos(filas)) return tensError("FORMATO_CENSO");
    return { ok: true, filas: filas };
  } catch (e) {
    return tensError("FORMATO_CENSO");
  }
}

/**
 * Camino PLANILLA: valores de la hoja CAMAS_ESTADO del RCE (v2/esquema.gs: fila 1 = título, fila 2 =
 * nombres de columna, datos desde la fila 3). Las columnas se ubican por su nombre en la fila de
 * encabezados (una de las 3 primeras que contenga ID_CAMA); si falta alguna de tensColumnasCamasRce()
 * el refresco falla. Cama vacía = OCUPADA no verdadera o PATIENT_ID vacío (como _kaptusCenso del RCE).
 * Ingreso = TS_INGRESO ('yyyy-MM-dd HH:mm'); si no está, FECHA_INGRESO a las 00:00 (igual que el RCE).
 * `numCamas` (opcional): las camas sobre ese número son camas de prueba del RCE y se ignoran.
 */
function tensCensoDesdeHoja(filas, zona, numCamas) {
  try {
    if (!Array.isArray(filas)) return tensError("FORMATO_CENSO");
    var fe = -1;
    for (var i = 0; i < Math.min(3, filas.length); i++) {
      if (Array.isArray(filas[i]) && filas[i].map(function (x) { return String(x).trim(); }).indexOf("ID_CAMA") >= 0) { fe = i; break; }
    }
    if (fe < 0) return tensError("FORMATO_CENSO");
    var enc = filas[fe].map(function (x) { return String(x).trim(); });
    var col = {};
    var nombres = tensColumnasCamasRce();
    for (var n = 0; n < nombres.length; n++) {
      col[nombres[n]] = enc.indexOf(nombres[n]);
      if (col[nombres[n]] < 0) return tensError("FORMATO_CENSO");
    }
    var tope = typeof numCamas === "number" && numCamas > 0 ? numCamas : 40;
    var texto = function (v) {
      if (tensEsFecha(v)) return tensTextoLocal(v, zona);
      return v === null || v === undefined ? "" : String(v).trim();
    };
    var salida = [];
    for (var r = fe + 1; r < filas.length; r++) {
      var f = filas[r];
      if (!Array.isArray(f)) return tensError("FORMATO_CENSO");
      var idCama = texto(f[col.ID_CAMA]);
      var pid = texto(f[col.PATIENT_ID]);
      var ocupada = f[col.OCUPADA] === true || f[col.OCUPADA] === 1 ||
        /^(TRUE|1|SI|SÍ|YES)$/.test(texto(f[col.OCUPADA]).toUpperCase());
      if (!idCama && !pid) continue;            // fila en blanco
      if (!ocupada || !pid) continue;           // cama vacía
      if (!/^\d{1,2}$/.test(idCama)) return tensError("FORMATO_CENSO");
      var cama = parseInt(idCama, 10);
      if (cama > tope) continue;                // cama de prueba del RCE
      var ts = texto(f[col.TS_INGRESO]).slice(0, 16);
      var dia = texto(f[col.FECHA_INGRESO]).slice(0, 10);
      var ingreso = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(ts) ? ts : (/^\d{4}-\d{2}-\d{2}$/.test(dia) ? dia + " 00:00" : "");
      var limpia = tensFilaCensoLimpia(pid, cama, ingreso, f[col.SEXO], f[col.EDAD], zona);
      if (!limpia) return tensError("FORMATO_CENSO");
      salida.push(limpia);
    }
    if (!tensSinRepetidos(salida)) return tensError("FORMATO_CENSO");
    return { ok: true, filas: salida };
  } catch (e) {
    return tensError("FORMATO_CENSO");
  }
}

/** Copia una fila ya limpia, solo con los campos permitidos; null si no calza. */
function tensFilaPermitida(f) {
  if (!f || typeof f !== "object") return null;
  if (typeof f.pid !== "string" || !/^[A-Za-z0-9-]{8,64}$/.test(f.pid)) return null;
  if (typeof f.cama !== "number" || Math.floor(f.cama) !== f.cama || f.cama < 1 || f.cama > 40) return null;
  if (typeof f.ingreso !== "string" || !isFinite(Date.parse(f.ingreso))) return null;
  if (!(f.sexo === "M" || f.sexo === "F" || f.sexo === null)) return null;
  if (!(f.rangoEdad === "" || tensRangosEdad().indexOf(f.rangoEdad) >= 0)) return null;
  return { pid: f.pid, cama: f.cama, ingreso: new Date(Date.parse(f.ingreso)).toISOString(), sexo: f.sexo, rangoEdad: f.rangoEdad };
}

function tensCodigoSeguro(v) {
  var t = String(v === null || v === undefined ? "" : v).toUpperCase().replace(/[^A-Z0-9_]/g, "").slice(0, 30);
  return t || "ERROR";
}

/** ¿Toca consultar el RCE? En LLAVE, no antes de 2 minutos desde la última consulta. */
function tensPuenteToca(origen, ultimaConsulta, ahora) {
  if (origen !== "LLAVE") return true;
  var u = Date.parse(ultimaConsulta || "");
  return !isFinite(u) || ahora.getTime() - u >= 2 * 60000;
}

/**
 * Puente: guarda el resultado de una lectura del RCE en sus propiedades. Con error conserva la copia
 * anterior y anota solo el código y la hora (nunca la respuesta del RCE ni su llave).
 */
function tensPuenteGuardar(almacen, ahora, resultado) {
  var en = ahora.toISOString();
  almacen.ponerProp("ESTADO_EN", en);
  if (!resultado || resultado.ok !== true || !Array.isArray(resultado.filas)) {
    var codigo = tensCodigoSeguro(resultado && resultado.error);
    almacen.ponerProp("ESTADO", codigo);
    return { ok: false, error: codigo };
  }
  var filas = [];
  for (var i = 0; i < resultado.filas.length; i++) {
    var f = tensFilaPermitida(resultado.filas[i]);
    if (!f) { almacen.ponerProp("ESTADO", "FORMATO_CENSO"); return tensError("FORMATO_CENSO"); }
    filas.push(f);
  }
  almacen.ponerProp("CENSO_FILAS", JSON.stringify(filas));
  almacen.ponerProp("CENSO_EN", en);
  almacen.ponerProp("ESTADO", "OK");
  return { ok: true, ocupadas: filas.length };
}

/** Puente, entrada web: solo `{llave, accion: "censo"}`. No hay ninguna acción que escriba. */
function tensPuenteAtender(cuerpo, almacen, util) {
  try {
    var huella = almacen.prop("LECTURA_LLAVE_HASH");
    if (!huella || !cuerpo || typeof cuerpo !== "object" || typeof cuerpo.llave !== "string" || !cuerpo.llave ||
        util.sha256(cuerpo.llave) !== huella) return tensError("LLAVE");
    if (cuerpo.accion !== "censo") return tensError("ACCION");
    var guardadas = [];
    try { guardadas = JSON.parse(almacen.prop("CENSO_FILAS") || "[]"); } catch (e) { guardadas = []; }
    var filas = [];
    for (var i = 0; i < (Array.isArray(guardadas) ? guardadas.length : 0); i++) {
      var f = tensFilaPermitida(guardadas[i]);
      if (f) filas.push(f);
    }
    return { ok: true, filas: filas, censoEn: almacen.prop("CENSO_EN") || null, estado: tensCodigoSeguro(almacen.prop("ESTADO") || "SIN_LECTURA") };
  } catch (e) {
    return tensError("INTERNO");
  }
}

/**
 * Servicio de TENS (origenCenso = PUENTE): valida lo que respondió el puente. Solo pasan los campos
 * permitidos; una fila mal formada invalida toda la respuesta. Sin censoEn (el puente aún no leyó
 * nunca el RCE) tampoco hay censo que copiar.
 */
function tensCensoDesdePuente(respuesta) {
  try {
    if (!respuesta || typeof respuesta !== "object") return tensError("FORMATO_CENSO");
    if (respuesta.ok !== true) return tensError(respuesta.error === "LLAVE" ? "PUENTE_LLAVE" : "PUENTE_" + tensCodigoSeguro(respuesta.error));
    if (!Array.isArray(respuesta.filas)) return tensError("FORMATO_CENSO");
    var censoEn = typeof respuesta.censoEn === "string" ? Date.parse(respuesta.censoEn) : NaN;
    if (!isFinite(censoEn)) return tensError("PUENTE_SIN_CENSO");
    var filas = [];
    for (var i = 0; i < respuesta.filas.length; i++) {
      var f = tensFilaPermitida(respuesta.filas[i]);
      if (!f) return tensError("FORMATO_CENSO");
      filas.push(f);
    }
    if (!tensSinRepetidos(filas)) return tensError("FORMATO_CENSO");
    return { ok: true, filas: filas, censoEn: new Date(censoEn).toISOString(), estado: tensCodigoSeguro(respuesta.estado || "OK") };
  } catch (e) {
    return tensError("FORMATO_CENSO");
  }
}

/**
 * Servicio de TENS: aplica el censo del puente con la hora en que el PUENTE leyó el RCE (no la de
 * ahora), así la frescura que ven los teléfonos es la real (R18). Si no es más nuevo que la copia, no
 * toca nada.
 */
function tensAplicarCensoPuente(almacen, censo) {
  var previo = Date.parse(almacen.prop("CENSO_EN") || "");
  var nuevo = Date.parse(censo.censoEn);
  if (isFinite(previo) && !(nuevo > previo)) return { ok: true, sinCambios: true };
  return tensRefrescarCenso(almacen, new Date(nuevo), censo.filas);
}

// ---------------------------------------------------------------------------
// Coordinación (desde el menú de la planilla)
// ---------------------------------------------------------------------------

/** Mueve a ARCHIVO los registros de pacientes fuera del censo hace más de 7 días (R19). */
function tensArchivar(almacen, ahora) {
  var limite = ahora.getTime() - 7 * 86400000;
  var fuera = {};
  var censo = almacen.leer("CENSO") || [];
  for (var i = 0; i < censo.length; i++) {
    if (!censo[i].ocupando && Date.parse(censo[i].vistoEn) < limite) fuera[censo[i].pid] = true;
  }
  var regs = almacen.leer("REGISTROS") || [];
  var mover = [];
  var quedan = [];
  for (var j = 0; j < regs.length; j++) (fuera[regs[j].pid] ? mover : quedan).push(regs[j]);
  if (mover.length) {
    var en = ahora.toISOString();
    // Primero se copia y después se quita: si algo se corta, sobra una copia, no falta un registro.
    almacen.agregar("ARCHIVO", mover.map(function (r) {
      var copia = {};
      for (var k in r) copia[k] = r[k];
      copia.archivadoEn = en;
      return copia;
    }));
    almacen.reemplazar("REGISTROS", quedan);
  }
  tensAuditar(almacen, ahora, "coordinacion", "archivar", mover.length + " registros");
  return { ok: true, movidos: mover.length };
}

/** Emite un código de activación de un solo uso. Devuelve el código en claro una sola vez (o null). */
function tensCodigoActivacion(almacen, correo, util, ahora) {
  var cuando = ahora || new Date();
  var c = tensNormalizarCorreo(correo);
  var dotacion = almacen.leer("DOTACION") || [];
  var i = tensBuscarPersona(dotacion, c);
  if (i < 0 || tensDesactivada(dotacion[i])) return null;
  var codigo = util.uuid().replace(/-/g, "").slice(0, 8).toUpperCase();
  dotacion[i].codigoHuella = tensHuellaCodigo(util, almacen, codigo);
  almacen.reemplazar("DOTACION", dotacion);
  tensAuditar(almacen, cuando, "coordinacion", "codigo_emitido", c);
  return codigo;
}

function tensDesbloquear(almacen, correo, ahora) {
  var c = tensNormalizarCorreo(correo);
  var dotacion = almacen.leer("DOTACION") || [];
  var i = tensBuscarPersona(dotacion, c);
  if (i < 0) return false;
  dotacion[i].bloqueada = false;
  dotacion[i].fallos = 0;
  almacen.reemplazar("DOTACION", dotacion);
  tensAuditar(almacen, ahora || new Date(), "coordinacion", "desbloquear", c);
  return true;
}

/** Desactiva a una persona y cierra sus sesiones (R21). Lo que anotó no se toca. */
function tensDesactivar(almacen, correo, ahora) {
  var cuando = ahora || new Date();
  var c = tensNormalizarCorreo(correo);
  var dotacion = almacen.leer("DOTACION") || [];
  var i = tensBuscarPersona(dotacion, c);
  if (i < 0) return false;
  dotacion[i].estado = "DESACTIVADA";
  almacen.reemplazar("DOTACION", dotacion);
  tensCerrarSesiones(almacen, c, cuando.toISOString());
  tensAuditar(almacen, cuando, "coordinacion", "desactivar", c);
  return true;
}
