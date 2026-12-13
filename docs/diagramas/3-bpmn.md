# Procesos BPMN

Cada proceso tiene su archivo BPMN 2.0 editable y una imagen. Las tareas con engranaje las hace el sistema o el agente;
las que llevan una persona, alguien del equipo.

## 1. Episodio del paciente

Del ingreso a la cama hasta el egreso. El egreso se puede deshacer solo el mismo día y con la cama libre.

Fuente: `rce/logica/camas.py`, `pacientes.py`, `evolucion_escritura.py`. Editable: [`1-episodio-del-paciente.bpmn`](bpmn/1-episodio-del-paciente.bpmn).

![Episodio del paciente](bpmn/1-episodio-del-paciente.svg)

## 2. Registro desde el celular hasta la planilla

El celular vacía su cola apenas el servidor guarda, aunque el RCE no haya respondido. El espejo es un proceso aparte, apagado hasta el corte.

Fuente: `movil/registros.py`, `movil/enlace.py`, `rce/espejo/trabajador.py`. Editable: [`2-registro-desde-el-celular.bpmn`](bpmn/2-registro-desde-el-celular.bpmn).

![Registro desde el celular hasta la planilla](bpmn/2-registro-desde-el-celular.svg)

## 3. Crear o recuperar la clave del celular

Dos caminos: código por correo, si está activado, o PIN temporal emitido por coordinación. El código dura 30 minutos y admite 5 intentos.

Fuente: `movil/codigo.py`, `movil/ingreso.py`. Editable: [`3-primera-clave.bpmn`](bpmn/3-primera-clave.bpmn).

![Crear o recuperar la clave del celular](bpmn/3-primera-clave.svg)

## 4. Registro de enfermería en Kaptus TENS

Alta de la persona, activación y registros del turno. El dibujo sigue el primer ingreso; después se entra con correo y PIN, con el mismo bloqueo al 5.º fallo.

Fuente: `tens/servicio/acceso.py`, `sincronizar.py`, `coordinacion.py`. Editable: [`4-kaptus-tens.bpmn`](bpmn/4-kaptus-tens.bpmn).

![Registro de enfermería en Kaptus TENS](bpmn/4-kaptus-tens.svg)

## 5. Despliegue a producción

Una migración de la base clínica exige ensayo sobre una copia y autorización de Manuel.

Fuente: `despliegue/GUION.md`. Editable: [`5-despliegue.bpmn`](bpmn/5-despliegue.bpmn).

![Despliegue a producción](bpmn/5-despliegue.svg)

## 6. Corte de la mudanza

Plan, todavía sin fecha. Criterios de vuelta atrás: una evolución perdida o duplicada, un indicador que cambia sin declararse, el servidor caído más de 20 minutos o una fuga de identidad.

Fuente: `docs/superpowers/specs/2026-12-09-mudanza-rce-kaptus-django-design.md` (7.1) y `despliegue/GUION.md`. Editable: [`6-corte-de-la-mudanza.bpmn`](bpmn/6-corte-de-la-mudanza.bpmn).

![Corte de la mudanza](bpmn/6-corte-de-la-mudanza.svg)
