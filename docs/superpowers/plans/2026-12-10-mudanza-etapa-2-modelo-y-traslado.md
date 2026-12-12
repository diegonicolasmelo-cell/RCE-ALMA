# Mudanza del RCE-KINE a Django — etapa 2: modelo y traslado (plan)

> **Cambio de destino (11-dic-2026, decisión de Manuel):** el servidor Django (Kaptus y todo el RCE) se despliega en
> la cuenta DirectAdmin nueva **`kaptus`** (dirección `kaptus.kaironda.com`, subdominio prestado de Kaironda desde el 11-dic-2026; alias SSH `kaptus-hosting`, `/home/kaptus`,
> mismo servidor `da006.servidoresph.com`, Python 3.13). Lo que este documento cuenta como comprobado en la cuenta
> FICLI (alias de SSH viejo, `kaptus.ficli.nexsecure.cl`) queda como registro de lo que se vio ese día; los pasos y
> nombres que siguen vigentes están en `servidor/despliegue/GUION.md` («Valores del host nuevo»).

Fecha: 10-dic-2026 · Diseño: `docs/superpowers/specs/2026-12-09-mudanza-rce-kaptus-django-design.md` (6.2, 6.3,
6.7, 7 y 8) · Mapa: `docs/superpowers/specs/2026-12-09-mapa-datos-rce-kaptus-kine.md`

**Meta de la etapa:** que exista en `servidor/` la base de datos de cada elemento que guarda el RCE KINE 3.0, el
programa que la llena desde una exportación de la planilla, las comprobaciones que dicen si quedó igual, y un
comando único de «ensayo de traslado» que carga, comprueba, informa y borra la base de ensayo.

**Límite duro:** la etapa 0 (visto bueno de Diego y de la jefatura) no está dada. Aquí no entra ningún dato real:
ni nombres, ni RUT, ni diagnósticos, ni una copia de la planilla. Todo se construye y se prueba con datos
inventados. Nada se despliega y no se toca el hosting.

## 1. Qué se construye

```
exportación (carpeta con un JSON por hoja)
        │  rce/traslado/lector.py      lee y valida la carpeta
        ▼
rce/traslado/conversion.py             celda de la planilla ⇄ valor de la base (y vuelta)
        ▼
rce/traslado/carga.py                  llena las tablas, repetible
        ▼
base clínica (alias `rce`)  ◄── rce/modelos: una tabla por hoja, generadas desde rce/esquema/
        ▼
rce/traslado/comprobaciones.py         conteos, huellas, sumas, celda por celda, censo, huérfanas
        ▼
manage.py rce_ensayo_traslado          base de ensayo → cargar → comprobar → repetir → informar → borrar
```

Aplicación nueva de Django: `rce`. Comandos: `rce_trasladar`, `rce_comprobar`, `rce_ensayo_traslado`,
`rce_exportacion_inventada`.

## 2. Decisiones del modelo

1. **Una tabla por hoja y una columna por columna, con los nombres de Diego** (regla de 6.2). Las columnas no se
   escriben a mano: `servidor/rce/esquema/esquema_rce.json` se genera evaluando `v2/esquema.gs` de Diego
   (30 hojas, 1.216 columnas, sello del commit de origen) con `scripts/rce-extraer-esquema.cjs`, y los modelos
   se arman desde ese archivo. Las 8 hojas con tabla que no están en `esquema.gs` (7 `MOVIL_*` y `PAUTAS_APLICADAS`) se
   declaran en `esquema_extra.json` con las columnas del mapa.
2. **Cada tabla es un espejo de su hoja**: lleva `fila` (el número de fila en la planilla, llave primaria), las
   columnas de la hoja, y tres campos técnicos: `x_crudo` (celdas que no calzan con el tipo declarado, tal como
   venían), `x_extras` (columnas que aparezcan en la planilla y el esquema no conozca) y `x_huella` (huella con
   llave de la fila, para saltar las que no cambiaron).
