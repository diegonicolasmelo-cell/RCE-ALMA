import { useMudanza, olvidarMudanza } from "../datos/mudanza";
import { fragmentoDeConfig } from "./ConectarCelular";

/**
 * «Kaptus cambió de servidor» (8-dic-2026): aparece cuando el servidor antiguo responde que se mudó, encima de
 * cualquier pantalla (también del ingreso). «Cambiar ahora» hace lo mismo que pegar el enlace para celulares.
 */
export function AvisoMudanza() {
  const enlace = useMudanza((s) => s.enlace);
  const fragmento = enlace ? fragmentoDeConfig(enlace) : null;
  if (!fragmento) return null;
  const cambiar = (): void => {
    olvidarMudanza();
    // Al recargar con el fragmento, la app guarda la conexión nueva y lo borra de la barra (servicios.ts).
    window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}${fragmento}`);
    window.location.reload();
  };
  return (
    <div className="aviso-mudanza" role="alertdialog" aria-modal="true" aria-labelledby="aviso-mudanza-titulo">
      <div className="card stack" style={{ gap: 10, maxWidth: 420 }}>
        <b id="aviso-mudanza-titulo" style={{ fontSize: 17 }}>Kaptus cambió de servidor</b>
        <p className="small" style={{ margin: 0 }}>
          Este celular sigue conectado a la dirección antigua: lo que registras aquí no lo ven tus colegas.
          Cámbiate ahora; lo que tienes sin subir no se pierde y sale hacia el servidor nuevo.
        </p>
        <p className="small muted" style={{ margin: 0 }}>Si al entrar te pide crear tu contraseña de nuevo, es normal: pasa una sola vez.</p>
        <button type="button" id="btn-cambiar-servidor" className="btn primary" onClick={cambiar}>Cambiar ahora</button>
      </div>
    </div>
  );
}
