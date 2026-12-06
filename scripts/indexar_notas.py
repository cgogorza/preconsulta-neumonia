"""Paso 3 · Indexa las notas clínicas simuladas en Chroma.

Cada nota se guarda como un documento con su texto y su metadata
(patient_id, note_id, fecha, tipo). La metadata es la que permite filtrar
por paciente y citar la nota por su identificador y su fecha.

Uso:  python scripts/indexar_notas.py
Sale: carpeta chroma_db/ (no se sube a GitHub: cada uno la genera)
La primera vez descarga el modelo de embeddings (~470 MB) de Hugging Face.
"""
import json
import sys
from pathlib import Path

from langchain_core.documents import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.historial import vector_store  # noqa: E402

NOTAS = ROOT / "data" / "notas_clinicas.json"


def main():
    notas = json.loads(NOTAS.read_text(encoding="utf-8"))
    docs = [
        Document(
            # Lo que se convierte en embedding: tipo, fecha y texto de la nota.
            page_content=f"{n['tipo']} ({n['fecha']}). {n['texto']}",
            metadata=n,
        )
        for n in notas
    ]

    store = vector_store()
    store.reset_collection()  # se puede correr varias veces sin duplicar notas
    store.add_documents(docs, ids=[n["note_id"] for n in notas])

    por_paciente = {}
    for n in notas:
        por_paciente[n["patient_id"]] = por_paciente.get(n["patient_id"], 0) + 1
    print(f"Indexadas {len(docs)} notas en chroma_db/")
    for pid, cant in por_paciente.items():
        print(f"  {pid}: {cant} notas")


if __name__ == "__main__":
    main()