3. **Tipos**: `texto`, `uuid`, `email` → texto; `entero` → entero; `decimal` → número de punto flotante (los
   números de la planilla lo son); `bool` → booleano con vacío; `fecha` → fecha; `ts` → fecha y hora; `json` →
   JSON. **Conversión estricta y sin pérdida**: si una celda no es exactamente del tipo declarado (un «SI» en una
   columna booleana, un número guardado como texto, una fecha en otro formato), la columna queda vacía y el
   valor original se guarda en `x_crudo`. Volver de la base a la planilla devuelve siempre la celda original. El
   informe cuenta esas celdas por columna, para decidir con Diego qué se normaliza.
4. **Identidad cifrada** (6.3): `NOMBRE`, `RUT` y `COD_HOSPITAL` de `CAMAS_ESTADO`; `NOMBRE` y `RUT` de
   `ARCHIVO_PACIENTES`; `PAC_NOMBRE` de las evoluciones; `NOMBRE` de `REINTUBACIONES` y de `IMPORTAR`; `dato` de
   `MOVIL_REFERENCIA`. Cifrado campo a campo (Fernet, biblioteca `cryptography`) con `RCE_LLAVE_IDENTIDAD`. Donde
   hay RUT se guarda además `x_huella_rut`: HMAC-SHA256 del RUT normalizado con `RCE_LLAVE_HUELLA_RUT`, distinta
   de la de cifrado. Tabla `RegistroAcceso` lista para la etapa 4.
5. **Base aparte** (6.1): los modelos de `rce` viven en el alias `rce` (`DATABASE_RCE_URL`), nunca en la base
   de TENS. Un enrutador lo impone. Si la variable falta en producción, el alias no existe, `migrate` no crea
   tablas clínicas y los comandos `rce_*` se niegan con un mensaje claro.
6. **Fuera de las hojas**: tabla `PropiedadScript` para las Propiedades que son datos (`ASIG_TURNO_*`,
   `MOVIL_EPISODIOS_BORRADOS`, `MOVIL_DATOS_EPOCA`, `MOVIL_RCE_CORR_DESDE`, `MOVIL_REASIGNADOS`). Tabla
   `FilaHuerfana` (hoja, fila, motivo) para las huérfanas de 6.2. Tabla `CorridaTraslado` con el resumen de cada
   corrida (sin datos de pacientes).
7. **Excepciones aprobadas** (diseño, 9): no se trasladan llaves, secretos, cachés, `_llaves_para_rce`, `REM_28`
   ni los respaldos de Drive. `MOVIL_PENDIENTES_RCE` no se traslada y, si la exportación la trae con filas, el
   traslado **falla** («hay que vaciarla antes»). `TURNOS` e `IMPORTAR` tienen tabla y se trasladan solo si
   traen filas. No se copian las columnas de PIN (`PIN_SAL`, `PIN_HUELLA` de `KINESIOLOGOS`; `sal`, `hashPin` de
   `MOVIL_USUARIOS`): los PIN se rehacen en Django.

## 3. Formato de la exportación (lo define esta etapa)

Una carpeta con:

- `manifiesto.json`: `{"formato": "rce-exportacion/1", "generado_en": "<ISO>", "origen": "<texto libre>",
  "hojas": {"<HOJA>": {"archivo": "<HOJA>.json", "filas": <n>}}}`.
- Un archivo por hoja: `{"hoja": "<HOJA>", "valores": [[…], […]]}`. `valores` es **lo que entrega la API de
  Google Sheets** (`spreadsheets.values.get` con `valueRenderOption=UNFORMATTED_VALUE`): todas las filas, con las
  de encabezado, cada celda como texto, número o booleano, y las filas recortadas a la derecha. Así el lector
  con la cuenta de servicio (etapa 3) produce lo mismo sin cambiar el traslado.
- `PROPIEDADES.json` (opcional): `{"propiedades": {"<clave>": "<valor>"}}`.

