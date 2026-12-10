/* Filtro de lo que la pantalla de Diego recibe y manda (bloque 4a; revisión de seguridad del PR #64, GRAVE 1).
 *
 * La pantalla de Diego arma HTML con plantillas e innerHTML y mete datos sin escapar en cuatro contextos:
 *   texto            <span>${c.NOMBRE}</span>
 *   atributo         <div title="${c.NOMBRE}">
 *   cadena JS        onclick="mover('${c.ID_CAMA}')"      (dentro de un manejador: el HTML decodifica entidades antes)
 *   URL              <a href="${x.foto}">
 * No se puede editar su archivo, así que el adaptador limpia cada texto de cada respuesta de /rce/api ANTES de que
 * Diego lo vea (y lo guarde en IndexedDB/localStorage). Método: cambiar cada carácter que puede romper alguno de esos
 * contextos por un carácter de aspecto parecido que no significa nada para HTML ni para JS:
 *   <  (si abre etiqueta; menos <b> y </b>, que Django manda a propósito)  → ‹ U+2039
 *   "                                                                     → ＂ U+FF02
 *   '                                                                     → ʼ U+02BC (O'Ryan se ve OʼRyan)
 *   `                                                                     → ˋ U+02CB
 *   \  (escaparía la comilla de cierre de una cadena JS)                  → ＼ U+FF3C
 *   &  (si forma una entidad: &#…, &nombre; o &quot/&lt/&gt/&amp sin «;») → ＆ U+FF06 («A & B», «R&D», «?a=1&b=2» no)
 *   :  de «javascript:»                                                   → ∶ U+2236
 * No se usan entidades (&#39;, &quot;): dentro de onclick="…" el navegador las decodifica antes de correr el JS, así que
 * no protegen la cadena; y en un input (.value) o en textContent se verían tal cual.
 *
 * Ida y vuelta: `restaurar` deshace el cambio en todo lo que la pantalla MANDA a /rce/api. Así, si la pantalla vuelve a
 * guardar un dato que recibió (la ficha de identificación, el texto de una evolución, un id de cama), queda en la
 * base exactamente como estaba (O'Ryan, «grave», R&B). Costo: si alguien escribe A PROPÓSITO uno de esos siete
 * caracteres de aspecto parecido, se guarda como su original (ʼ → '). Lo que se imprime o exporta desde la pantalla
 * (CSV, PDF) sale con el carácter de aspecto parecido.
 *
 * Un texto que es JSON (objeto o lista: las columnas *_JSON) se filtra por dentro (valores y claves) y se vuelve a
 * serializar, para que JSON.parse de Diego siga funcionando; solo se reescribe si algo cambió.
 * Las CLAVES de los objetos también se filtran, en todos los niveles (segunda revisión del PR #64, GRAVE 1): el servidor
 * usa texto libre como clave (EXT_MOTIVO en `motivosFuera` de GET_INDICADORES, motivos y procedimientos en GET_STATS) y
 * Diego las pinta con Object.keys sin escapar. Los nombres de columna ([A-Za-z0-9_]) no cambian; una clave que es un id
 * se filtra igual que el mismo id como valor, así siguen calzando. Dos claves distintas que filtran igual se pisarían
 * (solo si una trae el carácter de aspecto parecido y la otra el original: despreciable). */
(function (raiz) {
  'use strict';
  var ETIQUETA = /<(?!\/?b>)(?=[A-Za-z\/!?])/g;
  var ENTIDAD = /&(?=#|[A-Za-z][A-Za-z0-9]*;|quot|lt|gt|amp)/gi;
  var ESQUEMA = /(j\s*a\s*v\s*a\s*s\s*c\s*r\s*i\s*p\s*t\s*):/gi;
  var SIMPLES = /["'`\\]/g;
  var POR = { '"': '＂', "'": 'ʼ', '`': 'ˋ', '\\': '＼' };
  var DE = { '＂': '"', 'ʼ': "'", 'ˋ': '`', '＼': '\\', '‹': '<', '＆': '&' };
  var VUELTA = /[＂ʼˋ＼‹＆]/g;
  var ESQUEMA_VUELTA = /(j\s*a\s*v\s*a\s*s\s*c\s*r\s*i\s*p\s*t\s*)∶/gi;
  var PELIGRO = /[<&"'`\\:]/;

  function pareceJson(s) {
    var t = s.trim();
    var a = t.charAt(0), z = t.charAt(t.length - 1);
    return t.length > 1 && ((a === '{' && z === '}') || (a === '[' && z === ']'));
  }
  // Aplica `fn` a cada texto de un valor (y a las claves si `claves`). Devuelve un valor nuevo; no muta la entrada.
  function recorrer(x, fn, claves) {
    if (typeof x === 'string') return fn(x);
    if (Array.isArray(x)) { var l = new Array(x.length); for (var i = 0; i < x.length; i++) l[i] = recorrer(x[i], fn, claves); return l; }
    if (x && typeof x === 'object') {
      var o = {};
      for (var k in x) if (Object.prototype.hasOwnProperty.call(x, k)) o[claves ? fn(k) : k] = recorrer(x[k], fn, claves);
      return o;
    }
    return x;
  }
  function porDentroDeJson(s, fn) {
    if (!pareceJson(s)) return null;
    var v;
    try { v = JSON.parse(s); } catch (e) { return null; }
    if (!v || typeof v !== 'object') return null;
    var nuevo = JSON.stringify(recorrer(v, fn, true));
    return nuevo === JSON.stringify(v) ? s : nuevo;
  }

  function neutralizarTexto(s) {
    if (!PELIGRO.test(s)) return s;
    var j = porDentroDeJson(s, neutralizarTexto);
    if (j !== null) return j;
    return s.replace(ETIQUETA, '‹').replace(ENTIDAD, '＆').replace(ESQUEMA, '$1∶')
      .replace(SIMPLES, function (c) { return POR[c]; });
  }
  function restaurarTexto(s) {
    var j = porDentroDeJson(s, restaurarTexto);
    if (j !== null) return j;
    return s.replace(ESQUEMA_VUELTA, '$1:').replace(VUELTA, function (c) { return DE[c]; });
  }

  var filtro = {
    // Lo que llega del servidor, antes de que Diego lo vea.
    neutralizar: function (x) { return recorrer(x, neutralizarTexto, true); },
    // Lo que la pantalla manda al servidor: deshace el cambio (ida y vuelta exacta).
    restaurar: function (x) { return recorrer(x, restaurarTexto, true); },
    neutralizarTexto: neutralizarTexto,
    restaurarTexto: restaurarTexto
  };
  if (typeof module === 'object' && module && module.exports) module.exports = filtro;
  else raiz.__rceFiltro = filtro;
})(typeof window !== 'undefined' ? window : this);
