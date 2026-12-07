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
    AUDITORIA: [["en", "t"], ["quien", "t"], ["accion", "t"], ["detalle", "t"]]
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
  if (entrantes.length && !cfg.escritura) return tensError("SOLO_LECTURA");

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

  return {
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
