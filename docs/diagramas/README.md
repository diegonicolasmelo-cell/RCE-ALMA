# Diagramas del backend

Dibujados desde el código de `servidor/` en `develop`, commit `7b17567` (13-dic-2026). Muestran lo que el código hace,
no lo que está encendido en producción: eso depende del `.env` del servidor, que no se consultó.

| Documento | Contenido |
|---|---|
| [1 · Diagramas de flujo](1-flujos-backend.md) | Entradas, `POST /rce/api`, `/movil/exec`, Kaptus TENS, guardar evolución, sincronizar, espejo, traslado y tareas programadas |
| [2 · UML](2-uml.md) | Componentes, despliegue, clases, secuencias y estados |
| [3 · Procesos BPMN](3-bpmn.md) | Episodio del paciente, registro desde el celular, primera clave, Kaptus TENS, despliegue y corte |

## Cómo editarlos

- Los de flujo y UML son Mermaid: se edita el texto y GitHub los dibuja solo.
- Los procesos son BPMN 2.0. Se abre el archivo de `bpmn/` en Camunda Modeler o en [demo.bpmn.io](https://demo.bpmn.io),
  y al guardar se reemplaza también su `.svg`.

## Cuándo actualizarlos

Cuando cambie el orden de las puertas (`movil/puerta.py`, `rce/api/despachador.py`), un `models.py`,
`despliegue/crontab.txt` o el guion del corte.
