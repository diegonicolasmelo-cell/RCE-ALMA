# Hoja de pacientes de enfermería: plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Supervisión rellena e imprime una hoja con todos los pacientes.
**Architecture:** Documento HTML puro en `src/core`; armado de filas y guardado local en `src/supervision`; se imprime con `VisorHoja`.
**Tech Stack:** React 18, Dexie, Vitest, Playwright.
**Spec:** `docs/superpowers/specs/2026-12-30-hoja-pacientes-enfermeria-design.md`

## Global Constraints
- Sin cambios en `servidor/`. Solo pacientes inventados. Nombre y RUT nunca se guardan con las notas.

## Review Focus
- La cama cambia de paciente: las notas del anterior no aparecen (tarea 2).
- Episodio y RCE no coinciden: manda el RCE (tarea 2).
- El episodio se vincula al RCE después de rellenar: las notas se conservan (tarea 2).
- Texto con `<` o `&`: se escapa (tarea 1).
- 18 camas con textos largos: una sola página (tarea 3).

### Tarea 1: documento
- [x] `src/core/hoja-enfermeria.ts`: `hojaEnfermeriaHtml(filas: readonly FilaHojaEnfermeria[], fecha: string): string`, con pruebas.

### Tarea 2: filas y guardado
- [x] `src/supervision/notasHojaPacientes.ts`: `armarPacientes`, `notaDe`, `cambiarNota`, `podar`, `leerNotas`, `guardarNota`, con pruebas.
- [x] `enVm` pasa de `MedicoPc.tsx` a `src/celular/listaDia.ts`.

### Tarea 3: pantalla
- [x] `src/supervision/HojaPacientes.tsx`, botón en el inicio de Supervisión y estilos.
- [x] `e2e/supervision.cjs`: rellenar, reabrir, ver la hoja. El PDF de 18 camas tiene una página.
