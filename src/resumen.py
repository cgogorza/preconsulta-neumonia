"""Genera el "Resumen para revisión" con el LLM.

El LLM recibe tres fuentes (lo declarado por el paciente, el resultado del
clasificador y las notas recuperadas del historial) y devuelve una salida
ESTRUCTURADA (Pydantic, clase 3): cada oración trae la lista de sus fuentes.
Eso permite verificar el resumen con código (src/verificacion.py).

El LLM además toma una decisión: de las notas que trajo el RAG, cuáles son
pertinentes ante una sospecha de neumonía. Las que no, las descarta con un
motivo (por ejemplo, una vacuna antigripal sin relación con el cuadro).
"""
import json
import re
import unicodedata

from pydantic import BaseModel, Field

from src.llm import invocar_estructurado, llm

# ---------- Esquema de la salida ----------
class Oracion(BaseModel):
    texto: str = Field(description="Una oración del resumen, en castellano, en tono clínico neutro.")
    fuentes: list[str] = Field(description=(
        "Fuentes que respaldan la oración: 'PACIENTE', 'CLASIFICADOR', 'HISTORIAL' "
        "(solo para decir que no hay antecedentes) o el note_id de una nota citada."))
    inferencia: bool = Field(description="true si la oración combina fuentes para concluir algo "
                                         "que ninguna dice por sí sola.")


class NotaDescartada(BaseModel):
    note_id: str
    motivo: str = Field(description="Por qué no es pertinente para una sospecha de neumonía.")


class Resumen(BaseModel):
    notas_pertinentes: list[str] = Field(description="note_id de las notas candidatas que sí son pertinentes.")
    notas_descartadas: list[NotaDescartada] = Field(description="Notas candidatas que no son pertinentes.")
    oraciones: list[Oracion] = Field(description="Entre 3 y 6 oraciones.")
    falta_confirmar: list[str] = Field(description="Datos que faltan o que el médico debe confirmar.")


# ---------- Instrucciones fijas ----------
INSTRUCCIONES = """Sos un asistente que prepara un resumen para que un médico lo revise ANTES de una consulta.
No sos médico: NO diagnostiques, NO recomiendes tratamientos ni estudios, NO des consejos al paciente.

Reglas:
1. Separá tres fuentes: lo que declaró el paciente (fuente PACIENTE), el resultado del clasificador
   (fuente CLASIFICADOR) y los antecedentes del historial (fuente = note_id de la nota).
2. Primero decidí cuáles de las NOTAS CANDIDATAS son pertinentes ante una sospecha de neumonía
   (infecciones respiratorias, enfermedades pulmonares, vacunas antineumocócicas, radiografías de tórax).
   Una nota es pertinente AUNQUE descarte la neumonía: por ejemplo, una radiografía de tórax normal
   reciente o una exacerbación de EPOC le sirven al médico para comparar.
   Descartá las demás indicando el motivo. Solo podés citar notas candidatas que consideres pertinentes.
3. Citá cada nota por su note_id exacto. Nunca inventes identificadores ni datos que no estén en la entrada.
4. Una oración sobre el clasificador debe incluir la probabilidad EXACTAMENTE como viene en
   "probabilidad_texto" y decir si está por encima o por debajo del umbral.
5. Si ninguna nota es pertinente, escribí una oración que diga que no se encontraron antecedentes
   relevantes en el historial, con fuente HISTORIAL. La fuente HISTORIAL se usa SOLO para eso.
6. Marcá inferencia=true cuando una oración combine fuentes (por ejemplo, relacionar el dolor actual con
   una neumonía previa del mismo lado).
7. En falta_confirmar incluí TODOS los datos de "datos_faltantes", con su nombre, y lo que el médico
   debería confirmar a partir de las notas (por ejemplo, una vacuna indicada que no figura aplicada).
   Los datos faltantes van SOLO en falta_confirmar, no como oraciones del resumen.
8. La oración sobre lo que declaró el paciente debe incluir TODOS los signos vitales informados, con su
   valor y unidad (temperatura, saturación de oxígeno, frecuencia respiratoria y frecuencia cardíaca).
9. Escribí en castellano rioplatense neutro, entre 3 y 6 oraciones, sin comillas alrededor de los valores."""


def armar_entrada(estado: dict) -> dict:
    datos, pred, hist = estado["datos"], estado["prediccion"], estado["historial"]
    return {
        "paciente": {**estado["paciente"],
                     "declarado": {k: v for k, v in datos.items()}},
        "clasificador": {
            "probabilidad_texto": pred["probabilidad_texto"],
            "umbral": pred["umbral"],
            "por_encima_del_umbral": pred["sobre_umbral"],
            "variables_sin_dato": pred["variables_faltantes"],
        },
        "datos_faltantes": [f["etiqueta"] for f in estado["validacion"]["faltantes"]],
        "notas_candidatas": [
            {"note_id": n["note_id"], "fecha": n["fecha"], "tipo": n["tipo"], "texto": n["texto"]}
            for n in hist["recuperadas"]
        ],
    }


def generar_resumen(estado: dict, correcciones: list[str] | None = None) -> dict:
    mensajes = [("system", INSTRUCCIONES),
                ("human", json.dumps(armar_entrada(estado), ensure_ascii=False, indent=2))]
    if correcciones:
        # Patrón evaluador-optimizador (clase 6): se le devuelve lo que falló.
        mensajes.append(("human", "Tu resumen anterior no pasó la verificación. Corregí esto:\n- "
                                  + "\n- ".join(correcciones)))
    salida = invocar_estructurado(llm(), Resumen, mensajes)
    return limpiar(salida.model_dump())


def _limpiar_texto(txt: str) -> str:
    # Los LLM a veces escriben espacios especiales (fino, sin corte) o caracteres
    # de control que la terminal de Windows muestra mal. Se pasan a espacio normal.
    txt = "".join(" " if unicodedata.category(c) in ("Zs", "Zl", "Zp", "Cc") else c for c in txt)
    return re.sub(r" {2,}", " ", txt).strip()


def limpiar(resumen: dict) -> dict:
    for o in resumen["oraciones"]:
        o["texto"] = _limpiar_texto(o["texto"])
    resumen["falta_confirmar"] = [_limpiar_texto(f) for f in resumen["falta_confirmar"]]
    for d in resumen["notas_descartadas"]:
        d["motivo"] = _limpiar_texto(d["motivo"])
    return resumen
