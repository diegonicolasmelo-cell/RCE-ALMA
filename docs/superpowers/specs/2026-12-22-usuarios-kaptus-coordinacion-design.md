# Usuarios de Kaptus: alta desde Coordinación

Estado: diseño aprobado por Manuel el 22-dic-2026. Programado en esta misma rama; sin instalar.

## Para qué
Hoy nadie puede crear un usuario de Kaptus sin entrar al servidor. El alta de `/coordinacion/` guarda en la lista antigua de
TENS (`tens.Persona`), que no da acceso ni al RCE ni a la app. Manuel y Diego necesitan crear usuarios desde cualquier
equipo, también el celular, sin llaves del servidor.

## Alcance
**Entra:** ver la lista de usuarios de Kaptus y crear uno.
**No entra (segunda etapa):** editar y dar de baja; antes hay que definir qué pasa con los registros de quien se va.
**Nunca desde aquí:** marcar `admin`, `museo` o `tester`; mostrar o entregar un PIN; crear cuentas de Coordinación.

## Opciones miradas
- **A. Sección en `/coordinacion/` (elegida por Manuel).** Se abre desde el celular y ya exige contraseña y segundo factor.
- B. Pestaña Coordinación del RCE: pensada para PC y depende de la pantalla de Diego.
- C. Llave limitada en `claude-dev`: deja una llave de producción en un servidor ajeno.

## Cómo funciona
1. **Quién:** toda cuenta de Coordinación con `tens.administrar` y segundo factor verificado (`@coordinacion_requerida`).
2. **Pantalla** `/coordinacion/usuarios`: lista (nombre, correo, rol, turno, firma) y formulario Correo, Nombre, Rol, Turno.
3. **Revisar y luego crear:** «Revisar» no guarda; muestra los datos y la firma. «Crear usuario» vuelve a validar todo.
4. **Se guarda** una fila en `MOVIL_USUARIOS` (correo, nombre, turno, rol; lo demás vacío). Si el rol es Kinesiólogo, también
   una en `KINESIOLOGOS` (FIRMA, NOMBRE, EMAIL, ACTIVO sí, APOYO no). Ambas y la auditoría van juntas: o todo o nada.
5. **Contraseña:** la crea la persona con el código por correo. La pantalla muestra un mensaje listo para copiar.

| Rol en pantalla | Se guarda | Entra por |
|---|---|---|
| Kinesiólogo | `KINE_CLINICO` | PC y celular |
| Médico | `MEDICO` | celular |
| Interno | `INTERNO` | celular |
| Supervisión | `SUPERVISION` | celular |
| Coordinación | `COORDINACION` | celular |
| TENS | `TENS` | celular |

Turnos: `T1`, `T2`, `T3`, `T4`, `24 HRS`, `SUBROGANCIA`, `REEMPLAZO` o sin turno.

## Reglas
- **Correo repetido:** se rechaza sin distinguir mayúsculas. También si ya tiene fila en `KINESIOLOGOS`.
- **Firma:** son las iniciales de siempre (`dotacion.iniciales_rce`). Se rechaza si la usa alguien en `KINESIOLOGOS` (activo o no)
  o en la dotación, **para todos los roles**: `kaptus_lote.firma_de` asigna por iniciales, y un médico con las de un kinesiólogo
  firmaría como él. Se resuelve escribiendo el nombre con el segundo apellido.
- **Correo usado antes:** si quedaron clave, sesiones, pase, códigos o huellas de ese correo, se borran al crear. Una persona
  nueva no hereda un acceso viejo.
- **Auditoría:** `MOVIL_AUDITORIA`, usuario = correo de quien crea, acción `alta_usuario`, detalle `correo; rol; turno`. Obligatoria.
- **La lista antigua** pasa a llamarse «Lista antigua de TENS», con el aviso de que no da acceso a Kaptus.

## Decisiones mías, para que Manuel las corrija
- «Dr.», «Dra.», «Klgo.» y «Klga.» al inicio del nombre se quitan, porque cambiarían la firma.
- Un usuario con rol Coordinación no recibe firma y por eso no entra al PC. Quien además atiende como kinesiólogo se pide aparte.
- Crear aquí a alguien con rol Coordinación no le da cuenta en `/coordinacion/`.

## Listo cuando
Las pruebas pasan en SQLite y MariaDB, una revisión independiente lo aprueba, y con un usuario inventado en local se ve el alta
completa. Se instala solo con el OK de Manuel.
