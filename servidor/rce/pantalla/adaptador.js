/* Adaptador de la pantalla del RCE servida por Django (bloque 4a de la etapa 4; diseño 6.4 y 6.5).
 * Se inyecta al servir el index.html de Diego, después de todos sus scripts; el archivo de Diego no se toca.
 * 1. Reemplaza api(accion, datos) (google.script.run) por fetch('/rce/api') con el mismo sobre
 *    {accion, datos, token} → {ok, data|error, codigo}. La sesión va en una cookie HttpOnly (token del cuerpo vacío)
 *    y cada petición lleva la cabecera CSRF.
 * 2. Ingreso con correo + PIN: el arranque de Diego (window.onload) espera a que haya sesión; botón «Cambiar de
 *    persona»; a los 15 minutos sin uso la sesión se cierra y se pide el PIN de nuevo. Si lo que se cortó era un
 *    guardado (p. ej. una evolución), se reintenta solo si vuelve a entrar LA MISMA persona; si entra otra, la
 *    página se recarga y nada sale firmado por quien dejó el equipo.
 * 3. Agrega el paciente que la pantalla tiene a la vista (patientId / PATIENT_ID) en EVAL_REGISTRAR,
 *    EPISODIO_ESCALA, ANEXAR_EVENTO y GUARDAR_EVOLUCION cuando la pantalla no lo manda: así el servidor rechaza
 *    una pestaña vieja (la cama ya tiene otro paciente).
 * 4. Filtra lo que llega y lo que sale (filtro.js, revisión del PR #64): en cada texto de una respuesta cambia los
 *    caracteres que rompen HTML o JS (< " ' ` \ & y «javascript:») por otros de aspecto parecido, y en lo que la
 *    pantalla manda los devuelve a su original. La pantalla de Diego pinta varios campos con innerHTML y dentro de
 *    onclick="…('…')" sin escapar (XSS almacenado); así ninguno se ejecuta y el dato vuelve a la base sin cambios.
 * Nada de esto escribe datos en el navegador ni guarda el PIN. */
