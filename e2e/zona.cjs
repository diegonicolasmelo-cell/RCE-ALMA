/**
 * Zona horaria en que AHORA son las `hora` (con los minutos reales): así un recorrido corre siempre de día o siempre de
 * noche, sin tocar el reloj. En los nombres «Etc/GMT» el signo va al revés: Etc/GMT+3 es UTC-3.
 */
exports.zonaConHora = (hora, ahora = new Date()) => {
  const dif = ((hora - ahora.getUTCHours() + 36) % 24) - 12;
  return `Etc/GMT${dif > 0 ? "-" : "+"}${Math.abs(dif)}`;
};
