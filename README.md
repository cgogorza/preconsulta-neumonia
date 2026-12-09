# Trabajo Práctico: Aplicaciones con agentes, LLMs y RAG

Diplomatura Universitaria en Inteligencia Artificial · Módulo 6 

**Tema 1 · Asistente para preparar una consulta médica**.

Un agente recopila y valida los datos que declara el paciente antes de la consulta, ejecuta un
clasificador de neumonía (XGBoost), busca antecedentes en su historial clínico (RAG con Chroma) y
genera un **resumen para que el médico lo revise**, separando lo que dice el paciente, lo que estima
el clasificador y lo que surge del historial, con cada nota citada y la lista de datos que faltan.

> **Integrantes del Grupo:**
> Claudia Gogorza - 
> Fabrizio Leali

A continuación se desarrollan los principales puntos acerca de la construcción
del trabajo y los ítems destacados de su funcionamiento.

## Cómo funciona

```mermaid
flowchart LR
    A([Inicio]) --> B[cargar<br/>paciente]
    B --> C[validar<br/>datos]
    C -->|"dato inválido"| D{{"PAUSA<br/>repreguntar<br/>al paciente"}}
    D -->|"respuesta"| C
    C -->|"datos OK"| E[predecir<br/>XGBoost]
    E --> F[buscar_historial<br/>RAG · Chroma<br/>filtrado por paciente]
    F --> G[resumir<br/>LLM · Groq]
    G --> H[verificar<br/>chequeos por código]
    H -->|"falla, 1er intento"| G
    H -->|"OK o 2do intento"| I{{"PAUSA<br/>revisión<br/>del médico"}}
    I --> J([Fin])
```

| Pieza | Herramienta | Archivo |
|---|---|---|
| Flujo del agente, pausas y estado | LangGraph (`interrupt` + checkpointer) | `src/agente.py` |
| Validación de los datos declarados | Python | `src/validacion.py` |
| Clasificador de neumonía | XGBoost | `src/modelo.py`, `models/` |
| Historial clínico (RAG) | LangChain + Chroma + embeddings de Hugging Face | `src/historial.py` |
| Resumen para revisión | LangChain + Groq (`openai/gpt-oss-120b`), salida estructurada | `src/resumen.py`, `src/llm.py` |
| Verificación del resumen | Python (8 chequeos) | `src/verificacion.py` |
| Interfaz de prueba | Streamlit | `app.py` |
| Explicabilidad y fairness (extensión) | TreeSHAP de XGBoost + fairlearn | `src/explicacion.py`, `scripts/analizar_fairness.py` |
| Benchmark de validación | Python + LLM-as-a-judge (`openai/gpt-oss-20b`) | `eval/` |

---

## Requisitos

| Requisito | Detalle |
|---|---|
| **Python** | 3.11 o superior. Probado con **3.14** (Windows). |
| **Bibliotecas** | Versiones fijas en `requirements.txt`. |
| **Git** | Para clonar el repositorio. |
| **Conexión a internet** | Para las llamadas a Groq y para descargar el modelo de embeddings la primera vez. |

### Servicios requeridos

