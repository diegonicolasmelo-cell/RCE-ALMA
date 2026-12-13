import { useServicios } from "../app/contexto";
import { Aviso } from "../celular/componentes";
import type { EstadoHojas } from "./apkDocumento";

const cuantas = (n: number, una: string, varias: string): string => (n === 1 ? `1 ${una}` : `${n} ${varias}`);

/**
 * Barra de arriba: lo que impide que las hojas APK queden guardadas y completas. Solo en el PC de respaldo (el que tiene
 * la carpeta, o ya guardó hojas): los otros PC de la unidad no tienen nada que arreglar.
 */
export function AvisoHojas({ hojas }: { readonly hojas: EstadoHojas }) {
  const { local } = useServicios();
  if (local || !hojas.deRespaldo) return null;
  const { carpeta, permiso, faltan, errores, sinRun, distintas, huerfanas } = hojas;
  const egresados = sinRun.filter((h) => !h.ep.activo).length;
  const ver = <button type="button" className="btn sm" onClick={() => document.getElementById("hojas-apk")?.scrollIntoView({ behavior: "smooth" })}>Ver las hojas APK</button>;
  const porGuardar = faltan > 0 ? ` Hay ${cuantas(faltan, "hoja", "hojas")} por guardar.` : "";
  const avisos = [
    carpeta === null && <Aviso key="carpeta" tipo="crit">Este PC guardaba las hojas APK y ya no tiene carpeta elegida.{porGuardar} {ver}</Aviso>,
    carpeta !== null && permiso === false && <Aviso key="permiso" tipo="crit">Las hojas APK no se están guardando: falta confirmar el permiso de la carpeta «{carpeta}».{porGuardar} <button type="button" className="btn sm" onClick={() => void hojas.confirmarPermiso()}>Confirmar ahora</button></Aviso>,
    errores.length > 0 && <Aviso key="error" tipo="crit">No se pudo guardar {cuantas(errores.length, "hoja APK", "hojas APK")} ({errores.join(", ")}). Revisa que la carpeta «{carpeta}» siga en su lugar. Se reintenta sola cada minuto. {ver}</Aviso>,
    sinRun.length > 0 && <Aviso key="run" tipo="warn">{cuantas(sinRun.length, "hoja APK sin RUN", "hojas APK sin RUN")}: no {sinRun.length === 1 ? "cuenta" : "cuentan"} como {sinRun.length === 1 ? "guardada" : "guardadas"}.{egresados > 0 ? ` ${cuantas(egresados, "es de un paciente egresado", "son de pacientes egresados")} y hay que escribir su RUN.` : ""} {ver}</Aviso>,
    ...distintas.map((d) => <Aviso key={d.join()} tipo="crit">Hay hojas de una misma estadía con RUN distintos: {d.map((n) => `«${n}»`).join(" y ")}. Revisa la ficha y borra de la carpeta la que esté mal.</Aviso>),
    huerfanas.length > 0 && <Aviso key="huerfanas" tipo="warn">Hojas sin RUN de pacientes que ya no están en Kaptus: {huerfanas.map((n) => `«${n}»`).join(", ")}. Si no sirven, bórralas de la carpeta.</Aviso>
  ].filter(Boolean);
  if (avisos.length === 0) return null;
  return <div className="stack" role="status" aria-label="Avisos de las hojas APK" style={{ gap: 8, marginBottom: 16 }}>{avisos}</div>;
}