(function () {
  'use strict';
  var CFG = JSON.parse(document.getElementById('rce-adaptador-cfg').textContent || '{}');
  var MIN_SIN_USO = (CFG.minutosSinUso || 15) * 60000;
  var PING_MS = 60000;
  var yo = CFG.sesion || null;           // {correo, firma} de quien está adentro
  var ultimoUso = Date.now(), ultimoPing = 0;
  var pendiente = null;                   // {promesa, resolver, correo} mientras el ingreso está abierto
  var arrancado = false;

  // ── 4. Filtro de lo que llega y lo que sale (filtro.js, inyectado justo antes que este archivo) ──────────────
  var FILTRO = window.__rceFiltro;
  var neutralizar = FILTRO.neutralizar, restaurar = FILTRO.restaurar;
  window.__rceNeutralizar = neutralizar;

  // ── 3. El paciente que la pantalla tiene a la vista ──────────────────────────────────────────────────────
  var visto = {};   // 'panel' | 'escala:<cama>' | 'eval:<cama>' → PATIENT_ID cuando se abrió el formulario
  function camaEnPantalla(id) {
    var db = (typeof DB !== 'undefined' && Array.isArray(DB)) ? DB : [];
    for (var i = 0; i < db.length; i++) if (String(db[i].ID_CAMA) === String(id)) return db[i];
    return null;
  }
  function ocupada(c) { return !!c && (c.OCUPADA === true || String(c.OCUPADA).toUpperCase() === 'TRUE'); }
  function pidEnPantalla(id) { var c = camaEnPantalla(id); return ocupada(c) ? String(c.PATIENT_ID || '') : ''; }
  function envolver(nombre, antes) {
    try {
      var original = window[nombre];
      if (typeof original !== 'function') return;
      var envuelta = function () { try { antes.apply(this, arguments); } catch (e) { /* nunca rompe a Diego */ }
        return original.apply(this, arguments); };
      // Misma aridad que la de Diego (su guardia ficha_y_antes mira abrirPanel.length === 3; bloque 4b).
      try { Object.defineProperty(envuelta, 'length', { value: original.length }); } catch (e) { /* sigue igual */ }
      window[nombre] = envuelta;
    } catch (e) { /* sin la función, sin captura: queda el estado al guardar */ }
  }
  envolver('abrirPanel', function (id, esIng) { visto.panel = { cama: String(id), pid: esIng ? '' : pidEnPantalla(id) }; });
  envolver('escalaDesdeTarjeta', function (id) { visto['escala:' + id] = pidEnPantalla(id); });
  envolver('medirDesdeTarjeta', function (kind, id) { visto['eval:' + id] = pidEnPantalla(id); });
  function vacio(v) { return v === undefined || v === null || String(v).trim() === ''; }
  function completar(accion, datos) {
    var d = datos || {};
    try {
      if ((accion === 'EVAL_REGISTRAR' || accion === 'EPISODIO_ESCALA' || accion === 'ANEXAR_EVENTO') && vacio(d.patientId)) {
        var clave = (accion === 'EVAL_REGISTRAR' ? 'eval:' : 'escala:') + d.idCama;
        var pid = accion !== 'ANEXAR_EVENTO' && (clave in visto) ? visto[clave] : pidEnPantalla(d.idCama);
        if (pid) d = Object.assign({}, d, { patientId: pid });
      } else if (accion === 'GUARDAR_EVOLUCION' && vacio(d.PATIENT_ID)) {
        var p = visto.panel && visto.panel.cama === String(d.ID_CAMA) ? visto.panel.pid : pidEnPantalla(d.ID_CAMA);
        if (p) d = Object.assign({}, d, { PATIENT_ID: p });
      }
    } catch (e) { /* si no se puede, va como lo armó la pantalla */ }
    return d;
  }
  window.__rceCompletar = completar;

  // ── 1. api() sobre fetch('/rce/api') ─────────────────────────────────────────────────────────────────────
  function cabeceras(conUso) {
    var h = { 'Content-Type': 'text/plain;charset=utf-8', 'X-CSRFToken': CFG.csrf || '' };
    if (conUso) h['X-RCE-Uso'] = (Date.now() - ultimoUso < PING_MS) ? '1' : '0';
    return h;
  }
  function postJson(url, cuerpo, conUso) {
    return fetch(url, { method: 'POST', credentials: 'same-origin', headers: cabeceras(conUso), body: JSON.stringify(cuerpo || {}) })
      .then(function (r) { if (!r.ok) throw new Error('El servidor respondió ' + r.status + '. Reintenta.'); return r.json(); },
            function () { throw new Error('Sin conexión con el servidor: reintenta en un momento.'); });
  }
  function sinSesion(r) {
    return r && (r.codigo === 'SESION_INACTIVA' || r.codigo === 'SESION_NO_VALIDA' ||
                 (r.codigo === 'NO_AUTORIZADO' && /Sesi[oó]n no v[aá]lida/i.test(String(r.error || ''))));
  }
  function apiDjango(accion, datos) {
    return postJson('/rce/api', { accion: accion, datos: restaurar(completar(accion, datos || {})), token: '' }, true).then(function (r) {
      r = neutralizar(r);
      if (r && r.ok) return r.data;
      if (sinSesion(r) && accion !== 'GET_LOGIN_INFO') {
        return pedirIngreso(r.codigo === 'SESION_INACTIVA' ? 'inactiva' : 'vencida').then(function () { return apiDjango(accion, datos); });
      }
      throw new Error((r && r.error) || 'Error desconocido');
    });
  }
  window.api = apiDjango;
  try { api = apiDjango; } catch (e) { /* api ya quedó en window */ }

  // ── 2. Ingreso con correo + PIN ──────────────────────────────────────────────────────────────────────────
  function el(tag, attrs, texto) {
    var n = document.createElement(tag);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (texto) n.textContent = texto;
    return n;
  }
  var ovl = el('div', { id: 'rceIng', role: 'dialog', 'aria-modal': 'true' });
  var caja = el('div', { 'class': 'caja' });
  var titulo = el('h2', {}, 'RCE KINE UCIA');
  var sub = el('p', {}, 'Entra con tu correo y tu PIN.');
  var fCorreo = el('input', { type: 'email', id: 'rceCorreo', placeholder: 'Correo', autocomplete: 'username' });
  var fPin = el('input', { type: 'password', id: 'rcePin', placeholder: 'PIN', inputmode: 'numeric', autocomplete: 'current-password', 'class': 'norm' });
  var fTmp = el('input', { type: 'password', id: 'rcePinTemporal', placeholder: 'PIN temporal de coordinación', autocomplete: 'off', 'class': 'tmp' });
  var fNuevo = el('input', { type: 'password', id: 'rcePinNuevo', placeholder: 'PIN nuevo (4 o más)', inputmode: 'numeric', autocomplete: 'new-password', 'class': 'tmp' });
  var fNuevo2 = el('input', { type: 'password', id: 'rcePinNuevo2', placeholder: 'Repite el PIN nuevo', inputmode: 'numeric', autocomplete: 'new-password', 'class': 'tmp' });
  var bEntrar = el('button', { type: 'button', id: 'rceEntrar', 'class': 'norm' }, 'Entrar');
  var bDefinir = el('button', { type: 'button', id: 'rceDefinir', 'class': 'tmp' }, 'Definir PIN y entrar');
  var bTemporal = el('button', { type: 'button', id: 'rceTengoTemporal', 'class': 'sec norm' }, 'Tengo un PIN temporal de coordinación');
  var bVolver = el('button', { type: 'button', 'class': 'sec tmp' }, 'Volver');
  var bOtra = el('button', { type: 'button', id: 'rceOtraPersona', 'class': 'sec' }, 'Soy otra persona');
  var msg = el('div', { 'class': 'msg', id: 'rceIngMsg', 'aria-live': 'polite' });
  [titulo, sub, fCorreo, fPin, fTmp, fNuevo, fNuevo2, bEntrar, bDefinir, bTemporal, bVolver, bOtra, msg].forEach(function (n) { caja.appendChild(n); });
  ovl.appendChild(caja);
  var bCambiar = el('button', { type: 'button', id: 'rceCambiar', title: 'Cierra tu sesión en este equipo para que entre otra persona' }, '');

  function pintarBoton() {
    bCambiar.textContent = yo ? '👤 ' + (yo.firma || yo.correo) + ' · Cambiar de persona' : '';
    bCambiar.classList.toggle('on', !!yo);
  }
  function abrir(modo) {
    ovl.classList.remove('temporal');
    msg.textContent = '';
    fPin.value = fTmp.value = fNuevo.value = fNuevo2.value = '';
    var mismo = modo === 'inactiva' && yo;
    titulo.textContent = mismo ? 'Sesión en pausa' : 'RCE KINE UCIA';
    sub.textContent = mismo ? 'Pasaron ' + (CFG.minutosSinUso || 15) + ' minutos sin uso. ' + (yo.firma || '') + ': ingresa tu PIN para seguir.'
      : modo === 'vencida' ? 'Tu sesión terminó (fin de turno o cierre). Entra con tu correo y tu PIN.'
      : 'Entra con tu correo y tu PIN.';
    fCorreo.value = mismo ? yo.correo : '';
    bOtra.style.display = mismo ? '' : 'none';
    ovl.classList.add('on');
    setTimeout(function () { (mismo ? fPin : fCorreo).focus(); }, 30);
  }
  function cerrarOverlay() { ovl.classList.remove('on'); }
  function ocupado(b, si) { b.disabled = si; }

  function pedirIngreso(modo) {
    if (!pendiente) {
      var res;
      pendiente = { promesa: new Promise(function (r) { res = r; }), correo: yo && yo.correo, modo: modo };
      pendiente.resolver = res;
      abrir(modo);
    }
    return pendiente.promesa;
  }
  window.__rcePedirIngreso = pedirIngreso;

  function entro(r) {
    var p = pendiente;
    var antes = p && p.correo;
    yo = { correo: r.correo, firma: r.firma };
    ultimoUso = Date.now(); ultimoPing = Date.now();
    pintarBoton();
    if (!arrancado) { pendiente = null; cerrarOverlay(); if (p) p.resolver(); return; }
    if (antes && antes === r.correo) { pendiente = null; cerrarOverlay(); p.resolver(); return; }
    // Entró otra persona (o se cambió de persona): la pantalla parte de cero con su identidad.
    msg.textContent = 'Cargando…';
    location.reload();
  }
  function entrar() {
    msg.textContent = '';
    ocupado(bEntrar, true);
    postJson('/rce/ingreso', { correo: fCorreo.value.trim(), pin: fPin.value }).then(function (r) {
      ocupado(bEntrar, false);
      if (r && r.ok) entro(r); else { fPin.value = ''; msg.textContent = (r && r.error) || 'No se pudo entrar.'; }
    }, function (e) { ocupado(bEntrar, false); msg.textContent = e.message; });
  }
  function definir() {
    msg.textContent = '';
    if (fNuevo.value !== fNuevo2.value) { msg.textContent = 'Los dos PIN nuevos no coinciden.'; return; }
    ocupado(bDefinir, true);
    var correo = fCorreo.value.trim(), nuevo = fNuevo.value;
    postJson('/rce/pin', { correo: correo, pinTemporal: fTmp.value, pinNuevo: nuevo }).then(function (r) {
      if (!r || !r.ok) { ocupado(bDefinir, false); msg.textContent = (r && r.error) || 'No se pudo definir el PIN.'; return; }
      return postJson('/rce/ingreso', { correo: correo, pin: nuevo }).then(function (r2) {
        ocupado(bDefinir, false);
        if (r2 && r2.ok) entro(r2); else msg.textContent = (r2 && r2.error) || 'No se pudo entrar.';
      });
    }).catch(function (e) { ocupado(bDefinir, false); msg.textContent = e.message; });
  }
  function salir() { return postJson('/rce/salir', {}).catch(function () {}); }
  function cambiarPersona() {
    salir().then(function () {
      var antes = yo; yo = null; pintarBoton();
      pendiente = null;
      pedirIngreso('cambiar');
      if (pendiente) pendiente.correo = null;   // quien entre, recarga (aunque sea la misma persona)
      void antes;
    });
  }
  bEntrar.addEventListener('click', entrar);
  bDefinir.addEventListener('click', definir);
  bTemporal.addEventListener('click', function () { ovl.classList.add('temporal'); msg.textContent = ''; fTmp.focus(); });
  bVolver.addEventListener('click', function () { ovl.classList.remove('temporal'); msg.textContent = ''; });
  bOtra.addEventListener('click', function () {
    salir();
    if (pendiente) pendiente.correo = null;
    yo = null; pintarBoton();
    bOtra.style.display = 'none'; fCorreo.value = ''; titulo.textContent = 'RCE KINE UCIA';
    sub.textContent = 'Entra con tu correo y tu PIN.'; fCorreo.focus();
  });
  [fCorreo, fPin].forEach(function (f) { f.addEventListener('keydown', function (e) { if (e.key === 'Enter') entrar(); }); });
  fNuevo2.addEventListener('keydown', function (e) { if (e.key === 'Enter') definir(); });
  bCambiar.addEventListener('click', cambiarPersona);

  // El cierre de sesión y el «reconectar» de Diego pasan por aquí (su login de Google no se usa).
  try { window.mostrarLogin = function () { if (typeof loading === 'function') try { loading(false); } catch (e) {} cambiarPersona(); }; mostrarLogin = window.mostrarLogin; } catch (e) {}

  // ── Uso: 15 minutos sin tocar el equipo cierran la sesión ───────────────────────────────────────────────
  function huboUso() {
    if (ovl.classList.contains('on')) return;
    ultimoUso = Date.now();
    if (yo && arrancado && ultimoUso - ultimoPing > PING_MS) {
      ultimoPing = ultimoUso;
      postJson('/rce/uso', {}).then(function (r) { if (r && !r.ok && sinSesion(r)) pedirIngreso(r.codigo === 'SESION_INACTIVA' ? 'inactiva' : 'vencida'); }, function () {});
    }
  }
  ['pointerdown', 'keydown', 'touchstart', 'wheel'].forEach(function (t) { document.addEventListener(t, huboUso, { capture: true, passive: true }); });
  setInterval(function () {
    if (yo && arrancado && !pendiente && Date.now() - ultimoUso > MIN_SIN_USO) pedirIngreso('inactiva');
  }, 15000);

  // ── Arranque: el de Diego corre cuando hay sesión ────────────────────────────────────────────────────────
  var arranqueDiego = window.onload;
  window.onload = null;
  function arrancar() {
    if (arrancado) return;
    arrancado = true;
    if (typeof arranqueDiego === 'function') arranqueDiego.call(window);
  }
  window.addEventListener('load', function () {
    document.body.appendChild(ovl);
    document.body.appendChild(bCambiar);
    pintarBoton();
    if (yo) arrancar(); else pedirIngreso('inicio').then(arrancar);
  });
})();