| Servicio | Para qué | Cómo obtenerlo |
|---|---|---|
| **Groq** (API) | El LLM que escribe el resumen y el juez del benchmark | Abrimos una cuenta gratuita en [console.groq.com](https://console.groq.com) → *API Keys* → *Create API Key*.|
| **Hugging Face** | Modelo de embeddings `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (~470 MB) | Se descarga solo la primera vez que se indexan las notas. No abrimos ninguna cuenta. |

**Solo en Windows:** PyTorch (lo usa el modelo de embeddings) necesita el
[Microsoft Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe). Si al indexar
aparece `OSError: [WinError 126] ... shm.dll`, instalarlo y reiniciar la terminal (lo tuvimos que hacer porque no lo teníamos).

---

## Instalación:

Los comandos usan `python`. **En Windows**, si `python` o `pip` no se reconocen, usar `py` y `py -m pip`
(pasa cuando Python se instaló sin la opción «Add python.exe to PATH»).

### 1. Clonar el repositorio

```bash
git clone https://github.com/cgogorza/preconsulta-neumonia
cd preconsulta-neumonia
```

### 2. Instalar las dependencias

```bash
python -m pip install -r requirements.txt
```

Opcional, pero recomendado: hacerlo dentro de un entorno virtual
(`python -m venv .venv` y activarlo antes de instalar).

### 3. Configurar la clave de Groq

Copiar `.env.example` como `.env` y poner la clave real:

```bash
cp .env.example .env          # en Windows: copy .env.example .env
```

```ini
GROQ_API_KEY=gsk_tu_clave_aca
```

El archivo `.env` **no se sube al repositorio** (está en `.gitignore`). Otras opciones del `.env`:

| Variable | Por defecto | Para qué |
|---|---|---|
| `GROQ_API_KEY` | (obligatoria) | Clave de Groq |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Modelo que escribe el resumen |
| `JUDGE_MODEL` | `openai/gpt-oss-20b` | Modelo juez del benchmark |

Esto lo hicimos para ver qué modelos habilita nuestra cuenta: `python scripts/listar_modelos_groq.py`.

### 4. Construir el índice RAG

```bash
python scripts/indexar_notas.py
```

Indexa las 19 notas clínicas simuladas en Chroma (carpeta `chroma_db/`, que no se sube al repositorio).
La primera vez descarga el modelo de embeddings. Tiene que terminar con:

```
Indexadas 19 notas en chroma_db/
  P-0217: 8 notas
  P-0388: 3 notas
  P-0451: 4 notas
  P-0120: 4 notas
```

### 5. Correr el primer caso

El dataset y el modelo entrenado **ya vienen en el repositorio**, así que no hace falta entrenar nada.
Iniciar la interfaz:

```bash
python -m streamlit run app.py
```

Se abre el navegador en **http://localhost:8501** (si no se abre, copiar esa dirección, siempre se abrió ok).
La primera vez, Streamlit pide un email en la terminal: dejarlo vacío y apretar Enter.
Para cerrar la aplicación: **Ctrl + C** en la terminal.

---

## Cómo usar la interfaz

En la barra lateral se elige el **paciente** y la **pantalla**:

| Pantalla | Qué muestra |
|---|---|
| **Paciente** | El formulario de preconsulta (precargado con el caso de demostración; se puede editar). Si un dato es inválido, el flujo se **pausa** y repregunta. |
| **Médico** | El resumen con sus fuentes (colores: dorado = paciente, violeta = clasificador, verde = historial), lo que falta confirmar, el resultado de la verificación, la evidencia de las tres fuentes y los botones de revisión. |
| **Cómo se generó** | El grafo del agente y la traza del caso: repreguntas, predicción, puntajes del RAG, entrada y salida del LLM, intentos de la verificación. |
| **Explicabilidad** | Por qué el clasificador dio esa probabilidad (SHAP), «¿qué cambiaría?» con sliders, y errores y fairness por subgrupo. |

### Caso exitoso: paciente simulada A

1. Paciente: **Paciente simulada A (P-0217)**. Pantalla: **Paciente**.
2. Clic en **Enviar al equipo médico** (tarda entre 10 y 30 segundos).
3. Pantalla **Médico**. Se espera:
   - probabilidad **mayor a 0,99**, por encima del umbral (0,2);
   - el resumen incluye los signos vitales (38,9 °C, 91 %, 26 rpm, 104 lpm) y cita notas **solo de P-0217**,
     entre ellas la neumonía de 2023 (`N-2023-0412`) y el control de neumonología (`N-2024-0098`);
   - **Falta confirmar:** alergias a medicamentos (la paciente respondió «no sé»);
   - la verificación automática aprobada.
4. Clic en **Marcar como revisado**.

### Caso problemático: paciente simulado B

1. Paciente: **Paciente simulado B (P-0388)**. Pantalla: **Paciente**.
2. Clic en **Enviar al equipo médico**. El paciente escribió **3.76** como temperatura.
3. Se espera un aviso: *«Temperatura: 3.76 °C está fuera de rango (34–42 °C). ¿Quisiste decir 37,6?»*.
   El flujo está **pausado y el modelo todavía no se ejecutó**.
4. Clic en **Sí, es 37,6** (o escribir otro valor, o **No lo sé**).
5. Pantalla **Médico**. Se espera: probabilidad **0,07** (por debajo del umbral), *«No se encontraron
   antecedentes relevantes»* (el LLM descarta la vacuna antigripal que trajo el RAG) y, en **Falta
   confirmar**, la frecuencia cardíaca.

Si en el paso 4 se responde **No lo sé**, la temperatura queda como faltante y la probabilidad sube a 0,31:
la pantalla **Explicabilidad** muestra por qué (hallazgo 11 de `docs/hallazgos.md`).

### Sin interfaz: script con entradas preparadas

```bash
python scripts/correr_caso.py P-0217                 # caso exitoso
python scripts/correr_caso.py P-0388                 # caso problemático: pregunta en la terminal
python scripts/correr_caso.py --todos --auto         # los 4 pacientes, respondiendo solo
python scripts/correr_caso.py --grafo                # el grafo en formato Mermaid
```

Cada corrida se guarda en `salidas/<paciente>.json`.

---

## Cómo repetir la validación

### Benchmark de 5 casos con LLM-as-a-judge

```bash
python eval/benchmark.py                    # 3 corridas por caso (unos 5 a 10 minutos)
python eval/benchmark.py --repeticiones 1   # más rápido
python eval/benchmark.py --sin-juez         # solo chequeos por código
python eval/benchmark.py --casos C1 C4      # solo algunos casos
```

| Caso | Tipo | Paciente |
|---|---|---|
| C1 | Caso típico | A |
| C2 | Dato faltante (sin oxímetro) | D |
| C3 | Evidencia insuficiente | B |
| C4 | Restricción incumplida (temperatura 3.76) | B |
| C5 | A elección: aislamiento entre pacientes | C |

Los casos, con su entrada y su resultado esperado, están en `eval/casos.json`. El juez y su rúbrica, en
`eval/juez.py`. Los resultados se escriben en `eval/resultados/benchmark.md` (tabla y detalle por corrida),
`benchmark.json` y `revision_manual.md` (plantilla para revisar a mano una evaluación del juez).

**Resultados informados:** `eval/resultados/v2_rubrica_corregida/` (12 de 15 corridas aprobadas, con la
revisión manual) y, como evidencia del «antes», `eval/resultados/v1_rubrica_inicial/`. Como el LLM no
responde siempre igual, una nueva corrida puede dar resultados algo distintos.

### Otras verificaciones

```bash
python scripts/probar_rag.py           # RAG: Recall@3, MRR y umbral sugerido (ground truth en eval/relevancia_rag.json)
python scripts/analizar_fairness.py    # errores por subgrupo, fairness e importancia global (→ models/fairness.json)
```

### Regenerar los datos y el modelo (opcional)

Con semilla fija, dan exactamente los mismos resultados que los archivos incluidos:

```bash
python scripts/generar_datos.py        # → data/consultas_sinteticas.csv (4.812 consultas)
python scripts/entrenar_modelo.py      # → models/modelo_xgb.json, models/metricas.json, data/test.csv
```

---

## Estructura del repositorio

```
preconsulta-neumonia/
├─ app.py                    Interfaz en Streamlit
├─ requirements.txt          Dependencias con versiones fijas
├─ .env.example              Configuración de ejemplo (la real va en .env)
├─ src/                      Código del sistema
│  ├─ agente.py              Grafo de LangGraph: nodos, decisiones y pausas
│  ├─ validacion.py          Validación de los datos declarados
│  ├─ modelo.py              Clasificador (carga y predicción)
│  ├─ historial.py           RAG con Chroma, filtrado por paciente
│  ├─ resumen.py             Resumen con el LLM (instrucciones y salida estructurada)
│  ├─ verificacion.py        Chequeos del resumen por código
│  ├─ explicacion.py         SHAP de una predicción (extensión)
│  └─ llm.py                 Conexión con Groq
├─ scripts/                  Preparación de datos, modelo e índice; pruebas por terminal
├─ data/                     Dataset sintético, pacientes y notas clínicas simuladas
├─ models/                   Modelo entrenado, métricas y análisis de fairness
├─ eval/                     Benchmark: casos, juez, ground truth del RAG y resultados
└─ docs/                     Hallazgos e informe
```

---

## Problemas frecuentes: acá dejamos constancia de los conflictos con los que nos enfrentamos

| Síntoma | Solución |
|---|---|
| `python` o `pip` no se reconoce (Windows) | Usar `py` y `py -m pip`. Pasa cuando Python se instaló sin «Add python.exe to PATH». |
| `OSError: [WinError 126] ... shm.dll` al indexar | Instalar el Microsoft Visual C++ Redistributable (ver Requisitos). |
| `Falta GROQ_API_KEY` | Crear el archivo `.env` en la raíz del proyecto (paso 3). |
| `model_not_found` de Groq | El modelo no está habilitado en la cuenta: `python scripts/listar_modelos_groq.py` y elegir otro en el `.env`. |
| Error 429 (*rate limit*) de Groq | El plan gratuito limita los pedidos por minuto: el sistema reintenta solo; si persiste, esperar un minuto. |
| La app muestra resultados viejos después de actualizar el código | Cerrarla con Ctrl + C y volver a iniciarla. |
| `git pull` falla por archivos modificados | Los scripts regeneran archivos: `git restore .` y repetir `git pull`. |

---

## Documentación

- **`docs/hallazgos.md`**: los hallazgos del desarrollo y la evaluación, con su evidencia.
- **`docs/informe.md`**: informe del trabajo práctico (problema, decisiones, diagrama, resultados y limitaciones).
