# Diagramas de flujo del backend

Cada diagrama sigue el orden real de ejecución del código de `servidor/`. Corte: `develop` en `7b17567` (13-dic-2026).
En rojo, lo que termina en rechazo. Los códigos en mayúsculas son los literales que devuelve el servidor.

- [1. Mapa de entradas](#1-mapa-de-entradas)
- [2. Pantalla del RCE: `POST /rce/api`](#2-pantalla-del-rce-post-rceapi)
- [3. Celular de kinesiología: `/movil/exec`](#3-celular-de-kinesiología-movilexec)
- [4. Kaptus TENS: `POST /` y `/exec`](#4-kaptus-tens-post--y-exec)
- [5. Guardar una evolución](#5-guardar-una-evolución)
- [6. Sincronizar el celular y entregar al RCE](#6-sincronizar-el-celular-y-entregar-al-rce)
- [7. Espejo hacia la planilla de Google](#7-espejo-hacia-la-planilla-de-google)
- [8. Traslado de la planilla a la base](#8-traslado-de-la-planilla-a-la-base)
- [9. Tareas programadas](#9-tareas-programadas)

## 1. Mapa de entradas

Todas las rutas públicas y la base que toca cada una. Fuente: `kaptus/urls.py`, `rce/enrutador.py`.

```mermaid
flowchart LR
  PC["Pantalla del RCE<br/>(navegador)"] -->|"cookie + CSRF"| R["/rce/ · /rce/api<br/>app rce"]
  CEL["Celular Kaptus Kine<br/>y PC de estación"] -->|"llave y/o sesión"| M["/movil/exec<br/>app movil"]
  TENS["Kaptus TENS"] -->|"llave + sesión"| T["/ · /exec<br/>app tens"]
  CO["Coordinación TENS"] -->|"contraseña + TOTP"| C["/coordinacion/<br/>app coordinacion"]
  VIG["Vigía"] -->|"GET"| S["/salud"]
  VIEJO["Pulse (retirado)"] --> P["/pulse/exec<br/>siempre PUERTA_CERRADA"]

  R -->|"lógica clínica"| BR[("Base clínica<br/>alias rce")]
  M -->|"lógica clínica"| BR
  R -->|"sesiones y límites"| BD[("Base default<br/>TENS, cuentas, sesiones")]
  M -->|"sesiones y límites"| BD
  T --> BD
  C --> BD
  S -->|"comprueba"| BD
```

## 2. Pantalla del RCE: `POST /rce/api`

Una sola dirección para las 102 acciones (52 de lectura y 50 de escritura). Responde HTTP 200 siempre, salvo 405.
Fuente: `rce/api/vistas.py`, `rce/api/despachador.py`, `rce/logica/indivisible.py`.

```mermaid
flowchart TD
  A(["POST /rce/api"]) --> B{"¿Hay base clínica?"}
  B -->|no| X1["INTERNO<br/>SIN_BASE_CLINICA"]
  B -->|sí| C{"¿Más de 1.200 por minuto<br/>desde este origen?"}
  C -->|sí| X2["OCUPADO_REINTENTAR"]
  C -->|no| D{"¿Cuerpo de hasta 3 MB<br/>y JSON válido?"}
  D -->|no| X3["VALIDACION"]
  D -->|sí| E{"¿Trae cookie<br/>de pantalla?"}
  E -->|sí| F{"¿CSRF, sesión viva<br/>y misma persona?"}
  F -->|no| X4["NO_AUTORIZADO · SESION_NO_VALIDA<br/>SESION_INACTIVA · PERSONA_DISTINTA"]
  E -->|"no: token del cuerpo solo si<br/>RCE_API_TOKEN_CUERPO"| G
  F -->|sí| G{"¿RCE_SOLO_LECTURA y<br/>no es lectura?"}
  G -->|sí| X5["SOLO_LECTURA"]
  G -->|no| H{"¿Acción pública?<br/>(GET_LOGIN_INFO)"}
  H -->|sí| Z(["Respuesta ok"])
  H -->|no| I{"¿Sesión con firma activa<br/>en KINESIOLOGOS?"}
  I -->|no| X6["NO_AUTORIZADO"]
  I -->|sí| J{"¿Identificadores limpios<br/>y acción conocida?"}
  J -->|no| X7["VALIDACION"]
  J -->|sí| K{"¿Trae el paciente<br/>que veía en la cama?"}
  K -->|"no, y hacía falta"| X8["VALIDACION<br/>+ RECHAZADO en bitácora si es auditada"]
  K -->|sí| L{"¿Cómo corre<br/>la acción?"}
  L -->|"lectura / otra base"| M["Ejecuta sin<br/>transacción común"]
  M --> N["Registro de accesos<br/>si salió nombre o RUT"]
  N --> Z
  L -->|indivisible| O["Transacción + candado movil<br/>(espera hasta 10 s)"]
  O -->|"no lo obtiene"| X9["LOCK_TIMEOUT"]
  O --> Q["Ejecuta la acción"]
  Q --> S{"¿Resultado ok?"}
  S -->|no| T["Deshace todo<br/>y anota el rechazo aparte"]
  T --> X10["Rechazo de la acción"]
  S -->|sí| U["Accesos + AUDIT_LOG<br/>+ tareas del espejo"]
  U -->|"fallan la bitácora y su repuesto"| X11["INTERNO<br/>No se guardó nada"]
  U --> V["COMMIT"] --> Z

  classDef mal fill:#fde8e8,stroke:#b42318,color:#7a1a12
  class X1,X2,X3,X4,X5,X6,X7,X8,X9,X10,X11 mal
```

`GENERAR_REM` es la excepción: corre indivisible, pero toma el candado recién al final. Un interbloqueo de MariaDB
repite la vuelta completa, hasta 3 veces.

## 3. Celular de kinesiología: `/movil/exec`

28 acciones por POST y 3 lecturas por GET. `sesión exigida` = `MOVIL_EXIGIR_SESION` o `MOVIL_SIN_LLAVE`.
Fuente: `movil/vistas.py`, `movil/puerta.py`, `movil/ingreso.py`.

```mermaid
flowchart TD
  A(["Petición a /movil/exec"]) --> B{"¿Hay base clínica?"}
  B -->|no| X1["SIN_BASE_CLINICA<br/>o PUERTA_CERRADA"]
  B -->|sí| C{"¿Más de 1.200 por minuto<br/>desde este origen?"}
  C -->|sí| X2["OCUPADO_REINTENTAR"]
  C -->|no| D{"¿Método?"}

  D -->|GET| G1{"¿Qué recurso?"}
  G1 -->|referencia| G2{"¿Llave de estación?"}
  G2 -->|no| X3["TOKEN_INVALIDO"]
  G2 -->|sí| G3(["Bloques de identidad cifrados"])
  G1 -->|"dotacion o ninguno"| G4{"¿La app puede entrar<br/>y la sesión vale?"}
  G4 -->|no| X4["TOKEN_INVALIDO<br/>o SESION_INVALIDA"]
  G4 -->|"sí, registros"| G5["Trae correcciones del RCE<br/>(máx. 1 vez por minuto)"]
  G4 -->|"sí, dotacion"| G7(["Lista de la dotación"])
  G5 --> G6(["Registros desde el cursor"])

  D -->|POST| P1{"¿Llave de app o estación?<br/>(o modo sin llave)"}
  P1 -->|no| X5["PUERTA_CERRADA"]
  P1 -->|sí| P2{"¿La llave corresponde<br/>a la acción?"}
  P2 -->|no| X6["TOKEN_INVALIDO"]
  P2 -->|sí| P3{"¿Acción disponible?"}
  P3 -->|no| X7["ACCION_DESCONOCIDA"]
  P3 -->|sí| P4{"¿RCE_SOLO_LECTURA<br/>y la acción escribe?"}
  P4 -->|sí| X8["OCUPADO_REINTENTAR<br/>el celular guarda y reintenta"]
  P4 -->|no| P5{"Si la acción exige sesión:<br/>¿vale y es del autor?"}
  P5 -->|no| X9["SESION_INVALIDA"]
  P5 -->|sí| P6{"¿Tipo de acción?"}
  P6 -->|lectura| P7["Ejecuta directo"] --> Z(["Respuesta JSON"])
  P6 -->|"sincronizar · errorCelular"| P8["Maneja su propia<br/>transacción"] --> Z
  P6 -->|"otra escritura"| P9["Transacción + candado movil<br/>(espera hasta 20 s)"]
  P9 -->|"ocupado, o fallan la bitácora y su repuesto"| X10["OCUPADO_REINTENTAR"]
  P9 --> Z

  classDef mal fill:#fde8e8,stroke:#b42318,color:#7a1a12
  class X1,X2,X3,X4,X5,X6,X7,X8,X9,X10 mal
```

> **A revisar.** «Trae correcciones del RCE» escribe en `MOVIL_EVENTOS`, y `leer` no se corta con `RCE_SOLO_LECTURA=1`
> (ni por GET ni por POST). `rce/api/solo_lectura.py` dice que con el interruptor ninguna escritura entra por Django.

## 4. Kaptus TENS: `POST /` y `/exec`

Cuatro acciones: `entrar`, `activar`, `sincronizar` y `salir`.
Fuente: `tens/vistas.py`, `tens/servicio/procesar.py`, `acceso.py`, `sincronizar.py`, `pertenencias.py`.

```mermaid
flowchart TD
  A(["POST / o /exec"]) --> B{"¿JSON válido y<br/>dentro del tope?"}
  B -->|no| X1["FORMATO"]
  B -->|sí| C{"¿Pasó el límite de<br/>peticiones o fallos?"}
  C -->|sí| X2["OCUPADO_REINTENTAR<br/>+ auditoría limite"]
  C -->|no| D{"¿Llave correcta?"}
  D -->|no| X3["LLAVE"]
  D -->|sí| E{"¿Acción?"}
  E -->|desconocida| X4["ACCION"]
  E -->|salir| S1["Cierra la sesión"] --> Z(["Respuesta ok"])

  E -->|"entrar / activar"| L1{"¿Persona activa<br/>y sin bloqueo?"}
  L1 -->|no| X5["PIN o CODIGO si no existe<br/>DESACTIVADA · BLOQUEADA"]
  L1 -->|sí| L2{"¿PIN o código correcto?"}
  L2 -->|no| L3["Suma un fallo<br/>al 5.º bloquea y cierra sesiones"]
  L3 --> X6["PIN · CODIGO · BLOQUEADA"]
  L2 -->|sí| L4["Abre sesión de 13 h<br/>guarda solo la huella del token"] --> Z

  E -->|sincronizar| R1["Toma el candado único"]
  R1 --> R2{"¿Sesión vigente?"}
  R2 -->|no| X7["SESION"]
  R2 -->|sí| R3{"¿Trae algo y la escritura<br/>está apagada?"}
  R3 -->|sí| X8["SOLO_LECTURA"]
  R3 -->|no| R4["Cada registro: repetido = aceptado<br/>malo = FORMATO, CORRIGE o ANULADO"]
  R4 --> R5["Cada pertenencia: versión nueva<br/>o entrega, con 10 motivos de rechazo"]
  R5 --> R6["Baja hasta 500 novedades,<br/>pacientes visibles y totales"] --> Z

  classDef mal fill:#fde8e8,stroke:#b42318,color:#7a1a12
  class X1,X2,X3,X4,X5,X6,X7,X8 mal
```

Un registro de un paciente que no está en el censo se acepta y queda marcado `revisar`. El censo se llena desde la
tabla `CensoEnsayo`: en este código no hay conexión con el RCE ni con la planilla.

## 5. Guardar una evolución

`GUARDAR_EVOLUCION`, ya autorizada por el despachador (diagrama 2) y dentro de su transacción.
Fuente: `rce/logica/evolucion_escritura.py`, `evolucion_efectos.py`, `evolucion_comun.py`.

```mermaid
flowchart TD
  A(["GUARDAR_EVOLUCION"]) --> B{"¿Largos, rangos y<br/>TURNO_KEY válidos?"}
  B -->|no| X(["VALIDACION: deshace todo y anota<br/>GUARDAR_EVOLUCION_RECHAZADO"])
  B -->|sí| C["Lee la cama<br/>bajo el candado"]
  C --> D{"¿La cama y el paciente son<br/>los que veía la pantalla?"}
  D -->|"no: pestaña vieja, cama libre<br/>u otro paciente"| X
  D -->|sí| E{"¿Cambio de vía aérea<br/>declarado?"}
  E -->|"no, sin evento ni motivo"| X
  E -->|sí| F{"¿Ya hay evolución de esa<br/>cama y ese turno?"}
  F -->|no| G1["Crea CAMA_cama_turno"]
  F -->|"sí, del mismo paciente"| G2["Fusiona y actualiza"]
  F -->|"sí, de otro paciente"| G3{"¿Turno pasado?"}
  G3 -->|sí| X
  G3 -->|no| G4["Crea fila aparte<br/>con sufijo del paciente"]
  G1 & G2 & G4 --> H["Calcula días, contadores,<br/>respiratorio y texto"]
  H --> I["EVOLUCIONES"]
  I --> J["Hitos y NOTIFICACIONES"]
  J --> K["PROCEDIMIENTOS<br/>(reemplaza los de la evolución)"]
  K --> L["TIMELINE<br/>(reemplaza los automáticos del turno)"]
  L --> M{"¿Es el turno más<br/>reciente de la cama?"}
  M -->|sí| N1["Actualiza CAMAS_ESTADO"]
  M -->|no| N2["Solo TIMELINE_JSON:<br/>la cama no retrocede"]
  N1 & N2 --> O["EVALUACIONES y<br/>REINTUBACIONES"]
  O --> P["AUDIT_LOG + tareas del espejo"]
  P --> Z(["COMMIT y respuesta con<br/>idEvolucion y texto"])

  classDef mal fill:#fde8e8,stroke:#b42318,color:#7a1a12
  class X mal
```

## 6. Sincronizar el celular y entregar al RCE

Son dos transacciones separadas: lo del celular queda guardado aunque el RCE no responda.
Fuente: `movil/registros.py`, `movil/enlace.py`, `rce/logica/kaptus_lote.py`.

```mermaid
flowchart TD
  A(["sincronizar"]) --> B{"¿Viene nombre, RUT<br/>u otra identidad?"}
  B -->|sí| X1["PAYLOAD_CON_IDENTIDAD"]
  B -->|no| C{"¿El perfil puede<br/>escribir esto?"}
  C -->|no| X2["SOLO_LECTURA<br/>o SOLO_MEDICO"]
  C -->|sí| D["Transacción 1 + candado movil"]
  D -->|ocupado| X3["OCUPADO_REINTENTAR"]
  D --> E["MOVIL_EPISODIOS → CONTROLES →<br/>EVENTOS → APK<br/>id repetido = duplicado"]
  E --> F["Bitácora + cola PendienteRce"]
  F --> G["COMMIT 1"]
  G --> H{"¿Enlace activo<br/>y hay ítems?"}
  H -->|no| Z(["ok: el celular<br/>vacía su cola"])
  H -->|sí| I["Toma hasta 200 ítems:<br/>nuevos + en cola"]
  I --> J["Transacción 2:<br/>traslados de cama → equipos → filtros"]
  J --> K{"Por ítem: ¿id, hora, cama<br/>y paciente calzan?"}
  K -->|no| L["Rechazado con motivo<br/>no se reintenta"]
  K -->|"ya estaba"| M["Recibido sin repetir"]
  K -->|sí| N["KAPTUS_CONTROLES<br/>o KAPTUS_EVENTOS"]
  N --> O["Egresos al final:<br/>alta de la cama"]
  L & M & O --> P{"¿El lote respondió ok?"}
  P -->|sí| Q["Borra de la cola<br/>recibidos y rechazados"] --> Z
  P -->|no| R["Siguen en cola<br/>(a los 7 días se descartan<br/>y queda rce_perdido)"] --> Z

  classDef mal fill:#fde8e8,stroke:#b42318,color:#7a1a12
  class X1,X2,X3 mal
```

La cola `PendienteRce` no tiene tarea programada: se reintenta en el siguiente `sincronizar` o `egresoRce` de
cualquier celular.

## 7. Espejo hacia la planilla de Google

Apagado por defecto (`RCE_ESPEJO`). Cada escritura de una hoja deja su tarea en la misma transacción.
Fuente: `rce/logica/repo.py`, `rce/espejo/cola.py`, `rce/espejo/trabajador.py`.

```mermaid
flowchart TD
  A(["rce_espejo, cada minuto"]) --> B{"¿Otra corrida en curso?"}
  B -->|sí| Z0(["Termina sin hacer nada"])
  B -->|no| C{"¿La cola es de<br/>esta planilla?"}
  C -->|no| X1["Se niega a copiar"]
  C -->|sí| D["Toma filas listas,<br/>en tandas de 100"]
  D --> E["Lee la tarea, luego la base,<br/>luego la planilla"]
  E --> F{"¿La planilla ya es<br/>igual a la base?"}
  F -->|sí| K["Borra las tareas leídas"]
  F -->|no| G{"¿La fila está como la<br/>dejó el sistema?"}
  G -->|"no: alguien la editó"| H["Error FILA_AJENA<br/>decide una persona"]
  G -->|sí| I["batchUpdate a Google"]
  I -->|"rechaza el lote"| I2["Lo parte en dos<br/>y reintenta"] --> I
  I -->|"una sola fila rechazada"| H2["Error RECHAZADA"]
  I --> J{"Relee: ¿quedó igual?"}
  J -->|sí| K
  J -->|no| H3["Error NO_QUEDO_IGUAL<br/>o FORMATO_FECHA"]
  H & H2 & H3 --> L["Suma un intento y espera<br/>2ⁿ minutos, hasta 1 hora"]
  K --> Z(["Sigue con la otra tanda"])
  L --> Z

  classDef mal fill:#fde8e8,stroke:#b42318,color:#7a1a12
  class X1,H,H2,H3 mal
```

## 8. Traslado de la planilla a la base

Repetible: una segunda corrida con la misma exportación no cambia nada.
Fuente: `rce/traslado/`, `rce/management/commands/rce_*.py`.

```mermaid
flowchart TD
  A(["rce_exportar_planilla"]) --> B["Lee cada hoja dos veces<br/>en solo lectura"]
  B -->|"las lecturas difieren"| X1["Se niega"]
  B --> C["rce_ensayo_traslado<br/>en la base de ensayo"]
  C --> D{"¿LIMPIO?"}
  D -->|no| X2["Se corrige y se repite"]
  D -->|sí| E["rce_trasladar"]
  E --> F{"¿Sin marca del corte, espejo apagado<br/>y nada escrito por Django?"}
  F -->|no| X3["Se niega"]
  F -->|sí| G{"¿Hojas completas, conocidas<br/>y cola del celular vacía?"}
  G -->|no| X4["Se niega"]
  G -->|sí| H["Una transacción: crea, reemplaza<br/>o borra filas según su huella"]
  H --> I["Cifra nombre y RUT<br/>excluye los PIN"]
  I --> J["Marca filas huérfanas<br/>y anota la corrida"]
  J --> K["rce_comprobar: filas, episodios,<br/>huellas, sumas, celdas, censo"]
  K --> L{"¿Todo exacto?"}
  L -->|no| X5["Falla con el conteo<br/>nunca muestra valores"]
  L -->|sí| Z(["Base lista"])

  classDef mal fill:#fde8e8,stroke:#b42318,color:#7a1a12
  class X1,X2,X3,X4,X5 mal
```

## 9. Tareas programadas

Fuente: `despliegue/crontab.txt`, `tens/management/commands/`, `tens/servicio/respaldo.py`.

```mermaid
flowchart TD
  M(["Cada minuto<br/>kaptus_minuto"]) --> M1["Refresca el censo TENS"] --> M2["Envía códigos por correo<br/>si MOVIL_CODIGO_CORREO"]
  N(["03:20<br/>kaptus_noche"]) --> N1["Purga códigos de más de 24 h"] --> N2["Archiva registros de egresados<br/>hace más de 7 días"] --> N3["Borra intentos y<br/>sesiones vencidas"]
  R(["03:45<br/>kaptus_respaldo"]) --> R1["Por cada base: volcado<br/>con huella antes y después"]
  R1 --> R2{"¿Completo y<br/>sin cambios?"}
  R2 -->|"no, hasta 3 veces"| R1
  R2 -->|"no, tras la 3.ª"| X["Falla: correo del cron"]
  R2 -->|sí| R3["Comprime y cifra con age"] --> R4["Sube con rclone<br/>y compara el tamaño"] --> R5["Conserva 30 diarios<br/>y 12 mensuales"]
  E(["Cada minuto, solo tras el corte<br/>rce_espejo"]) --> E1["Vacía la cola del espejo"]

  classDef mal fill:#fde8e8,stroke:#b42318,color:#7a1a12
  class X mal
```

`rce_espejo` no está en `crontab.txt`: el guion lo agrega el día del corte. `kaptus_minuto` deja sus errores en el
registro, sin correo.
