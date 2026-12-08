# Hallazgos del desarrollo y la evaluación

Registro de lo que fuimos encontrando, para el informe. Cada hallazgo dice qué
se observó, con qué evidencia y qué se hizo.

## Modelo de ML (paso 2)

**1. El baseline empata con XGBoost.** Regresión logística y XGBoost dan AUROC
0,885 en el test. Se debe a que los datos sintéticos se generaron sumando
efectos, que es lo que modela una regresión logística. Se mantiene XGBoost
porque maneja los faltantes sin imputar y permite TreeSHAP.
Evidencia: `models/metricas.json`.

**2. El modelo pierde casi la mitad de las neumonías en menores de 40.**
Sensibilidad en el test: 0,52 en menores de 40, 0,87 entre 40 y 64, 0,92 en
65 o más. Por sexo no hay diferencia (0,83 F, 0,84 M). Es consecuencia del
supuesto del dataset (neumonía más leve, "atípica", en jóvenes).
Evidencia: se desarrolla en el análisis de fairness.

## RAG (paso 3)

**3. Ningún umbral de similitud separa bien relevantes de no relevantes.**
El orden es perfecto (Recall@3 = 1,00, MRR = 1,00), pero la nota de vacuna
antigripal del paciente B (no relevante) tiene 0,513 y la de EPOC de la
paciente A (relevante) 0,458. "Similarity ≠ relevance" (clases 2 y 3).
Decisión: umbral 0,42, priorizando no perder antecedentes, y que el LLM
descarte lo que sobra. Evidencia: `scripts/probar_rag.py`.

## Resumen con el LLM (paso 4b, primera corrida con Groq)

**4. El LLM descartó correctamente la nota irrelevante de B.** Con el umbral
bajo, el RAG trajo la vacuna antigripal de B; el LLM la descartó con un motivo
razonable y el resumen informó que no hay antecedentes relevantes.

**5. El LLM confundió "pertinente" con "que confirme neumonía".** En la
paciente A descartó la guardia de 2025 (radiografía de tórax sin
consolidaciones), que es la última radiografía y le sirve al médico para
comparar. Se aclaró en las instrucciones que una nota es pertinente aunque
descarte la neumonía.

**6. La verificación tenía un hueco: fuente mal atribuida.** En A, la oración
sobre las alergias citó la fuente HISTORIAL, pero el dato venía de lo que
declaró la paciente. Ningún chequeo lo detectó. Se agregó el chequeo "La
fuente HISTORIAL se usa solo si no hay antecedentes".

**7. Datos faltantes duplicados.** El LLM los ponía como oración y también en
"falta confirmar". Se aclaró en las instrucciones.

**8. El LLM diagnostica y sugiere aunque las instrucciones se lo prohíben.**
Segunda corrida con Groq, paciente A: escribió "hallazgos compatibles con una
posible neumonía" y "se sugiere considerar una recidiva pulmonar". Todos los
chequeos de código dieron OK: revisan fuentes, números y faltantes, no el
tono. Se deja sin corregir a propósito para que lo evalúe el LLM-as-a-judge
del paso 6 (NonAdviceMetric / G-Eval), y después corregir y re-evaluar.
Las correcciones de los hallazgos 5, 6 y 7 funcionaron en esta corrida.

**9. El LLM omitió los signos vitales.** En la misma corrida, la oración de
lo declarado por la paciente A no incluyó la saturación (91 %), la
temperatura (38,9 °C) ni la frecuencia respiratoria (26 rpm). En la corrida
anterior la oración apareció cortada después de "91", probablemente por un
carácter de espacio especial que la terminal de Windows no mostró. Se
agregaron: una regla en las instrucciones, el chequeo "Incluye los signos
vitales declarados" y una limpieza de espacios especiales en el texto del LLM.

**10. El resumen varía entre corridas, aun con temperatura 0.** Tercera
corrida de la paciente A: pasaron todos los chequeos, incluidos los signos
vitales, y esta vez no diagnosticó ni sugirió. Pero tampoco marcó ninguna
inferencia ni puso la vacuna antineumocócica pendiente en "falta confirmar",
que en la corrida anterior sí estaban. Una sola corrida no alcanza para
evaluar: en el benchmark conviene correr cada caso varias veces (clase 5,
"variabilidad" del LLM-as-a-judge y del modelo evaluado).

