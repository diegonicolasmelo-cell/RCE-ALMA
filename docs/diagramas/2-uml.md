# Diagramas UML del backend

Corte: `develop` en `7b17567` (13-dic-2026). Las clases salen de los `models.py`; las relaciones de la base clínica son
lógicas, porque ninguna tabla clínica tiene llave foránea.

- [1. Componentes](#1-componentes)
- [2. Despliegue](#2-despliegue)
- [3. Clases: base `default`](#3-clases-base-default)
- [4. Clases: base clínica](#4-clases-base-clínica)
- [5. Clases: tablas técnicas de la base clínica](#5-clases-tablas-técnicas-de-la-base-clínica)
- [6. Secuencia: ingreso a la pantalla del RCE](#6-secuencia-ingreso-a-la-pantalla-del-rce)
- [7. Secuencia: guardar una evolución](#7-secuencia-guardar-una-evolución)
- [8. Secuencia: del celular al RCE y a la planilla](#8-secuencia-del-celular-al-rce-y-a-la-planilla)
- [9. Secuencia: clave por correo](#9-secuencia-clave-por-correo)
- [10. Estados](#10-estados)

## 1. Componentes

```mermaid
flowchart TB
  subgraph WEB["Proyecto Django: servidor/"]
    direction TB
    subgraph ENT["Entradas HTTP"]
      API["«component»<br/>rce.api<br/>despachador · registro"]
      PAN["«component»<br/>rce.pantalla<br/>página y sesión"]
      MOV["«component»<br/>movil<br/>puerta · ingreso · enlace"]
      TEN["«component»<br/>tens<br/>vistas · servicio"]
      COO["«component»<br/>coordinacion<br/>cuentas + TOTP"]
    end
    subgraph NUC["Núcleo clínico"]
      LOG["«component»<br/>rce.logica<br/>camas · evoluciones · entrega<br/>equipos · rem · kaptus_lote"]
      IND["«component»<br/>indivisible + candado"]
      REP["«component»<br/>rce.logica.repo"]
      IDE["«component»<br/>rce.identidad<br/>cifrado y huellas"]
    end
    subgraph SAL["Procesos por comando"]
      ESP["«component»<br/>rce.espejo"]
      TRA["«component»<br/>rce.traslado"]
      RES["«component»<br/>tens.servicio.respaldo"]
    end
  end
  DBR[("rce")]
  DBD[("default")]
  API --> LOG
  MOV --> LOG
  PAN -->|"usa el login"| MOV
  API -->|"sesión y accesos"| MOV
  API -->|"límite por origen"| TEN
  MOV -->|"límite por origen"| TEN
  API -->|"modo Coordinación"| COO
  LOG --> IND
  LOG --> REP
  REP --> IDE
  REP --> DBR
  REP -->|"encola"| ESP
  IND --> DBR
  ESP --> DBR
  TRA --> DBR
  MOV --> DBD
  TEN --> DBD
  COO --> DBD
  RES --> DBD
  RES --> DBR
```

## 2. Despliegue

Las tareas, bases y rutas vienen de `despliegue/GUION.md`. No se consultó el servidor para este diagrama.

```mermaid
flowchart LR
  subgraph HOSP["«device» Red del hospital"]
    NAV["PC: pantalla del RCE"]
    EST["PC de estación"]
    TEL["Celulares<br/>Kine y TENS"]
  end
  subgraph DA["«node» Hosting DirectAdmin, cuenta kaptus"]
    LS["«server» LiteSpeed<br/>HTTPS"]
    APP["«artifact» /app/<br/>archivos estáticos"]
    PAS["«execution» Passenger<br/>Python 3.13 · Django"]
    CRON["«execution» cron"]
    subgraph MDB["«server» MariaDB 11.4"]
      D1[("kaptus_kaptus<br/>alias default")]
      D2[("kaptus_rce<br/>alias rce")]
      D3[("kaptus_rce_ensayo<br/>solo ensayos")]
    end
    MAIL["Casilla SMTP"]
  end
  subgraph GOO["«cloud» Google"]
    SH["Planilla del RCE"]
    DR["Drive: respaldos cifrados"]
  end
  subgraph VIG["«cloud» Google Apps Script"]
    VG["Vigía"]
  end
  NAV & EST & TEL -->|HTTPS| LS
  VG -->|"GET /salud cada 5 min"| LS
  LS --> APP
  LS --> PAS
  PAS --> D1
  PAS --> D2
  CRON --> D1
  CRON --> D2
  D2 -.-|"traslado, una vez"| SH
  CRON -.->|"espejo, tras el corte"| SH
  CRON -->|"rclone + age"| DR
  CRON -->|"códigos"| MAIL
```

## 3. Clases: base `default`

Cuentas, sesiones y todo Kaptus TENS. Nunca se guarda un PIN, código o token en claro.
Fuente: `tens/models.py`, `movil/models.py`, `coordinacion/models.py`.

### 3.1 Kaptus TENS

```mermaid
classDiagram
  direction LR
  class Persona {
    +correo : Email «unique»
    +nombre : str
    +turno : str
    +rol : str
    +estado : str
    +pin : hash
    +fallos : int
    +bloqueada : bool
    +codigo_huella : str
  }
  class Sesion {
    +huella : str «unique»
    +abierta : datetime
    +vence : datetime
    +equipo : str
    +cerrada : datetime
  }
  class Paciente {
    +pid : str «PK»
    +cama : float
    +ingreso : datetime
    +sexo : str
    +rango_edad : str
    +ocupando : bool
    +visto_en : datetime
    +orden : int
  }
  class Registro {
    +id : str «PK»
    +pid : str
    +cama : float
    +tipo : str
    +hora_control : datetime
    +temp_c : float
    +clase : str
    +ml : int
    +no_medida : str
    +obs : str
    +autor : str
    +corrige : str
    +anulado : bool
    +motivo : str
    +recibido_en : datetime
    +cursor_en : datetime
    +revisar : bool
    +archivado_en : datetime
  }
  class Pertenencia {
    +id : str «PK»
    +pid : str
    +cama : float
    +version : int
    +tipo : str
    +texto : str
    +entrega : str
    +recibe : str
    +anticipada : bool
    +cerrada : bool
    +previo : str
    +autor : str
    +correo : str
    +escrito_en : datetime
    +en : datetime
    +orden : int «unique»
  }
  class CensoEnsayo {
    +pid : str
    +cama : float
    +ingreso : datetime
    +sexo : str
    +edad : float
  }
  class Ajuste {
    +clave : str «PK»
    +valor : str
  }
  class Auditoria {
    +en : datetime
    +quien : str
    +accion : str
    +detalle : str
  }
  class Intento {
    +clave : str
    +en : datetime
  }
  class Candado {
    +id : int «PK»
  }
  Persona "1" *-- "0..*" Sesion : FK persona
  Paciente "1" .. "0..*" Registro : pid, sin FK
  Paciente "1" .. "0..*" Pertenencia : pid, sin FK
  Registro "0..1" .. "0..*" Registro : corrige
  Pertenencia "0..1" .. "0..1" Pertenencia : previo
  CensoEnsayo ..> Paciente : refresca
```

### 3.2 Celular y coordinación

`movil.Sesion` sirve a la vez para el celular y para la pantalla del RCE (`pantalla = true`).

```mermaid
classDiagram
  direction LR
  class Credencial {
    +correo : str «unique»
    +pin_hash : hash
    +fallos : int
    +bloqueado_hasta : datetime
    +actualizado : datetime
    +temporal : bool
    +temporal_vence : datetime
  }
  class Sesion {
    +huella : str «unique»
    +correo : str
    +creada : datetime
    +vence : datetime
    +pantalla : bool
    +ultimo_uso : datetime
  }
  class Pase {
    +huella : str «unique»
    +correo : str
    +rol : str
    +nombre : str
    +creado : datetime
    +vence : datetime
  }
  class CodigoCorreo {
    +correo : str
    +pedido_en : datetime
    +estado : str
    +tomado_en : datetime
    +envios : int
    +codigo_hash : hash
    +vence : datetime
    +fallos : int
    +usado_en : datetime
  }
  class User {
    «django.contrib.auth»
  }
  class InvitacionCoordinacion {
    +huella : str «unique»
    +vence : datetime
    +usada_en : datetime
  }
  class SesionRce {
    +huella : str «unique»
    +firma : str
    +vence : datetime
  }
  class FallosCoordRce {
    +temporal : bool
  }
  class IntentosCoordRce {
    +clave : str «unique»
    +n : int
    +desde : datetime
    +hasta : datetime
  }
  Credencial "1" .. "0..*" Sesion : correo, sin FK
  Credencial "1" .. "0..*" Pase : correo, sin FK
  Credencial "0..1" .. "0..*" CodigoCorreo : correo, sin FK
  User "1" *-- "0..*" InvitacionCoordinacion : FK usuario
  User "1" *-- "0..*" SesionRce : FK usuario
  User "1" *-- "0..1" FallosCoordRce : OneToOne
```

## 4. Clases: base clínica

38 tablas, una por hoja de la planilla, con 1.267 columnas. Las clases se generan desde `rce/esquema/`; aquí van solo
las columnas que unen tablas. **`PATIENT_ID` identifica el episodio** y `TURNO_KEY` es `AAAA-MM-DD-Dia|Noche`.

```mermaid
classDiagram
  direction TB
  class CAMAS_ESTADO {
    93 columnas
    +ID_CAMA
    +OCUPADA
    +PATIENT_ID
    +ULTIMO_TURNO_KEY
    +TIMELINE_JSON
  }
  class ARCHIVO_PACIENTES {
    44 columnas
    +ID_ARCHIVO
    +PATIENT_ID
    +CAMA_ORIGEN
    +DESEGRESO_JSON
  }
  class EVOLUCIONES {
    396 columnas
    +ID_EVOLUCION
    +ID_CAMA
    +PATIENT_ID
    +TURNO_KEY
  }
  class EVOLUCIONES_ARCHIVO {
    396 columnas
    +ID_EVOLUCION
    +PATIENT_ID
  }
  class TIMELINE {
    +ID_HITO
    +ID_CAMA
    +PATIENT_ID
  }
  class PROCEDIMIENTOS {
    +ID_PROC
    +ID_EVOLUCION
    +PATIENT_ID
  }
  class EVALUACIONES {
    +ID_EVAL
    +ID_EVOLUCION
    +PATIENT_ID
  }
  class REINTUBACIONES {
    +ID_REINTUB
    +ID_EVOLUCION
    +PATIENT_ID
  }
  class KAPTUS_CONTROLES {
    +ID_CONTROL
    +ID_CAMA
    +PATIENT_ID
    +TURNO_KEY
  }
  class KAPTUS_EVENTOS {
    +ID_EVENTO
    +ID_CAMA
    +PATIENT_ID
    +TURNO_KEY
    +CODIGO
  }
  class GSA_IMPORTADAS {
    +ID_GSA
    +PATIENT_ID
    +TURNO_KEY
  }
  class PAUTAS_APLICADAS {
    +ID_PAUTA_APL
    +ID_CAMA
    +PATIENT_ID
  }
  class MOVIL_HOJAS {
    MOVIL_EPISODIOS, MOVIL_CONTROLES,
    MOVIL_EVENTOS y MOVIL_APK
    +id
    +episodioId
    +registradoEn
    +json
  }
  CAMAS_ESTADO "1" .. "0..*" EVOLUCIONES : ID_CAMA + PATIENT_ID
  CAMAS_ESTADO "1" .. "0..*" TIMELINE : PATIENT_ID
  CAMAS_ESTADO "1" .. "0..*" KAPTUS_CONTROLES : PATIENT_ID
  CAMAS_ESTADO "1" .. "0..*" KAPTUS_EVENTOS : PATIENT_ID
  CAMAS_ESTADO "1" .. "0..*" GSA_IMPORTADAS : PATIENT_ID
  CAMAS_ESTADO "1" .. "0..*" PAUTAS_APLICADAS : PATIENT_ID
  CAMAS_ESTADO "0..1" .. "0..*" MOVIL_HOJAS : episodioId
  CAMAS_ESTADO ..> ARCHIVO_PACIENTES : egreso
  EVOLUCIONES ..> EVOLUCIONES_ARCHIVO : egreso
  ARCHIVO_PACIENTES "1" .. "0..*" EVOLUCIONES_ARCHIVO : PATIENT_ID
  EVOLUCIONES "1" .. "0..*" PROCEDIMIENTOS : ID_EVOLUCION
  EVOLUCIONES "1" .. "0..*" EVALUACIONES : ID_EVOLUCION
  EVOLUCIONES "1" .. "0..1" REINTUBACIONES : ID_EVOLUCION
```

> **A revisar.** Al cambiar a un paciente de cama, el código corrige `ID_CAMA` e `ID_EVOLUCION` solo en `EVOLUCIONES` y
> `TIMELINE` (`rce/logica/camas.py:831`). Las filas previas de `PROCEDIMIENTOS`, `EVALUACIONES` y `REINTUBACIONES` quedan
> con el `ID_EVOLUCION` anterior. El vínculo por `PATIENT_ID` se conserva. La función replica la de Apps Script; no se
> midió el efecto en pantalla ni en indicadores.

### 4.1 Equipos, turno y apoyo

```mermaid
classDiagram
  direction LR
  class CAMAS_ESTADO {
    +ID_CAMA
  }
  class VENTILADORES {
    +ID_VM
    +UBIC_TIPO
    +UBIC_DETALLE
    +EN_USO
  }
  class MOVIMIENTOS_VM {
    +ID_MOV
    +ID_VM
  }
  class FALLAS_VM {
    +ID_FALLA
    +ID_VM
  }
  class STOCK_EQUIPOS {
    +ID_STOCK
    +ASIGNACION_JSON
  }
  class MOVIMIENTOS_STOCK {
    +ID_MOV
    +ID_STOCK
  }
  class CHECK_EQUIPOS {
    +ID_CHECK
    +ID_CAMA
    +TURNO_KEY
  }
  class ENTREGAS_TURNO {
    +ID
    +CAMAS_IDS
    +SNAPSHOT_JSON
  }
  class NOTIFICACIONES {
    +ID_NOTIF
    +REF_CAMA
    +ORIGEN_ID
  }
  class KINESIOLOGOS {
    +EMAIL
    +FIRMA
  }
  class AUDIT_LOG {
    +ID
    +USUARIO_EMAIL
    +ACCION
    +ID_ENTIDAD
    +PATIENT_ID
  }
  CAMAS_ESTADO "0..1" .. "0..*" VENTILADORES : UBIC_DETALLE si UBIC_TIPO es CAMA
  VENTILADORES "1" .. "0..*" MOVIMIENTOS_VM : ID_VM
  VENTILADORES "1" .. "0..*" FALLAS_VM : ID_VM
  CAMAS_ESTADO "0..*" .. "0..*" STOCK_EQUIPOS : ASIGNACION_JSON
  STOCK_EQUIPOS "1" .. "0..*" MOVIMIENTOS_STOCK : ID_STOCK
  CAMAS_ESTADO "1" .. "0..*" CHECK_EQUIPOS : ID_CAMA
  CAMAS_ESTADO "1..*" .. "0..*" ENTREGAS_TURNO : CAMAS_IDS
  CAMAS_ESTADO "0..1" .. "0..*" NOTIFICACIONES : REF_CAMA
  KINESIOLOGOS "1" .. "0..*" AUDIT_LOG : USUARIO_EMAIL
```

Sin relación con pacientes: `CONFIG`, `CATALOGOS`, `CAT_MATRICES`, `ESTADISTICAS_REM`, `INDICADORES_HISTORICO`,
`SUGERENCIAS`, `PLANTILLAS_EVOLUCION`, `TURNOS`, `IMPORTAR`. Del celular quedan fuera del dibujo `MOVIL_REFERENCIA`
(identidad cifrada por la estación), `MOVIL_USUARIOS` y `MOVIL_AUDITORIA`.

## 5. Clases: tablas técnicas de la base clínica

Las 38 tablas clínicas comparten las columnas de control de `HojaClinica`, que es una abstracción del dibujo: en el
código las agrega `_modelo_de()`. Fuente: `rce/models.py`.

```mermaid
classDiagram
  direction LR
  class HojaClinica {
    «abstract»
    +fila : int «PK»
    +x_crudo : json
    +x_desborde : json
    +x_extras : cifrado
    +x_huella : str
    +x_huella_rut : str
  }
  class TareaEspejo {
    +hoja : str
    +fila : int
    +operacion : str
    +creado : datetime
    +huella_previa : str
    +intentos : int
    +proximo : datetime
    +error : str
  }
  class DestinoEspejo {
    +planilla_id : str
    +titulo : str
    +confirmado : datetime
  }
  class FilaHuerfana {
    +hoja : str
    +fila : int
    +motivo : str
  }
  class CorridaTraslado {
    +inicio : datetime
    +fin : datetime
    +origen : str
    +generado_en : str
    +resumen : json
  }
  class PendienteRce {
    +id_item : str «unique»
    +creado : str
    +json : str
    +subio : str
    +con_sesion : bool
  }
  class EgresoAplicado {
    +id_item : str
    +hora_toma : str
    +patient_id : str
    +en : datetime
  }
  class RegistroAcceso {
    +en : datetime
    +quien : str
    +desde : str
    +accion : str
    +episodios : json
  }
  class PropiedadScript {
    +clave : str «PK»
    +valor : str
    +actualizado : datetime
  }
  class Candado {
    +nombre : str «PK»
  }
  HojaClinica "1" .. "0..*" TareaEspejo : hoja + fila
  HojaClinica "1" .. "0..*" FilaHuerfana : hoja + fila
  TareaEspejo ..> DestinoEspejo : se copia a
```

## 6. Secuencia: ingreso a la pantalla del RCE

```mermaid
sequenceDiagram
  autonumber
  actor K as Kinesiólogo/a
  participant N as Navegador
  participant P as rce.pantalla
  participant I as movil.ingreso
  participant D as Base default
  participant R as Base clínica
  K->>N: Abre /rce/
  N->>P: GET /rce/
  P-->>N: Página con protección CSRF
  K->>N: Correo y PIN
  N->>P: POST /rce/ingreso
  P->>I: login(pantalla=True)
  I->>D: ¿Límite de fallos?
  I->>R: ¿Correo en la dotación?
  I->>D: ¿Bloqueado? ¿PIN correcto?
  alt PIN incorrecto
    I->>D: Suma un fallo, al 5.º bloquea 15 min
    P-->>N: CREDENCIALES o USUARIO_BLOQUEADO
  else PIN correcto
    I->>R: ¿Firma activa en KINESIOLOGOS?
    alt Sin firma
      P-->>N: NO_AUTORIZADO
    else Con firma
      I->>D: Crea Sesion, vence al fin del turno
      P-->>N: Cookie HttpOnly rce_sesion
    end
  end
  loop Mientras la usa, a lo más 1 vez por minuto
    N->>P: POST /rce/uso
    P->>D: Mueve ultimo_uso
  end
  Note over N,D: 15 minutos sin uso cierran la sesión: SESION_INACTIVA
```

## 7. Secuencia: guardar una evolución

```mermaid
sequenceDiagram
  autonumber
  participant N as Navegador
  participant V as rce.api.vistas
  participant D as despachador
  participant T as indivisible
  participant L as evolucion_escritura
  participant B as Base clínica
  N->>V: POST GUARDAR_EVOLUCION
  V->>V: Límite, tamaño, CSRF, sesión, persona
  V->>D: api(accion, datos, token)
  D->>D: Solo lectura, firma, ids, paciente a la vista
  D->>T: todo_o_nada(acción)
  T->>B: BEGIN y candado movil (FOR UPDATE)
  T->>L: guardar_evolucion(datos)
  L->>B: Lee cama y evolución previa
  alt Rechazo de validación
    L-->>T: ok = false
    T->>B: ROLLBACK
    D->>B: AUDIT_LOG … _RECHAZADO
    D-->>V: VALIDACION con el motivo
  else Válida
    L->>B: EVOLUCIONES, PROCEDIMIENTOS, TIMELINE
    L->>B: CAMAS_ESTADO, EVALUACIONES, REINTUBACIONES
    L-->>T: ok = true
    T->>B: AUDIT_LOG
    Note over T,B: Con el espejo encendido, cada escritura deja su TareaEspejo aquí mismo
    T->>B: COMMIT
    D-->>V: idEvolucion y texto generado
  end
  V-->>N: JSON, siempre HTTP 200
```

## 8. Secuencia: del celular al RCE y a la planilla

```mermaid
sequenceDiagram
  autonumber
  participant A as App del celular
  participant M as movil.puerta
  participant G as movil.registros
  participant E as movil.enlace
  participant K as rce.logica.kaptus_lote
  participant B as Base clínica
  participant W as rce_espejo (cron)
  participant S as Planilla de Google
  A->>M: POST sincronizar
  M->>G: sincronizar(cuerpo)
  G->>G: Rechaza identidad y perfil sin permiso
  rect rgba(120,150,200,0.15)
    G->>B: BEGIN y candado movil
    G->>B: Hojas MOVIL_*, bitácora
    G->>E: encolar(paraRce)
    E->>B: PendienteRce
    G->>B: COMMIT
  end
  G->>E: reenviar_al_rce()
  E->>K: entregar(hasta 200 ítems)
  rect rgba(120,150,200,0.15)
    K->>B: KAPTUS_CONTROLES, KAPTUS_EVENTOS, altas
    K-->>E: recibidos y rechazados
  end
  alt Entregado
    E->>B: Borra de la cola lo confirmado
  else Sin respuesta
    E->>B: Queda en PendienteRce para el próximo envío
  end
  G-->>A: ok, con el estado del RCE aparte
  A->>A: Vacía su cola local
  opt RCE_ESPEJO encendido
    loop Cada minuto
      W->>B: Lee TareaEspejo y las filas
      W->>S: Lee, compara y escribe
      W->>S: Relee para confirmar
      W->>B: Borra las tareas copiadas
    end
  end
```

## 9. Secuencia: clave por correo

Apagada por defecto: exige `MOVIL_CODIGO_CORREO` y `MOVIL_SIN_LLAVE`.

```mermaid
sequenceDiagram
  autonumber
  actor P as Persona
  participant A as App
  participant C as movil.codigo
  participant D as Base default
  participant J as kaptus_minuto (cron)
  participant S as SMTP
  P->>A: Es mi primera vez
  A->>C: pedirCodigo(correo)
  C->>D: Crea CodigoCorreo PENDIENTE, si hay cupo
  C-->>A: ok siempre, exista o no el correo
  J->>D: Toma los pedidos pendientes
  J->>J: Descarta correos fuera de la dotación
  J->>D: TOMADO, guarda el hash, vence en 30 min
  J->>S: Envía código de 8 dígitos
  J->>D: ENVIADO
  S-->>P: Correo con el código
  P->>A: Código y clave nueva
  A->>C: definirConCodigo
  C->>D: Descuenta un intento, luego verifica
  alt Correcto
    C->>D: USADO, guarda clave, cierra sesiones y pases
    C-->>A: ok
  else Incorrecto, vencido o 5 intentos
    C-->>A: CODIGO_INCORRECTO
  end
```

## 10. Estados

### 10.1 Cama y episodio

```mermaid
stateDiagram-v2
  [*] --> Libre
  Libre --> Ocupada : INGRESAR_PACIENTE
  Ocupada --> Ocupada : GUARDAR_EVOLUCION
  Ocupada --> Libre : DAR_ALTA
  Ocupada --> Libre : MOVER_A_CAMA_VACIA
  Ocupada --> Libre : LIMPIAR_CAMA
  Libre --> Ocupada : DESEGRESAR
```

- El episodio (`PATIENT_ID`) nace con `INGRESAR_PACIENTE` o con la primera evolución marcada `ES_INGRESO`.
- `DAR_ALTA` lo pasa a `ARCHIVO_PACIENTES`; `LIMPIAR_CAMA` archiva las evoluciones, pero no deja fila ahí.
- `MOVER_A_CAMA_VACIA` libera esta cama y el episodio sigue en la otra. `DESEGRESAR` solo vale el mismo día.

### 10.2 Código por correo

```mermaid
stateDiagram-v2
  [*] --> pendiente : pedirCodigo
  pendiente --> tomado : el cron genera el código
  tomado --> enviado : SMTP acepta
  tomado --> pendiente : SMTP falla, quedan envíos
  tomado --> fallido : 3.er envío fallido
  pendiente --> fallido : más de 10 min o tope diario
  tomado --> usado : código correcto
  enviado --> usado : código correcto
  pendiente --> anulado : reemplazado
  tomado --> anulado : reemplazado
  enviado --> anulado : reemplazado
```

`reemplazado`: hubo un pedido más nuevo o la persona cambió su PIN. Toda fila se borra a las 24 horas. Un código vencido (30 minutos) o con 5 intentos gastados deja de servir, pero su fila no cambia de estado.

### 10.3 Tarea del espejo

```mermaid
stateDiagram-v2
  [*] --> EnCola : escritura de una hoja
  EnCola --> Copiada : planilla confirmada igual
  EnCola --> EnEspera : error con código, intentos + 1
  EnEspera --> EnCola : vence la espera, hay escritura nueva o --ahora
  EnEspera --> Copiada : --pisar, por decisión de una persona
  Copiada --> [*] : se borra la tarea
```

### 10.4 Persona de Kaptus TENS

```mermaid
stateDiagram-v2
  [*] --> SinActivar : alta por coordinación
  SinActivar --> Activa : código y PIN propio
  SinActivar --> Bloqueada : 5 códigos malos
  Activa --> Bloqueada : 5 PIN malos, cierra sesiones
  Bloqueada --> Activa : desbloquear
  Bloqueada --> SinActivar : desbloquear, si nunca tuvo PIN
  SinActivar --> Desactivada : desactivar
  Activa --> Desactivada : desactivar, cierra sesiones
  Bloqueada --> Desactivada : desactivar
```

No hay en el código una vía para reactivar a una persona desactivada.
