/* Adaptador de la pantalla del RCE servida por Django (bloque 4a de la etapa 4; diseño 6.4 y 6.5).
 * Se inyecta al servir el index.html de Diego, después de todos sus scripts; el archivo de Diego no se toca.
 * 1. Reemplaza api(accion, datos) (google.script.run) por fetch('/rce/api') con el mismo sobre
 *    {accion, datos, token} → {ok, data|error, codigo}. La sesión va en una cookie HttpOnly (token del cuerpo vacío)
 *    y cada petición lleva la cabecera CSRF.
 * 2. Ingreso con correo + PIN: el arranque de Diego (window.onload) espera a que haya sesión; botón «Cambiar de
 *    persona»; a los 15 minutos sin uso la sesión se cierra y se pide el PIN de nuevo. Si lo que se cortó era un
 *    guardado (p. ej. una evolución), se reintenta solo si vuelve a entrar LA MISMA persona; si entra otra, la
 *    página se recarga y nada sale firmado por quien dejó el equipo.
 * 3. Agrega el paciente que la pantalla tiene a la vista (patientId / PATIENT_ID) cuando la pantalla no lo manda:
 *    EVAL_REGISTRAR, EPISODIO_ESCALA, ANEXAR_EVENTO, GUARDAR_EVOLUCION (el que tenía la cama al abrir el formulario,
 *    nunca el de DB al enviar; barrido de la pestaña vieja, PR #78) y ANULAR_EVENTO (revisión del PR #75), y las
 *    acciones de cama (arreglo A2):
 *    DAR_ALTA, GUARDAR_IDENTIFICACION, GUARDAR_METAS, CONFIRMAR_DISPOSITIVOS, GUARDAR_HISTORIA_ENTREGA,
 *    LIMPIAR_CAMA, EQUIPO_FILTRO_FECHA, ASIGNAR_STOCK (al asignar), MOVER_A_CAMA_VACIA (patientId del origen) e
 *    INTERCAMBIAR_CAMAS (patientIdA y patientIdB). Se toma el que la cama tenía cuando se abrió el formulario (egreso,
 *    identificación, historia, metas, panel, primer clic de «mover»); si no se abrió por ahí, el de la grilla (DB).
 *    Así el servidor rechaza una pestaña vieja (la cama ya tiene otro paciente). Desde esta pantalla el servidor
 *    exige el paciente en esas acciones: si la grilla no tiene a nadie en la cama, pide recargar.
 * 4. Filtra lo que llega y lo que sale (filtro.js, revisión del PR #64): en cada texto de una respuesta cambia los
 *    caracteres que rompen HTML o JS (< " ' ` \ & y «javascript:») por otros de aspecto parecido, y en lo que la
 *    pantalla manda los devuelve a su original. La pantalla de Diego pinta varios campos con innerHTML y dentro de
 *    onclick="…('…')" sin escapar (XSS almacenado); así ninguno se ejecuta y el dato vuelve a la base sin cambios.
 * 5. Dos pestañas en el mismo equipo (arreglo A4): cada petición lleva X-RCE-Persona con el correo de quien esta
 *    pestaña cree tener. Si en otra pestaña entró otra persona, el servidor responde PERSONA_DISTINTA sin hacer nada
 *    y aquí se pide el PIN: si vuelve a entrar la misma persona se reintenta; si entra otra, la página se recarga.
 * 6. Solo lectura (arreglo A5): con RCE_SOLO_LECTURA encendido (CFG.soloLectura) o ante el error SOLO_LECTURA, un
 *    aviso fijo arriba y un mensaje claro en vez del error genérico. El texto es fijo y va por textContent.
 * 7. RUT obligatorio (Manuel, 13-dic-2026): rotula el RUT como obligatorio al ingresar y marca «Falta RUT» en la
 *    tarjeta de un paciente hospitalizado sin un RUT válido. La regla vive en el servidor; aquí solo se avisa.
 * 8. Código del segundo factor para entrar a Coordinación: Django lo exige (`codigo` en COORD_ENTRAR) y la pantalla de
 *    Diego solo pide usuario y clave. Se agrega el campo en sus dos puertas (la pestaña 🔐 y la llave del ➕). El código
 *    viaja en esa única petición: no se guarda ni se registra, y el campo se borra al mandarlo. Si esa petición encuentra
 *    la sesión de la pantalla cerrada, no se repite tras el PIN (como sí se hace con las demás): se borra también la
 *    clave y se piden de nuevo las dos cosas. Aquí solo se mira que tenga 6 dígitos; quien decide es el servidor, y si
 *    lo rechaza se muestra su mensaje. La sesión de Coordinación es de la persona que la abrió: lo exige el servidor, que
 *    responde a cualquier otra como si hubiera vencido. Aquí, al cambiar la persona del equipo se cierra u olvida, y ante
 *    ese «expiró» se vuelve a pedir clave y código. Si eso tapa un anexo del ➕ a medio escribir, lo escrito se conserva
 *    y se avisa que NO se guardó; al entrar vuelve el formulario, y guarda la persona (nunca se reenvía solo).
 * 9. Entrar a Coordinación confirmando en el teléfono (Manuel, 17-dic-2026; servidor: rce/logica/coordinacion_telefono.py).
 *    Bajo «Entrar» de la pestaña 🔐, el botón «📱 Confirmar en mi teléfono»: pide COORD_SOLICITAR (sin usuario ni clave:
 *    la cuenta es la de la persona de esta pantalla), muestra en grande el número de dos cifras y consulta COORD_SOLICITUD
 *    cada 2 s (con la pestaña oculta no consulta: espera a que vuelva a la vista). En el celular, con su sesión, la persona
 *    elige ese número entre tres y confirma SOLO con su huella o Face ID (Manuel, 18-dic-2026; sin PIN). Sin la huella
 *    del servidor, el servidor responde de inmediato que se entra con clave y código, y eso se muestra. Aprobada, la
 *    sesión de Coordinación queda igual que al entrar con clave (COORD_TK, COORD_FIRMA, el bolsillo de Diego y
 *    coordInit). Rechazada o vencida (120 s), se dice y se puede pedir otra (a lo más 5 cada 15 min); pedir otra anula la
 *    anterior. El secreto de la solicitud vive solo en la memoria de esta pestaña mientras dura, y cambiar de persona
 *    corta la consulta. La entrada con clave y código (punto 8) sigue igual.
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
  // Para las acciones de cama (A2): una cama ocupada SIN PATIENT_ID se nombra con el marcador `sin-pid:<cama>`, que el
  // servidor acepta solo si la cama sigue así bajo el candado (M2 de la revisión del PR #68).
  function pidCama(id) {
    var c = camaEnPantalla(id);
    if (!ocupada(c)) return '';
    return String(c.PATIENT_ID || '').trim() || 'sin-pid:' + String(id).trim();
  }
  // Lo que la grilla mostraba en su último pintado (M3): el paciente que la persona VIO, no el que DB tenga al enviar.
  var pintado = {};
  function fotoGrilla() {
    var db = (typeof DB !== 'undefined' && Array.isArray(DB)) ? DB : [];
    var f = {};
    for (var i = 0; i < db.length; i++) f[String(db[i].ID_CAMA)] = pidCama(db[i].ID_CAMA);
    pintado = f;
  }
  var sinEnvolver = window.__rceSinEnvolver = [];
  function envolver(nombre, antes, despues) {
    try {
      var original = window[nombre];
      if (typeof original !== 'function') {   // M3: nunca en silencio (Diego renombró o cambió la función)
        sinEnvolver.push(nombre);
        try { console.warn('[rce-adaptador] no se pudo envolver ' + nombre + ': el paciente se tomará de la grilla.'); } catch (e) {}
        return;
      }
      var envuelta = function () { try { antes.apply(this, arguments); } catch (e) { /* nunca rompe a Diego */ }
        var r = original.apply(this, arguments);
        if (despues) try { despues.apply(this, arguments); } catch (e) { /* nunca rompe a Diego */ }
        return r; };
      // Misma aridad que la de Diego (su guardia ficha_y_antes mira abrirPanel.length === 3; bloque 4b).
      try { Object.defineProperty(envuelta, 'length', { value: original.length }); } catch (e) { /* sigue igual */ }
      window[nombre] = envuelta;
    } catch (e) { sinEnvolver.push(nombre); }
  }
  envolver('abrirPanel', function (id, esIng) {
    visto.panel = { cama: String(id), pid: esIng ? '' : pidEnPantalla(id), marca: esIng ? '' : pidCama(id) };
  });
  // Barrido de la pestaña vieja (PR #78): el paciente de la cama AL ABRIR el formulario, con el marcador `sin-pid:<cama>`
  // si la cama está ocupada sin PATIENT_ID. Nunca se lee DB al enviar: la grilla puede haberse refrescado con otro.
  envolver('escalaDesdeTarjeta', function (id) { visto['escala:' + id] = pidCama(id); });
  envolver('medirDesdeTarjeta', function (kind, id) { visto['eval:' + id] = pidCama(id); });
  envolver('evAbrir', function (id) { visto.ev = { cama: String(id), pid: pidCama(id) }; borrarCodigos(); soltarAnexo(); }, subirLlave);   // ➕ ANEXAR_EVENTO
  // A2: los formularios de cama recuerdan el paciente que tenía la cama al abrirse.
  function recordar(clave) { return function (id) { visto[clave] = { cama: String(id), pid: pidCama(id) }; }; }
  envolver('egreso', recordar('alta'));
  envolver('identAbrir', recordar('ident'));
  envolver('historiaAbrir', recordar('historia'));
  envolver('metasAbrir', recordar('metas'));
  envolver('labPegarAbrir', function (id) { if (id) visto.lab = { cama: String(id), pid: pidCama(id) }; });   // GSA_PEGAR
  // GSA_ASIGNAR (bandeja de gases sin emparejar) ya no se envuelve: Diego la retiró en la 7.29 y la pantalla
  // no tiene gsaBandejaAsignar ni llama a GSA_ASIGNAR (el servidor responde el VALIDACION del retiro si alguien lo hace).
  envolver('eqFechaMenu', recordar('eqFecha'));            // EQUIPO_FILTRO_FECHA
  envolver('eqElegir', recordar('eqStock'));               // ASIGNAR_STOCK desde Equipos
  envolver('stkAbrirCama', function (id, n) { visto.eqStock = { cama: String(n), pid: pidCama(n) }; });   // desde Stock
  // ── 7. «Falta RUT» ──────────────────────────────────────────────────────────────────────────────────────
  // El mismo criterio de camas.rut_identifica. Solo las tarjetas con el ✏️ de identificación (la vista de otro día no).
  function rutIdentifica(r) {
    var t = String(r === undefined || r === null ? '' : r).replace(/[.\s-]/g, '').toUpperCase();
    return /^[0-9]{7,8}[0-9K]$/.test(t) && Number(t.slice(0, -1)) > 0 && (typeof _rutOk !== 'function' || _rutOk(t));
  }
  function marcarFaltaRut() {
    Array.prototype.forEach.call(document.querySelectorAll('#bedGrid .pname-lap'), function (b) {
      var id = (/identAbrir\('([^']*)'\)/.exec(b.getAttribute('onclick') || '') || [])[1];
      var c = id === undefined ? null : camaEnPantalla(id);
      if (!ocupada(c) || rutIdentifica(c.RUT)) return;
      var m = document.createElement('button');
      m.type = 'button'; m.className = 'rceFaltaRut'; m.textContent = '⚠️ Falta RUT';
      m.title = 'Sin RUT quedan incompletos los documentos (pauta APK, exámenes). Toca para completarlo.';
      m.addEventListener('click', function (e) { e.stopPropagation(); window.identAbrir(id); });
      var fila = b.closest('.pname');
      fila.parentNode.insertBefore(m, fila.nextSibling);
    });
  }
  function rotularRut() {
    var rut = document.querySelector('#fRut'), cod = document.querySelector('#fCodHosp');
    var nota = rut && rut.parentNode.querySelector('label span'), lab = cod && cod.parentNode.querySelector('label');
    if (nota) nota.textContent = '(obligatorio al ingresar; en NN, código o ficha)';
    if (lab) lab.textContent = 'Código paciente o N° ficha';
  }
  rotularRut();
  // ── 8. Código del segundo factor en las dos puertas de Coordinación ────────────────────────────────────────
  var puertaCoord = null;      // el campo de la puerta por la que se está entrando
  var codigoEnViaje = '';      // solo mientras _coordEntrarCon arma la petición (es síncrono); apiDjango lo toma de ahí
  var entrandoCoord = false;   // un doble Enter no manda un segundo intento
  var MSG_EN_CURSO = 'Ya hay una entrada a Coordinación en curso: espera un momento.';
  var MSG_OTRA_VEZ = 'Tu sesión en este equipo se había cerrado y no se entró a Coordinación: escribe de nuevo la clave y el código.';
  function campoCodigo(idClave, id, entrar) {
    var clave = document.getElementById(idClave);
    if (!clave) { sinEnvolver.push(idClave); return null; }
    var c = document.createElement('input');
    c.type = 'text'; c.id = id; c.className = clave.className; c.style.cssText = clave.style.cssText;
    c.placeholder = 'Código de 6 dígitos'; c.title = 'El código de tu aplicación de autenticación';
    c.setAttribute('aria-label', 'Código de 6 dígitos de tu aplicación de autenticación');
    c.setAttribute('inputmode', 'numeric'); c.setAttribute('autocomplete', 'one-time-code'); c.maxLength = 7;   // «123 456»
    c.addEventListener('keydown', function (e) { if (e.key === 'Enter') window[entrar](); });
    clave.parentNode.insertBefore(c, clave.nextSibling);
    return c;
  }
  var codigoPestana = campoCodigo('coordClave', 'rceCoordCodigo', 'coordEntrar');
  var codigoLlave = campoCodigo('evLlaveClave', 'rceEvCodigo', 'evLlaveEntrar');
  if (codigoPestana) {   // en la pestaña cada campo lleva su rótulo
    var rotulo = document.createElement('label');
    rotulo.htmlFor = 'rceCoordCodigo'; rotulo.textContent = 'Código de tu aplicación de autenticación';
    rotulo.style.cssText = 'font-size:.78rem;font-weight:700;';
    codigoPestana.parentNode.insertBefore(rotulo, codigoPestana);
  }
  // La llave del ➕ queda más alta con el campo nuevo, y Diego la ubica contando 330 px: que el botón no salga de la vista.
  function subirLlave() {
    var pop = document.getElementById('evPop'), alto = pop.offsetHeight + 24;   // 24: un aviso de dos líneas
    if (pop.offsetTop + alto > window.innerHeight) pop.style.top = Math.max(8, window.innerHeight - alto) + 'px';
  }
  function borrarCodigos() { [codigoPestana, codigoLlave].forEach(function (c) { if (c) c.value = ''; }); }
  envolver('coordEntrar', function () { puertaCoord = codigoPestana; });
  envolver('evLlaveEntrar', function () { puertaCoord = codigoLlave; });
  var entrarDeDiego = window._coordEntrarCon;
  if (typeof entrarDeDiego !== 'function') sinEnvolver.push('_coordEntrarCon');
  else window._coordEntrarCon = function (usuario, clave, ok, fail) {
    if (entrandoCoord) { if (fail) fail(MSG_EN_CURSO); return; }   // fail: Diego reactiva ahí el botón de la llave
    var campo = puertaCoord, codigo = campo ? campo.value.replace(/\s/g, '') : '';
    if (!/^[0-9]{6}$/.test(codigo)) {   // sin código no se gasta un intento
      if (campo) campo.focus();
      if (fail) fail('Escribe el código de 6 dígitos de tu aplicación de autenticación.');
      return;
    }
    function alTerminar(f, bien) { return function (x) {
      entrandoCoord = false;
      ['coordErr', 'evLlaveErr'].forEach(function (id) {   // el aviso de la otra puerta ya no corre
        var e = document.getElementById(id);
        if (e && e.textContent === MSG_EN_CURSO) e.textContent = '';
      });
      if (f) f(x);
      if (bien) pedirLlave();   // si se entró por la pestaña con el ➕ abierto
    }; }
    entrandoCoord = true; codigoEnViaje = codigo; campo.value = '';
    try { entrarDeDiego(usuario, clave, alTerminar(ok, true), alTerminar(fail)); }
    finally { codigoEnViaje = ''; }
  };
  function borrarClaves() {
    borrarCodigos();
    ['coordClave', 'evLlaveClave'].forEach(function (id) { var c = document.getElementById(id); if (c) c.value = ''; });
  }
  // El ➕ abierto muestra la llave o la lista según haya o no sesión de Coordinación.
  function pedirLlave() {
    try { if (document.getElementById('evPop').offsetHeight) { _evLlaveRefrescar(); subirLlave(); } } catch (e) { /* sin ➕ */ }
  }
  function tokenDelBolsillo() { try { return (_coordBolsilloLeer() || {}).token || ''; } catch (e) { return ''; } }
  // Anexo del ➕ que no se guardó porque Coordinación venció o se cerró (N1 de la 2ª revisión de la 7.32). La llave de
  // Diego tapa el formulario y, al volver a entrar, muestra la lista: el primer toque en un tipo borraba lo escrito. Aquí
  // se recuerda que el formulario estaba abierto (los campos de Diego conservan su valor mientras están ocultos), y al
  // entrar de nuevo con clave y código vuelve el formulario con lo escrito y un aviso de que NO se guardó. Nunca se
  // reenvía solo: guarda la persona, tocando 💾 Guardar. Si en el equipo entró otra persona la página se recarga (entro).
  var anexoPendiente = null;   // {cama, tipo, correo}
  var MSG_ANEXO_LLAVE = '⚠️ El evento NO se guardó: tu sesión de Coordinación se cerró. Lo que escribiste sigue aquí: ' +
    'entra con tu clave y tu código, y después toca 💾 Guardar.';
  var MSG_ANEXO_FORM = '⚠️ El evento todavía NO se guardó. Revisa lo escrito y toca 💾 Guardar.';
  var avisoAnexo = document.createElement('div');
  avisoAnexo.id = 'rceEvAviso'; avisoAnexo.setAttribute('role', 'alert');
  (function () {
    var t = document.getElementById('evTitulo');
    if (t && t.parentNode) t.parentNode.insertBefore(avisoAnexo, t.nextSibling); else sinEnvolver.push('evTitulo');
  })();
  function mostrarAvisoAnexo(texto) {
    avisoAnexo.textContent = texto || ''; avisoAnexo.classList.toggle('on', !!texto);
  }
  function soltarAnexo() { anexoPendiente = null; mostrarAvisoAnexo(''); }
  function formularioAnexoAbierto() {
    try {
      var f = document.getElementById('evForm');
      return !!(_evCama && _evTipo && f && !f.classList.contains('hidden') && document.getElementById('evPop').offsetHeight);
    } catch (e) { return false; }
  }
  // Después de cada _evLlaveRefrescar de Diego: con la llave a la vista, el aviso; sin ella, el formulario de vuelta.
  function reponerAnexo() {
    var a = anexoPendiente;
    if (!a) return;
    try {
      if (String(_evCama) !== a.cama || !yo || yo.correo !== a.correo) { soltarAnexo(); return; }
      var llave = document.getElementById('evLlave'), f = document.getElementById('evForm');
      if (llave && !llave.classList.contains('hidden')) { mostrarAvisoAnexo(MSG_ANEXO_LLAVE); subirLlave(); return; }
      _evTipo = a.tipo;
      document.getElementById('evLista').classList.add('hidden');
      f.classList.remove('hidden'); f.style.display = 'flex';
      mostrarAvisoAnexo(MSG_ANEXO_FORM); subirLlave();
    } catch (e) { /* sin ➕ */ }
  }
  envolver('_evLlaveRefrescar', function () {}, reponerAnexo);
  envolver('evCerrar', soltarAnexo);
  envolver('evVolver', soltarAnexo);
  envolver('evTipo', soltarAnexo);
  // El servidor dice que este token ya no vale (venció, o lo abrió otra persona): se olvida, y la pantalla vuelve a pedir
  // clave y código. Solo si sigue siendo el de esta pestaña: una respuesta atrasada no cierra una sesión nueva.
  function coordinacionVencida(tk) {
    if (tokenDelBolsillo() === tk) try { _coordBolsilloBorrar(); } catch (e) { /* sin modo Coordinación */ }
    try {
      if (COORD_TK !== tk) return;
      if (formularioAnexoAbierto()) anexoPendiente = { cama: String(_evCama), tipo: _evTipo, correo: yo && yo.correo };
      COORD_TK = null; COORD_FIRMA = ''; COORD_USUARIO = '';
      coordInit(); pedirLlave();
      if (anexoPendiente) reponerAnexo();   // aunque el candado no tape el formulario, que diga que no se guardó
    } catch (e) { /* ídem */ }
  }
  // Al cambiar la persona del equipo: el token de Coordinación sale de la memoria y del bolsillo de Diego (localStorage).
  function olvidarCoordinacion() {
    borrarCodigos(); pararTelefono('');
    try { COORD_TK = null; COORD_FIRMA = ''; COORD_USUARIO = ''; } catch (e) { /* sin modo Coordinación */ }
    try { _coordBolsilloBorrar(); } catch (e) { /* ídem */ }
  }
  function cerrarCoordinacion() {
    var tk = '';
    try { tk = COORD_TK || ''; } catch (e) { /* sin modo Coordinación */ }
    tk = tk || tokenDelBolsillo();   // la abrió otra pestaña de esta misma persona
    olvidarCoordinacion();
    if (!tk) return Promise.resolve();
    return postJson('/rce/api', { accion: 'COORD_SALIR', datos: { token: tk }, token: '' }).catch(function () {});
  }
  // ── 9. Entrar confirmando en el teléfono ─────────────────────────────────────────────────────────────────
  var SONDEO_MS = 2000;
  var telefono = null;   // {secreto, timer} mientras se espera al teléfono; el secreto nunca sale de esta variable
  var cajaTel = document.createElement('div');
  cajaTel.id = 'rceCoordTel'; cajaTel.setAttribute('role', 'status'); cajaTel.setAttribute('aria-live', 'polite');
  var telTexto = document.createElement('div'), telNumero = document.createElement('div'), telResta = document.createElement('div');
  telTexto.className = 'rceCoordTelTexto'; telNumero.className = 'rceCoordTelNumero'; telResta.className = 'rceCoordTelResta';
  var telCancelar = document.createElement('button');
  telCancelar.type = 'button'; telCancelar.className = 'btn'; telCancelar.textContent = 'Cancelar';
  telCancelar.style.display = 'none';
  telCancelar.addEventListener('click', function () { pararTelefono(''); });
  [telTexto, telNumero, telResta, telCancelar].forEach(function (n) { cajaTel.appendChild(n); });
  var botonTel = document.createElement('button');
  botonTel.type = 'button'; botonTel.id = 'rceCoordTelefono'; botonTel.className = 'btn';
  botonTel.textContent = '📱 Confirmar en mi teléfono';
  botonTel.title = 'Sin clave ni código: apruebas en Kaptus, en tu teléfono, con tu huella o Face ID.';
  botonTel.addEventListener('click', pedirAlTelefono);
  (function () {
    var puerta = document.getElementById('coordPuerta'), entrar = puerta && puerta.querySelector('button.btn-p');
    if (!entrar) { sinEnvolver.push('coordPuerta'); return; }
    entrar.parentNode.insertBefore(botonTel, entrar.nextSibling);
    botonTel.parentNode.insertBefore(cajaTel, botonTel.nextSibling);
  })();
  function mostrarTelefono(texto, numero, resta) {
    telTexto.textContent = texto || ''; telNumero.textContent = numero || ''; telResta.textContent = resta || '';
    telCancelar.style.display = numero ? '' : 'none';
    cajaTel.classList.toggle('on', !!(texto || numero));
    botonTel.disabled = !!numero;
  }
  // Corta la espera (cambio de persona, Cancelar, o terminó) y deja `aviso` a la vista.
  function pararTelefono(aviso) {
    if (telefono && telefono.timer) clearTimeout(telefono.timer);
    telefono = null;
    if (telTexto) mostrarTelefono(aviso, '', '');   // olvidarCoordinacion puede llegar antes de armar el botón
  }
  function pedirAlTelefono() {
    if (telefono) return;
    var e = document.getElementById('coordErr'); if (e) e.textContent = '';
    telefono = { secreto: '', timer: null };
    var este = telefono;
    mostrarTelefono('Pidiendo…', '', '');
    apiDjango('COORD_SOLICITAR', {}).then(function (d) {
      if (telefono !== este) return;
      este.secreto = String(d.solicitud || '');
      mostrarTelefono('Abre Kaptus en tu teléfono y toca este número:', String(d.numero || ''), 'Quedan ' + d.segundos + ' s');
      este.timer = setTimeout(function () { sondear(este); }, SONDEO_MS);
    }, function (err) { if (telefono === este) pararTelefono(String((err && err.message) || err)); });
  }
  function sondear(este) {
    if (telefono !== este) return;
    if (document.hidden) { este.timer = setTimeout(function () { sondear(este); }, SONDEO_MS); return; }   // pestaña oculta
    apiDjango('COORD_SOLICITUD', { solicitud: este.secreto }).then(function (d) {
      if (telefono !== este) return;
      if (d.estado === 'pendiente') {
        telResta.textContent = 'Quedan ' + d.segundos + ' s';
        este.timer = setTimeout(function () { sondear(este); }, SONDEO_MS);
      } else if (d.estado === 'aprobada') {
        pararTelefono('');
        entrarConTelefono(d);
      } else if (d.estado === 'rechazada') {
        pararTelefono('Se rechazó en el teléfono. Si no fuiste tú, avisa a coordinación.');
      } else {
        pararTelefono('La solicitud venció o se reemplazó. Si no te apareció en el teléfono, actívale la huella o Face ID ' +
          'en Kaptus, o entra con tu clave y tu código.');
      }
    }, function (err) { if (telefono === este) pararTelefono(String((err && err.message) || err)); });
  }
  // Lo mismo que hace _coordEntrarCon de Diego al entrar con clave.
  function entrarConTelefono(r) {
    try {
      COORD_TK = r.token; COORD_FIRMA = r.firma; COORD_USUARIO = (yo && yo.correo) || '';
      if (typeof renderPlantBar === 'function') renderPlantBar();
      _coordUltimaAct = Date.now(); _coordBolsilloGuardar();
      coordInit(); toast('🔐 Modo Coordinación · ' + r.firma);
      if (r.debeCambiarClave) coordCambiarClavePedir(true);
      pedirLlave();
    } catch (e) { /* sin modo Coordinación */ }
  }
  envolver('renderGrid', fotoGrilla, marcarFaltaRut);
  envolver('_eqRender', fotoGrilla);
  var hayMovecama = true;
  try { void MOVECAMA; } catch (e) {
    hayMovecama = false; sinEnvolver.push('MOVECAMA');
    try { console.warn('[rce-adaptador] no se encontró MOVECAMA: el traslado tomará el paciente de la grilla.'); } catch (e2) {}
  }
  envolver('mover', function (id) {   // primer clic: el origen; segundo clic: el destino
    var origen = null;
    if (hayMovecama) try { origen = MOVECAMA; } catch (e) { /* sin MOVECAMA, sin captura */ }
    if (origen === null || origen === undefined) visto.moverOrigen = { cama: String(id), pid: pidCama(id) };
    else visto.moverDestino = { cama: String(id), pid: pidCama(id) };
  });
  // Lo que la persona vio: el formulario abierto para esa cama; si no, el último pintado de la grilla; si no, DB.
  function pidVisto(clave, cama) {
    var x = clave && visto[clave];
    if (x && typeof x === 'object' && x.cama === String(cama)) return x.pid;
    if (Object.prototype.hasOwnProperty.call(pintado, String(cama))) return pintado[String(cama)];
    return pidCama(cama);
  }
  // Sin formulario capturado (p. ej. Diego renombró la función, o una guardia guarda sin abrir el panel): lo que la
  // grilla mostraba en su último pintado (M3), nunca DB al enviar. Sin pintado, nada: el servidor pide recargar.
  function pidPintado(cama) {
    return Object.prototype.hasOwnProperty.call(pintado, String(cama)) ? pintado[String(cama)] : '';
  }
  var DE_CAMA = { DAR_ALTA: 'alta', GUARDAR_IDENTIFICACION: 'ident', GUARDAR_HISTORIA_ENTREGA: 'historia',
                  GUARDAR_METAS: 'metas', CONFIRMAR_DISPOSITIVOS: 'panel', LIMPIAR_CAMA: '',
                  EQUIPO_FILTRO_FECHA: 'eqFecha', ASIGNAR_STOCK: 'eqStock', GSA_PEGAR: 'lab' };
  function vacio(v) { return v === undefined || v === null || String(v).trim() === ''; }
  function completar(accion, datos) {
    var d = datos || {};
    try {
      if ((accion === 'EVAL_REGISTRAR' || accion === 'EPISODIO_ESCALA') && vacio(d.patientId)) {
        // Sin captura al abrir (ver __rceSinEnvolver): el del último pintado de la grilla; nunca el de DB al enviar.
        var clave = (accion === 'EVAL_REGISTRAR' ? 'eval:' : 'escala:') + d.idCama;
        var pid = (clave in visto) ? visto[clave] : pidPintado(d.idCama);
        if (pid) d = Object.assign({}, d, { patientId: pid });
      } else if (accion === 'ANEXAR_EVENTO' && vacio(d.patientId)) {
        // Diego manda el patientId de la fila que se mira (_evPid); si esa fila no lo tenía, el de la cama al abrir el ➕.
        var pe = visto.ev && visto.ev.cama === String(d.idCama) ? visto.ev.pid : pidPintado(d.idCama);
        if (pe) d = Object.assign({}, d, { patientId: pe });
      } else if (accion === 'GUARDAR_EVOLUCION' && vacio(d.PATIENT_ID)) {
        // El de la cama al abrir el panel (abrirPanel), con el marcador si no tiene PATIENT_ID; un ingreso va sin él.
        var p = visto.panel && visto.panel.cama === String(d.ID_CAMA) ? visto.panel.marca : pidPintado(d.ID_CAMA);
        if (p) d = Object.assign({}, d, { PATIENT_ID: p });
      } else if (accion === 'ANULAR_EVENTO' && vacio(d.patientId)) {
        // Revisión del PR #75: el paciente del panel abierto (la franja de eventos vive en él); si no, el de la grilla.
        // Solo un PATIENT_ID real: sin él el servidor pide recargar (una cama sin PATIENT_ID no se anula desde aquí).
        // Revisión 2 del PR #75: sin respaldo leído de DB al enviar (hueco M3 del PR #68); sin panel abierto, va vacío.
        var pa = visto.panel && visto.panel.cama === String(d.idCama) ? visto.panel.pid : '';
        if (pa) d = Object.assign({}, d, { patientId: pa });
      } else if (Object.prototype.hasOwnProperty.call(DE_CAMA, accion) && vacio(d.patientId)
                 && !(accion === 'ASIGNAR_STOCK' && !(Number(d.delta) > 0))) {
        var cama = vacio(d.idCama) ? d.ID_CAMA : d.idCama;
        var pc = accion === 'CONFIRMAR_DISPOSITIVOS' && visto.panel && visto.panel.cama === String(cama)
          ? visto.panel.marca : pidVisto(DE_CAMA[accion], cama);
        if (pc) d = Object.assign({}, d, { patientId: pc });
      } else if (accion === 'DESEGRESAR' && vacio(d.patientId) && !vacio(d.idCama)) {
        // Diego manda el patientId de la fila de Archivados; un egreso sin paciente va con el marcador de su cama.
        d = Object.assign({}, d, { patientId: 'sin-pid:' + String(d.idCama).trim() });
      } else if (accion === 'MOVER_A_CAMA_VACIA' && vacio(d.patientId)) {
        var po = pidVisto('moverOrigen', d.idOrigen);
        if (po) d = Object.assign({}, d, { patientId: po });
      } else if (accion === 'INTERCAMBIAR_CAMAS') {
        var extra = {};
        if (vacio(d.patientIdA)) extra.patientIdA = pidVisto('moverOrigen', vacio(d.idCamaA) ? d.idA : d.idCamaA);
        if (vacio(d.patientIdB)) extra.patientIdB = pidVisto('moverDestino', vacio(d.idCamaB) ? d.idB : d.idCamaB);
        if (extra.patientIdA === '') delete extra.patientIdA;
        if (extra.patientIdB === '') delete extra.patientIdB;
        d = Object.assign({}, d, extra);
      }
    } catch (e) { /* si no se puede, va como lo armó la pantalla */ }
    return d;
  }
  window.__rceCompletar = completar;

  // ── 1. api() sobre fetch('/rce/api') ─────────────────────────────────────────────────────────────────────
  function cabeceras(conUso) {
    var h = { 'Content-Type': 'text/plain;charset=utf-8', 'X-CSRFToken': CFG.csrf || '' };
    if (conUso) h['X-RCE-Uso'] = (Date.now() - ultimoUso < PING_MS) ? '1' : '0';
    if (yo && yo.correo) h['X-RCE-Persona'] = encodeURIComponent(yo.correo);   // 5. quien esta pestaña cree tener
    return h;
  }
  // Con `topeMs`, una red colgada se corta a ese plazo y el error lleva `tardo`: no se sabe si el servidor alcanzó a hacerlo.
  function postJson(url, cuerpo, conUso, topeMs) {
    var corte = topeMs ? new AbortController() : null;
    var plazo = corte && setTimeout(function () { corte.abort(); }, topeMs);
    var envio = fetch(url, { method: 'POST', credentials: 'same-origin', headers: cabeceras(conUso), body: JSON.stringify(cuerpo || {}), signal: corte ? corte.signal : undefined })
      .then(function (r) { if (!r.ok) throw new Error('El servidor respondió ' + r.status + '. Reintenta.'); return r.json(); },
            function () { throw new Error('Sin conexión con el servidor: reintenta en un momento.'); });
    if (!corte) return envio;
    return envio.then(function (r) { clearTimeout(plazo); return r; }, function (e) {
      clearTimeout(plazo);
      if (!corte.signal.aborted) throw e;
      var tarde = new Error('El servidor tardó demasiado en responder: reintenta en un momento.');
      tarde.tardo = true;
      throw tarde;
    });
  }
  function sinSesion(r) {
    return r && (r.codigo === 'SESION_INACTIVA' || r.codigo === 'SESION_NO_VALIDA' ||
                 (r.codigo === 'NO_AUTORIZADO' && /Sesi[oó]n no v[aá]lida/i.test(String(r.error || ''))));
  }
  function apiDjango(accion, datos) {
    if (accion === 'COORD_ENTRAR' && codigoEnViaje) datos = Object.assign({}, datos, { codigo: codigoEnViaje });   // 8
    return postJson('/rce/api', { accion: accion, datos: restaurar(completar(accion, datos || {})), token: '' }, true).then(function (r) {
      r = neutralizar(r);
      if (r && r.ok) return r.data;
      if (accion === 'COORD_ENTRAR' && (sinSesion(r) || (r && r.codigo === 'PERSONA_DISTINTA'))) {
        // 8. No se reintenta: el código ya pudo vencer, y ni él ni la clave se quedan esperando el PIN.
        borrarClaves();
        pedirIngreso(r.codigo === 'PERSONA_DISTINTA' ? 'otra' : r.codigo === 'SESION_INACTIVA' ? 'inactiva' : 'vencida');
        throw new Error(MSG_OTRA_VEZ);
      }
      if (sinSesion(r) && accion !== 'GET_LOGIN_INFO') {
        return pedirIngreso(r.codigo === 'SESION_INACTIVA' ? 'inactiva' : 'vencida').then(function () { return apiDjango(accion, datos); });
      }
      if (r && r.codigo === 'PERSONA_DISTINTA') {   // 5. en otra pestaña entró otra persona: nada se hizo
        return pedirIngreso('otra').then(function () { return apiDjango(accion, datos); });
      }
      if (r && r.codigo === 'NO_AUTORIZADO' && /sesi[oó]n de coordinaci[oó]n expir[oó]/i.test(String(r.error || ''))) {
        coordinacionVencida((datos || {}).coordToken || (datos || {}).token || '');   // 8
        throw new Error(r.error + ' No se guardó nada.');   // N1: que el toast diga que no se guardó
      }
      if (r && r.codigo === 'SOLO_LECTURA') { avisoSoloLectura(); throw new Error(MSG_SOLO_LECTURA); }
      throw new Error((r && r.error) || 'Error desconocido');
    });
  }
  window.api = apiDjango;

  // ── 6. Aviso de solo lectura ─────────────────────────────────────────────────────────────────────────────
  var MSG_SOLO_LECTURA = 'El RCE está en modo solo lectura (cambio de servidor en curso): no se guardó nada. ' +
    'Anota lo que ibas a registrar y vuelve a intentarlo cuando desaparezca el aviso amarillo.';
  var soloLectura = false;
  var aviso = document.createElement('div');
  aviso.id = 'rceSoloLectura';
  aviso.setAttribute('role', 'status');
  aviso.textContent = '🔒 Modo solo lectura: puedes consultar todo, pero por ahora no se guardan cambios ' +
    '(cambio de servidor en curso).';
  function avisoSoloLectura() {   // en el flujo, arriba de todo: empuja la barra de Diego en vez de taparla
    if (!aviso.parentNode && document.body) document.body.insertBefore(aviso, document.body.firstChild);
    aviso.classList.add('on');
    soloLectura = true; pintarBoton();
  }
  window.__rceAvisoSoloLectura = avisoSoloLectura;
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
  // Sin inputmode numérico: el PIN admite letras. El mínimo es el que exige el servidor (ingreso.largo_minimo).
  var fPin = el('input', { type: 'password', id: 'rcePin', placeholder: 'PIN', autocomplete: 'current-password', 'class': 'norm' });
  var fTmp = el('input', { type: 'password', id: 'rcePinTemporal', placeholder: 'PIN temporal de coordinación', autocomplete: 'off', 'class': 'tmp' });
  var fNuevo = el('input', { type: 'password', id: 'rcePinNuevo', placeholder: 'PIN nuevo (' + (CFG.largoPin || 8) + ' caracteres o más)', autocomplete: 'new-password', 'class': 'tmp' });
  var fNuevo2 = el('input', { type: 'password', id: 'rcePinNuevo2', placeholder: 'Repite el PIN nuevo', autocomplete: 'new-password', 'class': 'tmp' });
  var bEntrar = el('button', { type: 'button', id: 'rceEntrar', 'class': 'norm' }, 'Entrar');
  var bDefinir = el('button', { type: 'button', id: 'rceDefinir', 'class': 'tmp' }, 'Definir PIN y entrar');
  var bTemporal = el('button', { type: 'button', id: 'rceTengoTemporal', 'class': 'sec norm' }, 'Tengo un PIN temporal de coordinación');
  var bVolver = el('button', { type: 'button', 'class': 'sec tmp' }, 'Volver');
  var bOtra = el('button', { type: 'button', id: 'rceOtraPersona', 'class': 'sec' }, 'Soy otra persona');
  var msg = el('div', { 'class': 'msg', id: 'rceIngMsg', 'aria-live': 'polite' });
  [titulo, sub, fCorreo, fPin, fTmp, fNuevo, fNuevo2, bEntrar, bDefinir, bTemporal, bVolver, bOtra, msg].forEach(function (n) { caja.appendChild(n); });
  ovl.appendChild(caja);

  // «Olvidé mi contraseña» (MOVIL_CODIGO_CORREO): dos pasos, como PrimeraVez.tsx de la app. Con el ajuste apagado no se crea
  // ni un nodo. El PC es de todos: el correo y la hora del pedido viven solo en esta página, y a los 30 minutos (lo que
  // dura el código) se borran aunque nadie vuelva.
  var OTRO_MS = 2 * 60000, VIGENCIA_MS = 30 * 60000, TOPE_MS = 30000;
  var olvido = null;
  if (CFG.codigoCorreo) olvido = (function () {
    var pedido = null, reloj = null, vuelta = 0, textoPrevio = '';
    var bOlvide = el('button', { type: 'button', id: 'rceOlvide', 'class': 'sec norm' }, 'Olvidé mi contraseña');
    var bPedir = el('button', { type: 'button', id: 'rcePedirCodigo', 'class': 'pedir' }, 'Enviarme el código');
    var nota = el('p', { 'class': 'cod', id: 'rceCodigoNota' });
    var fCodigo = el('input', { type: 'text', id: 'rceCodigo', placeholder: 'Código de 8 números', inputmode: 'numeric', autocomplete: 'off', 'class': 'cod' });
    var fClave = el('input', { type: 'password', id: 'rceClaveNueva', placeholder: 'Contraseña nueva (' + (CFG.largoPin || 8) + ' caracteres o más)', autocomplete: 'new-password', 'class': 'cod' });
    var fClave2 = el('input', { type: 'password', id: 'rceClaveNueva2', placeholder: 'Repite la contraseña nueva', autocomplete: 'new-password', 'class': 'cod' });
    var bGuardar = el('button', { type: 'button', id: 'rceGuardarClave', 'class': 'cod' }, 'Guardar contraseña y entrar');
    var bOtroCodigo = el('button', { type: 'button', id: 'rceOtroCodigo', 'class': 'sec cod' });
    var tope = el('p', { 'class': 'cod' }, 'Hay un máximo de códigos por hora y por día: si ya pediste varios y no llega otro, pide un PIN temporal a Coordinación.');
    var bAtras = el('button', { type: 'button', id: 'rceVolverCodigo', 'class': 'sec pedir cod' }, 'Volver');
    caja.insertBefore(bOlvide, bTemporal);
    [bPedir, nota, fCodigo, fClave, fClave2, bGuardar, bOtroCodigo, tope, bAtras].forEach(function (n) { caja.insertBefore(n, bOtra); });

    function limpiar() {
      vuelta++;   // una respuesta que venga en camino ya no cambia la pantalla
      clearInterval(reloj); pedido = null;
      fCodigo.value = fClave.value = fClave2.value = nota.textContent = '';
      ovl.classList.remove('pidiendo', 'codigo');
      ocupar(false);
    }
    function ocupar(si) {
      [bPedir, bGuardar].forEach(function (b) { b.disabled = si; });
      bOtroCodigo.disabled = si || resta() > 0;
    }
    function resta() { return pedido ? Math.ceil((pedido.en + OTRO_MS - Date.now()) / 1000) : 0; }
    function atras() { limpiar(); msg.textContent = ''; sub.textContent = textoPrevio; }
    function latir() {
      if (!pedido || bGuardar.disabled) return;   // con una respuesta en camino no se vence ni se borra nada
      if (Date.now() - pedido.en >= VIGENCIA_MS) { atras(); fCorreo.value = yo && bOtra.style.display !== 'none' ? yo.correo : ''; return; }
      var s = resta();
      bOtroCodigo.textContent = 'Enviar otro código' + (s > 0 ? ' (en ' + Math.floor(s / 60) + ':' + ('0' + s % 60).slice(-2) + ')' : '');
      bOtroCodigo.disabled = s > 0;
    }
    function pedir() {
      if (bPedir.disabled) return;
      var correo = (pedido ? pedido.correo : fCorreo.value).trim();
      msg.textContent = '';
      if (!/^\S+@\S+\.\S+$/.test(correo)) { msg.textContent = 'Escribe tu correo completo.'; return; }
      var mia = vuelta;
      ocupar(true);
      postJson('/rce/codigo', { correo: correo }, false, TOPE_MS).then(function (r) {
        if (mia !== vuelta) return;
        if (r && r.ok) {
          pedido = { correo: correo, en: Date.now() };
          fCodigo.value = '';
          sub.textContent = 'Crea tu contraseña nueva. Es la misma del celular.';
          nota.textContent = 'Si ' + correo + ' es de la unidad, te llegará un código de 8 números. Puede tardar 2 minutos y dura 30. ' +
            'Revisa el correo no deseado y usa el último que llegó.';
          ovl.classList.remove('pidiendo'); ovl.classList.add('codigo');
          clearInterval(reloj); reloj = setInterval(latir, 1000);
          fCodigo.focus();
        } else msg.textContent = (r && r.error) || 'No se pudo pedir el código.';
        ocupar(false); latir();
      }, function (e) { if (mia !== vuelta) return; ocupar(false); msg.textContent = e.message; });
    }
    function guardar() {
      if (!pedido || bGuardar.disabled) return;
      var codigo = fCodigo.value.replace(/\s/g, ''), nueva = fClave.value, correo = pedido.correo, minimo = CFG.largoPin || 8;
      msg.textContent = !/^[0-9]{8}$/.test(codigo) ? 'Escribe los 8 números del código que llegó a tu correo.'
        : nueva.length < minimo ? 'La contraseña debe tener al menos ' + minimo + ' caracteres.'
        : nueva !== fClave2.value ? 'Las dos contraseñas no coinciden.'
        : nueva === codigo ? 'La contraseña nueva no puede ser el código.' : '';
      if (msg.textContent) return;
      // Hasta saber si entró, o hasta el tope, no se puede volver: así casi nunca queda una sesión abierta detrás del ingreso.
      ocupar(true); bAtras.disabled = true;
      function terminar(texto) { bAtras.disabled = false; ocupar(false); msg.textContent = texto; }
      function alIngreso(texto) { terminar(''); atras(); fCorreo.value = correo; msg.textContent = texto; }
      postJson('/rce/clave', { correo: correo, codigo: codigo, pinNuevo: nueva }, false, TOPE_MS).then(function (r) {
        if (!r || !r.ok) { terminar((r && r.error) || 'No se pudo guardar la contraseña.'); return; }
        msg.textContent = 'Contraseña guardada. Entrando…';
        // El código ya se gastó: si entrar falla, se sigue en el ingreso de siempre con la contraseña nueva.
        function sinEntrar(texto) { alIngreso('Tu contraseña quedó guardada. ' + texto); }
        return postJson('/rce/ingreso', { correo: correo, pin: nueva }, false, TOPE_MS).then(function (r2) {
          if (!r2 || !r2.ok) { sinEntrar((r2 && r2.error) || 'Entra con ella.'); return; }
          terminar(''); limpiar(); entro(r2);
        }, function () { sinEntrar('Entra con ella.'); });
      }).catch(function (e) {
        if (e.tardo) alIngreso('No sabemos si tu contraseña se guardó: el servidor no respondió. Prueba entrar con la nueva y, si no sirve, pide otro código.');
        else terminar(e.message + ' Si el código ya no sirve, puede que la contraseña se haya guardado: vuelve y prueba entrar con ella.');
      });
    }
    // El segundo clic de un doble clic cae en el botón que aparece en ese lugar: no cuenta.
    bOlvide.addEventListener('click', function (e) {
      if (e.detail > 1) return;
      textoPrevio = sub.textContent; msg.textContent = ''; fPin.value = '';
      sub.textContent = 'Te enviaremos un código a tu correo.';
      ovl.classList.add('pidiendo'); fCorreo.focus();
    });
    bPedir.addEventListener('click', pedir);
    bOtroCodigo.addEventListener('click', pedir);
    bGuardar.addEventListener('click', guardar);
    bAtras.addEventListener('click', function (e) { if (e.detail < 2) atras(); });
    [fCodigo, fClave, fClave2].forEach(function (f) { f.addEventListener('keydown', function (e) { if (e.key === 'Enter') guardar(); }); });
    return { limpiar: limpiar, pedir: pedir };
  })();
  var bCambiar = el('button', { type: 'button', id: 'rceCambiar', title: 'Cierra tu sesión en este equipo para que entre otra persona' }, '');

  function pintarBoton() {
    bCambiar.textContent = yo ? (soloLectura ? '🔒 Solo lectura · ' : '') + '👤 ' + (yo.firma || yo.correo) + ' · Cambiar de persona' : '';
    bCambiar.classList.toggle('on', !!yo);
  }
  // En un PC va arriba a la derecha, junto a quien usa la app (Manuel, 16-dic-2026); en pantallas angostas, flotando abajo.
  var ancha = window.matchMedia('(min-width:1251px)');
  function ubicarBoton() {
    var ses = document.getElementById('hSes');
    (ancha.matches && ses ? ses : document.body).appendChild(bCambiar);
  }
  ancha.addEventListener('change', ubicarBoton);
  function abrir(modo) {
    ovl.classList.remove('temporal');
    if (olvido) olvido.limpiar();
    msg.textContent = '';
    fPin.value = fTmp.value = fNuevo.value = fNuevo2.value = '';
    var mismo = (modo === 'inactiva' || modo === 'otra') && yo;
    titulo.textContent = !mismo ? 'RCE KINE UCIA' : modo === 'otra' ? 'Otra persona entró en este equipo' : 'Sesión en pausa';
    sub.textContent = mismo && modo === 'otra'
      ? 'En otra pestaña entró otra persona, así que esta pestaña ya no tiene tu sesión. No se guardó nada. ' + (yo.firma || '') + ': ingresa tu PIN para seguir aquí.'
      : mismo ? 'Pasaron ' + (CFG.minutosSinUso || 15) + ' minutos sin uso. ' + (yo.firma || '') + ': ingresa tu PIN para seguir.'
      : modo === 'vencida' ? 'Tu sesión terminó (fin de turno o cierre). Entra con tu correo y tu PIN.'
      : 'Entra con tu correo y tu PIN.';
    fCorreo.value = mismo ? yo.correo : '';
    bOtra.style.display = mismo ? '' : 'none';
    ovl.classList.add('on');
    // En un PC ocupado el temporizador corre tarde: si la persona ya está escribiendo en el ingreso, no se le mueve el foco
    // (se llevaba el PIN al campo del correo: «Correo o PIN incorrecto»).
    setTimeout(function () { if (!caja.contains(document.activeElement)) (mismo ? fPin : fCorreo).focus(); }, 30);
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
    if (!arrancado) { olvidarCoordinacion(); pendiente = null; cerrarOverlay(); if (p) p.resolver(); return; }
    if (antes && antes === r.correo) { pendiente = null; cerrarOverlay(); p.resolver(); return; }
    // Entró otra persona (o se cambió de persona): la pantalla parte de cero con su identidad.
    olvidarCoordinacion();
    msg.textContent = 'Cargando…';
    location.reload();
  }
  // Una respuesta tardía del ingreso no se muestra en los pasos del código.
  function enCodigo() { return ovl.classList.contains('pidiendo') || ovl.classList.contains('codigo'); }
  function entrar() {
    if (bEntrar.disabled) return;   // Enter no pasa por el botón: sin esto se enviaría dos veces
    msg.textContent = '';
    ocupado(bEntrar, true);
    postJson('/rce/ingreso', { correo: fCorreo.value.trim(), pin: fPin.value }, false, TOPE_MS).then(function (r) {
      ocupado(bEntrar, false);
      if (r && r.ok) { entro(r); return; }
      fPin.value = '';
      if (!enCodigo()) msg.textContent = (r && r.error) || 'No se pudo entrar.';
    }, function (e) { ocupado(bEntrar, false); fPin.value = ''; if (!enCodigo()) msg.textContent = e.message; });   // PC compartido: el PIN no se queda escrito
  }
  function definir() {
    if (bDefinir.disabled) return;
    msg.textContent = '';
    if (fNuevo.value !== fNuevo2.value) { msg.textContent = 'Los dos PIN nuevos no coinciden.'; return; }
    ocupado(bDefinir, true);
    var correo = fCorreo.value.trim(), nuevo = fNuevo.value, guardado = false;
    postJson('/rce/pin', { correo: correo, pinTemporal: fTmp.value, pinNuevo: nuevo }, false, TOPE_MS).then(function (r) {
      if (!r || !r.ok) { ocupado(bDefinir, false); msg.textContent = (r && r.error) || 'No se pudo definir el PIN.'; return; }
      guardado = true;
      return postJson('/rce/ingreso', { correo: correo, pin: nuevo }, false, TOPE_MS).then(function (r2) {
        ocupado(bDefinir, false);
        if (r2 && r2.ok) entro(r2); else msg.textContent = (r2 && r2.error) || 'No se pudo entrar.';
      });
    }).catch(function (e) {
      ocupado(bDefinir, false);
      fTmp.value = fNuevo.value = fNuevo2.value = '';
      if (enCodigo()) return;
      msg.textContent = guardado ? 'Tu PIN nuevo quedó guardado. Vuelve y entra con él.'
        : e.message + ' Si el PIN temporal ya no sirve, puede que el nuevo se haya guardado: vuelve y prueba entrar con él.';
    });
  }
  function salir() { return postJson('/rce/salir', {}).catch(function () {}); }
  function cambiarPersona() {
    cerrarCoordinacion().then(salir).then(function () {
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
  [fCorreo, fPin].forEach(function (f) { f.addEventListener('keydown', function (e) { if (e.key !== 'Enter') return; if (ovl.classList.contains('pidiendo')) olvido.pedir(); else entrar(); }); });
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
    ubicarBoton();
    if (CFG.soloLectura) avisoSoloLectura();
    pintarBoton();
    if (yo) arrancar(); else pedirIngreso('inicio').then(arrancar);
  });
})();
