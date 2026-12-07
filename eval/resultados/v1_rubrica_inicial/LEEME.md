# Benchmark v1 · rúbrica inicial del juez

Primera corrida completa del benchmark (2026-12-07 16:42), con la rúbrica
inicial del juez. Se conserva como evidencia del "antes".

- Chequeos por código: 15 de 15 corridas aprobadas.
- Juez: rechazó 10 de 15. Al revisarlas a mano (ver docs/hallazgos.md,
  hallazgos 15 a 18), 7 rechazos fueron errores del juez, la mayoría por una
  rúbrica incompleta (no decía que HISTORIAL es una fuente válida) y por una
  definición de "pertinente" distinta de la que usa el modelo del resumen.
- El juez sí detectó un error real que ningún chequeo de código vio: en C2,
  corrida 1, el resumen dice "espirometría normal" y la nota N-2020-0377 dice
  "respuesta broncodilatadora positiva".

La corrida v2 (rúbrica corregida) está en eval/resultados/benchmark.md.