Las columnas se ubican **por el nombre del encabezado**, no por la posición.

## 4. Comprobaciones (6.7)

Todas comparan la exportación contra la base y deben dar exacto:

| Comprobación | Cómo |
|---|---|
| Filas por hoja | cuenta de filas con datos |
| Filas por episodio | por `PATIENT_ID`, en cada hoja que lo tenga |
| Huella por episodio con sus evoluciones | SHA-256 de las evoluciones (viva + archivo) de cada episodio |
| Sumas | suma de cada columna numérica |
| Celda por celda | todas las celdas, o una muestra con `--muestra N --semilla S` |
| Censo de camas | `CAMAS_ESTADO` completo y la lista cama → episodio |
| Huérfanas | lista de la exportación = tabla `FilaHuerfana` |
| Diferencias declaradas | celdas en `x_crudo`, columnas desconocidas, columnas faltantes, hojas ignoradas |

El informe **nunca muestra el valor de una celda**: solo hoja, fila, columna y el tipo de diferencia.

## 5. Decisiones tomadas sin preguntar

Manuel pidió avanzar sin detenerse. Donde el diseño dejó algo abierto se eligió la opción más conservadora:

1. **D1 a D4 (pregunta abierta 2) no están aprobadas: se aplica la columna «si se rechaza» de 6.2.** Las copias
   del nombre se guardan cifradas en cada tabla (D1), `EVOLUCIONES` lleva sus 396 columnas reales (D2), viva y
   archivo son dos tablas (D3) y no hay restricción de unicidad (D4): las repetidas de (episodio, `TURNO_KEY`)
   se informan. Aprobarlas después es una migración sobre este modelo.
2. **Indicadores y REM por mes (6.7, punto 2) no se comparan en esta etapa.** Necesitan las reglas clínicas
   portadas (etapa 4) y el simulador de Diego corriendo en el servidor sobre datos reales. El informe lo dice en
   cada corrida.
3. **Conversión estricta** (2.3): no se «arregla» ningún valor al trasladar.
4. **`uuid` y `email` como texto**: hay episodios provisorios (`rce-<pid>`) que no son UUID.
5. **Pases del teléfono y claves de coordinación no se trasladan**: son credenciales; la gente vuelve a entrar.
6. **`COD_HOSPITAL` y `MOVIL_REFERENCIA.dato` también se cifran**, aunque el diseño nombra solo nombre y RUT.
7. **La base de ensayo no se crea ni se elimina como base**: en hosting compartido eso se hace en el panel. El
   comando exige una base vacía, y al terminar borra todas sus tablas y comprueba que quedó vacía.
8. **No se crea la aplicación `identidad` separada**: sin D1 no hay tabla de personas; el cifrado vive en `rce`.
9. Las hojas «Histórico <año>» no entran: nadie las ha visto (mapa, SV 12).
10. **Tope de fila de MariaDB** (agregada al implementar; lo encontró el CI). Con 396 columnas reales, una
    evolución con casi todos sus textos de 21 a 40 bytes pasa los 8.126 bytes por fila de InnoDB y MariaDB la
    rechaza. Los textos cortos que sobran se guardan sin pérdida en `x_desborde`. El diseño afirmaba que «MariaDB
    lo soporta»: es cierto solo para filas normales, y es un argumento para aprobar D2.

## 6. Tareas (pruebas primero)

Cada tarea: escribir la prueba, verla fallar, programar, verla pasar, `pytest -q` completo, commit.

- **T1. Esquema.** `scripts/rce-extraer-esquema.cjs`, los dos JSON de esquema y `rce/esquema/__init__.py`.
  Pruebas: 30 + 8 hojas, 1.216 columnas, 396 en evoluciones, filas de encabezado 2 y 3, tipos válidos, columnas
  de identidad y excluidas existen.
- **T2. Base aparte.** `DATABASE_RCE_URL`, alias `rce`, enrutador, ajustes de pruebas. Pruebas: el enrutador
  manda `rce` a su alias y nada de `rce` migra en `default`; sin la variable y sin DEBUG el alias no existe.