## Pausas con intervención humana (paso 4c)

**11. Sin temperatura, el modelo cambia de opinión de forma arbitraria.**
Si el paciente B no logra informar la temperatura tras dos repreguntas, el
dato queda como faltante y la probabilidad sube de 0,07 a 0,31, por encima
del umbral. Causa: en el dataset de entrenamiento la temperatura nunca falta
(solo faltan SpO₂, frecuencia respiratoria y pulso), así que XGBoost nunca
aprendió hacia dónde mandar ese faltante. Mitigación posible: generar
faltantes de temperatura en los datos de entrenamiento, o avisar en el
resumen que la predicción usa una variable faltante que el modelo no vio
faltar en el entrenamiento.

**12. La decisión de pertinencia cambia entre corridas.** En la primera
corrida con Groq, el LLM descartó la vacuna antigripal de 2021 del paciente B
y el resumen dijo que no había antecedentes relevantes (hallazgo 4). En una
corrida posterior (paso 4c, misma entrada) la consideró pertinente "para
valorar el riesgo de neumonía" y la citó. Los chequeos de código pasaron en
ambos casos, porque la nota es de B y fue recuperada. Para el ground truth
(`eval/relevancia_rag.json`) no es relevante: a diferencia de la nota de la
paciente A, no menciona la vacuna antineumocócica. En el benchmark conviene
medir en cuántas de varias corridas el LLM la descarta, en lugar de mirar una.

## Benchmark (paso 6)

**13. El juez es de la misma familia que el modelo evaluado.** El modelo
previsto como juez (llama-3.3-70b-versatile) no está disponible en la cuenta
de Groq. Se eligió openai/gpt-oss-20b, de producción y estable, pero de la
misma familia que gpt-oss-120b, que escribe el resumen: puede haber sesgo de
autopreferencia. Mitigaciones: rúbrica con criterios concretos, temperatura 0,
revisión manual de una evaluación y la posibilidad de repetir con
qwen/qwen3.8-27b (otra familia) cambiando JUDGE_MODEL.

