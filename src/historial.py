"""Búsqueda en el historial clínico (RAG) con Chroma.

Cada nota clínica se indexa entera como un solo fragmento (chunk): son textos
cortos, y partirlas separaría un diagnóstico de su fecha o de su tratamiento.

La búsqueda siempre se filtra por patient_id DENTRO de Chroma, así nunca puede
devolver notas de otro paciente. Después se aplica un umbral de similitud: si
ninguna nota lo supera, se informa que no hay antecedentes relevantes
(caso de evidencia insuficiente que pide la consigna).
"""
from functools import lru_cache
from pathlib import Path

from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

ROOT = Path(__file__).resolve().parents[1]
CHROMA_DIR = ROOT / "chroma_db"
COLECCION = "notas_clinicas"
# Modelo multilingüe (las notas están en castellano). 384 dimensiones.
MODELO_EMBEDDINGS = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

K = 5          # cuántas notas candidatas se traen de cada paciente
# Similitud mínima para considerar relevante una nota. Calibrado con
# scripts/probar_rag.py sobre eval/relevancia_rag.json: 0.42 clasifica bien
# 17 de 19 notas. Se prioriza no perder antecedentes (recall): la nota de
# vacuna antigripal del paciente B (0.513) pasa el umbral aunque no es
# relevante, y la decide descartar el LLM en el paso 4.
UMBRAL = 0.42

# Lo que se busca en el historial además del motivo de consulta: los
# antecedentes que le importan al médico ante una sospecha de neumonía.
TEMAS_NEUMONIA = ("antecedentes de neumonía e infecciones respiratorias, internaciones, "
                  "EPOC o asma, vacuna antineumocócica, radiografía de tórax")


@lru_cache
def embeddings():
    return HuggingFaceEmbeddings(model_name=MODELO_EMBEDDINGS,
                                 encode_kwargs={"normalize_embeddings": True})


@lru_cache
def vector_store():
    return Chroma(
        collection_name=COLECCION,
        embedding_function=embeddings(),
        persist_directory=str(CHROMA_DIR),
        collection_metadata={"hnsw:space": "cosine"},  # score = similitud coseno
    )


def construir_consulta(motivo: str) -> str:
    return f"{motivo}. {TEMAS_NEUMONIA}"


def buscar_historial(patient_id: str, motivo: str, k: int = K, umbral: float = UMBRAL) -> dict:
    """Devuelve las notas del paciente separadas en recuperadas y descartadas."""
    store = vector_store()
    consulta = construir_consulta(motivo)
    indexadas = len(store.get(where={"patient_id": patient_id})["ids"])

    resultados = store.similarity_search_with_relevance_scores(
        consulta, k=min(k, indexadas) or 1, filter={"patient_id": patient_id})

    recuperadas, descartadas = [], []
    for doc, score in resultados:
        nota = {**doc.metadata, "score": round(score, 3), "texto": doc.metadata["texto"]}
        # Control de seguridad: el filtro de Chroma ya lo garantiza.
        assert nota["patient_id"] == patient_id, "Se recuperó una nota de otro paciente"
        (recuperadas if score >= umbral else descartadas).append(nota)

    return {
        "patient_id": patient_id,
        "consulta": consulta,
        "indexadas": indexadas,
        "umbral": umbral,
        "recuperadas": recuperadas,
        "descartadas": descartadas,
        "evidencia_suficiente": bool(recuperadas),
    }
