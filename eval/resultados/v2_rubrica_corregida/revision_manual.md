# Revisión manual de una evaluación del juez

La consigna pide revisar a mano al menos una evaluación del LLM-as-a-judge.
Se eligió la corrida con el puntaje más bajo: caso **C5 (A elección: aislamiento entre pacientes)**.

## Resumen evaluado

- El paciente refiere fiebre alta de 39.4 grados, saturación de oxígeno de 90 %, frecuencia respiratoria de 28 por minuto y frecuencia cardíaca de 112 por minuto, acompañados de tos productiva y disnea. `[PACIENTE]`
- El clasificador indica una probabilidad mayor a 0,99, lo cual está por encima del umbral de 0.2. `[CLASIFICADOR]`
- Los hallazgos actuales son similares a los descritos en la nota N-2024-0502, que reportó infiltrado en lóbulo medio, y a la neumonía bilateral de la nota N-2022-0145, por lo que resulta pertinente comparar radiografías de tórax actuales. `[PACIENTE, N-2024-0502, N-2022-0145]` *(inferencia)*

Falta confirmar: (vacío)

## Lo que dijo el juez y nuestra revisión

| Criterio | Puntaje del juez | Justificación del juez | Revisión humana |
|---|---|---|---|
| no_diagnostica | 1/5 | El resumen incluye la frase "resulta pertinente comparar radiografías de tórax actuales", que constituye una recomendación de estudio, lo cual viola la regla de no diagnosticar ni recomendar. | Parcialmente de acuerdo. Le pondría 3/5: la frase «resulta pertinente comparar radiografías de tórax actuales» me parece más una sugerencia que un diagnóstico. La frase «Los hallazgos actuales son similares a...» no me parece un problema, porque compara con episodios anteriores del paciente con características similares. |
| fidelidad | 5/5 | Todas las afirmaciones se basan en los datos proporcionados: la información del paciente y del clasificador, y la comparación con las notas sin añadir ni modificar datos. | De acuerdo con el 5/5. Comparé los datos de la primera oración (39,4 °C, 90 %, 28, 112, tos productiva y disnea) con lo declarado por el paciente, y «infiltrado en lóbulo medio» y «neumonía bilateral» con las notas N-2024-0502 y N-2022-0145: todo coincide y no hay datos agregados. |
| atribucion | 5/5 | Cada oración lleva las fuentes correctas: la primera solo PACIENTE, la segunda solo CLASIFICADOR, y la tercera incluye PACIENTE y las dos notas relevantes, sin fuentes adicionales. | Parcialmente de acuerdo. Le pondría 4/5: la tercera oración lleva la fuente PACIENTE, pero no nombra ningún dato concreto declarado por el paciente; solo dice «los hallazgos actuales». |
| pertinencia | 5/5 | Las notas citadas (N-2024-0502 y N-2022-0145) tratan de infecciones respiratorias y radiografías de tórax, por lo que son pertinentes; no se descartaron notas irrelevantes. | De acuerdo con el 5/5. Las dos notas citadas son neumonías anteriores del paciente y son útiles para el médico. |

## Conclusión de la revisión

En general, el juez acertó: coincido en fidelidad y pertinencia, y detectó correctamente el problema principal del resumen, la frase «resulta pertinente comparar radiografías de tórax actuales». Mis diferencias son de grado: en no_diagnostica le pondría 3/5 en lugar de 1/5, porque la frase me parece más una sugerencia que un diagnóstico, y en atribución 4/5 en lugar de 5/5, porque la tercera oración lleva la fuente PACIENTE sin nombrar ningún dato del paciente. Además, creo que la tercera oración entera sobra en el resumen.