- **T3. Identidad.** `rce/identidad.py`: cifrar, descifrar, normalizar RUT, huella. Pruebas: ida y vuelta, el
  texto cifrado no contiene el original, la huella iguala `12.345.678-5` y `123456785`, llaves obligatorias.
- **T4. Modelos y migración.** Fábrica de modelos, tablas auxiliares, `0001_initial`, colación binaria en
  MariaDB. Pruebas: una tabla por hoja, columnas con el nombre exacto, la migración está al día, una fila
  completa de evoluciones se guarda (también en MariaDB, con textos largos).
- **T5. Conversión.** Celda ⇄ valor por tipo, con `x_crudo`. Pruebas por tipo y casos raros.
- **T6. Lector.** Carpeta de exportación: manifiesto, encabezados, filas recortadas, filas vacías, errores.
- **T7. Datos inventados.** `rce/inventados.py` y `rce_exportacion_inventada`: una exportación completa y
  determinista con los casos raros del mapa. Prueba: no hay RUT ni nombres con forma real fuera de la lista
  inventada, y cubre cada caso.
- **T8. Carga.** `rce_trasladar`: carga repetible, borra filas sobrantes, propiedades, huérfanas, corrida.
- **T9. Comprobaciones.** `rce_comprobar`: las ocho de la sección 4. Pruebas: limpio sobre los inventados y cada
  comprobación detecta su daño (una fila borrada, una celda cambiada, un número alterado, una cama movida).
- **T10. Ensayo.** `rce_ensayo_traslado`. Pruebas: limpio, deja la base vacía, se niega sobre una base con
  tablas o sobre la base real, sale con error si hay diferencias, el informe no trae valores.
- **T11. Documentación y CI.** `servidor/LEEME.md`, `.env.example`, `requirements.txt`; tres ensayos limpios
  seguidos con sus salidas en el PR.

## 7. Casos raros que cubren los datos inventados

Fila vacía en medio; filas recortadas; hoja con solo encabezados; columna desconocida; columna faltante; «SI» y
«TRUE» en columnas booleanas; número como texto; decimal en columna entera; fecha en `dd/MM/yyyy`; marca de
tiempo con desfase y sin milisegundos; JSON inválido y JSON con espacios; evolución sin `PATIENT_ID`; episodio
provisorio `rce-<pid>`; paciente «Sin nombre · cama N»; reingreso (mismo RUT, dos episodios); evoluciones del
mismo episodio en viva y archivo; (episodio, `TURNO_KEY`) repetido; camas 19 y 20 de prueba; cama vacía;
`rutAutor` con correo; `_verificacion` en `MOVIL_REFERENCIA`; nombre con tilde, ñ y emoji; texto de más de
5.000 caracteres; `LEGACY_IPAP_MAX_DUP`; `UPOT_MEDIDAS` booleano en una hoja y texto en otra; propiedades
secretas que no deben pasar.

## 8. Qué queda para después de la etapa 0 (solo con datos reales)

- Correr el ensayo sobre copias reales en el servidor (`kaptus_rce_ensayo` en la cuenta `kaptus`; el panel antepone `kaptus_`), tres veces en días distintos.
- Ver cuántas celdas caen en `x_crudo` y decidir con Diego qué se normaliza.
- Confirmar los formatos reales de fecha y hora y el contenido de `TURNOS`, `IMPORTAR` y los «Histórico <año>».
- Comparar indicadores y REM contra el simulador de Diego.
- El lector con la cuenta de servicio de Google (etapa 3) y la creación de la base clínica en el panel.

## 9. Cómo se sabe que está

`pytest -q` pasa en SQLite y en MariaDB 11.4 (CI); `manage.py rce_ensayo_traslado` da limpio tres veces
seguidas sobre los datos inventados y deja la base de ensayo vacía; `servidor/LEEME.md` explica el comando.
