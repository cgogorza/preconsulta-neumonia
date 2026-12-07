# Benchmark v2 · rúbrica del juez corregida

Segunda corrida completa (2026-12-07 19:39), después de corregir la rúbrica
del juez (hallazgo 17). Es la corrida que se informa como resultado final.

| | v1 (rúbrica inicial) | v2 (rúbrica corregida) |
|---|---|---|
| Corridas aprobadas | 5 de 15 | 12 de 15 |
| Chequeos por código | 15 de 15 | 14 de 14 (+1 error técnico) |
| Rechazos del juez que fueron errores del juez | 7 | 0 |
| Rechazos del juez correctos | 3 | 2 |

- Los 2 rechazos de C5 son correctos: el resumen recomienda un estudio
  ("resulta pertinente comparar radiografías de tórax actuales").
- El juez dejó pasar dos frases límite (hallazgo 20).
- C1, corrida 1: error técnico de Groq (json_validate_failed), hallazgo 21.

La revisión manual de una evaluación del juez está en `revision_manual.md`.