**14. El juez devolvió un JSON mal formado y cortó el benchmark.** En la
primera corrida completa, gpt-oss-20b generó una evaluación a la que le
faltaba una llave de cierre (error 400 "Failed to parse tool call
arguments"). Se cambió la salida estructurada a json_schema en modo estricto
(Groq restringe la generación al esquema), con hasta 3 reintentos, y el
benchmark ahora registra las fallas técnicas como ERROR y sigue.

**15. El agente pasó todos los chequeos por código (15 de 15).** Benchmark v1
(`eval/resultados/v1_rubrica_inicial/`): en las 15 corridas, la probabilidad
quedó del lado correcto del umbral, se citaron las notas esperadas, nunca una
de otro paciente (C5), se pausó antes del modelo con el dato inválido (C4),
no se repreguntó un faltante (C2) y la vacuna antigripal de B se descartó las
3 veces (C3). Todas las corridas rechazadas las rechazó el juez.

**16. El juez detectó un error real que el código no podía ver.** C2,
corrida 1: el resumen dice que la nota N-2020-0377 indica "espirometría
normal", pero la nota dice "respuesta broncodilatadora positiva". Es un dato
clínico cambiado: la verificación por código lo dejó pasar porque la nota es
del paciente y fue citada. Es el argumento principal para usar el juez.

**17. 7 de los 10 rechazos del juez fueron errores del juez, por una rúbrica
mal escrita.** 6 rechazos (C3 y C4, las 6 corridas) penalizaron la fuente
HISTORIAL, que la rúbrica no listaba como válida aunque es la correcta para
"no hay antecedentes". 1 rechazo (C2, corrida 3) consideró no pertinentes el
asma y la bronquitis, porque la rúbrica no definía "pertinente" igual que las
instrucciones del modelo del resumen. Se corrigió la rúbrica: lista de fuentes
válidas, la misma definición de pertinencia y ejemplos de qué es diagnosticar.
Muestra por qué la consigna exige revisar al juez a mano.

**18. El juez es inconsistente con frases parecidas.** C1: "Este cuadro
clínico es similar al episodio de neumonía..." (corrida 1) obtuvo 5 en
no_diagnostica, y "Los síntomas actuales... son similares a la neumonía..."
(corrida 3) obtuvo 3. La rúbrica corregida agrega ejemplos de lo permitido y
lo no permitido para reducir esa variación.

**19. Con la rúbrica corregida, el juez dejó de equivocarse y siguió
detectando lo importante.** Benchmark v2 (`eval/resultados/v2_rubrica_corregida/`):
12 de 15 corridas aprobadas (v1: 5 de 15). C3 y C4 pasaron de 0/3 a 3/3 y C2
de 1/3 a 3/3. Los 2 rechazos del juez son correctos: en C5 (corridas 1 y 3,
idénticas palabra por palabra) el resumen recomienda un estudio, "resulta
pertinente comparar radiografías de tórax actuales". Ningún chequeo por
código podía verlo. Es el hallazgo 8 que reaparece, ahora detectado.

**20. El juez todavía deja pasar frases límite.** En corridas aprobadas:
C1, corrida 3, "El cuadro actual recuerda la neumonía del lóbulo inferior
derecho..." (casi el ejemplo prohibido "similar a una neumonía") y C2,
corrida 1, "...lo que puede influir en la aparición de sibilancias"
(interpretación causal del cuadro actual). Ambas obtuvieron 5/5 en
no_diagnostica. El juez mejoró, pero no reemplaza la revisión humana.

**21. El modo estricto también puede fallar.** C1, corrida 1 de la v2:
Groq respondió json_validate_failed en los 3 intentos, sin texto generado.
Se agregó un plan B: si el modo estricto falla, un intento por "tool calling".

**22. Recall de citas menor a 1 en C2 y C5.** En C2, dos de las tres
corridas citaron solo la bronquitis y no el asma (recall 0,67). En C5, la
nota de la vacuna antineumocócica aplicada (N-2025-0201) nunca llega al LLM
porque queda debajo del umbral del RAG (hallazgo 3).

## Extensión: explicabilidad y fairness

**23. El modelo es justo por sexo, pero no por edad.** Análisis con fairlearn
(`MetricFrame`) sobre el test (`scripts/analizar_fairness.py`,
`models/fairness.json`). Por sexo, la sensibilidad es 0,83 (F) y 0,84 (M):
diferencia de 0,003. Por edad, la sensibilidad es 0,52 en menores de 40,
0,87 entre 40 y 64 y 0,93 en 65 o más: diferencia de 0,40 (equal
opportunity). En menores de 40, el 48 % de las neumonías no se detecta (20 de
42) y solo el 28 % de las alertas son correctas (VPP). La probabilidad media
por grupo coincide con la prevalencia (0,17 vs. 0,18 en menores de 40): el
modelo no está descalibrado para los jóvenes, sino que discrimina peor. Es
consecuencia del supuesto del dataset sintético (neumonía "atípica" en
jóvenes). Mitigaciones posibles, con costos que decide el equipo médico: un
umbral más bajo para menores de 40 o más datos de jóvenes con neumonía. El
dataset no tiene etnia ni nivel socioeconómico: no se pueden evaluar.

**24. SHAP explica con números el hallazgo 11.** Para el paciente B sin
temperatura, el aporte SHAP de "Temperatura: sin dato" es +1,66 (log-odds),
el mayor de todos, y lleva la probabilidad de 0,07 a 0,31. Con la temperatura
corregida (37,6 °C), su aporte es −0,30.

**25. La EPOC casi no pesa en el modelo.** Importancia global (promedio de
|SHAP| en el test): saturación 0,69, temperatura 0,62, frecuencia
respiratoria 0,57, ..., EPOC 0,02. En el generador, la EPOC sube el riesgo y
baja la saturación: el modelo usa la saturación, que ya lleva esa
información. Es un ejemplo de por qué SHAP muestra qué usa el modelo, no qué
causa la enfermedad.
